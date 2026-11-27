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
import re
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any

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
LOGS_DIR = ROOT_DIR / "logs"

ANSI_ESCAPE_RE = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')


class UnifiedSessionLogger:
    """
    Manages session-based file logging for all application processes.
    Creates a new timestamped log file on EVERY startup and maintains
    a *_latest.log mirror for quick debugging.
    """

    def __init__(self, log_dir: Path, session_name: str = "app"):
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.session_name = session_name
        self.start_time = time.time()

        # Housekeeping: prune old logs beyond 50 files
        try:
            old_logs = sorted(
                [f for f in self.log_dir.glob(f"{session_name}_*.log") if not f.name.endswith("_latest.log")],
                key=lambda x: x.stat().st_mtime,
                reverse=True,
            )
            for old in old_logs[50:]:
                try:
                    old.unlink()
                except OSError:
                    pass
        except Exception:
            pass

        # 12-hour format with separated numbers: YYYY-MM-DD_hh-mm-ss-AM/PM
        timestamp = datetime.now().strftime("%Y-%m-%d_%I-%M-%S-%p")
        self.session_file = self.log_dir / f"{session_name}_{timestamp}.log"
        self.latest_file = self.log_dir / f"{session_name}_latest.log"

        start_time_human = datetime.now().strftime("%Y-%m-%d %I:%M:%S %p")
        header = (
            f"{'=' * 80}\n"
            f"VFSTR ACSE Automated Timetable Scheduler — Process Execution Log\n"
            f"Session Name  : {session_name}\n"
            f"Start Time    : {start_time_human} IST\n"
            f"Log File      : {self.session_file.resolve()}\n"
            f"Latest File   : {self.latest_file.resolve()}\n"
            f"Python Runtime: {sys.version.split()[0]} ({sys.executable})\n"
            f"OS Platform   : {sys.platform} ({os.name})\n"
            f"Root Directory: {ROOT_DIR}\n"
            f"{'=' * 80}\n\n"
        )
        try:
            with open(self.session_file, "w", encoding="utf-8") as f:
                f.write(header)
            with open(self.latest_file, "w", encoding="utf-8") as f:
                f.write(header)
        except Exception as e:
            print(f"[Logger Warning] Could not initialize log file: {e}")

    _SECRET_BUFFER_RE = re.compile(
        r"\b(privKey|rootKey|chainKey|ephemeralKeyPair)\s*:\s*<Buffer\s+[^>]+>",
        re.IGNORECASE,
    )

    def log(self, prefix: str, message: str):
        """Thread-safe write of cleaned plain-text lines with secret redaction to log files."""
        clean_msg = ANSI_ESCAPE_RE.sub("", message).rstrip()
        if not clean_msg:
            return
        clean_msg = self._SECRET_BUFFER_RE.sub(r"\1: [REDACTED]", clean_msg)
        now = datetime.now()
        ms = now.microsecond // 1000
        now_str = f"{now.strftime('%Y-%m-%d %I:%M:%S')}.{ms:03d} {now.strftime('%p')}"
        formatted_line = f"[{now_str}] [{prefix:8s}] {clean_msg}\n"
        with self.lock:
            try:
                with open(self.session_file, "a", encoding="utf-8") as f:
                    f.write(formatted_line)
                with open(self.latest_file, "a", encoding="utf-8") as f:
                    f.write(formatted_line)
            except Exception:
                pass

    def close(self, summary: str = ""):
        """Write session summary footer and close."""
        uptime = int(time.time() - self.start_time)
        end_time_human = datetime.now().strftime("%Y-%m-%d %I:%M:%S %p")
        footer = (
            f"\n{'=' * 80}\n"
            f"Session Ended : {end_time_human} IST\n"
            f"Total Uptime  : {uptime} seconds\n"
            f"Summary       : {summary or 'Graceful shutdown completed.'}\n"
            f"{'=' * 80}\n"
        )
        with self.lock:
            try:
                with open(self.session_file, "a", encoding="utf-8") as f:
                    f.write(footer)
                with open(self.latest_file, "a", encoding="utf-8") as f:
                    f.write(footer)
            except Exception:
                pass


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


def stream_output(pipe, prefix: str, color: str, session_logger: Optional[UnifiedSessionLogger] = None):
    """Stream process stdout/stderr with a colored tag prefix and write to session log file."""
    try:
        for line in iter(pipe.readline, ""):
            if not line:
                break
            stripped = line.rstrip()
            if stripped:
                print(f"{color}{BOLD}[{prefix}]{RESET} {stripped}")
                if session_logger:
                    session_logger.log(prefix, stripped)
    except (ValueError, OSError):
        pass
    finally:
        pipe.close()


