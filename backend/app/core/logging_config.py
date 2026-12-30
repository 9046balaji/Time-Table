"""
VFSTR ACSE Automated Timetable Scheduler — Enterprise Logging Infrastructure
=============================================================================
Provides production-grade, file-based structured logging for the backend.

Key Features:
- Timestamped log file created automatically on EVERY application startup:
    logs/backend_YYYYMMDD_HHMMSS.log
- Active pointer/duplicate mirror:
    logs/backend_latest.log
- Captures Root, Uvicorn, Uvicorn Access/Error, FastAPI, SQLAlchemy, and App loggers.
- Uncaught exception hook (sys.excepthook) and threading exception hook.
- HTTP Request & Error Logging Middleware capturing full request context and stack traces.
- Automatic retention policy (keeps recent log files, cleans stale ones).
"""

import os
import re
import sys
import glob
import time
import logging
import threading
import traceback
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

# Determine Repo/App Root safely across both local and container environments
def find_app_root() -> Path:
    """Find the project or container root directory safely."""
    curr = Path(__file__).resolve()
    for p in curr.parents:
        if (p / "start.py").exists() or (p / "docker-compose.yml").exists():
            return p
        if p.name == "app" and (p / "main.py").exists():
            return p
        if str(p) == "/app":
            return p
    if Path("/app").exists() and os.name != "nt":
        return Path("/app")
    return Path.cwd()


REPO_ROOT = find_app_root()
DEFAULT_LOG_DIR = REPO_ROOT / "logs"

# Global references to current run's log files
_CURRENT_LOG_FILE: Optional[Path] = None
_LATEST_LOG_FILE: Optional[Path] = None
_LOGGING_INITIALIZED: bool = False
_LOCK = threading.Lock()
_FALLBACK_LOG_DIR: Optional[Path] = None


def _get_private_fallback_log_dir() -> Path:
    """Create one process-private log directory when the configured path fails."""
    global _FALLBACK_LOG_DIR
    if _FALLBACK_LOG_DIR is None:
        # mkdtemp creates the directory atomically with owner-only permissions.
        _FALLBACK_LOG_DIR = Path(tempfile.mkdtemp(prefix="timetable_logs_"))
    return _FALLBACK_LOG_DIR


def get_log_dir() -> Path:
    """Return the resolved Path for log files with guaranteed write fallback."""
    env_dir = os.getenv("LOG_DIR")
    if env_dir:
        p = Path(env_dir)
        candidate = p if p.is_absolute() else find_app_root() / p
    else:
        candidate = find_app_root() / "logs"

    try:
        candidate.mkdir(parents=True, exist_ok=True)
        # Test write permission
        test_file = candidate / ".test_write"
        test_file.touch()
        test_file.unlink()
        return candidate
    except Exception:
        try:
            return _get_private_fallback_log_dir()
        except Exception as fallback_error:
            raise RuntimeError("Unable to create a private fallback directory for application logs") from fallback_error


def get_current_log_file() -> Optional[Path]:
    """Return path to the active timestamped log file for this run."""
    return _CURRENT_LOG_FILE


def get_latest_log_file() -> Optional[Path]:
    """Return path to the latest log file."""
    return _LATEST_LOG_FILE


def cleanup_old_logs(log_dir: Path, max_files: int = 50, prefix: str = "backend_") -> None:
    """Keep the most recent log files and remove older ones to prevent disk bloat."""
    try:
        matching = sorted(
            [f for f in log_dir.glob(f"{prefix}*.log") if not f.name.endswith("_latest.log")],
            key=lambda x: x.stat().st_mtime,
            reverse=True,
        )
        for old_file in matching[max_files:]:
            try:
                old_file.unlink()
            except OSError:
                pass
    except Exception:
        pass


class TwelveHourFormatter(logging.Formatter):
    """Formats timestamps in UTC ISO-8601 with millisecond precision: YYYY-MM-DDTHH:MM:SS.mmmZ."""

    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, tz=timezone.utc)
        return f"{dt.strftime('%Y-%m-%dT%H:%M:%S')}.{int(record.msecs):03d}Z"


