# Registers a Windows Task Scheduler task that runs scripts\run-update.ps1 every day.
#
#   .\scripts\schedule-update.ps1   # from the repo root
#   .\scripts\schedule-update.ps1 -Remove
#
# No execution policy bypass is used: the scripts run under your normal policy, the same
# one that lets you run backend\.venv\Scripts\Activate.ps1. If that is blocked, run once:
#   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
#
# Default times (UK time on this PC) are just after each usual price window has finished:
# UK data at 07:00 (window ends 09:01), US data at 13:30 (ends 15:31) and FOMC at 19:00
# (ends 21:01). The task runs only while you are logged in, and catches up on a missed
# run when the PC is next on.

param(
    [string[]]$Times = @("09:30", "16:00", "21:30"),
    [switch]$Remove
)

$ErrorActionPreference = "Stop"
$taskName = "FX Event Lens update"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    Write-Output "Removed the task '$taskName'."
    return
}

$script = Join-Path $PSScriptRoot "run-update.ps1"
$arguments = "-NoProfile -WindowStyle Hidden -File `"$script`""
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $arguments
$triggers = @($Times | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ })
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $triggers `
    -Settings $settings -Description "Runs fxlens update (FX Event Lens)." -Force | Out-Null

Write-Output "Registered '$taskName' to run daily at $($Times -join ', ')."
Write-Output "Logs: $(Join-Path (Split-Path -Parent $PSScriptRoot) 'data\logs')"
