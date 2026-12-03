# Restart-safe setup for the existing Smart City VM; Windows PowerShell 5.1+.
# Parse JSON lists without capturing a nested array in Windows PowerShell 5.1.
param([Parameter(Mandatory=$true)][string]$Repository,
      [Parameter(Mandatory=$true)][string]$RepositoryId,
      [Parameter(Mandatory=$true)][string]$OwnerId)
$ErrorActionPreference = 'Stop'
if ($Repository -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$' -or $RepositoryId -notmatch '^\d+$' -or $OwnerId -notmatch '^\d+$') { throw 'Supply OWNER/REPO and numeric GitHub repository/owner IDs.' }
$Project = 'smart-city-demo-515718'
$Zone = 'northamerica-northeast2-a'
$VM = 'smart-city-vm'
$Pool = 'scms-github'
$Provider = 'main-branch'
$SA = "scms-github-deploy@$Project.iam.gserviceaccount.com"
$Role = "projects/$Project/roles/scmsVmSshMetadata"
function Invoke-GCloud {
    & gcloud @args
    if ($LASTEXITCODE -ne 0) { throw 'Google Cloud command failed. Stop and inspect the error; do not grant broader roles to bypass it.' }
}
Invoke-GCloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com "--project=$Project"
$Number = (Invoke-GCloud projects describe $Project '--format=value(projectNumber)').Trim()
if ($Number -ne '919511208368') { throw 'Unexpected project number.' }
$Accounts = ConvertFrom-Json -InputObject ((Invoke-GCloud iam service-accounts list "--project=$Project" '--format=json') -join "`n")
$Existing = $Accounts | Where-Object { $_.email -ceq $SA }
if ($Existing) {
    # Describe the exact account; do not evaluate a collection of disabled flags.
    $Account = ConvertFrom-Json -InputObject ((Invoke-GCloud iam service-accounts describe $SA "--project=$Project" '--format=json') -join "`n")
    if ($Account.email -cne $SA) { throw 'Unexpected deployment account returned.' }
    if ($Account.disabled -eq $true) { throw 'Existing deployment service account is disabled in Google Cloud. Review manually.' }
    Write-Host "Reusing existing service account: $SA"
} else {
    Invoke-GCloud iam service-accounts create scms-github-deploy '--display-name=Smart City GitHub deployment' "--project=$Project"
}
$Pools = ConvertFrom-Json -InputObject ((Invoke-GCloud iam workload-identity-pools list '--location=global' "--project=$Project" '--show-deleted' '--format=json') -join "`n")
$PoolName = "projects/$Number/locations/global/workloadIdentityPools/$Pool"
$Existing = $Pools | Where-Object { $_.name -ceq $PoolName }
if ($Existing) {
    if ($Existing.state -ne 'ACTIVE' -or $Existing.disabled -eq $true) { throw 'Existing identity pool is not active. Review manually.' }
    Write-Host "Reusing existing identity pool: $Pool"
} else {
    Invoke-GCloud iam workload-identity-pools create $Pool '--location=global' '--display-name=Smart City GitHub' "--project=$Project"
}
$Condition = "assertion.repository_id == '$RepositoryId' && assertion.repository_owner_id == '$OwnerId' && assertion.ref == 'refs/heads/main' && assertion.workflow_ref == '$Repository/.github/workflows/ci.yml@refs/heads/main' && (assertion.event_name == 'push' || assertion.event_name == 'workflow_dispatch')"
$Providers = ConvertFrom-Json -InputObject ((Invoke-GCloud iam workload-identity-pools providers list "--project=$Project" '--location=global' "--workload-identity-pool=$Pool" '--show-deleted' '--format=json') -join "`n")
$ProviderName = "$PoolName/providers/$Provider"
$Existing = $Providers | Where-Object { $_.name -ceq $ProviderName }
if ($Existing) {
    $Details = Invoke-GCloud iam workload-identity-pools providers describe $Provider "--project=$Project" '--location=global' "--workload-identity-pool=$Pool" '--format=json' | ConvertFrom-Json
    if ($Details.state -ne 'ACTIVE' -or $Details.disabled -eq $true -or $Details.oidc.issuerUri -cne 'https://token.actions.githubusercontent.com' -or $Details.attributeCondition -cne $Condition -or $Details.attributeMapping.'google.subject' -cne 'assertion.sub' -or $Details.attributeMapping.'attribute.repository_id' -cne 'assertion.repository_id' -or @($Details.oidc.allowedAudiences | Where-Object { $_ }).Count -ne 0) {
        throw 'Existing identity provider differs from the intended configuration. Review manually; no trust policy was overwritten.'
    }
    Write-Host "Reusing verified identity provider: $Provider"
} else {
    Invoke-GCloud iam workload-identity-pools providers create-oidc $Provider "--project=$Project" '--location=global' "--workload-identity-pool=$Pool" '--issuer-uri=https://token.actions.githubusercontent.com' '--attribute-mapping=google.subject=assertion.sub,attribute.repository_id=assertion.repository_id' "--attribute-condition=$Condition"
}
# The pool-scoped principal binding must not also trust unrelated providers.
$Providers = ConvertFrom-Json -InputObject ((Invoke-GCloud iam workload-identity-pools providers list "--project=$Project" '--location=global' "--workload-identity-pool=$Pool" '--format=json') -join "`n")
if (@($Providers | Where-Object { $_.name -and $_.name -cne $ProviderName }).Count -ne 0) { throw 'Unexpected additional provider in the deployment identity pool. Review manually.' }
$Roles = ConvertFrom-Json -InputObject ((Invoke-GCloud iam roles list "--project=$Project" '--show-deleted' '--format=json') -join "`n")
$Existing = $Roles | Where-Object { $_.name -ceq $Role }
if ($Existing) {
    $Details = Invoke-GCloud iam roles describe scmsVmSshMetadata "--project=$Project" '--format=json' | ConvertFrom-Json
    if ($Details.deleted -eq $true -or $Details.stage -eq 'DISABLED' -or @($Details.includedPermissions).Count -ne 1 -or $Details.includedPermissions[0] -cne 'compute.instances.setMetadata') { throw 'Existing custom role differs from the intended single-permission role. Review manually.' }
    Write-Host "Reusing verified custom role: $Role"
} else {
    Invoke-GCloud iam roles create scmsVmSshMetadata "--project=$Project" '--title=Smart City VM SSH metadata' '--permissions=compute.instances.setMetadata' '--stage=GA'
}
$Principal = "principalSet://iam.googleapis.com/projects/$Number/locations/global/workloadIdentityPools/$Pool/attribute.repository_id/$RepositoryId"
Invoke-GCloud iam service-accounts add-iam-policy-binding $SA "--project=$Project" "--member=$Principal" '--role=roles/iam.workloadIdentityUser' '--condition=None'
Invoke-GCloud projects add-iam-policy-binding $Project "--member=serviceAccount:$SA" '--role=roles/compute.viewer' '--condition=None'
Invoke-GCloud compute instances add-iam-policy-binding $VM "--project=$Project" "--zone=$Zone" "--member=serviceAccount:$SA" "--role=$Role" '--condition=None'
$InstanceId = (Invoke-GCloud compute instances describe $VM "--project=$Project" "--zone=$Zone" '--format=value(id)').Trim()
Write-Host "`nAdd these GitHub repository Actions variables:"
Write-Host "GCP_WIF_PROVIDER=$ProviderName"
Write-Host "GCP_DEPLOY_SERVICE_ACCOUNT=$SA"
Write-Host "GCE_INSTANCE_ID=$InstanceId"
Write-Host 'DEPLOY_ENABLED=false (set true only after CI passes and IAP/host key are configured)'
Write-Host "`nIn the Google Cloud IAP SSH and TCP Resources tab grant $SA IAP-secured Tunnel User on smart-city-vm ONLY, condition destination.port == 22."
Write-Host 'Do not create a service account JSON key. If OS Login is enabled or metadata SSH is blocked by policy, stop; this setup assumes the existing metadata-based Matth SSH login.'
