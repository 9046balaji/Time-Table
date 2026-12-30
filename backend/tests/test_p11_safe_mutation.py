"""Synthetic P11 mutation-gate regressions; acceptance is an explicit test seam."""

import datetime

import pytest
from sqlalchemy import select
from pydantic import ValidationError

from app.models.agent import AgentSession
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.services import write_tools
from app.services.write_tools import apply_timetable_change
from app.api.v1.agent import AssignFacultyRequest, SubstituteDispatchRequest, dispatch_substitute_faculty
from app.services.substitute_dispatcher import SubstituteDispatcher


async def _fixture(async_db_session):
    section = Section(name="II P11 A", label="A", branch_id=1, academic_year_id=1, year_level=2)
    rooms = [
        Room(code="P11-601", capacity=60, room_type="classroom"),
        Room(code="P11-602", capacity=60, room_type="classroom"),
    ]
    subject = Subject(code="P11DS", full_name="P11 Data Structures", slot_type="L")
    slots = [
        TimeSlot(academic_year_id=1, shift_code="REGULAR", day="MON", period=1, start_time=datetime.time(8, 15), end_time=datetime.time(9, 5)),
        TimeSlot(academic_year_id=1, shift_code="REGULAR", day="MON", period=2, start_time=datetime.time(9, 5), end_time=datetime.time(9, 55)),
        TimeSlot(academic_year_id=1, shift_code="REGULAR", day="TUE", period=1, start_time=datetime.time(8, 15), end_time=datetime.time(9, 5)),
    ]
    faculty = [
        Faculty(name="P11 Lead", designation="Assistant Professor", max_hours_per_week=16),
        Faculty(name="P11 Co", designation="Assistant Professor", max_hours_per_week=16),
        Faculty(name="P11 Other", designation="Assistant Professor", max_hours_per_week=16),
    ]
    version = TimetableVersion(academic_year_id=1, version_label="P11-SYNTHETIC", is_current=True)
    async_db_session.add_all([section, *rooms, subject, *slots, *faculty, version])
    await async_db_session.flush()
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    version.period_config_snapshot = build_period_config_snapshot(
        institution_id=int(getattr(version, "institution_id", None) or 1),
        academic_year_id=int(version.academic_year_id or 1),
        shift_code="REGULAR",
        calendar_status="ACTIVE",
        teaching_slots=[
            {
                "id": s.id,
                "day": s.day,
                "period": s.period,
                "start_time": s.start_time.strftime("%H:%M"),
                "end_time": s.end_time.strftime("%H:%M"),
                "coordinate_span": 1,
            }
            for s in slots
        ],
        blocked_intervals=[],
    )

    first = TimetableEntry(
        timetable_version_id=version.id, section_id=section.id, subject_id=subject.id,
        room_id=rooms[0].id, time_slot_id=slots[0].id, faculty_ids=[faculty[0].id, faculty[1].id],
        entry_type="L", raw_room_text=rooms[0].code, raw_subject_text=subject.code,
    )
    second = TimetableEntry(
        timetable_version_id=version.id, section_id=section.id, subject_id=subject.id,
        room_id=rooms[0].id, time_slot_id=slots[1].id, faculty_ids=[faculty[2].id],
        entry_type="L", raw_room_text=rooms[0].code, raw_subject_text=subject.code,
    )
    async_db_session.add_all([first, second])
    await async_db_session.flush()
    async_db_session.add_all([
        TimetableEntryFaculty(timetable_entry_id=first.id, faculty_id=faculty[0].id, role_type="LEAD"),
        TimetableEntryFaculty(timetable_entry_id=first.id, faculty_id=faculty[1].id, role_type="CO_INSTRUCTOR"),
        TimetableEntryFaculty(timetable_entry_id=second.id, faculty_id=faculty[2].id, role_type="LEAD"),
        AgentSession(goal="P11 synthetic repair", status="active"),
    ])
    await async_db_session.commit()
    session = (await async_db_session.execute(select(AgentSession).where(AgentSession.goal == "P11 synthetic repair"))).scalar_one()
    return section, rooms, subject, slots, faculty, version, first, second, session


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_processing_notification_is_surfaced_as_ambiguous_and_never_redispatched(monkeypatch):
    from app.api.v1 import timetable

    class Result:
        def __init__(self, row=None):
            self.row = row

        def first(self):
            return self.row

    class Bind:
        class Dialect:
            name = "sqlite"

        dialect = Dialect()

    class FakeDB:
        info = {"institution_id": 1}

        def get_bind(self):
            return Bind()

        async def execute(self, statement, parameters=None):
            query = str(statement)
            if "SELECT id, version_id FROM timetable_change_sets" in query:
                status = (parameters or {}).get("status")
                return Result((91, 7) if status == "PROCESSING" else None)
            if "SELECT id, version_id, status, dispatch_id" in query:
                return Result((91, 7, "PROCESSING", None, "[]", "[]"))
            raise AssertionError(f"Unexpected database query: {query}")

        async def rollback(self):
            raise AssertionError("Processing lookup must not roll back")

    fake_db = FakeDB()
    monkeypatch.setattr(timetable, "_current_tenant_id", lambda _db: 1)

    async def has_tenant_column(_db, _table):
        return True

    monkeypatch.setattr(timetable, "_table_has_tenant_column", has_tenant_column)

    pending = await timetable.get_pending_timetable_change_notification(7, fake_db)
    assert pending == {
        "change_set_id": None,
        "version_id": None,
        "processing_change_set_id": 91,
        "processing_version_id": 7,
        "outcome_unknown": True,
    }

    async def must_not_dispatch(*_args, **_kwargs):
        raise AssertionError("An ambiguous PROCESSING change set must never be resent")

    from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent
    monkeypatch.setattr(TargetedTimetableNotificationAgent, "dispatch_change_set", must_not_dispatch)
    outcome = await timetable.dispatch_timetable_change_notifications(91, fake_db)
    assert outcome["status"] == "PROCESSING"
    assert outcome["outcome_unknown"] is True
    assert "reconcile delivery" in outcome["message"]


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_pending_notification_lookup_failure_is_not_reported_as_empty(monkeypatch):
    from fastapi import HTTPException
    from app.api.v1 import timetable

    class FakeDB:
        async def execute(self, *_args, **_kwargs):
            raise RuntimeError("synthetic database connectivity failure")

        async def rollback(self):
            return None

    monkeypatch.setattr(timetable, "_current_tenant_id", lambda _db: 1)

    async def has_tenant_column(_db, _table):
        return True

    monkeypatch.setattr(timetable, "_table_has_tenant_column", has_tenant_column)
    with pytest.raises(HTTPException) as raised:
        await timetable.get_pending_timetable_change_notification(7, FakeDB())
    assert raised.value.status_code == 503
    assert "do not dispatch" in raised.value.detail


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_dispatch_audit_failure_keeps_delivery_outcome_ambiguous(monkeypatch):
    from fastapi import HTTPException
    from app.api.v1 import timetable
    from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent

    class Result:
        def __init__(self, row=None):
            self.row = row

        def first(self):
            return self.row

    class Bind:
        class Dialect:
            name = "sqlite"

        dialect = Dialect()

    class FakeDB:
        info = {"institution_id": 1}

        def __init__(self):
            self.status = "PENDING"
            self.failed_updates = 0

        def get_bind(self):
            return Bind()

        async def execute(self, statement, parameters=None):
            query = str(statement)
            if "SELECT id, version_id FROM timetable_change_sets" in query:
                requested_status = (parameters or {}).get("status")
                return Result((92, 7) if self.status == requested_status else None)
            if "SELECT id, version_id, status, dispatch_id" in query:
                return Result((92, 7, self.status, None, "[]", "[]"))
            if "UPDATE timetable_change_sets SET status = 'PROCESSING'" in query:
                self.status = "PROCESSING"
                return Result()
            if "UPDATE timetable_change_sets SET status = 'FAILED'" in query:
                self.failed_updates += 1
                self.status = "FAILED"
                return Result()
            raise AssertionError(f"Unexpected database query: {query}")

        async def commit(self):
            return None

        async def rollback(self):
            return None

    async def has_tenant_column(_db, _table):
        return True

    async def provider_accepted_then_audit_failed(_db, _change_set):
        raise RuntimeError("synthetic audit commit failure after provider acceptance")

    db = FakeDB()
    monkeypatch.setattr(timetable, "_current_tenant_id", lambda _db: 1)
    monkeypatch.setattr(timetable, "_table_has_tenant_column", has_tenant_column)
    monkeypatch.setattr(TargetedTimetableNotificationAgent, "dispatch_change_set", provider_accepted_then_audit_failed)

    with pytest.raises(HTTPException) as raised:
        await timetable.dispatch_timetable_change_notifications(92, db)

    assert raised.value.status_code == 500
    assert db.status == "PROCESSING"
    assert db.failed_updates == 0
    pending = await timetable.get_pending_timetable_change_notification(7, db)
    assert pending["outcome_unknown"] is True
    assert pending["processing_change_set_id"] == 92


