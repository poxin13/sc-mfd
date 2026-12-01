# Switches the MFD between this version and your original MFD app (in the folder above). Only one runs at a time.
# It never changes the original app, its settings or its sign-in task, so restarting the PC also brings it back.
#
#   try-on-mfd.bat       -To New       (not while Star Citizen is running)
#   back-to-my-mfd.bat   -To Original  (also in this version's tray menu, and it works at any time)
#
# If this version doesn't start properly, and your original app was running before, the original is started again.
# -Yes doesn't ask first. The other options are for tests.
param(
    [Parameter(Mandatory = $true)][ValidateSet("New", "Original")][string]$To,
    [switch]$Yes,
    [string]$New = "",
    [string]$Original = "",
    [string]$Task = "SC MFD",
    [string]$Game = "StarCitizen",
    [string]$Python = "",
    [int]$WaitS = 20
)
$ErrorActionPreference = "Stop"
# (these can't be defaults above: Windows PowerShell doesn't know the script's folder yet)
if (-not $New) { $New = $PSScriptRoot }
if (-not $Original) { $Original = Split-Path $New }
$env:Path = "$env:SystemRoot\System32;$env:Path"      # stop.bat needs Windows' own find command
$newPid = Join-Path $New "my-setup\scmfd.pid"
$originalPid = Join-Path $Original "scmfd.pid"

function Get-App($pidFile) {
    # the MFD app this file names, if it's running. Windows may have given its number to another program since.
    if (-not (Test-Path -LiteralPath $pidFile)) { return $null }
    $id = "$(Get-Content -LiteralPath $pidFile -TotalCount 1)".Trim()
    if ($id -notmatch '^\d+$') { return $null }
    $found = Get-CimInstance Win32_Process -Filter "ProcessId=$id"
    if ($found -and $found.CommandLine -match 'scmfd' -and $found.CommandLine -notmatch 'scmfd\.editor') { return $found }
    return $null
}

function Stop-App($folder, $pidFile) {
    # True once it's closed. It's asked to close first, so it can leave the MFD's screen on.
    if (Get-App $pidFile) { $null = & (Join-Path $folder "stop.bat") }
    return -not (Get-App $pidFile)
}

function Wait-App($pidFile) {
    # True if it starts, and is still running a few seconds later
    $end = (Get-Date).AddSeconds($WaitS)
    while (-not (Get-App $pidFile)) {
        if ((Get-Date) -gt $end) { return $false }
        Start-Sleep -Milliseconds 300
    }
    $first = (Get-App $pidFile).ProcessId
    Start-Sleep -Seconds 4
    $now = Get-App $pidFile
    return [bool]($now -and $now.ProcessId -eq $first)
}

function Start-Original {
    if (Get-App $originalPid) { return $true }
    $found = if ($Task) { Get-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue }
    if ($found -and "$($found.Actions[0].WorkingDirectory)".TrimEnd('\') -eq $Original.TrimEnd('\')) {
        Start-ScheduledTask -TaskName $Task
    } else {
        Start-Process -FilePath (Join-Path $Original "run.bat") -WorkingDirectory $Original -WindowStyle Hidden
    }
    return (Wait-App $originalPid)
}

foreach ($part in "scmfd\app.py", "stop.bat", "run.bat") {
    if (-not (Test-Path -LiteralPath (Join-Path $Original $part))) {
        Write-Host "STOPPED: your original MFD app isn't in $Original, so nothing was changed."
        exit 1
    }
}

# ---- back to the original
if ($To -eq "Original") {
    if (-not (Stop-App $New $newPid)) {
        Write-Host "STOPPED: the new version won't close. Exit it from its tray icon, then try again."
        exit 1
    }
    if (-not (Start-Original)) {
        Write-Host "The new version is closed, but your original MFD app didn't start. Run run.bat in:"
        Write-Host "  $Original"
        exit 1
    }
    Write-Host "Your original MFD app is running again. The panel you've been working on is still saved in the editor."
    exit 0
}

# ---- try the new version
if (Get-Process -Name $Game -ErrorAction SilentlyContinue) {
    Write-Host "STOPPED: close Star Citizen first. Nothing was changed."
    exit 1
}
if (-not $Python) {
    $Python = @((Join-Path $New ".venv\Scripts\pythonw.exe"), (Join-Path $Original ".venv\Scripts\pythonw.exe")) |
        Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $Python) {
    Write-Host "STOPPED: Python isn't set up. Run setup.bat in $Original. Nothing was changed."
    exit 1
}
if (Get-App $newPid) {
    Write-Host "The new version is already running."
    exit 0
}
if (-not $Yes) {
    Write-Host "This puts the new version on your MFD, with the panel you've saved in the editor."
    Write-Host "Your original MFD app is closed first, if it's running. Nothing in it changes."
    Write-Host ""
    Write-Host "To go back, run back-to-my-mfd.bat or use this version's tray menu. Restarting the PC also brings it back."
    if ((Read-Host "Type Y to continue") -notmatch '^\s*[yY]') { Write-Host "Cancelled. Nothing changed."; exit 0 }
}
$wasRunning = [bool](Get-App $originalPid)
if (-not (Stop-App $Original $originalPid)) {
    Write-Host "STOPPED: your original MFD app won't close. Exit it from its tray icon, then try again."
    exit 1
}
$started = $false
try {
    Start-Process -FilePath $Python -ArgumentList "-m", "scmfd" -WorkingDirectory $New
    $started = Wait-App $newPid
} catch {
    Write-Host "It couldn't be started: $($_.Exception.Message)"
}
if ($started) {
    Write-Host "The new version is on your MFD. To go back, run back-to-my-mfd.bat or use its tray menu."
    exit 0
}
Write-Host "FAILED: the new version didn't start properly. Details are in my-setup\scmfd.log."
$null = Stop-App $New $newPid
if (-not $wasRunning) {
    Write-Host "Your original MFD app wasn't running before, so it hasn't been started."
} elseif (Start-Original) {
    Write-Host "Your original MFD app is running again."
} else {
    Write-Host "Your original MFD app didn't start either. Run run.bat in $Original"
}
exit 1
