#!/usr/bin/env python3
"""
VFSTR ACSE Automated Timetable Scheduler — Application Launcher
================================================================
Unified root-level starter script for local development and Docker deployment.

Usage:
    python start.py                  # Starts full stack locally (FastAPI + Next.js)
    python start.py --docker         # Starts production/container fleet via Docker Compose
    python start.py --backend-only   # Starts only FastAPI backend (port 8000)
    python start.py --frontend-only  # Starts only Next.js frontend (port 3000)
    python start.py --open           # Auto-opens browser to http://localhost:3000 once ready
"""

import sys
import os
import time
import socket
import signal
import shutil
import argparse
import subprocess
import threading
import webbrowser
from pathlib import Path

# Enable ANSI color support on Windows
if sys.platform == "win32":
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        h_out = kernel32.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(h_out, ctypes.byref(mode)):
            kernel32.SetConsoleMode(h_out, mode.value | 0x0004)
    except Exception:
        pass

# ANSI Color Codes
CYAN = "\033[96m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
MAGENTA = "\033[95m"
BOLD = "\033[1m"
DIM = "\033[2m"
RESET = "\033[0m"

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"


def banner():
    print(f"{CYAN}{BOLD}")
    print("=" * 72)
    print("   VFSTR ACSE Automated Timetable Scheduler — Full App Launcher")
    print("   Neuro-Symbolic Constraint Solving & Multi-Agent Operations")
    print("=" * 72)
    print(f"{RESET}")


