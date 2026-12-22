# ai: claude-sonnet-5-5 | 2026-12-22
<#
.SYNOPSIS
    Copies the nightly database dumps from the server to this machine (the offsite layer).

.DESCRIPTION
    Runs on sapling, normally from a daily scheduled task (see docs/SERVER_RUNBOOK.md, step 9).
    Copies every costco_prices-*.dump that is not already here, verifying each by size before it
    gets its real name, then prunes local copies older than -KeepDays.

    It exits non-zero, which Task Scheduler reports as a failed run, when:
      * the server cannot be reached (exit 1),
      * the server has no dumps at all (exit 1), or
      * the newest dump on the server is older than -MaxAgeHours, meaning the server's own
        nightly backup has stopped (exit 2).

    Requires key-based SSH to the server. The key must be loaded in the Windows ssh-agent
    (ssh-add), because the task runs without a terminal and BatchMode forbids prompting.

.PARAMETER Server
    user@host of the server. Defaults to $env:COSTCO_DEPLOY_SERVER.
.PARAMETER RemoteDir
    Backup directory on the server, relative to its home. Default: backups/costcoprices.
.PARAMETER Dest
    Local destination folder. Default: F:\Backups\costcoprices.
.PARAMETER KeepDays
    Local copies older than this are deleted. Default: 30.
.PARAMETER MaxAgeHours
    Fail if the newest server dump is older than this. Default: 36 (one missed night).
#>
[CmdletBinding()]
param(
    [string]$Server = $env:COSTCO_DEPLOY_SERVER,
    [string]$RemoteDir = 'backups/costcoprices',
    [string]$Dest = 'F:\Backups\costcoprices',
    [int]$KeepDays = 30,
    [int]$MaxAgeHours = 36
)

$ErrorActionPreference = 'Stop'

$logPath = Join-Path $Dest 'pull.log'

function Write-Log([string]$Message, [string]$Level = 'INFO') {
    $line = '{0} [{1}] {2}' -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'), $Level, $Message
    Write-Host $line
    Add-Content -Path $logPath -Value $line
}

function Fail([string]$Message, [int]$Code = 1) {
    Write-Log $Message 'ERROR'
    exit $Code
}

# These values end up on a remote command line, so only plain characters pass.
if (-not $Server) { throw 'No server given. Pass -Server user@host or set $env:COSTCO_DEPLOY_SERVER.' }
if ($Server -notmatch '^[A-Za-z0-9._@-]+$') { throw "Server '$Server' contains unexpected characters." }
if ($RemoteDir -notmatch '^[A-Za-z0-9._/-]+$') { throw "RemoteDir '$RemoteDir' contains unexpected characters." }

New-Item -ItemType Directory -Force -Path $Dest | Out-Null

# One line per dump: "<epoch-seconds> <bytes> <name>". Epoch avoids parsing dates across time zones.
$listing = ssh -o BatchMode=yes -o ConnectTimeout=15 $Server "cd $RemoteDir && stat -c '%Y %s %n' costco_prices-*.dump" 2>&1
if ($LASTEXITCODE -ne 0) { Fail "Could not list backups on ${Server}: $($listing -join ' ')" }

$remote = foreach ($line in $listing) {
    if ($line -match '^(\d+) (\d+) (costco_prices-[0-9TZ]+\.dump)$') {
        [pscustomobject]@{ Epoch = [int64]$Matches[1]; Size = [int64]$Matches[2]; Name = $Matches[3] }
    }
}
if (-not $remote) { Fail "No costco_prices-*.dump files found in $RemoteDir on $Server." }

$newest = ($remote | Measure-Object -Property Epoch -Maximum).Maximum
$ageHours = ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $newest) / 3600

Push-Location $Dest   # scp reads "F:\..." as host "F", so copy into a relative name instead
try {
    $copied = 0
    foreach ($file in $remote | Sort-Object Epoch) {
        if ((Test-Path $file.Name) -and (Get-Item $file.Name).Length -eq $file.Size) { continue }

        $partial = "$($file.Name).partial"
        scp -q -p -o BatchMode=yes -o ConnectTimeout=15 "${Server}:$RemoteDir/$($file.Name)" $partial
        if ($LASTEXITCODE -ne 0) { Remove-Item $partial -Force -ErrorAction SilentlyContinue; Fail "scp failed for $($file.Name)" }
        if ((Get-Item $partial).Length -ne $file.Size) {
            Remove-Item $partial -Force
            Fail "$($file.Name) arrived with the wrong size (expected $($file.Size) bytes); discarded."
        }
        Move-Item -Force $partial $file.Name
        Write-Log "copied $($file.Name) ($($file.Size) bytes)"
        $copied++
    }

    $cutoff = (Get-Date).AddDays(-$KeepDays)
    $pruned = Get-ChildItem -Filter 'costco_prices-*.dump' | Where-Object { $_.LastWriteTime -lt $cutoff }
    $pruned | Remove-Item -Force
    $localCount = (Get-ChildItem -Filter 'costco_prices-*.dump').Count
    Write-Log "ok: $copied new, $($pruned.Count) pruned, $localCount kept locally; newest on server is $([math]::Round($ageHours, 1)) h old"
} finally {
    Pop-Location
}

if ($ageHours -gt $MaxAgeHours) {
    Fail "The newest dump on $Server is $([math]::Round($ageHours, 1)) h old (limit $MaxAgeHours h): the server's nightly backup has stopped." 2
}
