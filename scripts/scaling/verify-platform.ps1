# Run after starting Compose. Checks real registry and discovered gateway paths.
param([string]$Registry='http://127.0.0.1:8090',[string]$Gateway='http://127.0.0.1:8091')
$ErrorActionPreference='Stop'
$expected=[ordered]@{s1='live-traffic';s2='traffic-predictor';s3='construction-incidents';s4='parking-analytics';s5='weather-analytics';s6='transit-analytics';s7='gasoline-analytics'}
Invoke-RestMethod "$Registry/ready" -TimeoutSec 10 | Out-Host
$rows=@(foreach($key in $expected.Keys){
    $id=$expected[$key]
    try {
        $found=Invoke-RestMethod "$Registry/v1/services/$id" -TimeoutSec 10
        if (@($found.instances).Count -lt 1) {throw 'No registered instances'}
        $probe=Invoke-WebRequest "$Gateway/$key/ready" -UseBasicParsing -TimeoutSec 10
        $instance=[string]($probe.Headers['X-Service-Instance'] | Select-Object -First 1)
        if ($instance -notin @($found.instances.instance_id)) {throw 'Gateway instance not present in Find response'}
        [pscustomobject]@{Service=$key;Id=$id;Instances=@($found.instances).Count;Selected=$instance;Result='PASS'}
    } catch {
        [pscustomobject]@{Service=$key;Id=$id;Instances=0;Selected='';Result="FAIL: $($_.Exception.Message)"}
    }
})
$rows | Format-Table -AutoSize
if (@($rows | Where-Object Result -ne 'PASS').Count) {throw 'One or more services are not discoverable and ready; inspect Compose logs and data setup.'}
Write-Host 'PASS: all seven logical services discovered and routed to ready instances. This is not a domain-business or performance test.'
