<#
.SYNOPSIS
    Lean Oracle Cloud deployment & remote paper-trading helper for nse-trader.
    Uploads ONLY src/nse_trader, pyproject.toml, and ops/ (keeps heavy local DB & reports local).

.EXAMPLE
    .\ops\sync_nse_trader.ps1 -Deploy
    .\ops\sync_nse_trader.ps1 -Deploy -Capital 25000 -MaxPositions 2
    .\ops\sync_nse_trader.ps1 -PaperStatus
    .\ops\sync_nse_trader.ps1 -RunNow
    .\ops\sync_nse_trader.ps1 -ApproveKey "hv_breakout:2026-11-23:MARUTI.NS:BUY" -FillPrice 14180
#>

param(
    [string]$ServerHost = $(if ($env:NSE_TRADER_VPS_HOST) { $env:NSE_TRADER_VPS_HOST } else { "YOUR_VPS_IP" }),
    [string]$RemoteUser = $(if ($env:NSE_TRADER_VPS_USER) { $env:NSE_TRADER_VPS_USER } else { "ubuntu" }),
    [string]$KeyPath = $env:NSE_TRADER_SSH_KEY,
    [string]$RemoteAppDir = "/opt/nse-trader",
    [string]$Strategy = "hv_trend",
    [int]$Capital = 50000,
    [int]$MaxPositions = 3,
    [int]$RollingDays = 450,
    [switch]$Deploy,
    [switch]$SkipGates,
    [switch]$SkipInitialSync,
    [switch]$NoAutoFill,
    [switch]$PaperStatus,
    [switch]$RunNow,
    [switch]$WatchNow,
    [switch]$ResetKillSwitch,
    [string]$SetDiscordWebhook = "",
    [switch]$TestDiscord,
    [string]$ApproveKey = "",
    [double]$FillPrice = 0.0,
    [string]$CancelKey = ""
)

$ErrorActionPreference = "Stop"

function Assert-LastExit {
    param([string]$Step)
    if ($LASTEXITCODE -ne 0) {
        throw "$Step failed with exit code $LASTEXITCODE"
    }
}

if ([string]::IsNullOrWhiteSpace($ServerHost) -or $ServerHost -eq "YOUR_VPS_IP") {
    throw "Set `$env:NSE_TRADER_VPS_HOST or pass -ServerHost <ubuntu@YOUR_VPS_IP host>."
}

if ([string]::IsNullOrWhiteSpace($KeyPath) -or -not (Test-Path -LiteralPath $KeyPath -PathType Leaf)) {
    throw "SSH key not found. Set `$env:NSE_TRADER_SSH_KEY or pass -KeyPath <path>."
}

$RepoRoot = Split-Path -Parent $PSScriptRoot
$RuffExe = Join-Path $RepoRoot ".venv\Scripts\ruff.exe"
$MypyExe = Join-Path $RepoRoot ".venv\Scripts\mypy.exe"
$PytestExe = Join-Path $RepoRoot ".venv\Scripts\pytest.exe"
$TarExe = "$env:SystemRoot\System32\tar.exe"
$RemoteTarget = "${RemoteUser}@${ServerHost}"
$RemoteNse = "${RemoteAppDir}/.venv/bin/nse"
$RemoteDb = "${RemoteAppDir}/data/nse_trader.db"

# ------------------------------------------------------------------
# Quick remote management actions (no upload needed)
# ------------------------------------------------------------------
if ($PaperStatus) {
    $cmd = "echo '--- Timers ---' && systemctl list-timers --no-pager 'nse-trader-*.timer' && echo '' && '$RemoteNse' paper status --db '$RemoteDb' --capital $Capital && echo '' && echo '--- DB Size ---' && ls -lh '$RemoteDb' 2>/dev/null || true && if [ -f '${RemoteAppDir}/data/last_watch.txt' ]; then echo '' && echo '--- Last 30m Watch ---' && tail -n 20 '${RemoteAppDir}/data/last_watch.txt'; fi && if [ -f '${RemoteAppDir}/data/last_scan.txt' ]; then echo '' && echo '--- Last Automated Scan ---' && tail -n 25 '${RemoteAppDir}/data/last_scan.txt'; fi"
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget $cmd
    Assert-LastExit "ssh paper status"
    exit 0
}

if ($RunNow) {
    Write-Host "Triggering immediate daily sync + scan on ${ServerHost}..." -ForegroundColor Cyan
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget "sudo systemctl start nse-trader-daily.service && cat '${RemoteAppDir}/data/last_scan.txt'"
    Assert-LastExit "ssh run-now"
    exit 0
}