async def _candidate(async_db_session, version_id, target_entry_id, period=3):
    from app.services.timetable_service import TimetableService

    current = await TimetableService.get_version_timetable(
        async_db_session, version_id=version_id, section_name="ALL", bypass_cache=True
    )
    candidate = [dict(item) for item in current["entries"]]
    target = next(item for item in candidate if item["id"] == target_entry_id)
    target["day"] = "TUE" if period == 3 else "MON"
    target["period"] = 1 if period == 3 else period
    return candidate


async def _accept(*args, **kwargs):
    return {"demand": {"is_complete": True}, "matrix": {"is_valid": True}, "hard_violations": 0}


@pytest.mark.asyncio
async def test_apply_rejects_stale_target_token_without_mutation(async_db_session, monkeypatch):
    _, _, _, _, _, version, first, _, session = await _fixture(async_db_session)
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", _accept)
    candidate = await _candidate(async_db_session, version.id, first.id)
    target = next(row for row in candidate if row["id"] == first.id)
    target["version_token"] += 1

    with pytest.raises(ValueError, match="stale"):
        await apply_timetable_change(async_db_session, session.id, candidate, version.id)
    await async_db_session.refresh(first)
    assert first.time_slot_id != (await async_db_session.execute(
        select(TimeSlot.id).where(TimeSlot.day == "TUE", TimeSlot.period == 1)
    )).scalar_one()


