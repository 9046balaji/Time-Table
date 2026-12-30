"""Regression tests for asyncpg DataError (int32 overflow) -> HTTP 422 normalization."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from fastapi import Request
from sqlalchemy.exc import DBAPIError

import main as backend_main


class _FakeAsyncpgDataError(Exception):
    pass


_FakeAsyncpgDataError.__name__ = "DataError"


def _dummy_request() -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/academic-policies",
        "headers": [],
        "query_string": b"academic_year_id=63940615022",
    }
    return Request(scope)


def test_dbapi_wrapped_asyncpg_data_error_returns_422():
    wrapped = DBAPIError("SELECT 1", {"id": 63940615022}, _FakeAsyncpgDataError("value out of int32 range"))
    resp = asyncio.run(backend_main.database_dbapi_data_error_handler(_dummy_request(), wrapped))
    assert resp.status_code == 422


def test_dbapi_non_data_error_is_reraised_not_masked():
    wrapped = DBAPIError("SELECT 1", {}, RuntimeError("unexpected connection error"))
    raised = False
    try:
        asyncio.run(backend_main.database_dbapi_data_error_handler(_dummy_request(), wrapped))
    except DBAPIError:
        raised = True
    assert raised is True


def test_check_master_revision_skips_invalid_assignment_ids():
    """Invalid string/out-of-range assignment IDs must not reach Postgres before Pydantic 422."""
    from unittest.mock import AsyncMock
    from app.services.master_data_revision import check_master_revision

    async def _run(payload):
        db = SimpleNamespace(info={"institution_id": 1001}, execute=AsyncMock())
        req = SimpleNamespace(
            method="POST",
            headers={"content-type": "application/json"},
            url=SimpleNamespace(path="/api/v1/assignments"),
            json=AsyncMock(return_value=payload),
        )
        await check_master_revision(req, db)
        assert db.execute.await_count == 0

    for bad_payload in [
        {"section_id": 0, "subject_id": "AAA", "expected_updated_at": "2000-01-01T00:00:00Z"},
        {"section_id": 1, "subject_id": 9223372036854775808, "expected_updated_at": "2000-01-01T00:00:00Z"},
        {"section_id": True, "subject_id": 1, "expected_updated_at": "2000-01-01T00:00:00Z"},
    ]:
        asyncio.run(_run(bad_payload))


def test_timetable_change_set_routes_bound_int32_path_param():
    """dispatch and reconcile routes must reject non-int32 change_set_id at the FastAPI boundary."""
    from app.api.v1.timetable import dispatch_timetable_change_notifications, reconcile_timetable_change_notification
    import inspect

    for fn in (dispatch_timetable_change_notifications, reconcile_timetable_change_notification):
        param = inspect.signature(fn).parameters["change_set_id"]
        metadata = getattr(param.default, "metadata", ())
        assert any(getattr(m, "ge", None) == 1 for m in metadata), f"{fn.__name__} missing ge=1"
        assert any(getattr(m, "le", None) == 2_147_483_647 for m in metadata), f"{fn.__name__} missing int32 le"


def test_null_byte_and_surrogate_errors_return_422():
    """CharacterNotInRepertoireError and UnicodeEncodeError must normalize to 422."""
    class _FakeCharError(Exception):
        pass
    _FakeCharError.__name__ = "CharacterNotInRepertoireError"

    wrapped = DBAPIError("INSERT INTO x VALUES ($1)", {"v": "\x00"}, _FakeCharError("invalid byte sequence"))
    resp = asyncio.run(backend_main.database_dbapi_data_error_handler(_dummy_request(), wrapped))
    assert resp.status_code == 422

    uerr = UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")
    resp2 = asyncio.run(backend_main.unicode_encode_error_handler(_dummy_request(), uerr))
    assert resp2.status_code == 422


def test_generate_time_grid_rejects_tz_aware_morning_start():
    """TimeGridPresetRequest must reject timezone-aware wall-clock morning_start."""
    import pytest
    from pydantic import ValidationError
    from app.schemas.multi_campus import TimeGridPresetRequest

    with pytest.raises(ValidationError):
        TimeGridPresetRequest(morning_start="00:00:00Z")


def test_authenticate_membership_allows_resource_manager_role():
    """All VALID_INSTITUTIONAL_ROLES including RESOURCE_MANAGER must be permitted at login."""
    from unittest.mock import AsyncMock, MagicMock
    from app.core.auth import VALID_INSTITUTIONAL_ROLES
    from app.core.security import authenticate_membership, hash_password

    assert "RESOURCE_MANAGER" in VALID_INSTITUTIONAL_ROLES
    pw = "SynthRmPassword123!"
    user_row = SimpleNamespace(
        id=1, institution_id=1001, email="rm@synth.example.test",
        password_hash=hash_password(pw), role="RESOURCE_MANAGER", is_active=True,
    )
    inst_res = MagicMock()
    inst_res.scalar_one_or_none.return_value = True
    user_res = MagicMock()
    user_res.scalars.return_value.all.return_value = [user_row]
    db = SimpleNamespace(
        bind=SimpleNamespace(dialect=SimpleNamespace(name="sqlite")),
        execute=AsyncMock(side_effect=[user_res, inst_res]),
    )
    authed = asyncio.run(authenticate_membership(db, "rm@synth.example.test", pw))
    assert authed is not None and authed["role"] == "RESOURCE_MANAGER" and authed["institution_id"] == 1001
