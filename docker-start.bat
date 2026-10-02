@echo off
REM ==============================================================================
REM VFSTR ACSE Automated Timetable Scheduler — Docker Fleet Launcher
REM Starts full Docker fleet and streams all container logs into a new log file.
REM ==============================================================================

setlocal
cd /d "%~dp0"

REM Prefer local .venv or Conda heart environment
if exist "C:\ProgramData\anaconda3\envs\heart\python.exe" (
    set "PYTHON_EXE=C:\ProgramData\anaconda3\envs\heart\python.exe"
) else if exist ".\.venv\python.exe" (
    set "PYTHON_EXE=.\.venv\python.exe"
) else if exist ".\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=.\.venv\Scripts\python.exe"
) else (
    set "PYTHON_EXE=python"
)

echo.
echo ==============================================================================
echo   VFSTR ACSE Automated Timetable Scheduler - Starting Docker Fleet
echo ==============================================================================
echo.

"%PYTHON_EXE%" start.py --docker %*

if %ERRORLEVEL% neq 0 (
    echo.
    echo [Docker Launcher Error] Application exited with error code %ERRORLEVEL%.
    pause
)
endlocal