@pytest.mark.asyncio
async def test_apply_rejects_missing_or_unknown_acceptance_evidence(async_db_session, monkeypatch):
    _, _, _, _, _, version, first, _, session = await _fixture(async_db_session)
    candidate = await _candidate(async_db_session, version.id, first.id)

    async def unknown(*args, **kwargs):
        raise ValueError("independent hard-rule acceptance failed: unevaluated=[HC-15]")
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", unknown)
    with pytest.raises(ValueError, match="unevaluated"):
        await apply_timetable_change(async_db_session, session.id, candidate, version.id)
    await async_db_session.refresh(first)
    assert first.time_slot_id != (await async_db_session.execute(
        select(TimeSlot.id).where(TimeSlot.day == "TUE", TimeSlot.period == 1)
    )).scalar_one()


@pytest.mark.asyncio
async def test_apply_rolls_back_if_post_write_full_acceptance_fails(async_db_session, monkeypatch):
    _, _, _, slots, _, version, first, second, session = await _fixture(async_db_session)
    first_slot_id, second_slot_id = slots[0].id, slots[1].id
    calls = 0

    async def accept_then_reject(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            return await _accept(*args, **kwargs)
        raise ValueError("candidate introduced a hard violation")

    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", accept_then_reject)
    candidate = await _candidate(async_db_session, version.id, first.id)
    with pytest.raises(ValueError, match="hard violation"):
        await apply_timetable_change(async_db_session, session.id, candidate, version.id)
    await async_db_session.refresh(first)
    await async_db_session.refresh(second)
    assert first.time_slot_id == first_slot_id
    assert second.time_slot_id == second_slot_id


@pytest.mark.asyncio
async def test_valid_apply_preserves_untouched_identity_and_coteacher_roles(async_db_session, monkeypatch):
    _, _, _, slots, faculty, version, first, second, session = await _fixture(async_db_session)
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", _accept)
    untouched_token = second.version_token
    candidate = await _candidate(async_db_session, version.id, first.id)
    target = next(row for row in candidate if row["id"] == first.id)
    target_token = target["version_token"]

    result = await apply_timetable_change(async_db_session, session.id, candidate, version.id)
    assert result["status"] == "applied"
    assert result["notification_status"] == "PENDING"
    from app.models.notification import TimetableChangeSet
    change_set = (await async_db_session.execute(
        select(TimetableChangeSet).where(TimetableChangeSet.id == result["change_set_id"])
    )).scalar_one()
    assert change_set.version_id == version.id
    assert change_set.status == "PENDING"
    assert len(change_set.before_entries) == len(change_set.after_entries) == 2
    await async_db_session.refresh(first)
    await async_db_session.refresh(second)
    assert first.time_slot_id == slots[2].id
    assert first.version_token == target_token + 1
    assert second.time_slot_id == slots[1].id
    assert second.version_token == untouched_token
    roles = (await async_db_session.execute(
        select(TimetableEntryFaculty).where(TimetableEntryFaculty.timetable_entry_id == first.id)
    )).scalars().all()
    assert {row.faculty_id: row.role_type for row in roles} == {
        faculty[0].id: "LEAD", faculty[1].id: "CO_INSTRUCTOR"
    }


@pytest.mark.asyncio
async def test_apply_audit_failure_rolls_back_mutation(async_db_session, monkeypatch):
    """Required agent audit and timetable write must share the commit boundary."""
    _, _, _, slots, _, version, first, _, session = await _fixture(async_db_session)
    original_time_slot_id = slots[0].id
    version_id = version.id
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", _accept)
    candidate = await _candidate(async_db_session, version.id, first.id)

    async def fail_audit(*_args, **_kwargs):
        raise RuntimeError("synthetic audit persistence failure")

    from app.services.tool_registry import ToolRegistry
    monkeypatch.setattr(ToolRegistry, "log_action", fail_audit)
    with pytest.raises(RuntimeError, match="synthetic audit persistence failure"):
        await apply_timetable_change(async_db_session, session.id, candidate, version.id)

    await async_db_session.rollback()
    await async_db_session.refresh(first)
    assert first.time_slot_id == original_time_slot_id
    from app.models.notification import TimetableChangeSet
    assert (await async_db_session.execute(
        select(TimetableChangeSet).where(TimetableChangeSet.version_id == version_id)
    )).scalars().all() == []


@pytest.mark.asyncio
async def test_faculty_assignment_increments_occ_and_fences_stale_repair(async_db_session, monkeypatch):
    _, _, _, _, faculty, version, first, _, session = await _fixture(async_db_session)
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", _accept)
    stale_candidate = await _candidate(async_db_session, version.id, first.id)
    old_token = first.version_token

    result = await write_tools.assign_faculty_to_entry(
        async_db_session,
        session_id=session.id,
        entry_id=first.id,
        faculty_ids=[faculty[2].id],
        expected_version_token=old_token,
    )
    assert result["version_token"] == old_token + 1
    await async_db_session.refresh(first)
    assert first.version_token == old_token + 1

    with pytest.raises(ValueError, match="OCC Conflict"):
        await apply_timetable_change(async_db_session, session.id, stale_candidate, version.id)
    await async_db_session.refresh(first)
    assert first.faculty_ids == [faculty[2].id]
    assert first.version_token == old_token + 1


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_assign_faculty_scopes_entry_lookup_to_authenticated_tenant():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    class EmptyResult:
        @staticmethod
        def scalar_one_or_none():
            return None

    db = SimpleNamespace(info={"institution_id": 42}, execute=AsyncMock(return_value=EmptyResult()))

    with pytest.raises(ValueError, match="Timetable entry 99 not found"):
        await write_tools.assign_faculty_to_entry(
            db, session_id=1, entry_id=99, faculty_ids=[123], expected_version_token=1,
        )

    statement = db.execute.await_args.args[0]
    assert "timetable_entries.institution_id =" in str(statement)
    assert 42 in statement.compile().params.values()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_assign_faculty_rejects_faculty_ids_outside_authenticated_tenant(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    class Result:
        def __init__(self, scalar=None, rows=None):
            self.scalar = scalar
            self.rows = rows or []

        def scalar_one_or_none(self):
            return self.scalar

        def scalars(self):
            return self

        def all(self):
            return self.rows

    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            Result(scalar=10),
            Result(scalar=SimpleNamespace(
                id=99, institution_id=42, timetable_version_id=10, version_token=1,
            )),
            Result(rows=[]),
        ]),
    )
    monkeypatch.setattr(
        "app.services.advisory_lock_manager.AdvisoryLockManager.acquire_version_lock_now",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "app.services.session_compatibility_bridge.assert_legacy_mutation_supported",
        AsyncMock(),
    )

    with pytest.raises(ValueError, match="Unknown faculty id"):
        await write_tools.assign_faculty_to_entry(
            db, session_id=1, entry_id=99, faculty_ids=[123], expected_version_token=1,
        )

    faculty_statement = db.execute.await_args_list[2].args[0]
    assert "faculty.institution_id =" in str(faculty_statement)
    assert 42 in faculty_statement.compile().params.values()