def run_docker(build: bool = False, follow_logs: bool = True):
    """Run full application fleet using Docker Compose, recording all container logs to session file."""
    docker_logger = UnifiedSessionLogger(LOGS_DIR, session_name="docker")
    print(f"{GREEN}[Logging]{RESET} Docker fleet logs directed to:")
    print(f"  • New Log File : {BOLD}{docker_logger.session_file}{RESET}")
    print(f"  • Latest File  : {BOLD}{docker_logger.latest_file}{RESET}\n")

    print(f"{CYAN}[Docker]{RESET} Launching Docker Compose fleet...")
    docker_logger.log("DOCKER", f"Launching Docker Compose fleet (build={build})")

    cmd = ["docker", "compose", "up"]
    if build:
        cmd.append("--build")
    cmd.append("-d")

    try:
        ret = subprocess.run(cmd, cwd=str(ROOT_DIR))
        if ret.returncode != 0:
            err_msg = f"Docker Compose failed with exit code {ret.returncode}."
            print(f"{RED}[Error]{RESET} {err_msg}")
            docker_logger.log("DOCKER_ERROR", err_msg)
            docker_logger.close(summary=err_msg)
            sys.exit(ret.returncode)

        msg = "All Docker services started successfully."
        print(f"\n{GREEN}[Docker]{RESET} {msg}")
        print(f"  • Frontend & Web Ingress : {BOLD}http://localhost{RESET}")
        print(f"  • Direct Backend API     : {BOLD}http://localhost:8000/docs{RESET}")
        print(f"  • Active Session Log     : {BOLD}{docker_logger.session_file}{RESET}\n")
        docker_logger.log("DOCKER", msg)

        if not follow_logs:
            print(f"View live logs with: {YELLOW}docker compose logs -f{RESET}")
            print(f"Stop services with:  {YELLOW}docker compose down{RESET}\n")
            docker_logger.close(summary="Docker Compose launched in detached mode (log streaming detached).")
            return

        print(f"{CYAN}[Docker Logs]{RESET} Streaming live logs from all containers into {BOLD}{docker_logger.session_file.name}{RESET}...")
        print(f"{GREEN}{BOLD}Containers are running! Press Ctrl+C at any time to detach from log streaming.{RESET}\n")

        # Spawn live log streamer for ALL containers
        log_cmd = ["docker", "compose", "logs", "-f", "--tail=50"]
        log_proc = subprocess.Popen(
            log_cmd,
            cwd=str(ROOT_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=dict(os.environ),
        )

        def shutdown_docker(signum=None, frame=None):
            print(f"\n\n{YELLOW}[Docker]{RESET} Detaching from live log stream...")
            if log_proc.poll() is None:
                log_proc.terminate()
            docker_logger.log("DOCKER", "Log streamer detached by user")
            docker_logger.close(summary="Docker log streamer detached. Containers remain running.")
            print(f"{GREEN}[Docker]{RESET} Containers are still running in the background.")
            print(f"  • To stop all containers: {BOLD}docker compose down{RESET}")
            print(f"  • Complete log saved to:  {BOLD}{docker_logger.session_file}{RESET}\n")
            sys.exit(0)

        signal.signal(signal.SIGINT, shutdown_docker)
        if sys.platform != "win32":
            signal.signal(signal.SIGTERM, shutdown_docker)

        try:
            stream_output(log_proc.stdout, "DOCKER", MAGENTA, docker_logger)
        except KeyboardInterrupt:
            shutdown_docker()

    except FileNotFoundError:
        err_msg = "`docker` CLI not found. Please ensure Docker Desktop is installed and running."
        print(f"{RED}[Error]{RESET} {err_msg}")
        docker_logger.log("DOCKER_ERROR", err_msg)
        docker_logger.close(summary="Docker CLI not found.")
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

    # Initialize Unified Session Logger (creates new file on every start)
    session_logger = UnifiedSessionLogger(LOGS_DIR, session_name="app")
    print(f"\n{GREEN}[Logging]{RESET} Full application session logs directed to:")
    print(f"  • New Log File : {BOLD}{session_logger.session_file}{RESET}")
    print(f"  • Latest File  : {BOLD}{session_logger.latest_file}{RESET}\n")

    # Port conflict pre-checks
    if backend and not check_port("127.0.0.1", 5432):
        warn_db = "PostgreSQL not detected on 127.0.0.1:5432. Use 'python start.py --docker' to run with containerized PostgreSQL & Redis."
        print(f"{YELLOW}[Database]{RESET} {warn_db}")
        session_logger.log("DATABASE_WARN", warn_db)
    if backend and check_port("127.0.0.1", 8000):
        warn_b = "Port 8000 is already in use. Backend might fail to bind if another instance is running."
        print(f"{YELLOW}[Warning]{RESET} {warn_b}")
        session_logger.log("PORT_WARN", warn_b)
    if frontend and check_port("127.0.0.1", 3000):
        warn_f = "Port 3000 is already in use. Next.js will likely bind to port 3001."
        print(f"{YELLOW}[Warning]{RESET} {warn_f}")
        session_logger.log("PORT_WARN", warn_f)

    print(f"\n{CYAN}[Launcher]{RESET} Starting development processes...")
    session_logger.log("LAUNCHER", f"Starting local stack (backend={backend}, frontend={frontend})")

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
        session_logger.log("LAUNCHER", f"Spawning backend: {' '.join(backend_cmd)}")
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
        session_logger.log("BACKEND", f"Backend process spawned (PID {b_proc.pid})")
        t_b = threading.Thread(
            target=stream_output,
            args=(b_proc.stdout, "BACKEND", GREEN, session_logger),
            daemon=True,
        )
        t_b.start()

    # 2. Start Frontend
    if frontend:
        print(f"  • Frontend : Next.js 14 on {BOLD}http://localhost:3000{RESET}")
        frontend_bin = str(npm_exe) if npm_exe else "npm"
        frontend_cmd: list[str] = [frontend_bin, "run", "dev"]
        session_logger.log("LAUNCHER", f"Spawning frontend: {' '.join(frontend_cmd)}")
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
        session_logger.log("FRONTEND", f"Frontend process spawned (PID {f_proc.pid})")
        t_f = threading.Thread(
            target=stream_output,
            args=(f_proc.stdout, "FRONTEND", CYAN, session_logger),
            daemon=True,
        )
        t_f.start()

    print(f"\n{GREEN}{BOLD}Services are spinning up! Press Ctrl+C at any time to shut down all processes.{RESET}\n")

    # Optional: Open browser once frontend is reachable
    if open_browser and frontend:
        def _browser_opener():
            if wait_for_port("127.0.0.1", 3000, timeout=25.0):
                time.sleep(1.0)
                session_logger.log("BROWSER", "Opening default browser at http://localhost:3000")
                webbrowser.open("http://localhost:3000")
        threading.Thread(target=_browser_opener, daemon=True).start()

    # Clean shutdown handler
    def shutdown(signum=None, frame=None):
        print(f"\n\n{YELLOW}[Shutdown]{RESET} Stopping all services gracefully...")
        session_logger.log("SHUTDOWN", "Shutdown signal received. Terminating child processes...")
        for name, p in procs:
            if p.poll() is None:
                print(f"  Terminating {name} (PID {p.pid})...")
                session_logger.log("SHUTDOWN", f"Terminating {name} (PID {p.pid})")
                p.terminate()
        time.sleep(0.8)
        for name, p in procs:
            if p.poll() is None:
                print(f"  Killing {name} (PID {p.pid})...")
                session_logger.log("SHUTDOWN", f"Killing {name} (PID {p.pid})")
                p.kill()
        msg_exit = "All processes cleanly exited. Goodbye!"
        print(f"{GREEN}[Shutdown]{RESET} {msg_exit}\n")
        session_logger.close(summary=msg_exit)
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
                    alert_msg = f"Process {name} exited unexpectedly with code {ret}!"
                    print(f"\n{RED}[Alert]{RESET} {alert_msg}")
                    session_logger.log("ALERT", alert_msg)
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
        "--no-stream",
        action="store_true",
        help="Do not follow live docker logs in the terminal after starting containers",
    )
    parser.add_argument(
        "--docker-logs",
        action="store_true",
        help="Connect to running Docker fleet and stream all container logs into a new log file",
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

    if args.docker_logs:
        # Stream logs from already-running Docker containers
        docker_logger = UnifiedSessionLogger(LOGS_DIR, session_name="docker")
        print(f"\n{GREEN}[Logging]{RESET} Streaming logs from running Docker fleet into:")
        print(f"  • New Log File : {BOLD}{docker_logger.session_file}{RESET}")
        print(f"  • Latest File  : {BOLD}{docker_logger.latest_file}{RESET}\n")
        print(f"{GREEN}{BOLD}Streaming logs! Press Ctrl+C at any time to detach.{RESET}\n")
        log_proc = subprocess.Popen(
            ["docker", "compose", "logs", "-f", "--tail=100"],
            cwd=str(ROOT_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=dict(os.environ),
        )
        try:
            stream_output(log_proc.stdout, "DOCKER", MAGENTA, docker_logger)
        except KeyboardInterrupt:
            if log_proc.poll() is None:
                log_proc.terminate()
            docker_logger.close(summary="Docker log streaming detached.")
            print(f"\n{GREEN}[Docker]{RESET} Detached. Logs saved to: {docker_logger.session_file}\n")
            sys.exit(0)
    elif args.docker:
        run_docker(build=args.build, follow_logs=not args.no_stream)
    else:
        run_local_dev(
            backend=not args.frontend_only,
            frontend=not args.backend_only,
            open_browser=args.open,
        )


if __name__ == "__main__":
    main()
