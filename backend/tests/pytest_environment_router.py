"""Pytest entry point and child protocol for automatic environment routing."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


def canonical_nodeid(nodeid):
    return nodeid.replace("\\", "/").removeprefix("backend/")


def is_timetable_checkout(root: Path) -> bool:
    """Recognize the source checkout without depending on an optional manifest."""
    return (
        (root / "backend" / "pytest.ini").is_file()
        and (root / "scripts" / "timetable_pytest_runner.py").is_file()
    )


def route_for(nodeid, fixtures):
    path, *parts = canonical_nodeid(nodeid).split("::")
    filename = path.rsplit("/", 1)[-1]
    name = parts[-1] if parts else ""
    if (filename == "test_p08_synthetic_full44_postgres.py"
            and name.startswith("test_p08_synthetic_full44_authenticated_wizard_celery")
            and os.getenv("TIMETABLE_P08_RETAINED_TARGET") == "1"):
        return "retained_p08"
    if filename in {
        "test_pytest_environment_router.py",
        "test_p00_evidence_register.py",
        "test_provisional_acse_policy_profile.py",
        # This test exercises the root checkout's scripts/ tree, which is not
        # mounted in the backend-only test container.
        "test_environment_contract.py",
        # This guard imports helpers from the checkout's root scripts/ tree,
        # which is not mounted in the backend-only test container.
        "test_p07_bootstrap_target_guard.py",
        "test_p19_integrated_release_gate.py",
        "test_unified_release_evidence.py",
        "test_p06_celery_redis_redelivery_integration.py",
        "test_p18_genuine_backup_restore.py",
        "test_p18_operational_recovery.py",
        "test_p19_live_draft_evidence.py",
        "test_p20_physical_room_allocator.py",
        # These tests read repo-root scripts/ or reviewed .xlsx workbooks not mounted in vfstr_backend.
        "test_compliance_adversarial.py",
        "test_api_import.py",
        "test_college_source_report_import.py",
    }:
        return "host"
    if filename in {
        "test_master_configuration_postgres.py",
        "test_timetable_output_publish_lock_postgres.py",
        "test_p02_policy_postgres.py",
        "test_p03_master_data_postgres.py",
        "test_p04_session_postgres.py",
        "test_p06_solve_job_postgres.py",
        "test_durable_solve_job_sequence_race_postgres.py",
        "test_p06_broker_worker_redelivery.py",
        "test_p07_postgres_acceptance.py",
        "test_p08_synthetic_full44_postgres.py",
        "test_p11_substitute_offer_postgres.py",
        "test_p13_exam_postgres.py",
        "test_p11_occ_postgres.py",
        "test_p14_calendar_exception_outbox_postgres.py",
        "test_p15_workflow_postgres.py",
        "test_p18_fencing_postgres.py",
        "test_p18_worker_redelivery.py",
        "test_p01_write_ack_postgres.py",
        "test_analytics_report_postgres.py",
        # Room-pending wizard acceptance inserts source rows and timetable
        # drafts through the production async session factory. Keep its writes
        # inside the disposable master database lane rather than vfstr_backend.
        "test_class_coverage_room_pending.py",
        "test_period_config_scope_lock_postgres.py",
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
        "test_frontend_does_not_embed_demo_credentials_in_public_assets",
    }) or (filename == "test_logging_system.py" and name == "test_docker_session_logger_naming"):
        return "host"
    if filename == "test_laya_service_live.py" or (
        filename == "test_gemini_agent_integration.py" and name == "test_gemini_system2_live_connection"
    ):
        return "services"
    # Resource-intensive solver benchmarks and contention-sensitive tests run
    # sequentially (-n 0) so xdist CPU starvation cannot cause false timeouts.
    if (
        filename == "test_e2e_timetable_suite.py"
        or (filename == "test_phase7_benchmarks_security_and_recovery.py" and name == "test_benchmark_medium_44_and_large_100_cpsat_full_solve")
        or (filename == "test_latency_benchmark.py" and name == "test_comprehensive_latency_benchmark")
        or (filename == "test_agent_api.py" and name == "test_create_agent_session_and_room_failure_event")
    ):
        return "sequential_solver"
    return "backend"


def pytest_addoption(parser):
    group = parser.getgroup("timetable environments")
    group.addoption("--local-only", action="store_true", help="Run directly in this interpreter, without environment routing")
    group.addoption("--environments-report", help="Directory for environment plan, logs and merged JUnit")
    group.addoption("--preserve-temp-artifacts", action="store_true",
                    help="Keep the generated PostgreSQL fixture dump in the routed run artifact directory")
    group.addoption("--exclude-live-service-tests", action="store_true",
                    help="Exclude tests routed to live Laya/Gemini services and mark full-suite coverage incomplete")


@pytest.hookimpl(tryfirst=True)
def pytest_cmdline_main(config):
    if (os.getenv("TIMETABLE_PYTEST_CHILD") == "1" or config.getoption("local_only")
            or any(config.getoption(name, default=False) for name in (
                "collectonly", "help", "version", "markers", "showfixtures", "show_fixtures_per_test", "traceconfig",
            ))):
        return None
    root = Path(__file__).resolve().parents[2]
    if not is_timetable_checkout(root):
        raise pytest.UsageError("Automatic environments require the Time_Table host checkout and Docker CLI. Run pytest from Conda heart on the host, or use --local-only for a direct container run.")
    import sys
    sys.path.insert(0, str(root / "scripts"))
    from timetable_pytest_runner import run
    return run(config, root)


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    if os.getenv("TIMETABLE_EXCLUDE_LIVE_SERVICE_TESTS") == "1":
        excluded = [item for item in items if route_for(item.nodeid, item.fixturenames) == "services"]
        items[:] = [item for item in items if route_for(item.nodeid, item.fixturenames) != "services"]
        destination = os.getenv("TIMETABLE_EXCLUDED_SERVICE_MANIFEST")
        if destination:
            Path(destination).write_text(json.dumps(
                [canonical_nodeid(item.nodeid) for item in excluded], indent=2
            ), encoding="utf-8")
        if excluded:
            config.hook.pytest_deselected(items=excluded)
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
