from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.calendar_exception import CalendarEventSeries, CalendarPublicationApproval
from app.models.timetable import TimetableVersion
from app.services import session_compatibility_bridge
from app.services.calendar_publication_service import approve_and_provision_calendar_series


class _Result:
    def __init__(self, scalar=None, rows=None):
        self._scalar = scalar
        self._rows = rows or []

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_calendar_publish_batches_existing_series_lookup(monkeypatch):
    starts_on = date(2026, 12, 1)
    sessions = [
        SimpleNamespace(
            teaching_session_id=session_id,
            recurrence=SimpleNamespace(
                weekday_keys=("TUE",), frequency="WEEKLY", starts_on=starts_on,
                ends_on=date(2027, 1, 1),
            ),
        )
        for session_id in ("session-a", "session-b", "session-c")
    ]
    snapshot = SimpleNamespace(
        calendar=SimpleNamespace(institution_id=7, weekday_iso_numbers={"TUE": 2}, timezone="UTC"),
        sessions=sessions,
        content_sha256="snapshot-digest",
    )
    events = [
        {
            "activity_kind": "TEACHING",
            "teaching_session_id": session.teaching_session_id,
            "uid": f"{session.teaching_session_id}@example.test",
            "starts_at_local": "08:00:00",
            "ends_at_local": "09:00:00",
        }
        for session in sessions
    ]
    events.reverse()  # Deliberately opposite the required UID lock order.
    monkeypatch.setattr(session_compatibility_bridge.SessionContractSnapshot, "model_validate", lambda _value: snapshot)
    monkeypatch.setattr(session_compatibility_bridge, "verify_snapshot_digest", lambda _value: None)
    monkeypatch.setattr(session_compatibility_bridge, "snapshot_for_ics", lambda _value: events)

    version = SimpleNamespace(
        id=101,
        institution_id=7,
        is_current=True,
        session_contract_snapshot={"snapshot": "verified-by-mock"},
    )
    approval = SimpleNamespace(
        id=202,
        approved_by=303,
        approval_ref="approval-1",
        provenance="approved committee record",
        snapshot_sha256="snapshot-digest",
        approved_at=datetime(2026, 11, 30, tzinfo=timezone.utc),
    )
    existing = SimpleNamespace(
        teaching_session_id="session-a",
        publication_approval_id=202,
        uid="session-a@example.test",
        publication_status="PUBLISHED",
        approval_status="APPROVED",
    )
    db = SimpleNamespace(
        info={"institution_id": 7},
        get_bind=lambda: SimpleNamespace(dialect=SimpleNamespace(name="postgresql")),
        execute=AsyncMock(side_effect=[
            _Result(scalar=version), _Result(scalar=approval), _Result(rows=[existing]),
            _Result(), _Result(),
        ]),
        scalar=AsyncMock(return_value=None),
        add=MagicMock(),
        commit=AsyncMock(),
    )

    result = await approve_and_provision_calendar_series(
        db,
        version_id=101,
        approver_id=303,
        approval_ref="approval-1",
        provenance="approved committee record",
    )

    assert result["series_count"] == 3
    assert result["series_created"] == 2
    assert db.execute.await_count == 5  # version, approval, one batch lookup, two ordered UID locks
    assert db.scalar.await_count == 2  # sequence lookup remains per new UID
    lock_params = [call.args[1]["resource_key"] for call in db.execute.await_args_list[3:]]
    assert lock_params == [
        "calendar-uid-sequence:7:session-b@example.test",
        "calendar-uid-sequence:7:session-c@example.test",
    ]
    created = [call.args[0] for call in db.add.call_args_list if isinstance(call.args[0], CalendarEventSeries)]
    assert [row.teaching_session_id for row in created] == ["session-c", "session-b"]
    assert all(row.sequence == 0 for row in created)
    db.commit.assert_awaited_once()
