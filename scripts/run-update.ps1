# Runs `fxlens update` once and appends the output to data\logs\update-YYYY-MM.log.
# Windows Task Scheduler runs this (see schedule-update.ps1). You can also run it by hand:
#   .\scripts\run-update.ps1   # from the repo root

# Native tools write progress to stderr; with "Stop" Windows PowerShell 5.1 would treat
# that as a failure, so errors are checked by exit code instead.
$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"

$repo = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $repo "data\logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("update-{0}.log" -f (Get-Date -Format "yyyy-MM"))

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

# Work in the repo, then put the caller back where they were.
Push-Location $repo
try {
    # Make sure the database container is up. After a sign-in or a wake from sleep Docker
    # Desktop may not be running yet, so start it if needed, then try `docker compose up`
    # for up to 5 minutes (the same as scripts/run-update.sh on macOS).
    docker info 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        $desktop = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
        if (Test-Path $desktop) {
            Write-Log "Docker is not running. Starting Docker Desktop."
            Start-Process -FilePath $desktop
        }
        else {
            Write-Log "Docker is not running and Docker Desktop was not found at $desktop."
        }
    }
    $composeOk = $false
    for ($try = 1; $try -le 10; $try++) {
        docker compose up -d --wait 2>&1 | ForEach-Object { Write-Log "$_" }
        if ($LASTEXITCODE -eq 0) {
            $composeOk = $true
            break
        }
        if ($try -lt 10) {
            Write-Log "docker compose failed, try $try of 10. Waiting 30s."
            Start-Sleep -Seconds 30
        }
    }
    if (-not $composeOk) {
        Write-Log "docker compose failed 10 times. Is Docker Desktop installed and running?"
        $code = 3
    }
    else {
        Set-Location (Join-Path $repo "backend")
        & $fxlens update 2>&1 | ForEach-Object { Write-Log "$_" }
        $code = $LASTEXITCODE
        Write-Log "fxlens update finished with exit code $code"
    }
}
finally {
    Pop-Location
}
Write-Output "fxlens update finished with exit code $code. Log: $log"
exit $code
