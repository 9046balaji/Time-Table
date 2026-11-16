"""Pytest entry point and child protocol for automatic environment routing."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


def canonical_nodeid(nodeid):
    return nodeid.replace("\\", "/").removeprefix("backend/")


def route_for(nodeid, fixtures):
    path, *parts = canonical_nodeid(nodeid).split("::")
    filename = path.rsplit("/", 1)[-1]
    name = parts[-1] if parts else ""
    if filename in {"test_pytest_environment_router.py", "test_p00_evidence_register.py"}:
        return "host"
    if filename in {
        "test_master_configuration_postgres.py",
        "test_p02_policy_postgres.py",
        "test_p03_master_data_postgres.py",
        "test_p04_session_postgres.py",
    }:
        return "master"
    if filename.startswith(("test_phase1a_", "test_phase1b_", "test_phase1c_", "test_phase1d_", "test_phase1e_", "test_phase1g_")):
        if set(fixtures) & {"clone_engine", "clone_conn", "clone_connection", "clone_session", "db_session"}:
            return "clone"
    if filename == "test_faculty_deduplication_and_reconciliation.py" and name == "test_database_has_zero_multiline_or_duplicate_faculty":
        return "clone"
    if (filename == "test_phase0_1_security_surface.py" and name in {
        "test_example_configuration_has_no_demo_credentials",
        "test_development_compose_does_not_inject_demo_credentials",
        "test_production_compose_requires_redis_and_jwt_secrets",
    }) or (filename == "test_logging_system.py" and name == "test_docker_session_logger_naming"):
        return "host"
    if filename == "test_laya_service_live.py" or (
        filename == "test_gemini_agent_integration.py" and name == "test_gemini_system2_live_connection"
    ):
        return "services"
    return "backend"


def pytest_addoption(parser):
    group = parser.getgroup("timetable environments")
    group.addoption("--local-only", action="store_true", help="Run directly in this interpreter, without environment routing")
    group.addoption("--environments-report", help="Directory for environment plan, logs and merged JUnit")


@pytest.hookimpl(tryfirst=True)
def pytest_cmdline_main(config):
    if (os.getenv("TIMETABLE_PYTEST_CHILD") == "1" or config.getoption("local_only")
            or any(config.getoption(name, default=False) for name in (
                "collectonly", "help", "version", "markers", "showfixtures", "show_fixtures_per_test", "traceconfig",
            ))):
        return None
    root = Path(__file__).resolve().parents[2]
    if not (root / "AGENTS.md").is_file():
        raise pytest.UsageError("Automatic environments require the host checkout and Docker CLI. Run pytest from Conda heart on the host, or use --local-only for a direct container run.")
    import sys
    sys.path.insert(0, str(root / "scripts"))
    from timetable_pytest_runner import run
    return run(config, root)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    selected_file = os.getenv("TIMETABLE_SELECTED_NODEIDS")
    if not selected_file:
        return
    selected = set(json.loads(Path(selected_file).read_text(encoding="utf-8")))
    available = {canonical_nodeid(item.nodeid) for item in items}
    missing = selected - available
    if missing:
        raise pytest.UsageError(f"Routed cases were not collected: {sorted(missing)}")
    kept, excluded = [], []
    for item in items:
        (kept if canonical_nodeid(item.nodeid) in selected else excluded).append(item)
    items[:] = kept
    config.hook.pytest_deselected(items=excluded)


def pytest_collection_finish(session):
    destination = os.getenv("TIMETABLE_COLLECTION_MANIFEST")
    if destination:
        rows = [{"nodeid": canonical_nodeid(item.nodeid), "lane": route_for(item.nodeid, item.fixturenames)}
                for item in session.items]
        Path(destination).write_text(json.dumps(rows, indent=2), encoding="utf-8")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    report.user_properties.append(("timetable_nodeid", canonical_nodeid(item.nodeid)))