class _SensitiveDataRedactionFilter(logging.Filter):
    """Redact credentials, bearer tokens, API keys, and DSN passwords from log records."""

    _PATTERNS = (
        (re.compile(r"(?i)(/calendar/signed/)[^/\s?#\"']+"), r"\1[REDACTED]"),
        (re.compile(r"(?i)([?&](?:api_)?key=)[^'\"\s&#]+"), r"\1[REDACTED]"),
        (re.compile(r"(?i)(x-goog-api-key['\"]?\s*[:=]\s*['\"]?)([^'\"\s,;]+)"), r"\1[REDACTED]"),
        (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]+"), r"\1[REDACTED]"),
        (re.compile(r"(?i)(authorization['\"]?\s*[:=]\s*['\"]?)([^'\"\s,;]+)"), r"\1[REDACTED]"),
        (re.compile(r"(?i)((?:password|passwd|secret|secret_key|api_key|access_token|refresh_token|hmac_key|hmac|signature|sig|token)['\"]?\s*[:=]\s*['\"]?)([^'\"\s,&;]+)"), r"\1[REDACTED]"),
        (re.compile(r"(?i)((?:postgres(?:ql)?(?:\+\w+)?|redis|rediss)://[^:\s/@]*:)([^@\s]+)(@)"), r"\1[REDACTED]\3"),
    )

    @classmethod
    def redact(cls, text: str) -> str:
        out = text
        for pat, repl in cls._PATTERNS:
            out = pat.sub(repl, out)
        return out

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            redacted = self.redact(rendered)
            if redacted != rendered:
                record.msg = redacted
                record.args = None
        except Exception:
            pass
        return True


class _HealthCheckAccessFilter(logging.Filter):
    """Suppresses noisy 200 OK health/readiness probe lines from uvicorn.access."""

    _NOISY_PATHS = ('"GET /ready ', '"GET /ready/jobs ', '"GET /health ', '"GET /api/v1/health ')

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if any(p in msg for p in self._NOISY_PATHS) and " 200" in msg:
            return False
        return True