if ($WatchNow) {
    Write-Host "Triggering immediate 30m stop/trailing-stop watch on ${ServerHost}..." -ForegroundColor Cyan
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget "sudo systemctl start nse-trader-watch.service && cat '${RemoteAppDir}/data/last_watch.txt'"
    Assert-LastExit "ssh watch-now"
    exit 0
}

if ($ResetKillSwitch) {
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget "'$RemoteNse' paper reset-kill-switch --db '$RemoteDb' --capital $Capital"
    Assert-LastExit "ssh reset-kill-switch"
    exit 0
}

if (-not [string]::IsNullOrWhiteSpace($SetDiscordWebhook)) {
    Write-Host "Saving Discord webhook to ${RemoteAppDir}/.env (chmod 600) and sending test ping..." -ForegroundColor Cyan
    $TmpEnvScript = Join-Path $env:TEMP ("nse_set_discord_" + [guid]::NewGuid().ToString("N") + ".sh")
    $RemoteEnvScript = "/tmp/nse_set_discord_" + [guid]::NewGuid().ToString("N") + ".sh"
    $EnvBash = @'
#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$1"
WEBHOOK="$2"
SELF="$3"
trap 'rm -f "$SELF"' EXIT
printf 'NSE_DISCORD_WEBHOOK_URL=%s\n' "$WEBHOOK" > "${APP_DIR}/.env"
chmod 600 "${APP_DIR}/.env"
NSE_DISCORD_WEBHOOK_URL="$WEBHOOK" "${APP_DIR}/.venv/bin/nse" notify-test
'@
    try {
        $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($TmpEnvScript, ($EnvBash -replace "`r`n", "`n"), $Utf8NoBom)
        & scp -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $TmpEnvScript "${RemoteTarget}:${RemoteEnvScript}"
        Assert-LastExit "scp discord env script"
        & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget "bash '$RemoteEnvScript' '$RemoteAppDir' '$SetDiscordWebhook' '$RemoteEnvScript'"
        Assert-LastExit "remote set discord webhook"
    } finally {
        if (Test-Path -LiteralPath $TmpEnvScript) { Remove-Item -LiteralPath $TmpEnvScript -Force }
    }
    exit 0
}

if ($TestDiscord) {
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget "set -a && [ -f '${RemoteAppDir}/.env' ] && . '${RemoteAppDir}/.env' && set +a && '$RemoteNse' notify-test"
    Assert-LastExit "ssh test discord"
    exit 0
}

if (-not [string]::IsNullOrWhiteSpace($ApproveKey)) {
    if ($FillPrice -le 0) {
        throw "Provide -FillPrice > 0 when using -ApproveKey."
    }
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget "'$RemoteNse' paper approve --db '$RemoteDb' --capital $Capital --key '$ApproveKey' --fill-price $FillPrice"
    Assert-LastExit "ssh paper approve"
    exit 0
}

if (-not [string]::IsNullOrWhiteSpace($CancelKey)) {
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget "'$RemoteNse' paper cancel --db '$RemoteDb' --capital $Capital --key '$CancelKey'"
    Assert-LastExit "ssh paper cancel"
    exit 0
}

# ------------------------------------------------------------------
# Deploy / Code Sync (lean package only: src/nse_trader, pyproject.toml, ops/)
# ------------------------------------------------------------------
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  nse-trader Lean Oracle Cloud Sync ($ServerHost)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if (-not $SkipGates) {
    Write-Host "[1/4] Running local quality gates (ruff, mypy --strict, pytest)..." -ForegroundColor Yellow
    Push-Location $RepoRoot
    try {
        & $RuffExe check src tests
        Assert-LastExit "ruff check"
        & $MypyExe --strict src
        Assert-LastExit "mypy --strict"
        & $PytestExe tests/ -q
        Assert-LastExit "pytest"
    } finally {
        Pop-Location
    }
} else {
    Write-Host "[1/4] Skipping local quality gates (-SkipGates)..." -ForegroundColor DarkYellow
}

$RunId = [guid]::NewGuid().ToString("N")
$BundlePath = Join-Path $env:TEMP "nse_trader_bundle_${RunId}.tar.gz"
$LocalRemoteScript = Join-Path $env:TEMP "nse_trader_remote_${RunId}.sh"
$RemoteBundle = "/tmp/nse_trader_bundle_${RunId}.tar.gz"
$RemoteScript = "/tmp/nse_trader_remote_${RunId}.sh"