def test_assign_faculty_api_requires_positive_integer_occ_token():
    with pytest.raises(ValidationError):
        AssignFacultyRequest.model_validate({"entry_id": 1, "faculty_ids": [2]})
    with pytest.raises(ValidationError):
        AssignFacultyRequest(entry_id=1, faculty_ids=[2], expected_version_token="3")
    with pytest.raises(ValidationError):
        AssignFacultyRequest(entry_id=1, faculty_ids=[2], expected_version_token=0)


@pytest.mark.asyncio
async def test_version_lock_acquisition_fails_closed_and_rolls_back(monkeypatch):
    from app.services.advisory_lock_manager import AdvisoryLockManager
    from app.services.substitute_offer_service import is_retryable_transaction_error

    class BrokenPostgresSession:
        rolled_back = False
        error = RuntimeError("database lock function unavailable")

        async def execute(self, *_args, **_kwargs):
            raise self.error

        async def rollback(self):
            self.rolled_back = True

    session = BrokenPostgresSession()
    monkeypatch.setattr(AdvisoryLockManager, "_get_dialect_name", staticmethod(lambda _db: "postgresql"))
    with pytest.raises(RuntimeError, match="Could not acquire timetable version lock") as raised:
        await AdvisoryLockManager.acquire_version_lock_now(session, 17)
    assert session.rolled_back is True
    assert raised.value.__cause__ is session.error
    assert not is_retryable_transaction_error(raised.value)