def setup_backend_logging(log_level: Optional[str] = None, force_new: bool = False) -> Path:
    """
    Initializes unified backend file and console logging.
    Creates a new timestamped log file for EVERY application start.
    Returns the path to the newly created log file.
    """
    global _CURRENT_LOG_FILE, _LATEST_LOG_FILE, _LOGGING_INITIALIZED

    with _LOCK:
        if not force_new and _LOGGING_INITIALIZED and _CURRENT_LOG_FILE and _CURRENT_LOG_FILE.exists():
            return _CURRENT_LOG_FILE

        log_dir = get_log_dir()
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        # Cleanup old logs beyond retention threshold
        cleanup_old_logs(log_dir, max_files=50, prefix="backend_")

        # 1. Generate unique timestamped filename for this start (12-hour separated numbers: YYYY-MM-DD_hh-mm-ss-AM/PM)
        start_ts = datetime.now().strftime("%Y-%m-%d_%I-%M-%S-%p")
        log_file = log_dir / f"backend_{start_ts}.log"
        latest_file = log_dir / "backend_latest.log"

        _CURRENT_LOG_FILE = log_file
        _LATEST_LOG_FILE = latest_file

        # 2. Determine Log Level
        raw_level = log_level or os.getenv("LOG_LEVEL") or "INFO"
        level_str = raw_level.upper()
        numeric_level = getattr(logging, level_str, logging.INFO)

        # 3. Formatters with 12-hour time and separated numbers
        file_formatter = TwelveHourFormatter(
            fmt="[%(asctime)s] [%(levelname)-8s] [pid:%(process)d] [%(name)s:%(lineno)d] %(message)s"
        )
        console_formatter = TwelveHourFormatter(
            fmt="%(asctime)s | %(levelname)-8s | [%(name)s:%(lineno)d] %(message)s"
        )

        # 4. Handlers
        # Main timestamped file handler (UTF-8)
        run_file_handler = logging.FileHandler(str(log_file), mode="a", encoding="utf-8")
        run_file_handler.setLevel(numeric_level)
        run_file_handler.setFormatter(file_formatter)

        # Latest file handler (append mode so multi-worker/Celery startups never truncate active logs)
        latest_file_handler = logging.FileHandler(str(latest_file), mode="a", encoding="utf-8")
        latest_file_handler.setLevel(numeric_level)
        latest_file_handler.setFormatter(file_formatter)

        # Console stream handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(numeric_level)
        console_handler.setFormatter(console_formatter)

        # Write Startup Banner directly to the new log files
        human_start_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        startup_banner = (
            f"\n{'=' * 80}\n"
            f"Automated Timetable Scheduler — Backend Application Service\n"
            f"Start Timestamp   : {human_start_time} UTC\n"
            f"Log File Path     : {log_file.resolve()}\n"
            f"Latest File Alias : {latest_file.resolve()}\n"
            f"Python Runtime    : {sys.version.split()[0]} ({sys.executable})\n"
            f"Process ID        : {os.getpid()}\n"
            f"Log Level         : {level_str}\n"
            f"{'=' * 80}\n"
        )
        try:
            if run_file_handler.stream:
                run_file_handler.stream.write(startup_banner)
                run_file_handler.flush()
            if latest_file_handler.stream:
                latest_file_handler.stream.write(startup_banner)
                latest_file_handler.flush()
        except Exception:
            pass

        # 5. Root Logger Setup
        root_logger = logging.getLogger()
        root_logger.setLevel(numeric_level)

        # Remove previous existing handlers to avoid duplicates on reloads
        for h in list(root_logger.handlers):
            root_logger.removeHandler(h)

        root_logger.addHandler(run_file_handler)
        root_logger.addHandler(latest_file_handler)
        root_logger.addHandler(console_handler)
        redaction_filter = _SensitiveDataRedactionFilter()
        for handler in (run_file_handler, latest_file_handler, console_handler):
            handler.addFilter(redaction_filter)

        # 6. Configure specific subsystems to ensure full coverage
        subsystem_loggers = [
            "uvicorn",
            "uvicorn.error",
            "uvicorn.access",
            "fastapi",
            "app",
            "backend",
            "solver",
            "tasks",
            "celery",
        ]
        for name in subsystem_loggers:
            sub_logger = logging.getLogger(name)
            sub_logger.setLevel(numeric_level)
            # Clear pre-existing Uvicorn/subsystem handlers so logs only emit
            # once through the unified root handlers (prevents duplicate lines).
            sub_logger.handlers.clear()
            sub_logger.propagate = True

        uvicorn_access = logging.getLogger("uvicorn.access")
        uvicorn_access.filters.clear()
        uvicorn_access.addFilter(_HealthCheckAccessFilter())

        # Keep database query logging at WARNING by default to avoid flooding log files
        sql_log_level = getattr(logging, os.getenv("SQL_LOG_LEVEL", "WARNING").upper(), logging.WARNING)
        logging.getLogger("sqlalchemy.engine").setLevel(sql_log_level)
        logging.getLogger("sqlalchemy.engine").propagate = True

        # 7. Uncaught Global Exception Hooks
        def handle_uncaught_exception(exc_type, exc_value, exc_traceback):
            if issubclass(exc_type, KeyboardInterrupt):
                sys.__excepthook__(exc_type, exc_value, exc_traceback)
                return
            root_logger.critical(
                "CRITICAL UNCAUGHT EXCEPTION: %s",
                exc_value,
                exc_info=(exc_type, exc_value, exc_traceback),
            )

        def handle_thread_exception(args: threading.ExceptHookArgs):
            if issubclass(args.exc_type, KeyboardInterrupt):
                return
            thread_name = args.thread.name if args.thread is not None else "UnknownThread"
            root_logger.critical(
                "CRITICAL UNCAUGHT THREAD EXCEPTION in thread [%s]: %s",
                thread_name,
                args.exc_value,
                exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
            )

        sys.excepthook = handle_uncaught_exception
        if hasattr(threading, "excepthook"):
            threading.excepthook = handle_thread_exception

        _LOGGING_INITIALIZED = True
        root_logger.info("Logging infrastructure initialized successfully: %s", log_file.name)
        return log_file


