# Run only against the local classroom deployment. Restores the stopped registry.
$ErrorActionPreference='Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
$registry='http://127.0.0.1:8090'
$baseline=Invoke-RestMethod "$registry/v1/services" -TimeoutSec 5
if (!$baseline.services.Count) { throw 'No service ready before failover.' }
try {
    docker compose stop registry-1
    if ($LASTEXITCODE -ne 0) { throw 'Failed to stop registry-1' }
    Start-Sleep -Seconds 6
    1..5 | ForEach-Object {
        $found=Invoke-RestMethod "$registry/v1/services" -TimeoutSec 5
        if (!$found.services.Count) {throw 'Discovery returned no services during failover.'}
        Write-Host "Discovery request $_ succeeded with registry-1 stopped."
    }
} finally { docker compose start registry-1; if ($LASTEXITCODE -ne 0) {throw 'Failed to restore registry-1'} }
Start-Sleep -Seconds 6
Invoke-RestMethod "$registry/ready" -TimeoutSec 5
Write-Host 'PASS: registry discovery while primary stopped and endpoint ready after recovery.'