def check_port(host: str, port: int) -> bool:
    """Return True if port is already in use."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def wait_for_port(host: str, port: int, timeout: float = 30.0) -> bool:
    """Wait until a port begins accepting connections."""
    start = time.time()
    while time.time() - start < timeout:
        if check_port(host, port):
            return True
        time.sleep(0.5)
    return False


def ensure_env_file():
    """Ensure a .env file exists in root; copy from .env.example if missing."""
    env_file = ROOT_DIR / ".env"
    example_file = ROOT_DIR / ".env.example"
    if not env_file.exists():
        if example_file.exists():
            print(f"{YELLOW}[Setup]{RESET} .env not found. Copying defaults from .env.example...")
            shutil.copy(example_file, env_file)
        else:
            print(f"{YELLOW}[Setup]{RESET} Creating minimal local .env...")
            with open(env_file, "w", encoding="utf-8") as f:
                f.write(
                    "DATABASE_URL=sqlite+aiosqlite:///./data/timetable.db\n"
                    "SECRET_KEY=vfstr-dev-secret-key-change-in-production-32bytes!\n"
                    "ENVIRONMENT=development\n"
                    "CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000\n"
                )
    print(f"{GREEN}[Setup]{RESET} Environment configuration verified ({env_file.name}).")


def stream_output(pipe, prefix: str, color: str):
    """Stream process stdout/stderr with a colored tag prefix."""
    try:
        for line in iter(pipe.readline, ""):
            if not line:
                break
            stripped = line.rstrip()
            if stripped:
                print(f"{color}{BOLD}[{prefix}]{RESET} {stripped}")
    except (ValueError, OSError):
        pass
    finally:
        pipe.close()


def run_docker(build: bool = False):
    """Run full application fleet using Docker Compose."""
    print(f"\n{CYAN}[Docker]{RESET} Launching Docker Compose fleet...")
    cmd = ["docker", "compose", "up"]
    if build:
        cmd.append("--build")
    cmd.append("-d")

    try:
        ret = subprocess.run(cmd, cwd=str(ROOT_DIR))
        if ret.returncode != 0:
            print(f"{RED}[Error]{RESET} Docker Compose failed with exit code {ret.returncode}.")
            sys.exit(ret.returncode)

        print(f"\n{GREEN}[Docker]{RESET} All services started successfully!")
        print(f"  • Frontend & Web Ingress : {BOLD}http://localhost{RESET}")
        print(f"  • Direct Backend API     : {BOLD}http://localhost:8000/docs{RESET}")
        print(f"\nView live logs with: {YELLOW}docker compose logs -f{RESET}")
        print(f"Stop services with:  {YELLOW}docker compose down{RESET}\n")
    except FileNotFoundError:
        print(f"{RED}[Error]{RESET} `docker` CLI not found. Please ensure Docker Desktop is installed and running.")
        sys.exit(1)


def run_local_dev(backend: bool = True, frontend: bool = True, open_browser: bool = False):
    """Run FastAPI Backend and Next.js Frontend concurrently for local development."""
    ensure_env_file()

    # Determine Python executable (prefer local .venv or conda heart environment)
    python_candidates = [
        ROOT_DIR / ".venv" / "python.exe",
        ROOT_DIR / ".venv" / "Scripts" / "python.exe",
        ROOT_DIR / ".venv" / "bin" / "python",
        Path("C:/ProgramData/anaconda3/envs/heart/python.exe"),
    ]
    python_exe = sys.executable
    for cand in python_candidates:
        if cand.exists():
            python_exe = str(cand)
            break

    # Determine npm executable
    npm_exe = shutil.which("npm") or shutil.which("npm.cmd")
    if frontend and not npm_exe:
        print(f"{RED}[Error]{RESET} `npm` executable not found. Please install Node.js (v18+) to run the frontend.")
        sys.exit(1)

    procs = []

    # Port conflict pre-checks
    if backend and not check_port("127.0.0.1", 5432):
        print(f"{YELLOW}[Database]{RESET} PostgreSQL not detected on 127.0.0.1:5432. Use 'python start.py --docker' to run with containerized PostgreSQL & Redis.")
    if backend and check_port("127.0.0.1", 8000):
        print(f"{YELLOW}[Warning]{RESET} Port 8000 is already in use. Backend might fail to bind if another instance is running.")
    if frontend and check_port("127.0.0.1", 3000):
        print(f"{YELLOW}[Warning]{RESET} Port 3000 is already in use. Next.js will likely bind to port 3001.")

    print(f"\n{CYAN}[Launcher]{RESET} Starting development processes...")

    # 1. Start Backend
    if backend:
        print(f"  • Backend  : FastAPI (Uvicorn) on {BOLD}http://127.0.0.1:8000{RESET}")
        backend_cmd = [
            python_exe,
            "-m",
            "uvicorn",
            "main:app",
            "--app-dir",
            "backend",
            "--reload-dir",
            "backend",
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
            "--reload",
        ]
        b_proc = subprocess.Popen(
            backend_cmd,
            cwd=str(ROOT_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        procs.append(("BACKEND", b_proc))
        t_b = threading.Thread(
            target=stream_output,
            args=(b_proc.stdout, "BACKEND", GREEN),
            daemon=True,
        )
        t_b.start()

    # 2. Start Frontend
    if frontend:
        print(f"  • Frontend : Next.js 14 on {BOLD}http://localhost:3000{RESET}")
        frontend_bin = str(npm_exe) if npm_exe else "npm"
        frontend_cmd: list[str] = [frontend_bin, "run", "dev"]
        f_proc = subprocess.Popen(
            frontend_cmd,
            cwd=str(FRONTEND_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=dict(os.environ),
        )
        procs.append(("FRONTEND", f_proc))
        t_f = threading.Thread(
            target=stream_output,
            args=(f_proc.stdout, "FRONTEND", CYAN),
            daemon=True,
        )
        t_f.start()

    print(f"\n{GREEN}{BOLD}Services are spinning up! Press Ctrl+C at any time to shut down all processes.{RESET}\n")

    # Optional: Open browser once frontend is reachable
    if open_browser and frontend:
        def _browser_opener():
            if wait_for_port("127.0.0.1", 3000, timeout=25.0):
                time.sleep(1.0)
                webbrowser.open("http://localhost:3000")
        threading.Thread(target=_browser_opener, daemon=True).start()

    # Clean shutdown handler
    def shutdown(signum=None, frame=None):
        print(f"\n\n{YELLOW}[Shutdown]{RESET} Stopping all services gracefully...")
        for name, p in procs:
            if p.poll() is None:
                print(f"  Terminating {name} (PID {p.pid})...")
                p.terminate()
        time.sleep(0.8)
        for name, p in procs:
            if p.poll() is None:
                print(f"  Killing {name} (PID {p.pid})...")
                p.kill()
        print(f"{GREEN}[Shutdown]{RESET} All processes cleanly exited. Goodbye!\n")
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    if sys.platform != "win32":
        signal.signal(signal.SIGTERM, shutdown)

    # Monitor running processes
    try:
        while True:
            for name, p in procs:
                ret = p.poll()
                if ret is not None:
                    print(f"\n{RED}[Alert]{RESET} Process {name} exited unexpectedly with code {ret}!")
                    shutdown()
            time.sleep(1.0)
    except KeyboardInterrupt:
        shutdown()


def main():
    banner()
    parser = argparse.ArgumentParser(
        description="VFSTR ACSE Timetable Scheduler — Root Application Launcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--docker",
        action="store_true",
        help="Launch the complete production stack using Docker Compose",
    )
    parser.add_argument(
        "--build",
        action="store_true",
        help="Rebuild docker containers when used with --docker",
    )
    parser.add_argument(
        "--backend-only",
        action="store_true",
        help="Run only the FastAPI backend on port 8000",
    )
    parser.add_argument(
        "--frontend-only",
        action="store_true",
        help="Run only the Next.js frontend on port 3000",
    )
    parser.add_argument(
        "--open",
        action="store_true",
        help="Automatically open web browser to http://localhost:3000 when ready",
    )

    args = parser.parse_args()

    if args.docker:
        run_docker(build=args.build)
    else:
        run_local_dev(
            backend=not args.frontend_only,
            frontend=not args.backend_only,
            open_browser=args.open,
        )


if __name__ == "__main__":
    main()
