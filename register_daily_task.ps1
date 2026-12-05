param(
    [string]$RunTime = "08:30",
    [string]$TaskName = "SGCareerSwitcherDailyMonitor"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PyExe = Join-Path $env:LOCALAPPDATA "Python\bin\pythonw.exe"
if (-not (Test-Path $PyExe)) {
    $PyExe = Join-Path $env:LOCALAPPDATA "Python\bin\python.exe"
}
if (-not (Test-Path $PyExe)) {
    $PyExe = (Get-Command python -ErrorAction Stop).Source
}

$MonitorScript = Join-Path $ScriptDir "monitor.py"

$Action = New-ScheduledTaskAction `
    -Execute $PyExe `
    -Argument "`"$MonitorScript`" --trigger scheduled" `
    -WorkingDirectory $ScriptDir

$Trigger = New-ScheduledTaskTrigger -Daily -At $RunTime

$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -NetworkOnly

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "Daily Singapore job monitor for Careers@Gov and MyCareersFuture agencies with Telegram alerts." `
    -Force | Out-Null

Write-Host "Registered daily Windows Scheduled Task '$TaskName' at $RunTime (runs automatically if PC wakes later)." -ForegroundColor Green
