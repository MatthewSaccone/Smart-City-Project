# Trusted local operator only. Never exposes a Docker socket or web management API.
param(
    [Parameter(Mandatory=$true)][ValidateSet('Start','Remove','Demo')][string]$Action,
    [ValidateSet('live-traffic')][string]$Service = 'live-traffic',
    [string]$InstanceName,
    [string]$Registry = 'http://127.0.0.1:8090',
    [string]$Gateway = 'http://127.0.0.1:8091'
)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
$serviceKey = 's1'
function Docker-Checked { & docker @args; if ($LASTEXITCODE -ne 0) { throw "Docker command failed (exit $LASTEXITCODE)" } }
function Find-Instances {
    try { @((Invoke-RestMethod "$Registry/v1/services/$Service" -TimeoutSec 5).instances) }
    catch { if ($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 503) { @() } else { throw } }
}
function Wait-Until($Condition, [string]$Message, [int]$Seconds=90) {
    $end=(Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $end) { if (& $Condition) { return }; Start-Sleep -Milliseconds 500 }
    throw $Message
}
function Get-ContainerIp([string]$Name) {
    $inspect = (Docker-Checked inspect $Name | ConvertFrom-Json)[0]
    $network = @($inspect.NetworkSettings.Networks.PSObject.Properties.Value)
    if ($network.Count -ne 1 -or !$network[0].IPAddress) { throw 'Expected one Compose network with an IPv4 address.' }
    $network[0].IPAddress
}
function Start-Replica {
    $script:Name = "scms-extra-$Service-$([guid]::NewGuid().ToString('N').Substring(0,8))"
    # S1 is safe here only with its shared DB and no independently enabled poller.
    if ($Service -eq 'live-traffic') {
        $base = Docker-Checked compose ps -q live-traffic
        if (!$base) { throw 'Start original service first.' }
        $inspect = (Docker-Checked inspect $base | ConvertFrom-Json)[0]
        if (@($inspect.Config.Env | Where-Object {$_ -match '^(S1_.*SOURCE_URL|TRAFFIC_.*SOURCE_URL)=[^ ]+'}).Count) { throw 'Disable the separate ingestion poller before scaling S1.' }
    }
    try {
        # `compose run` does not publish service host ports; existing 8081/8087 stay intact.
        Docker-Checked compose run --no-deps -d --name $Name $Service | Out-Host
        $script:Endpoint = "http://$(Get-ContainerIp $Name):8080"
        Wait-Until { @(Find-Instances | Where-Object {$_.endpoint.TrimEnd('/') -eq $Endpoint}).Count -eq 1 } 'Replica did not become ready and registered.'
        $script:Identity = (Find-Instances | Where-Object {$_.endpoint.TrimEnd('/') -eq $Endpoint}).instance_id
        Write-Host "Registered $Name ($Identity)"
    } catch {
        & docker rm -f $Name 2>$null | Out-Null
        throw
    }
}
function Remove-Replica([string]$Name) {
    if ($Name -notmatch "^scms-extra-$Service-[a-f0-9]{8}$") { throw 'Only controller-created replicas can be removed.' }
    $inspect = (Docker-Checked inspect $Name | ConvertFrom-Json)[0]
    if ($inspect.Config.Labels.'com.docker.compose.service' -ne $Service -or $inspect.Config.Labels.'com.docker.compose.project' -ne 'smart-city-microservices') { throw 'Not a replica of this project/service.' }
    $ep = "http://$(Get-ContainerIp $Name):8080"
    # Local drain flag prevents the client from re-publishing while the process finishes requests.
    Docker-Checked exec $Name python -c "from pathlib import Path; Path('/tmp/scms-drain').touch()" | Out-Null
    Wait-Until { @(Find-Instances | Where-Object {$_.endpoint.TrimEnd('/') -eq $ep}).Count -eq 0 } 'Replica still discoverable; not stopping it.'
    # Graceful Uvicorn shutdown drains in-flight requests before lifespan exits.
    Docker-Checked stop --time 30 $Name | Out-Null
    Docker-Checked rm $Name | Out-Null
    Write-Host "Removed $Name"
}
if ($Action -eq 'Start') { Start-Replica; Find-Instances | Format-Table instance_id,endpoint,status; return }
if ($Action -eq 'Remove') { if (!$InstanceName) {throw 'Supply -InstanceName from Start output.'}; Remove-Replica $InstanceName; return }
$original = @(Find-Instances)
if ($original.Count -ne 1) { throw 'Demo expects exactly one ready original instance.' }
Start-Replica
try {
    $ids = @()
    $Path = "/$serviceKey/health"
    $Headers = @{}
    # Optional authenticated business request to prove actual S1 execution.
    # Token is supplied by the operator, never logged or stored.
    if ($env:SCMS_ACCESS_TOKEN) {
        $Path = "/s1/v1/traffic/congestion/area?latitude=43.0096&longitude=-81.2737&radius_m=1000"
        $Headers = @{Authorization="Bearer $env:SCMS_ACCESS_TOKEN"}
    }
    foreach ($i in 1..8) { $r=Invoke-WebRequest "$Gateway$Path" -Headers $Headers -UseBasicParsing -TimeoutSec 10; $ids += [string]($r.Headers['X-Service-Instance'] | Select-Object -First 1) }
    $ids | Group-Object | Format-Table Name,Count
    if ($ids -notcontains $Identity -or $ids -notcontains $original[0].instance_id) { throw 'Did not observe requests reaching both instances.' }
} finally { Remove-Replica $Name }
$remaining=@(Find-Instances)
if ($remaining.Count -ne 1 -or $remaining[0].instance_id -ne $original[0].instance_id) { throw 'Original instance not preserved.' }
Invoke-RestMethod "$Gateway/$serviceKey/health" -TimeoutSec 10
Write-Host 'PASS: runtime provision, discover, route to both, drain, remove, original remains.'
