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


@pytest.mark.parametrize("port", [15434, 16433])
def test_target_guard_accepts_only_the_configured_designated_loopback_port(
    monkeypatch: pytest.MonkeyPatch,
    port: int,
) -> None:
    monkeypatch.setenv("TIMETABLE_TEST_POSTGRES_PORT", str(port))
    dsn = f"postgresql+asyncpg://codex:ephemeral@127.0.0.1:{port}/p07_fresh_0123456789ab"
    assert _target(monkeypatch, dsn) == dsn


def test_target_guard_rejects_alternate_port_when_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TIMETABLE_TEST_POSTGRES_PORT", raising=False)
    dsn = "postgresql+asyncpg://codex:ephemeral@127.0.0.1:15434/p07_fresh_0123456789ab"
    with pytest.raises(RuntimeError, match="Refusing bootstrap"):
        _target(monkeypatch, dsn)


def test_target_guard_accepts_exact_p10_internal_alias_and_run_id(monkeypatch: pytest.MonkeyPatch) -> None:
    dsn = "postgresql+asyncpg://codex:ephemeral@p10-postgres:5432/p07_fresh_0123456789ab"
    marker = "20261117T204357-95d1a46f06"
    assert _target(monkeypatch, dsn, marker) == dsn


class _RoleConnection:
    """Small asyncpg-shaped fake for validating role setup without PostgreSQL."""

    def __init__(self, role: dict | None, memberships: int = 0):
        self.roles = {"timetable_auth_lookup": role, "timetable_app": role}
        self.memberships = memberships
        self.executed: list[str] = []

    async def fetchrow(self, query: str, role_name: str):
        assert role_name in self.roles
        return self.roles[role_name]

    async def execute(self, query: str):
        self.executed.append(query)
        role_name = "timetable_app" if "CREATE ROLE timetable_app" in query else "timetable_auth_lookup"
        assert f"CREATE ROLE {role_name}" in query
        self.roles[role_name] = {
            "rolcanlogin": role_name == "timetable_app", "rolsuper": False, "rolcreatedb": False,
            "rolcreaterole": False, "rolbypassrls": False, "rolinherit": False,
            "rolreplication": False, "rolconnlimit": -1,
        }

    async def fetchval(self, query: str, role_name: str):
        assert role_name in self.roles
        return self.memberships


def _role_flags() -> dict[str, bool | int]:
    module = _load_script_module("p07_postgres_bootstrap_role_tests", "p07_postgres_bootstrap.py")
    return dict(module.AUTH_LOOKUP_ROLE_FLAGS)


@pytest.mark.asyncio
async def test_role_baseline_creates_only_nonlogin_least_privilege_identity() -> None:
    module = _load_script_module("p07_postgres_bootstrap_role_create", "p07_postgres_bootstrap.py")
    connection = _RoleConnection(None)

    created = await module._ensure_auth_lookup_role(connection)

    assert created is True
    assert len(connection.executed) == 1
    assert "NOLOGIN" in connection.executed[0]
    assert "NOSUPERUSER" in connection.executed[0]
    assert "NOBYPASSRLS" in connection.executed[0]
    assert "PASSWORD" not in connection.executed[0]


@pytest.mark.asyncio
async def test_role_baseline_accepts_existing_safe_role_without_altering_it() -> None:
    module = _load_script_module("p07_postgres_bootstrap_role_existing", "p07_postgres_bootstrap.py")
    connection = _RoleConnection(_role_flags())

    created = await module._ensure_auth_lookup_role(connection)

    assert created is False
    assert connection.executed == []


@pytest.mark.asyncio
async def test_role_baseline_refuses_unsafe_existing_role_or_membership() -> None:
    module = _load_script_module("p07_postgres_bootstrap_role_unsafe", "p07_postgres_bootstrap.py")
    unsafe = _role_flags()
    unsafe["rolcanlogin"] = True
    connection = _RoleConnection(unsafe)
    with pytest.raises(RuntimeError, match="unsafe role attributes"):
        await module._ensure_auth_lookup_role(connection)
    assert connection.executed == []

    connection = _RoleConnection(_role_flags(), memberships=1)
    with pytest.raises(RuntimeError, match="role memberships"):
        await module._ensure_auth_lookup_role(connection)
    assert connection.executed == []


@pytest.mark.asyncio
async def test_app_role_baseline_creates_restricted_login_without_password() -> None:
    module = _load_script_module("p07_postgres_bootstrap_app_role", "p07_postgres_bootstrap.py")
    connection = _RoleConnection(None)

    created = await module._ensure_app_role(connection)

    assert created is True
    assert len(connection.executed) == 1
    assert "LOGIN" in connection.executed[0]
    assert "NOSUPERUSER" in connection.executed[0]
    assert "NOBYPASSRLS" in connection.executed[0]
    assert "NOINHERIT" in connection.executed[0]
    assert "PASSWORD" not in connection.executed[0]


@pytest.mark.asyncio
async def test_app_role_baseline_refuses_unsafe_role_or_memberships() -> None:
    module = _load_script_module("p07_postgres_bootstrap_app_role_unsafe", "p07_postgres_bootstrap.py")
    unsafe = dict(module.APP_ROLE_FLAGS)
    unsafe["rolbypassrls"] = True
    connection = _RoleConnection(unsafe)
    with pytest.raises(RuntimeError, match="unsafe role attributes"):
        await module._ensure_app_role(connection)
    assert connection.executed == []

    connection = _RoleConnection(dict(module.APP_ROLE_FLAGS), memberships=1)
    with pytest.raises(RuntimeError, match="role memberships"):
        await module._ensure_app_role(connection)
    assert connection.executed == []


def test_app_password_matches_hardening_migration_contract():
    module = _load_script_module("p07_postgres_bootstrap_password", "p07_postgres_bootstrap.py")
    module._validate_app_password("a" * 32)
    for invalid in ("short", "a" * 31, "a" * 31 + "!", "é" * 32):
        with pytest.raises(RuntimeError, match="TIMETABLE_APP_PASSWORD"):
            module._validate_app_password(invalid)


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
