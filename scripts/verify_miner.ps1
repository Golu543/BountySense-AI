# Windows PowerShell 5.1. No credentials, retries or validation submissions.
[CmdletBinding()]
param(
    [switch]$AllowMetered,
    [switch]$Review,
    [switch]$ExportReport,
    [ValidateSet('Regression', 'Independent')][string]$Group = 'Regression',
    [ValidateRange(1, 5)][int]$Count = 1
)

$ErrorActionPreference = 'Stop'
$base = 'https://loving-magic-production.up.railway.app'
$since = [DateTime]::UtcNow.AddSeconds(-5).ToString('yyyy-MM-ddTHH:mm:ssZ')
$health = Invoke-RestMethod "$base/health" -MaximumRedirection 0 -TimeoutSec 20
$ready = Invoke-RestMethod "$base/ready" -MaximumRedirection 0 -TimeoutSec 20
Write-Output ("Health {0}, readiness {1}, providers {2}" -f $health.status, $ready.status, ($ready.providers -join ', '))
if ($health.status -ne 'ok' -or $ready.status -ne 'ready') { throw 'Check health and quotas' }
if (!$AllowMetered) { return }
if ($ready.providers -notcontains 'tavily') { throw 'Tavily is not enabled' }
$utf8 = [Text.UTF8Encoding]::new($false)
$records = [Collections.Generic.List[object]]::new()
if ($ExportReport) {
    $dir = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
    $root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')).TrimEnd('\') + '\'
    if ($dir.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Configure a temporary directory outside the repository.'
    }
    $path = Join-Path $dir ("miner-review-" + [Guid]::NewGuid().ToString('N') + ".json")
}
$questions = @(
    'Who designed the Sydney Opera House?',
    'What is the latest release of the Rust programming language?',
    'Where is the headquarters of the European Space Agency?',
    'What is the population of Indonesia according to the World Bank?',
    'Recent research on ocean heat uptake'
)
if ($Group -eq 'Independent') {
    $questions = @(
        'Who wrote The Left Hand of Darkness?',
        'What is the latest stable release of the Julia programming language?',
        'Where is the headquarters of the International Maritime Organization?',
        'What was the population of Argentina in 2023?',
        'Recent research on coastal wetlands'
    )
}
Write-Output "UTC start $since, group $Group"
function Add-ReviewRecord($status, $headers, $quality) {
    $id = [string]$headers['X-Request-ID']
    if ($id -notmatch '^[a-zA-Z0-9-]{1,80}$') { $id = '' }
    $records.Add([PSCustomObject]@{
        Case=$attempted; Utc=$utc; Status=$status; Id=$id
        Milliseconds=$timer.ElapsedMilliseconds; Quality=$quality
    })
}
$encoding = [Console]::OutputEncoding
$attempted = $success = $supported = $incorrect = $insufficient = $unreviewed = 0
try {
    [Console]::OutputEncoding = $utf8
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
        $utc = [DateTime]::UtcNow.ToString('o')
        $timer = [Diagnostics.Stopwatch]::StartNew()
        $attempted++
        try {
            $r = Invoke-WebRequest @options
        } catch {
            $timer.Stop()
            $failed = $_.Exception.Response
            if (!$failed) {
                Add-ReviewRecord 0 @{} 'Unanswered'
                $records[-1]
                throw 'Transport failure. No retries.'
            }
            $status = [int]$failed.StatusCode
            Add-ReviewRecord $status $failed.Headers 'Unanswered'
            $records[-1]
            if ($failed.Headers['Retry-After']) { Write-Warning "Honor Retry-After $($failed.Headers['Retry-After'])" }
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
        Add-ReviewRecord 200 $r.Headers 'Insufficient'
        $insufficient++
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
        $insufficient--
        $quality = 'Unreviewed'
        $display = [PSCustomObject]@{
            Case=$attempted; Utc=$utc; Id=$records[-1].Id; Status=200
            Milliseconds=$timer.ElapsedMilliseconds; Answer=$data.answer
            Brief=$data.brief; Sources=($data.sources -join ', ')
        }
        $display | Format-List | Out-Host
        if ($data.brief -match '^(No qualifying|No GitHub|A matching public record)') {
            $quality = 'Insufficient'
        } elseif ($Review) {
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
        $records[-1].Quality = $quality
        $records[-1]
        if ($r.Headers['X-Search-Limited'] -eq '1' -or $r.Headers['Retry-After']) {
            throw 'Provider unavailable or limited despite fallback success. No retries.'
        }
        Start-Sleep -Milliseconds 1100
    }
} finally {
    [Console]::OutputEncoding = $encoding
    $summary = [PSCustomObject]@{
        Attempted=$attempted; HttpSuccess=$success; Unanswered=($attempted - $success)
        Supported=$supported; Incorrect=$incorrect; Insufficient=$insufficient; Unreviewed=$unreviewed
        UtcEnd=[DateTime]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ssZ')
    }
    $summary
    if ($ExportReport) {
        # Exclude questions, answers, source URLs, error bodies and headers.
        $json = @{Group=$Group; Cases=$records.ToArray(); Summary=$summary} | ConvertTo-Json -Depth 5
        [IO.File]::WriteAllText($path, $json, $utf8)
        Write-Host "Saved sanitized report $path"
    }
}
