#!/usr/bin/env bash
# ==============================================================================
# VFSTR ACSE Automated Timetable Scheduler — Bash Application Launcher
# Runs the full application stack (FastAPI Backend + Next.js Frontend)
# ==============================================================================

set -e

# Change directory to the root of the project
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Locate Python (prefer local .venv, conda, or active python3/python)
if [ -f ".venv/bin/python" ]; then
    PYTHON_EXE=".venv/bin/python"
elif [ -f ".venv/Scripts/python.exe" ]; then
    PYTHON_EXE=".venv/Scripts/python.exe"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON_EXE="python3"
elif command -v python >/dev/null 2>&1; then
    PYTHON_EXE="python"
else
    echo "[Error] Python 3 executable not found in PATH."
    exit 1
fi

exec "$PYTHON_EXE" start.py "$@"
