param([ValidateSet('calibration','test','diagnostic')][string]$Split='calibration')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
$conf=Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'protocol.json')|ConvertFrom-Json
$dir=Join-Path $PSScriptRoot 'raw'
New-Item -ItemType Directory -Force -Path $dir |Out-Null
function Invoke-CityRetry([scriptblock]$Request) {
    for($attempt=1;$attempt -le 4;$attempt++){
        try { return (& $Request) }
        catch {
            if($attempt -eq 4){throw}
            Start-Sleep -Seconds (2*$attempt)
        }
    }
}
foreach ($day in $conf.$Split) {
  foreach($window in $conf.windows.psobject.Properties.Name) {
    $name=('fdr_'+$day.Replace('-','')+'_'+$window)
    $raw=Join-Path $dir ($name+'.csv')
    $receipt=Join-Path $dir ($name+'.receipt.json')
    if((Test-Path -LiteralPath $raw) -and (Test-Path -LiteralPath $receipt)){
      $r=Get-Content -LiteralPath $receipt -Raw |ConvertFrom-Json
      if((Get-FileHash -LiteralPath $raw).Hash.ToLowerInvariant() -ne $r.sha256){throw "Frozen output changed $raw"}
      continue
    }
    $from=$day+'T'+('{0:D2}' -f $conf.windows.$window[0])+':00:00.000'
    $end=$day+'T'+('{0:D2}' -f $conf.windows.$window[1])+':00:00.000'
    $ids=($conf.corridors |ForEach-Object { "'"+$_+"'" })-join ','
    $condition="upper(borough)='MANHATTAN' AND link_id in ($ids) AND data_as_of >= '$from' AND data_as_of < '$end'"
    $where=[uri]::EscapeDataString($condition)
    $api='https://data.cityofnewyork.us/resource/i4gi-tjb9.'
    $url=$api+'csv?%24where='+$where+'&%24order=data_as_of%2Clink_id%2Cid&%24limit=50000'
    $counturl=$api+'json?%24where='+$where+'&%24select=count%28%2A%29%20as%20n'
    $countReply=Invoke-CityRetry {Invoke-RestMethod -HttpVersion 1.1 -TimeoutSec 35 -Uri $counturl}
    $expected=[int](@($countReply)[0].n)
    if($expected -ge 50000){throw 'Result potentially truncated'}
    $resp=Invoke-CityRetry {Invoke-WebRequest -HttpVersion 1.1 -UseBasicParsing -TimeoutSec 45 -Uri $url -OutFile ($raw+'.part') -PassThru}
    $rows=@(Import-Csv -LiteralPath ($raw+'.part'))
    if($rows.Count -ne $expected){throw 'Server row count differs from download'}
    Move-Item -LiteralPath ($raw+'.part') -Destination $raw -Force
    $record=[ordered]@{url=$url;rowcount_url=$counturl;source_id='i4gi-tjb9';fetched_utc=[DateTime]::UtcNow.ToString('o');sha256=(Get-FileHash -LiteralPath $raw).Hash.ToLowerInvariant();bytes=(Get-Item -LiteralPath $raw).Length;raw_rows=$expected;local_date=$day;window=$window;timezone=$conf.local_timezone;http_status=[int]$resp.StatusCode}
    $record|ConvertTo-Json -Depth 3|Set-Content -LiteralPath $receipt -Encoding utf8
    Write-Output "$name archived $expected source rows"
  }
}