try {
    Write-Host "[2/4] Packaging lean bundle (code + ops only; big DB stays local)..." -ForegroundColor Yellow
    & $TarExe -czf $BundlePath -C $RepoRoot `
        --exclude="__pycache__" `
        --exclude="*.pyc" `
        --exclude=".pytest_cache" `
        "src/nse_trader" `
        "ops/deploy_nse_trader.sh" `
        "pyproject.toml" `
        "ARCHITECTURE.md"
    Assert-LastExit "tar bundle creation"

    $SizeKb = [math]::Round((Get-Item -LiteralPath $BundlePath).Length / 1KB, 1)
    Write-Host "      Bundle size: ${SizeKb} KB (zero local SQLite/reports uploaded)" -ForegroundColor Gray

    Write-Host "[3/4] Uploading bundle to ${RemoteTarget}..." -ForegroundColor Yellow
    & scp -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $BundlePath "${RemoteTarget}:${RemoteBundle}"
    Assert-LastExit "scp upload"

    Write-Host "[4/4] Unpacking and deploying under ${RemoteAppDir}..." -ForegroundColor Yellow
    $DeployFlag = if ($Deploy) { "true" } else { "false" }
    $SkipSyncFlag = if ($SkipInitialSync) { "true" } else { "false" }
    $AutoFillFlag = if ($NoAutoFill) { "false" } else { "true" }

    $RemoteBash = @'
#!/usr/bin/env bash
set -euo pipefail

REMOTE_APP_DIR="$1"
REMOTE_USER="$2"
REMOTE_BUNDLE="$3"
DEPLOY_FLAG="$4"
STRATEGY="$5"
CAPITAL="$6"
MAX_POSITIONS="$7"
ROLLING_DAYS="$8"
SKIP_SYNC_FLAG="$9"
SELF_SCRIPT="${10}"
AUTO_FILL_FLAG="${11}"

cleanup() {
    rm -f "${REMOTE_BUNDLE}" "${SELF_SCRIPT}"
}
trap cleanup EXIT

sudo mkdir -p "${REMOTE_APP_DIR}/repo" "${REMOTE_APP_DIR}/data"
sudo chown -R "${REMOTE_USER}:${REMOTE_USER}" "${REMOTE_APP_DIR}"
rm -rf "${REMOTE_APP_DIR}/repo/src/nse_trader" "${REMOTE_APP_DIR}/repo/ops"
tar -xzf "${REMOTE_BUNDLE}" -C "${REMOTE_APP_DIR}/repo"
sed -i 's/\r$//' "${REMOTE_APP_DIR}/repo/ops/deploy_nse_trader.sh"
chmod +x "${REMOTE_APP_DIR}/repo/ops/deploy_nse_trader.sh"
export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"

if [[ "${DEPLOY_FLAG}" == "true" ]]; then
    deploy_args=(
        --strategy "${STRATEGY}"
        --capital "${CAPITAL}"
        --max-positions "${MAX_POSITIONS}"
        --rolling-days "${ROLLING_DAYS}"
    )
    if [[ "${SKIP_SYNC_FLAG}" == "true" ]]; then
        deploy_args+=(--skip-initial-sync)
    fi
    if [[ "${AUTO_FILL_FLAG}" == "true" ]]; then
        deploy_args+=(--auto-fill)
    else
        deploy_args+=(--no-auto-fill)
    fi
    NSE_APP_DIR="${REMOTE_APP_DIR}" bash "${REMOTE_APP_DIR}/repo/ops/deploy_nse_trader.sh" "${deploy_args[@]}"
else
    uv pip install --python "${REMOTE_APP_DIR}/.venv/bin/python" -e "${REMOTE_APP_DIR}/repo"
    echo "Updated package in ${REMOTE_APP_DIR}/.venv."
fi
'@
    $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($LocalRemoteScript, ($RemoteBash -replace "`r`n", "`n"), $Utf8NoBom)

    & scp -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $LocalRemoteScript "${RemoteTarget}:${RemoteScript}"
    Assert-LastExit "scp remote script upload"

    $RemoteExec = "bash '$RemoteScript' '$RemoteAppDir' '$RemoteUser' '$RemoteBundle' '$DeployFlag' '$Strategy' '$Capital' '$MaxPositions' '$RollingDays' '$SkipSyncFlag' '$RemoteScript' '$AutoFillFlag'"
    & ssh -i $KeyPath -o BatchMode=yes -o ConnectTimeout=15 $RemoteTarget $RemoteExec
    Assert-LastExit "remote deploy"

    Write-Host "============================================================" -ForegroundColor Green
    Write-Host "  nse-trader Oracle Cloud sync complete!" -ForegroundColor Green
    Write-Host "============================================================" -ForegroundColor Green
} finally {
    if (Test-Path -LiteralPath $BundlePath) {
        Remove-Item -LiteralPath $BundlePath -Force
    }
    if (Test-Path -LiteralPath $LocalRemoteScript) {
        Remove-Item -LiteralPath $LocalRemoteScript -Force
    }
}
