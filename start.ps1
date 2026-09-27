<#
.SYNOPSIS
    VFSTR ACSE Automated Timetable Scheduler - PowerShell Application Launcher
.DESCRIPTION
    Launches the full application stack (FastAPI Backend + Next.js Frontend) locally,
    or triggers Docker Compose for full-fleet containerized deployment.
.EXAMPLE
    .\start.ps1
    .\start.ps1 -Docker
    .\start.ps1 -BackendOnly
    .\start.ps1 -FrontendOnly
    .\start.ps1 -Open
#>

param (
    [switch]$Docker,
    [switch]$Build,
    [switch]$BackendOnly,
    [switch]$FrontendOnly,
    [switch]$Open
)

$Host.UI.RawUI.WindowTitle = 'VFSTR Timetable Scheduler Launcher'

Write-Host '==========================================================================' -ForegroundColor Cyan
Write-Host '   VFSTR ACSE Automated Timetable Scheduler - Application Launcher' -ForegroundColor Cyan
Write-Host '   Department of Advanced Computer Science and Engineering (ACSE)' -ForegroundColor Cyan
Write-Host '==========================================================================' -ForegroundColor Cyan

# Locate Python
$PythonExe = 'python'
if (Test-Path '.\.venv\python.exe') {
    $PythonExe = '.\.venv\python.exe'
} elseif (Test-Path '.\.venv\Scripts\python.exe') {
    $PythonExe = '.\.venv\Scripts\python.exe'
} elseif (Test-Path 'C:\ProgramData\anaconda3\envs\heart\python.exe') {
    $PythonExe = 'C:\ProgramData\anaconda3\envs\heart\python.exe'
}

# Build arguments array
$ArgsList = @('start.py')

if ($Docker) {
    $ArgsList += '--docker'
    if ($Build) { $ArgsList += '--build' }
} else {
    if ($BackendOnly) { $ArgsList += '--backend-only' }
    if ($FrontendOnly) { $ArgsList += '--frontend-only' }
    if ($Open) { $ArgsList += '--open' }
}

# Run the master python launcher
& $PythonExe @ArgsList
