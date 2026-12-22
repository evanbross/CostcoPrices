# ai: claude-sonnet-5-5 | 2026-12-20
<#
.SYNOPSIS
    Deploys the current, pushed branch to the home server and verifies the new build.
.DESCRIPTION
    Local checks (nothing touches the server until all pass):
      1. working tree is clean
      2. the branch you are on is pushed and identical to origin
      3. `uv lock --check` passes (the Docker build uses `uv sync --frozen`, which does
         not itself notice a stale lockfile)
      4. the version in backend/pyproject.toml is read for later verification
    Then scripts/remote_deploy.sh runs on the server over SSH: it refuses to redeploy a
    version that is already running, pulls the branch, rebuilds the container, and waits
    for /api/health to report the new version.

    Setup is in docs/SERVER_RUNBOOK.md.
.PARAMETER Server
    SSH target, e.g. evan@appserver. Defaults to $env:COSTCO_DEPLOY_SERVER.
.PARAMETER RemoteDir
    Checkout location on the server. Default ~/apps/costcoprices.
.PARAMETER Branch
    Branch to deploy. Default: the branch you currently have checked out.
.PARAMETER AllowSameVersion
    Redeploy even though the server already runs this version.
.PARAMETER DryRun
    Run the local checks and print what would happen, without contacting the server.
.EXAMPLE
    .\deploy.ps1 -Server evan@appserver
.EXAMPLE
    $env:COSTCO_DEPLOY_SERVER = 'evan@appserver'; .\deploy.ps1 -DryRun
#>
[CmdletBinding()]
param(
    [string]$Server = $env:COSTCO_DEPLOY_SERVER,
    [string]$RemoteDir = '~/apps/costcoprices',
    [string]$Branch = '',
    [switch]$AllowSameVersion,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
Set-Location $root

function Fail([string]$Message) {
    Write-Host "[deploy] ERROR: $Message" -ForegroundColor Red
    exit 1
}

# Run a native command and stop on a non-zero exit (PowerShell does not do this itself).
function Invoke-Native([string]$Description, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { Fail "$Description failed (exit code $LASTEXITCODE)." }
}

# ── validate inputs ───────────────────────────────────────────────────────────
# These values end up on a remote shell command line, so only plain characters pass.
if (-not $Server) { Fail 'No server given. Pass -Server user@host or set $env:COSTCO_DEPLOY_SERVER.' }
if ($Server -notmatch '^[A-Za-z0-9._@-]+$') { Fail "Server '$Server' contains unexpected characters." }
if ($RemoteDir -notmatch '^[A-Za-z0-9._/~-]+$') { Fail "RemoteDir '$RemoteDir' contains unexpected characters." }
# ai: claude-sonnet-5-5 | 2026-12-22
# A leading '~' must not travel through the local shell/ssh client: on Windows it was rewritten
# to the local home folder ("C:Usersevan/..."), a path that does not exist on the server. Send
# '$HOME' instead (single-quoted, so it is literal here) and let the remote shell expand it.
$remoteDirArg = if ($RemoteDir.StartsWith('~')) { '$HOME' + $RemoteDir.Substring(1) } else { $RemoteDir }

# ai: claude-sonnet-5-5 | 2026-12-22
# The "$(...)" wrapper turns git's empty output on a detached HEAD into '' instead of $null,
# so the friendly error below fires rather than a "null-valued expression" crash on .Trim().
$currentBranch = "$(git branch --show-current)".Trim()
if (-not $currentBranch) { Fail 'HEAD is detached; check out the branch you want to deploy.' }
if (-not $Branch) { $Branch = $currentBranch }
if ($Branch -notmatch '^[A-Za-z0-9._/-]+$') { Fail "Branch '$Branch' contains unexpected characters." }
if ($Branch -ne $currentBranch) {
    Fail "You have '$currentBranch' checked out but asked to deploy '$Branch'. Check out '$Branch' first, so the local checks run against what gets deployed."
}

# ── 1. clean working tree ─────────────────────────────────────────────────────
if (git status --porcelain) { Fail 'Working tree has uncommitted changes. Commit (or stash) them first.' }
Write-Host "[deploy] working tree clean, branch '$Branch'"

# ── 2. pushed and identical to origin ─────────────────────────────────────────
Invoke-Native 'git fetch' { git fetch --quiet origin }
$remoteSha = (git rev-parse --verify --quiet "origin/$Branch")
if (-not $remoteSha) { Fail "origin/$Branch does not exist. Push the branch first: git push -u origin $Branch" }
$localSha = (git rev-parse HEAD).Trim()
if ($localSha -ne $remoteSha.Trim()) {
    Fail "Local '$Branch' and origin/$Branch differ. The server pulls from origin, so push (or pull) first."
}
Write-Host "[deploy] origin/$Branch is at $($localSha.Substring(0, 7))"

# ── 3. lockfile freshness ─────────────────────────────────────────────────────
Push-Location (Join-Path $root 'backend')
try { Invoke-Native 'uv lock --check (run `uv lock` and commit the result)' { uv lock --check } }
finally { Pop-Location }
Write-Host '[deploy] uv.lock is up to date'

# ── 4. version ────────────────────────────────────────────────────────────────
$pyproject = Get-Content (Join-Path $root 'backend/pyproject.toml') -Raw
if ($pyproject -notmatch '(?m)^version\s*=\s*"(\d+\.\d+\.\d+)"') { Fail 'Could not read x.y.z version from backend/pyproject.toml.' }
$version = $Matches[1]
Write-Host "[deploy] deploying version $version"

# ── remote step ───────────────────────────────────────────────────────────────
$allowSame = if ($AllowSameVersion) { '1' } else { '0' }
$remoteScriptPath = Join-Path $root 'scripts/remote_deploy.sh'
# Bash chokes on CRLF; normalise whatever the working copy has.
$remoteScript = (Get-Content $remoteScriptPath -Raw) -replace "`r`n", "`n"

if ($DryRun) {
    Write-Host "[deploy] DRY RUN: would run on ${Server}: bash -s -- $remoteDirArg $Branch $version $allowSame" -ForegroundColor Yellow
    exit 0
}

Write-Host "[deploy] connecting to $Server ..."
# BatchMode: fail immediately instead of hanging on a password prompt.
$remoteScript | ssh -o BatchMode=yes -o ConnectTimeout=10 $Server bash -s -- $remoteDirArg $Branch $version $allowSame
$code = $LASTEXITCODE

switch ($code) {
    0 { Write-Host "[deploy] Done. The app footer should now show v$version." -ForegroundColor Green }
    2 { Fail 'Server is not set up yet. Follow docs/SERVER_RUNBOOK.md.' }
    3 { Fail 'That version is already running. Bump backend/pyproject.toml (then `uv lock`, commit, push) or use -AllowSameVersion.' }
    255 { Fail "SSH to $Server failed. Check the hostname, that Tailscale is up, and that key login works." }
    default { Fail "Remote deploy failed (exit code $code). See the output above for logs and the rollback command." }
}
