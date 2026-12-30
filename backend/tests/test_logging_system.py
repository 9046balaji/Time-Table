import os
import sys
import logging
from pathlib import Path
import tempfile
import pytest
from httpx import AsyncClient, ASGITransport

from app.core.logging_config import (
    setup_backend_logging,
    get_current_log_file,
    get_latest_log_file,
    get_log_dir,
    read_recent_log_lines,
    list_available_log_files,
)
from main import app
from app.core import logging_config


def test_log_directory_fallback_uses_a_private_temporary_directory(tmp_path, monkeypatch):
    configured_dir = tmp_path / "unavailable-logs"
    monkeypatch.setenv("LOG_DIR", str(configured_dir))
    monkeypatch.setattr(logging_config, "_FALLBACK_LOG_DIR", None)

    real_mkdir = Path.mkdir

    def deny_configured_path(self, *args, **kwargs):
        if self == configured_dir:
            raise PermissionError("configured log directory is unavailable")
        return real_mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", deny_configured_path)
    real_mkdtemp = tempfile.mkdtemp
    monkeypatch.setattr(
        logging_config.tempfile,
        "mkdtemp",
        lambda prefix: real_mkdtemp(prefix=prefix, dir=tmp_path),
    )

    fallback = get_log_dir()
    assert fallback.parent == tmp_path
    assert fallback.name.startswith("timetable_logs_")
    assert not fallback.is_symlink()
    if sys.platform != "win32":
        assert fallback.stat().st_mode & 0o077 == 0


@pytest.mark.asyncio
async def test_backend_logging_initialization(tmp_path, monkeypatch):
    """Verify that backend logging creates a new timestamped file and updates *_latest.log."""
    test_log_dir = tmp_path / "test_logs"
    monkeypatch.setenv("LOG_DIR", str(test_log_dir))

    # Initialize logging with force_new=True
    log_file = setup_backend_logging(log_level="DEBUG", force_new=True)
    assert log_file.exists(), "Timestamped log file was not created"
    assert "backend_" in log_file.name
    import re
    # Verify 12-hour format with separated numbers: backend_YYYY-MM-DD_hh-mm-ss-AM/PM.log
    filename_pattern = r"^backend_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}-(AM|PM)\.log$"
    assert re.match(filename_pattern, log_file.name), f"Filename {log_file.name} does not match expected 12-hour separated pattern {filename_pattern}"

    latest_file = get_latest_log_file()
    assert latest_file is not None
    assert latest_file.exists(), "Latest log file pointer was not created"
    assert latest_file.name == "backend_latest.log"

    # Emit test logs
    test_logger = logging.getLogger("test_subsystem")
    test_logger.info("VERIFICATION_INFO_MESSAGE_XYZ")
    test_logger.warning("VERIFICATION_WARNING_MESSAGE_XYZ")
    try:
        raise ValueError("Simulated diagnostic error for logging test")
    except ValueError:
        test_logger.exception("VERIFICATION_EXCEPTION_OCCURRED")

    # Flush handlers
    for h in logging.getLogger().handlers:
        h.flush()

    # Verify content in log file
    content = log_file.read_text(encoding="utf-8")
    assert "VERIFICATION_INFO_MESSAGE_XYZ" in content
    assert "VERIFICATION_WARNING_MESSAGE_XYZ" in content
    assert "VERIFICATION_EXCEPTION_OCCURRED" in content
    assert "ValueError: Simulated diagnostic error for logging test" in content

    # Verify latest log file also got the messages
    latest_content = latest_file.read_text(encoding="utf-8")
    assert "VERIFICATION_INFO_MESSAGE_XYZ" in latest_content


def test_docker_session_logger_naming(tmp_path):
    """Verify Docker session logger generates 12-hour separated timestamp filenames and captures logs."""
    import re
    import importlib.util
    from audit_test_support import require_asset
    source = require_asset("start.py")
    spec = importlib.util.spec_from_file_location("timetable_launcher_under_test", source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    UnifiedSessionLogger = module.UnifiedSessionLogger

    d_logger = UnifiedSessionLogger(tmp_path, session_name="docker")
    filename_pattern = r"^docker_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}-(AM|PM)\.log$"
    assert re.match(filename_pattern, d_logger.session_file.name), f"Filename {d_logger.session_file.name} does not match {filename_pattern}"
    
    d_logger.log("DOCKER", "vfstr_backend | INFO: Application startup complete")
    d_logger.log("DOCKER", "vfstr_postgres | database system is ready to accept connections")
    d_logger.close("Docker test complete")

    content = d_logger.session_file.read_text(encoding="utf-8")
    assert "vfstr_backend" in content
    assert "vfstr_postgres" in content
    assert d_logger.latest_file.exists()
    latest_content = d_logger.latest_file.read_text(encoding="utf-8")
    assert "vfstr_backend" in latest_content


def test_list_and_read_log_utilities(tmp_path, monkeypatch):
    """Test log listing and tail reading functions."""
    test_log_dir = tmp_path / "test_logs_utils"
    monkeypatch.setenv("LOG_DIR", str(test_log_dir))

    log_file = setup_backend_logging(log_level="INFO", force_new=True)
    test_logger = logging.getLogger("app.utility_test")
    test_logger.info("Line 1 from utility test")
    test_logger.info("Line 2 from utility test")

    for h in logging.getLogger().handlers:
        h.flush()

    files = list_available_log_files(target_dir=test_log_dir)
    assert len(files) >= 1

    filenames = [f["filename"] for f in files]
    assert log_file.name in filenames

    recent_lines = read_recent_log_lines(lines=50, target_file=log_file)
    combined = "".join(recent_lines)
    assert "Line 1 from utility test" in combined
    assert "Line 2 from utility test" in combined


@pytest.mark.asyncio
async def test_telemetry_logs_api_endpoints():
    """Verify HTTP API endpoints for inspecting application logs."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Test listing available logs
        resp_list = await client.get("/api/v1/telemetry/logs")
        assert resp_list.status_code == 200
        data_list = resp_list.json()
        assert data_list["status"] == "success"
        assert "files" in data_list
        assert isinstance(data_list["files"], list)

        # 2. Test reading latest logs
        resp_latest = await client.get("/api/v1/telemetry/logs/latest?lines=20")
        assert resp_latest.status_code == 200
        data_latest = resp_latest.json()
        assert "file" in data_latest
        assert "lines" in data_latest
        assert isinstance(data_latest["lines"], list)