@pytest.mark.asyncio
async def test_version_lock_wait_timeout_preserves_sqlstate_and_is_retryable(monkeypatch):
    from app.services.advisory_lock_manager import AdvisoryLockManager, RetryableVersionLockTimeout
    from app.services.substitute_offer_service import is_retryable_transaction_error
    from backend.tasks.substitute_offer_tasks import process_substitute_offer_response

    class StatementTimeout(Exception):
        sqlstate = "57014"

    class DatabaseWrapper(Exception):
        def __init__(self, orig):
            super().__init__("wrapped database timeout")
            self.orig = orig

    class TimedOutPostgresSession:
        rolled_back = False
        timeout = StatementTimeout("canceling statement due to lock wait timeout")
        wrapper = DatabaseWrapper(timeout)

        async def execute(self, *_args, **_kwargs):
            raise self.wrapper

        async def rollback(self):
            self.rolled_back = True

    session = TimedOutPostgresSession()
    monkeypatch.setattr(AdvisoryLockManager, "_get_dialect_name", staticmethod(lambda _db: "postgresql"))
    with pytest.raises(RetryableVersionLockTimeout, match="Timed out waiting") as raised:
        await AdvisoryLockManager.acquire_version_lock_now(session, 17)
    assert session.rolled_back is True
    assert raised.value.__cause__ is session.wrapper
    assert raised.value.__cause__.orig is session.timeout
    assert raised.value.__cause__.orig.sqlstate == "57014"
    assert is_retryable_transaction_error(raised.value)
    assert process_substitute_offer_response.max_retries == 5

    # SQLSTATE 57014 outside the narrowly scoped version-lock wrapper must not
    # trigger a retry of arbitrary timed-out application work.
    assert not is_retryable_transaction_error(session.timeout)


