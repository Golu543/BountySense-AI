# Windows PowerShell 5.1. No credentials, retries or validation submissions.
[CmdletBinding()]
param([switch]$AllowMetered, [ValidateRange(1, 5)][int]$Count = 1)

$ErrorActionPreference = 'Stop'
$base = 'https://loving-magic-production.up.railway.app'
$since = [DateTime]::UtcNow.AddSeconds(-5).ToString('yyyy-MM-ddTHH:mm:ssZ')
$health = Invoke-RestMethod "$base/health" -MaximumRedirection 0 -TimeoutSec 20
$ready = Invoke-RestMethod "$base/ready" -MaximumRedirection 0 -TimeoutSec 20
[PSCustomObject]@{Health=$health.status; Ready=$ready.status; Providers=($ready.providers -join ', ')}
if ($health.status -ne 'ok' -or $ready.status -ne 'ready') { throw 'Check health and quotas' }
if (!$AllowMetered) { return }
if ($ready.providers -notcontains 'tavily') { throw 'Tavily is not enabled' }
$questions = @(
    'Who designed the Sydney Opera House?',
    'What is the latest release of the Rust programming language?',
    'Where is the headquarters of the European Space Agency?',
    'What is the population of Indonesia according to the World Bank?',
    'Recent research on ocean heat uptake'
)
Write-Output "UTC start $since"
try {
    foreach ($q in ($questions | Select-Object -First $Count)) {
        $body = [Text.Encoding]::UTF8.GetBytes((@{query=$q} | ConvertTo-Json -Compress))
        $options = @{
            UseBasicParsing=$true
            MaximumRedirection=0
            Method='Post'
            Uri="$base/miner/v1/search"
            ContentType='application/json; charset=utf-8'
            Body=$body
            TimeoutSec=40
        }
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $r = Invoke-WebRequest @options
        $timer.Stop()
        $data = $r.Content | ConvertFrom-Json
        if ($r.StatusCode -ne 200 -or $r.Headers['Content-Type'] -notmatch 'charset=utf-8' -or
            (($data.PSObject.Properties.Name | Sort-Object) -join ',') -ne 'answer,brief,sources' -or
            [String]::IsNullOrWhiteSpace($data.answer) -or [String]::IsNullOrWhiteSpace($data.brief) -or
            $data.brief.Length -gt 80 -or $data.sources -isnot [Array] -or !$data.sources.Count -or
            ($data.sources | Where-Object { $_ -notmatch '^https://[^/ ]+/' })) {
            throw 'Invalid response'
        }
        [PSCustomObject]@{Id=$r.Headers['X-Request-ID']; Milliseconds=$timer.ElapsedMilliseconds
            Question=$q; Brief=$data.brief; Answer=$data.answer; Sources=($data.sources -join ', ')} | Format-List
        Start-Sleep -Milliseconds 1100
    }
} catch {
    if ($_.Exception.Response) {
        Write-Warning ("Status {0}, Retry-After {1}" -f [int]$_.Exception.Response.StatusCode,
            $_.Exception.Response.Headers['Retry-After'])
    }
    throw
} finally {
    Write-Output ("UTC end " + [DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ'))
}
