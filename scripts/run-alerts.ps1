# Starts `fxlens alerts watch`, which checks every minute and sends a Telegram message
# about 15 minutes before each high-impact USD or GBP release. Output is appended to
# data\logs\alerts-YYYY-MM.log. It keeps running until you log off or stop it.
# Windows Task Scheduler starts this at log on (see schedule-alerts.ps1). By hand:
#   .\scripts\run-alerts.ps1   # from the repo root, Ctrl+C to stop

# Native tools write progress to stderr; with "Stop" Windows PowerShell 5.1 would treat
# that as a failure, so errors are checked by exit code instead.
$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"

$repo = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $repo "data\logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("alerts-{0}.log" -f (Get-Date -Format "yyyy-MM"))

function Write-Log([string]$text) {
    $text | Out-File -FilePath $log -Append -Encoding utf8
}

Write-Log ""
Write-Log ("==== {0} ====" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))

$fxlens = Join-Path $repo "backend\.venv\Scripts\fxlens.exe"
if (-not (Test-Path $fxlens)) {
    Write-Log "fxlens not found at $fxlens. Set up backend\.venv first (see README)."
    exit 2
}

Push-Location $repo
try {
    # At log on Docker Desktop may still be starting, so try for up to 10 minutes.
    for ($try = 1; $try -le 20; $try++) {
        docker compose up -d --wait 2>&1 | ForEach-Object { Write-Log "$_" }
        if ($LASTEXITCODE -eq 0) { break }
        Write-Log "docker compose failed (exit $LASTEXITCODE), try $try of 20. Waiting 30s."
        Start-Sleep -Seconds 30
    }
    # Even if the database is not up yet, start watching: each check retries.
    Set-Location (Join-Path $repo "backend")
    & $fxlens alerts watch 2>&1 | ForEach-Object { Write-Log "$_" }
    $code = $LASTEXITCODE
    Write-Log "fxlens alerts watch stopped with exit code $code"
}
finally {
    Pop-Location
}
exit $code