def test_substitute_api_requires_typed_source_token():
    with pytest.raises(ValidationError):
        SubstituteDispatchRequest.model_validate(
            {"entry_id": 1, "substitute_faculty_id": 2, "session_id": 3}
        )
    with pytest.raises(ValidationError):
        SubstituteDispatchRequest(
            entry_id=1, substitute_faculty_id=2, session_id=3, expected_version_token="4"
        )


@pytest.mark.asyncio
async def test_substitute_api_passes_exact_token_without_outbound_dispatch(monkeypatch):
    from app.services.substitute_dispatcher import SubstituteDispatcher

    received = {}

    async def fake_dispatch(**kwargs):
        received.update(kwargs)
        return {"status": "synthetic"}

    monkeypatch.setattr(SubstituteDispatcher, "dispatch_substitute", fake_dispatch)
    payload = SubstituteDispatchRequest(
        entry_id=10, substitute_faculty_id=20, session_id=30,
        expected_version_id=40, expected_version_token=7,
    )
    result = await dispatch_substitute_faculty(payload, db=object())
    assert result == {"status": "synthetic"}
    assert received["expected_version_id"] == 40
    assert received["expected_version_token"] == 7


@pytest.mark.asyncio
async def test_substitute_mutation_rejects_stale_source_token(async_db_session):
    _, _, _, _, _, version, first, _, session = await _fixture(async_db_session)
    with pytest.raises(ValueError, match="changed after the offer"):
        await SubstituteDispatcher.dispatch_substitute(
            db=async_db_session, session_id=session.id, entry_id=first.id,
            substitute_faculty_id=1, expected_version_id=version.id,
            expected_version_token=first.version_token - 1,
        )
    await async_db_session.refresh(first)
    assert first.version_token >= 1


@pytest.mark.asyncio
async def test_substitute_mutation_accepts_valid_token_and_preserves_coteacher_roles(async_db_session, monkeypatch):
    _, _, _, _, faculty, version, first, _, session = await _fixture(async_db_session)
    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", _accept)

    async def eligible(cls, *args, **kwargs):
        return {"candidates": [{"id": faculty[2].id, "name": faculty[2].name, "is_eligible": True}]}

    monkeypatch.setattr(SubstituteDispatcher, "find_candidate_substitutes", classmethod(eligible))
    result = await SubstituteDispatcher.dispatch_substitute(
        db=async_db_session, session_id=session.id, entry_id=first.id,
        substitute_faculty_id=faculty[2].id, original_faculty_name=faculty[0].name,
        expected_version_id=version.id, expected_version_token=first.version_token,
    )
    assert result["status"] == "DISPATCHED"
    assert result["notification_status"] == "PENDING"
    from app.models.notification import TimetableChangeSet
    change_set = (await async_db_session.execute(
        select(TimetableChangeSet).where(TimetableChangeSet.id == result["change_set_id"])
    )).scalar_one()
    assert change_set.trigger_source == "substitute_dispatch"
    assert change_set.status == "PENDING"
    await async_db_session.refresh(first)
    assert first.version_token == 2
    roles = (await async_db_session.execute(
        select(TimetableEntryFaculty).where(TimetableEntryFaculty.timetable_entry_id == first.id)
    )).scalars().all()
    assert {row.faculty_id: row.role_type for row in roles} == {
        faculty[1].id: "CO_INSTRUCTOR", faculty[2].id: "LEAD"
    }
