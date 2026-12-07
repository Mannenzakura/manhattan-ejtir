param([Parameter(Mandatory=$true)][string]$Cache)
$Cache = (Resolve-Path -LiteralPath $Cache).Path
$expected = [ordered]@{
    'AnalysisFiles.zip'='c43320aae74988e2bfbd145d7f2870921e9dc1dc92a99da750e0b4dec85e0dd1'
    'tr09_d90_shp.zip'='f418ac957b5766942402e5e26e2f1afd1570c85682050922ba03b2500aaf30fd'
    'tr34_d90_shp.zip'='90b202904f61a134ca24c2b653e13c64b64faedf0697e6ac363d0357957f8f15'
    'tr36_d90_shp.zip'='74b4ab0cc87ee519d90200885f029e101513432b6ec98013a234d8863a0d42f8'
    'tr42_d90_shp.zip'='e717b9cda7915cb709dfdc3dfc93a5fe001f16fc04aef3bf11926d6498596dc1'
}
$receipts = [ordered]@{}
foreach($entry in $expected.GetEnumerator()){
    $name=$entry.Key
    if($name -eq 'AnalysisFiles.zip'){ $url='https://www.nymtc.org/sites/default/files/rfp/AnalysisFiles.zip' }
    else { $url='https://www2.census.gov/geo/tiger/PREVGENZ/tr/tr90shp/'+$name }
    $temporary=Join-Path $Cache ('receipt-'+$name)
    $response = Invoke-WebRequest -Uri $url -Headers @{'User-Agent'='OpenCity/1.0'} -TimeoutSec 45 -OutFile $temporary -PassThru -ErrorAction Stop
    $digest=(Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash.ToLowerInvariant()
    if($digest -ne $entry.Value){throw "Changed publisher input: $name $digest"}
    $initial=Join-Path $Cache $name
    if((Test-Path -LiteralPath $initial) -and (Get-FileHash -LiteralPath $initial -Algorithm SHA256).Hash.ToLowerInvariant() -ne $digest){throw "Different initial archive: $name"}
    $receipts[$name]=[ordered]@{url=$url;bytes=(Get-Item -LiteralPath $temporary).Length;checksum=$digest;http_status=[int]$response.StatusCode;fetched_utc=[DateTimeOffset]::UtcNow.ToString('o');detail='Official publisher original fetched again with OpenCity/1.0. Byte hash matches original pinned acquisition.'}
    $receipts | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $Cache 'history_receipts.json') -Encoding utf8
}

