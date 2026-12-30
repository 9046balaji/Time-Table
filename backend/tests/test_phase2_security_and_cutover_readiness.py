"""Phase 2 verification tests: Alembic index parity, log RBAC, security headers, WS tickets, and cutover gate."""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Boolean, Column, Index, Integer, MetaData, Table
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.auth import create_websocket_ticket
from app.api.v1.telemetry import get_cutover_readiness, get_latest_logs, list_logs, view_specific_log
from app.core.alembic_filter import include_object
from app.core.auth import (
    consume_websocket_ticket,
    create_access_token,
    get_current_user,
    issue_websocket_ticket,
)
from app.core.database import authenticated_connection_user
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.user import User
from app.services.cutover_readiness_service import CutoverReadinessService
from app.services.wizard_defaults_service import WizardDefaultsService


class _FakeRedis:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def delete(self, key):
        self.store.pop(key, None)

    async def getdel(self, key):
        return self.store.pop(key, None)


@pytest.mark.no_db
def test_alembic_filter_recognizes_20261126_hot_path_indexes():
    meta = MetaData()
    tbl = Table("section_subjects", meta, Column("institution_id", Integer), Column("section_id", Integer))
    for idx_name in (
        "ix_constraint_definitions_inst_active",
        "ix_section_subjects_inst_sec_covering",
        "ix_timetable_entries_inst_ver_sec_slot",
    ):
        idx = Index(idx_name, tbl.c.institution_id)
        assert include_object(idx, idx_name, "index", True, None) is False

    unknown_idx = Index("ix_unexpected_drift_index", tbl.c.institution_id)
    assert include_object(unknown_idx, "ix_unexpected_drift_index", "index", True, None) is True


@pytest.mark.asyncio
async def test_security_headers_and_admin_log_rbac_enforced(monkeypatch):
    from backend.main import app

    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.core.redis_cache.RedisCacheManager.get_client", classmethod(lambda cls: fake_redis))

    async def student_override():
        return {"sub": "student@vfstr.edu", "role": "STUDENT", "institution_id": 1, "dept_id": 1}

    app.dependency_overrides[get_current_user] = student_override
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            health = await client.get("/health")
            assert health.status_code == 200
            assert health.headers.get("x-content-type-options") == "nosniff"
            assert health.headers.get("x-frame-options") == "DENY"
            assert health.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

            api_health = await client.get("/api/v1/health")
            assert api_health.headers.get("cache-control") == "no-store"

            logs_resp = await client.get("/api/v1/telemetry/logs/latest")
            assert logs_resp.status_code == 403

            cutover_resp = await client.get("/api/v1/telemetry/cutover-readiness")
            assert cutover_resp.status_code == 403
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_websocket_single_use_ticket_and_raw_query_token_rejected(async_db_session: AsyncSession, monkeypatch):
    fake_redis = _FakeRedis()
    monkeypatch.setattr("app.core.redis_cache.RedisCacheManager.get_client", classmethod(lambda cls: fake_redis))

    user = User(
        institution_id=1,
        email="ws.admin@vfstr.test",
        password_hash="argon2id$hashed",
        role="ADMIN",
        is_active=True,
    )
    async_db_session.add(user)
    await async_db_session.commit()

    issued = await create_websocket_ticket({"sub": "ws.admin@vfstr.test", "role": "ADMIN", "institution_id": 1, "dept_id": 1})
    ticket = issued["ws_ticket"]
    assert issued["expires_in_seconds"] == 30

    ws_conn = SimpleNamespace(
        headers={},
        scope={"type": "websocket"},
        query_params={"ws_ticket": ticket},
        state=SimpleNamespace(),
    )
    resolved = await authenticated_connection_user(ws_conn, auth_db=async_db_session)
    assert resolved["sub"] == "ws.admin@vfstr.test"
    assert resolved["institution_id"] == 1

    # Single-use: replaying the same ticket on a second connection fails closed with 401
    ws_replay = SimpleNamespace(
        headers={},
        scope={"type": "websocket"},
        query_params={"ws_ticket": ticket},
        state=SimpleNamespace(),
    )
    with pytest.raises(HTTPException) as replay_exc:
        await authenticated_connection_user(ws_replay, auth_db=async_db_session)
    assert replay_exc.value.status_code == 401

    # Raw JWT passed in ?token= query parameter must never authenticate WebSockets
    raw_jwt = create_access_token({"sub": "ws.admin@vfstr.test", "role": "ADMIN", "institution_id": 1})
    ws_query_jwt = SimpleNamespace(
        headers={},
        scope={"type": "websocket"},
        query_params={"token": raw_jwt},
        state=SimpleNamespace(),
    )
    with pytest.raises(HTTPException) as raw_exc:
        await authenticated_connection_user(ws_query_jwt, auth_db=async_db_session)
    assert raw_exc.value.status_code == 401


@pytest.mark.asyncio
async def test_cutover_readiness_evaluates_go_and_no_go_states(async_db_session: AsyncSession, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "SECRET_KEY", "a" * 32 + "9f8e7d6c5b4a3210")
    monkeypatch.setattr("app.core.redis_cache.RedisCacheManager.get_client", classmethod(lambda cls: _FakeRedis()))

    go_report = await CutoverReadinessService.evaluate(
        async_db_session,
        include_infra=False,
        simulated_catalog={
            "role": {
                "current_user": "timetable_app",
                "rolsuper": False,
                "rolbypassrls": False,
                "rolcreatedb": False,
                "rolcreaterole": False,
            },
            "missing_forced_rls": [],
            "rls_without_policy": [],
            "snapshot_triggers": ["trg_protect_timetable_snapshots"],
            "alembic_version": ["20261126_solver_hot_path_indexes"],
            "code_heads": ["20261126_solver_hot_path_indexes"],
        },
    )
    assert go_report["overall_verdict"] == "GO"
    assert go_report["failed_count"] == 0

    no_go_report = await CutoverReadinessService.evaluate(
        async_db_session,
        include_infra=False,
        simulated_catalog={
            "role": {
                "current_user": "vfstr",
                "rolsuper": True,
                "rolbypassrls": True,
                "rolcreatedb": True,
                "rolcreaterole": True,
            },
            "missing_forced_rls": ["new_unprotected_table"],
            "rls_without_policy": [],
            "snapshot_triggers": [],
            "alembic_version": ["old_rev"],
            "code_heads": ["20261126_solver_hot_path_indexes"],
        },
    )
    assert no_go_report["overall_verdict"] == "NO-GO"
    failed_ids = {c["id"] for c in no_go_report["checks"] if c["status"] == "FAIL"}
    assert {
        "db_least_privilege",
        "rls_forced_coverage",
        "snapshot_immutability_trigger",
        "alembic_head_parity",
    }.issubset(failed_ids)
