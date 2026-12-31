"""Regression tests for scripts/p07_postgres_bootstrap.py."""
from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "p07_postgres_bootstrap.py"

spec = importlib.util.spec_from_file_location("p07_postgres_bootstrap", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)


class _FakeConn:
    def __init__(self, *, existing_role: dict | None = None, memberships: int = 0):
        self.existing_role = existing_role
        self.memberships = memberships
        self.executed: list[str] = []

    async def fetchrow(self, query: str, *args):
        return self.existing_role

    async def fetchval(self, query: str, *args):
        return self.memberships

    async def execute(self, query: str, *args):
        self.executed.append(query)
        if query.startswith("CREATE ROLE timetable_app"):
            self.existing_role = dict(mod.APP_ROLE_FLAGS)


def _valid_pw() -> str:
    return "AbCdEf1234567890GhIjKl1234567890"


def test_validate_app_password() -> None:
    mod._validate_app_password(_valid_pw())
    for bad in ("", "short", "a" * 31, "a" * 31 + "!", "a" * 32 + " "):
        try:
            mod._validate_app_password(bad)
            raise AssertionError(f"Expected failure for {bad!r}")
        except RuntimeError:
            pass


def test_ensure_app_role_assigns_password_on_create() -> None:
    conn = _FakeConn(existing_role=None)
    pw = _valid_pw()
    created = asyncio.run(mod._ensure_app_role(conn, pw))
    assert created is True
    assert len(conn.executed) == 1
    assert f"PASSWORD '{pw}'" in conn.executed[0]
    assert "NOSUPERUSER" in conn.executed[0] and "NOBYPASSRLS" in conn.executed[0]


def test_ensure_app_role_does_not_rotate_existing_role() -> None:
    conn = _FakeConn(existing_role=dict(mod.APP_ROLE_FLAGS))
    created = asyncio.run(mod._ensure_app_role(conn, _valid_pw()))
    assert created is False
    assert conn.executed == []


def test_ensure_app_role_rejects_unsafe_attributes_and_memberships() -> None:
    unsafe = dict(mod.APP_ROLE_FLAGS, rolbypassrls=True)
    try:
        asyncio.run(mod._ensure_app_role(_FakeConn(existing_role=unsafe), _valid_pw()))
        raise AssertionError("Expected unsafe role attribute failure")
    except RuntimeError as exc:
        assert "unsafe role attributes" in str(exc)

    try:
        asyncio.run(mod._ensure_app_role(_FakeConn(existing_role=dict(mod.APP_ROLE_FLAGS), memberships=1), _valid_pw()))
        raise AssertionError("Expected role membership failure")
    except RuntimeError as exc:
        assert "role memberships" in str(exc)


def test_target_url_guards(monkeypatch) -> None:
    monkeypatch.setenv("TIMETABLE_TEST_POSTGRES_PORT", "15433")
    monkeypatch.setenv(
        "P07_BOOTSTRAP_DATABASE_URL",
        "postgresql+asyncpg://postgres:pw@127.0.0.1:15433/p07_fresh_a1b2c3d4e5f6",
    )
    assert mod._target_url().endswith("/p07_fresh_a1b2c3d4e5f6")

    for bad in (
        "postgresql+asyncpg://postgres:pw@127.0.0.1:5432/p07_fresh_a1b2c3d4e5f6",
        "postgresql+asyncpg://postgres:pw@127.0.0.1:15433/timetable_db",
        "postgresql://postgres:pw@127.0.0.1:15433/p07_fresh_a1b2c3d4e5f6",
    ):
        monkeypatch.setenv("P07_BOOTSTRAP_DATABASE_URL", bad)
        try:
            mod._target_url()
            raise AssertionError(f"Expected target rejection for {bad}")
        except RuntimeError:
            pass


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))
