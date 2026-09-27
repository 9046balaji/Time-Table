@echo off
REM ==============================================================================
REM VFSTR ACSE Automated Timetable Scheduler — Windows Quick Launcher
REM Double-click this file or run from Command Prompt to start the full application.
REM ==============================================================================

setlocal
cd /d "%~dp0"

REM Prefer local .venv or Conda heart environment
if exist ".\.venv\python.exe" (
    set "PYTHON_EXE=.\.venv\python.exe"
) else if exist ".\.venv\Scripts\python.exe" (
    set "PYTHON_EXE=.\.venv\Scripts\python.exe"
) else if exist "C:\ProgramData\anaconda3\envs\heart\python.exe" (
    set "PYTHON_EXE=C:\ProgramData\anaconda3\envs\heart\python.exe"
) else (
    set "PYTHON_EXE=python"
)

"%PYTHON_EXE%" start.py %*

if %ERRORLEVEL% neq 0 (
    echo.
    echo [Launcher Error] Application exited with error code %ERRORLEVEL%.
    pause
)
endlocal
