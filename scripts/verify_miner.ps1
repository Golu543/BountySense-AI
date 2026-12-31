# Windows PowerShell 5.1. No credentials, retries or validation submissions.
[CmdletBinding()]
param([switch]$AllowMetered, [switch]$Review, [ValidateRange(1, 5)][int]$Count = 1)

$ErrorActionPreference = 'Stop'
$base = 'https://loving-magic-production.up.railway.app'
$since = [DateTime]::UtcNow.AddSeconds(-5).ToString('yyyy-MM-ddTHH:mm:ssZ')
$health = Invoke-RestMethod "$base/health" -MaximumRedirection 0 -TimeoutSec 20
$ready = Invoke-RestMethod "$base/ready" -MaximumRedirection 0 -TimeoutSec 20
Write-Output ("Health {0}, readiness {1}, providers {2}" -f $health.status, $ready.status, ($ready.providers -join ', '))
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
$attempted = $success = $supported = $incorrect = $insufficient = $unreviewed = 0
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
        $attempted++
        try {
            $r = Invoke-WebRequest @options
        } catch {
            $timer.Stop()
            $failed = $_.Exception.Response
            if (!$failed) { throw 'Transport failure. No retries.' }
            $status = [int]$failed.StatusCode
            [PSCustomObject]@{
                Case=$attempted; Status=$status; Id=$failed.Headers['X-Request-ID']
                Milliseconds=$timer.ElapsedMilliseconds; Quality='Unanswered'
                RetryAfter=$failed.Headers['Retry-After']
            }
            if ($status -notin 404,422 -or $failed.Headers['Retry-After'] -or
                $failed.Headers['X-Search-Limited'] -eq '1') {
                throw "Stopped on HTTP $status or provider limit. No retries."
            }
            Start-Sleep -Milliseconds 1100
            continue
        }
        $timer.Stop()
        if ($r.StatusCode -ne 200) { throw "Unexpected HTTP $($r.StatusCode)" }
        $success++
        $data = $r.Content | ConvertFrom-Json
        if ($r.Headers['Content-Type'] -notmatch 'charset=utf-8' -or
            (($data.PSObject.Properties.Name | Sort-Object) -join ',') -ne 'answer,brief,sources' -or
            $data.answer -isnot [string] -or $data.brief -isnot [string] -or
            [String]::IsNullOrWhiteSpace($data.answer) -or [String]::IsNullOrWhiteSpace($data.brief) -or
            $data.brief.Length -gt 80 -or $data.sources -isnot [Array] -or !$data.sources.Count -or
            ($data.sources | Where-Object { $_ -notmatch '^https://[^/ ]+/' })) {
            throw 'Invalid response'
        }
        # Count a fact only after reviewing the answer and supporting citation.
        $quality = 'Unreviewed'
        if ($data.brief -match '^(No qualifying|No GitHub|A matching public record)') {
            $quality = 'Insufficient'
        } elseif ($Review) {
            Write-Host ("Case {0} - {1}" -f $attempted, $data.answer)
            Write-Host ($data.sources -join ', ')
            switch (Read-Host 'Supported (s), incorrect (i), insufficient (u), or Enter to skip') {
                's' { $quality = 'Supported' }
                'i' { $quality = 'Incorrect' }
                'u' { $quality = 'Insufficient' }
            }
        }
        switch ($quality) {
            'Supported' { $supported++ }
            'Incorrect' { $incorrect++ }
            'Insufficient' { $insufficient++ }
            default { $unreviewed++ }
        }
        [PSCustomObject]@{
            Case=$attempted; Status=200; Id=$r.Headers['X-Request-ID']
            Milliseconds=$timer.ElapsedMilliseconds; Quality=$quality
            Brief=$data.brief; Sources=($data.sources -join ', ')
        }
        if ($r.Headers['X-Search-Limited'] -eq '1' -or $r.Headers['Retry-After']) {
            throw 'Provider unavailable or limited despite fallback success. No retries.'
        }
        Start-Sleep -Milliseconds 1100
    }
} finally {
    [PSCustomObject]@{
        Attempted=$attempted; HttpSuccess=$success; Unanswered=($attempted - $success)
        Supported=$supported; Incorrect=$incorrect; Insufficient=$insufficient; Unreviewed=$unreviewed
        UtcEnd=[DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    }
}
