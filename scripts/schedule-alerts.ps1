# Registers a Windows Task Scheduler task that starts scripts\run-alerts.ps1 when you log
# on, and starts it straight away.
#
#   .\scripts\schedule-alerts.ps1   # from the repo root
#   .\scripts\schedule-alerts.ps1 -Remove
#
# Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env first, and check them with
# `fxlens alerts test`. Alerts only go out while this PC is on, awake and logged in.
#
# No execution policy bypass is used, the same as schedule-update.ps1. If scripts are
# blocked, run once: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

param(
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$taskName = "FX Event Lens alerts"

if ($Remove) {
    Stop-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Output "Stopped and removed the task '$taskName'."
    return
}

$script = Join-Path $PSScriptRoot "run-alerts.ps1"
$arguments = "-NoProfile -WindowStyle Hidden -File `"$script`""
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arguments
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
# No time limit (it runs until log off), restart if it crashes, and never run two at once.
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 3 `
    -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Settings $settings -Description "Runs fxlens alerts watch (FX Event Lens)." -Force | Out-Null
Start-ScheduledTask -TaskName $taskName

Write-Output "Registered '$taskName' to start at log on, and started it now."
Write-Output "Log: $(Join-Path (Split-Path -Parent $PSScriptRoot) 'data\logs')"
