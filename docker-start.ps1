<#
.SYNOPSIS
    VFSTR ACSE Automated Timetable Scheduler - Dedicated Docker Launcher
.DESCRIPTION
    Launches the full containerized application fleet using Docker Compose,
    creates a timestamped log file with 12-hour time and separated numbers,
    and streams all container logs (backend, frontend, postgres, redis, nginx, etc.) in real time.
.EXAMPLE
    .\docker-start.ps1
    .\docker-start.ps1 -Build
#>

param (
    [switch]$Build,
    [switch]$NoStream,
    [switch]$LogsOnly
)

$Host.UI.RawUI.WindowTitle = 'VFSTR Timetable Scheduler - Docker Fleet'

Write-Host '==========================================================================' -ForegroundColor Cyan
Write-Host '   VFSTR ACSE Automated Timetable Scheduler - Docker Fleet Launcher' -ForegroundColor Cyan
Write-Host '   Department of Advanced Computer Science and Engineering (ACSE)' -ForegroundColor Cyan
Write-Host '==========================================================================' -ForegroundColor Cyan

# Locate Python
$PythonExe = 'python'
if (Test-Path 'C:\ProgramData\anaconda3\envs\heart\python.exe') {
    $PythonExe = 'C:\ProgramData\anaconda3\envs\heart\python.exe'
} elseif (Test-Path '.\.venv\python.exe') {
    $PythonExe = '.\.venv\python.exe'
} elseif (Test-Path '.\.venv\Scripts\python.exe') {
    $PythonExe = '.\.venv\Scripts\python.exe'
}

$ArgsList = @('start.py')
if ($LogsOnly) {
    $ArgsList += '--docker-logs'
} else {
    $ArgsList += '--docker'
    if ($Build) { $ArgsList += '--build' }
    if ($NoStream) { $ArgsList += '--no-stream' }
}

& $PythonExe @ArgsList