class RequestAndErrorLoggingMiddleware(BaseHTTPMiddleware):
    """
    FastAPI / Starlette Middleware that intercepts all requests, responses,
    and unhandled errors, ensuring full stack traces and diagnostic context
    are written directly to the active log file.
    """

    def __init__(self, app):
        super().__init__(app)
        self.logger = logging.getLogger("app.middleware.logging")

    async def dispatch(self, request: Request, call_next):
        start_time = time.perf_counter()
        client_ip = request.client.host if request.client else "unknown"
        method = request.method
        url_path = request.url.path
        query_str = f"?{request.url.query}" if request.url.query else ""
        is_health_check = url_path in {"/health", "/api/v1/health", "/ready", "/ready/jobs"}

        # Log incoming request
        if not is_health_check:
            self.logger.debug("--> [HTTP REQ] %s %s%s from %s", method, url_path, query_str, client_ip)

        try:
            response: Response = await call_next(request)
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            if response.status_code >= 500:
                self.logger.error(
                    "<-- [HTTP 5xx ERROR] %s %s%s status=%d duration=%.2fms client=%s",
                    method,
                    url_path,
                    query_str,
                    response.status_code,
                    duration_ms,
                    client_ip,
                )
            elif response.status_code >= 400:
                self.logger.warning(
                    "<-- [HTTP 4xx WARN] %s %s%s status=%d duration=%.2fms client=%s",
                    method,
                    url_path,
                    query_str,
                    response.status_code,
                    duration_ms,
                    client_ip,
                )
            elif is_health_check:
                self.logger.debug(
                    "<-- [HEALTH] %s status=%d duration=%.2fms",
                    url_path,
                    response.status_code,
                    duration_ms,
                )
            else:
                self.logger.info(
                    "<-- [HTTP RES] %s %s%s status=%d duration=%.2fms client=%s",
                    method,
                    url_path,
                    query_str,
                    response.status_code,
                    duration_ms,
                    client_ip,
                )

            return response

        except Exception as exc:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            self.logger.exception(
                "[UNHANDLED EXCEPTION] %s %s%s failed after %.2fms client=%s: %s",
                method,
                url_path,
                query_str,
                duration_ms,
                client_ip,
                str(exc),
            )
            # Re-raise so exception handlers or RFC7807 handler can respond
            raise exc


def read_recent_log_lines(lines: int = 100, target_file: Optional[Path] = None) -> List[str]:
    """Read the last N lines from the active or specified log file."""
    file_path = target_file or _LATEST_LOG_FILE or _CURRENT_LOG_FILE
    if not file_path or not file_path.exists():
        return [f"[No log file found at {file_path}]"]

    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
            return all_lines[-lines:] if len(all_lines) > lines else all_lines
    except Exception as e:
        return [f"[Error reading log file: {e}]"]


def list_available_log_files(target_dir: Optional[Path] = None) -> List[Dict[str, Any]]:
    """List all log files in the log directory with metadata."""
    log_dir = target_dir or get_log_dir()
    if not log_dir.exists():
        return []

    results = []
    for f in sorted(log_dir.glob("*.log"), key=lambda x: x.stat().st_mtime, reverse=True):
        stat = f.stat()
        results.append({
            "filename": f.name,
            "size_bytes": stat.st_size,
            "size_formatted": f"{stat.st_size / 1024:.1f} KB",
            "modified_time": datetime.fromtimestamp(stat.st_mtime).isoformat(),
            "is_latest": f.name.endswith("_latest.log"),
            "absolute_path": str(f.resolve()),
        })
    return results
