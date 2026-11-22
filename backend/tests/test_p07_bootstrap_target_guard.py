"""Fail-closed target checks for the guarded P07 schema bootstrap helper."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]


def _load_script_module(module_name: str, filename: str):
    """Load a checkout-root helper when a test executes, not during collection.

    The full-suite router initially collects tests inside the backend container,
    which mounts ``backend/`` but not the repository-root ``scripts/`` tree.
    These guard tests execute later in the host lane, where the router supplies
    ``TIMETABLE_TEST_REPO_ROOT``. Deferring the import lets container collection
    see the test module without weakening or skipping the actual guard tests.
    """
    root = Path(os.environ.get("TIMETABLE_TEST_REPO_ROOT", ROOT))
    script_path = root / "scripts" / filename
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load test helper: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _target(monkeypatch: pytest.MonkeyPatch, dsn: str, run_marker: str | None = None) -> str:
    monkeypatch.setenv("P07_BOOTSTRAP_DATABASE_URL", dsn)
    if run_marker is None:
        monkeypatch.delenv("P07_BOOTSTRAP_P10_NETWORK", raising=False)
    else:
        monkeypatch.setenv("P07_BOOTSTRAP_P10_NETWORK", run_marker)
    return _load_script_module("p07_postgres_bootstrap_guard", "p07_postgres_bootstrap.py")._target_url()


def test_target_guard_keeps_loopback_15433_bootstrap_lane(monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = "postgresql+asyncpg://codex:ephemeral@127.0.0.1:15433/p07_fresh_0123456789ab"
    assert _target(monkeypatch, dsn) == dsn


def test_target_guard_accepts_exact_p10_internal_alias_and_run_id(monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = "postgresql+asyncpg://codex:ephemeral@p10-postgres:5432/p07_fresh_0123456789ab"
    marker = "20261117T204357-95d1a46f06"
    assert _target(monkeypatch, dsn, marker) == dsn


def test_p10_runner_passes_the_exact_run_id_to_internal_bootstrap() -> None:
    p10_runner = _load_script_module("p10_real_browser_environment_guard", "p10_real_browser_environment.py")
    run_id = "20261117T204357-95d1a46f06"
    environment = p10_runner.p10_bootstrap_environment(
        run_id,
        "p07_fresh_0123456789ab",
        "a" * 64,
        "b" * 64,
        "c" * 96,
    )
    assert environment["P07_BOOTSTRAP_P10_NETWORK"] == run_id
    assert environment["P07_BOOTSTRAP_DATABASE_URL"].endswith("@p10-postgres:5432/p07_fresh_0123456789ab")


def test_p10_runner_refuses_malformed_run_id_before_bootstrap() -> None:
    p10_runner = _load_script_module("p10_real_browser_environment_guard", "p10_real_browser_environment.py")
    with pytest.raises(p10_runner.HarnessError, match="strict timestamp"):
        p10_runner.p10_bootstrap_environment(
            "not-a-run-id", "p07_fresh_0123456789ab", "a" * 64, "b" * 64, "c" * 96,
        )


@pytest.mark.parametrize(
    ("dsn", "marker"),
    [
        ("postgresql+asyncpg://codex:ephemeral@p10-postgres:5432/p07_fresh_0123456789ab", None),
        ("postgresql+asyncpg://codex:ephemeral@p10-postgres:5432/p07_fresh_0123456789ab", "latest"),
        ("postgresql+asyncpg://codex:ephemeral@p10-postgres:5432/p07_fresh_0123456789ab", "20261117T204357-ABCDEF1234"),
        ("postgresql+asyncpg://codex:ephemeral@production-db:5432/p07_fresh_0123456789ab", "20261117T204357-95d1a46f06"),
        ("postgresql+asyncpg://codex:ephemeral@p10-postgres:5433/p07_fresh_0123456789ab", "20261117T204357-95d1a46f06"),
        ("postgresql+asyncpg://codex:ephemeral@p10-postgres:15433/p07_fresh_0123456789ab", "20261117T204357-95d1a46f06"),
        ("postgresql+asyncpg://codex:ephemeral@p10-postgres:5432/timetable_db", "20261117T204357-95d1a46f06"),
        ("postgresql+asyncpg://timetable_app:ephemeral@p10-postgres:5432/p07_fresh_0123456789ab", "20261117T204357-95d1a46f06"),
        ("postgresql+asyncpg://codex:ephemeral@127.0.0.1:15432/p07_fresh_0123456789ab", None),
        ("postgresql+asyncpg://codex:ephemeral@127.0.0.1:15433/timetable_db", None),
        ("postgresql+asyncpg://timetable_app:ephemeral@127.0.0.1:15433/p07_fresh_0123456789ab", None),
    ],
)
def test_target_guard_refuses_unrecognized_targets(
    monkeypatch: pytest.MonkeyPatch,
    dsn: str,
    marker: str | None,
) -> None:
    with pytest.raises(RuntimeError, match="Refusing bootstrap"):
        _target(monkeypatch, dsn, marker)
