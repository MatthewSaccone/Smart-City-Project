# Run once from Windows PowerShell as an authorized Google Cloud administrator.
# Creates a keyless GitHub identity; does not create any VM, disk or service-account key.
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
function Gc {
    & gcloud @args
    if ($LASTEXITCODE -ne 0) { throw "Google Cloud command failed. Stop and inspect the error; do not grant broader roles to bypass it." }
}
Gc services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com "--project=$Project"
$Number = (Gc projects describe $Project '--format=value(projectNumber)').Trim()
Gc iam service-accounts create scms-github-deploy '--display-name=Smart City GitHub deployment' "--project=$Project"
Gc iam workload-identity-pools create $Pool '--location=global' '--display-name=Smart City GitHub' "--project=$Project"
$Condition = "assertion.repository_id == '$RepositoryId' && assertion.repository_owner_id == '$OwnerId' && assertion.ref == 'refs/heads/main' && assertion.workflow_ref == '$Repository/.github/workflows/ci.yml@refs/heads/main' && (assertion.event_name == 'push' || assertion.event_name == 'workflow_dispatch')"
Gc iam workload-identity-pools providers create-oidc $Provider "--project=$Project" '--location=global' "--workload-identity-pool=$Pool" '--issuer-uri=https://token.actions.githubusercontent.com' '--attribute-mapping=google.subject=assertion.sub,attribute.repository_id=assertion.repository_id' "--attribute-condition=$Condition"
$Principal = "principalSet://iam.googleapis.com/projects/$Number/locations/global/workloadIdentityPools/$Pool/attribute.repository_id/$RepositoryId"
Gc iam service-accounts add-iam-policy-binding $SA "--project=$Project" "--member=$Principal" '--role=roles/iam.workloadIdentityUser' '--condition=None'
# Project read-only metadata; SSH-key write permission is scoped to the existing VM.
Gc projects add-iam-policy-binding $Project "--member=serviceAccount:$SA" '--role=roles/compute.viewer' '--condition=None'
Gc iam roles create scmsVmSshMetadata "--project=$Project" '--title=Smart City VM SSH metadata' '--permissions=compute.instances.setMetadata' '--stage=GA'
Gc compute instances add-iam-policy-binding $VM "--project=$Project" "--zone=$Zone" "--member=serviceAccount:$SA" "--role=$Role" '--condition=None'
$InstanceId = (Gc compute instances describe $VM "--project=$Project" "--zone=$Zone" '--format=value(id)').Trim()
Write-Host "`nAdd these GitHub repository Actions variables:"
Write-Host "GCP_WIF_PROVIDER=projects/$Number/locations/global/workloadIdentityPools/$Pool/providers/$Provider"
Write-Host "GCP_DEPLOY_SERVICE_ACCOUNT=$SA"
Write-Host "GCE_INSTANCE_ID=$InstanceId"
Write-Host 'DEPLOY_ENABLED=false (set true only after CI passes and IAP/host key are configured)'
Write-Host "`nIn the Google Cloud IAP SSH and TCP Resources tab grant $SA IAP-secured Tunnel User on smart-city-vm ONLY, condition destination.port == 22."
Write-Host 'Do not create a service account JSON key. If OS Login is enabled or metadata SSH is blocked by policy, stop; this setup assumes the existing metadata-based Matth SSH login.'
