"""Transaction-outcome tests with the whole acceptance matrix explicitly stubbed.

These do not certify real academic policy or institutional publication.
"""
from datetime import time
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.models.agent import AgentAction, AgentSession
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.solver_run import SolverRun
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services import write_tools
from app.services.tool_registry import ToolRegistry


@pytest_asyncio.fixture
async def draft_input(monkeypatch):
    from app.core.database import async_session_factory
    db = async_session_factory()
    db.info["institution_id"] = 1
    section = Section(name="III P01", label="P", branch_id=1, academic_year_id=1, year_level=3)
    room = Room(code="P01", capacity=60, room_type="classroom")
    subject = Subject(code="P01", full_name="Persistence test", slot_type="L")
    slot = TimeSlot(day="TUE", period=3, start_time=time(10, 10), end_time=time(11))
    faculty = Faculty(name="P01 Instructor", designation="Assistant Professor", max_hours_per_week=16)
    source = TimetableVersion(academic_year_id=1, version_label="P01-SOURCE", is_current=False)
    session = AgentSession(goal="P01 outcome tests", status="active")
    solver_run = SolverRun(institution_id=1, algorithm="CP-SAT", status="completed")
    db.add_all([section, room, subject, slot, faculty, source, session, solver_run])
    await db.flush()
    db.add(SectionSubject(institution_id=1, section_id=section.id, subject_id=subject.id,
                          lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0))
    from app.models.campus import SectionProfile
    db.add(SectionProfile(institution_id=1, section_id=section.id, shift_code="REGULAR"))
    from wizard_persistence_support import ensure_synthetic_calendar, seed_approved_policy_bundle
    await ensure_synthetic_calendar(db, institution_id=1, academic_year_id=1)
    calendar_rows = (await db.execute(select(TimeSlot).where(
        TimeSlot.institution_id == 1, TimeSlot.academic_year_id.is_(None),
        TimeSlot.shift_code == "REGULAR", TimeSlot.period.is_not(None),
    ))).scalars().all()
    from app.services.version_calendar_slots import ensure_version_calendar_time_slots
    await ensure_version_calendar_time_slots(
        db, institution_id=1, academic_year_id=1, shift_code="REGULAR",
        teaching_slots=[{
            "day": row.day, "period": int(row.period), "slot_name": row.slot_label,
            "start_time": row.start_time.isoformat(), "end_time": row.end_time.isoformat(),
            "shift_id": "REGULAR", "is_blocked": bool(row.is_blocked),
        } for row in calendar_rows],
    )
    calendar_rows = (await db.execute(select(TimeSlot).where(
        TimeSlot.institution_id == 1, TimeSlot.academic_year_id == 1,
        TimeSlot.shift_code == "REGULAR", TimeSlot.period.is_not(None),
    ))).scalars().all()
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    source.period_config_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=1,
        shift_code="REGULAR",
        calendar_status="CONFIGURED",
        teaching_slots=[{
            "id": int(row.id), "day": row.day, "period": int(row.period),
            "slot_name": row.slot_label, "start_time": row.start_time.isoformat(),
            "end_time": row.end_time.isoformat(), "is_blocked": bool(row.is_blocked),
            "shift_id": "REGULAR",
        } for row in calendar_rows],
        blocked_intervals=[{
            "id": "synthetic-lunch", "day": "TUE", "period": None,
            "slot_name": "LUNCH", "interval_type": "MEAL_INTERVAL",
            "start_time": "12:40", "end_time": "13:40",
            "duration_minutes": 60, "is_blocked": True, "shift_id": "REGULAR",
        }],
    )
    await db.flush()
    await seed_approved_policy_bundle(
        db, institution_id=1, academic_year_id=1, section_ids={section.id},
        year_levels={3}, quota_by_section={section.id: 1},
    )
    await db.commit()
    monkeypatch.setattr(write_tools.ConflictChecker, "generate_constraint_satisfaction_matrix",
                        lambda *args, **kwargs: {"is_valid": True, "rules": {}})
    monkeypatch.setattr(write_tools.TimetableService, "get_version_timetable", AsyncMock(return_value={}))
    monkeypatch.setattr(write_tools.RedisCacheManager, "invalidate_version_cache", AsyncMock())
    yield db, {"session_id": session.id, "source_version_id": source.id,
               "solver_run_id": solver_run.id,
               "version_label": "P01-DRAFT", "entries": [{
                   "section": section.name, "subject": subject.code, "subject_code": subject.code,
                   "day": slot.day, "period": slot.period, "room": room.code,
                   "faculty_ids": [faculty.id], "entry_type": "L"}]}
    await db.close()


@pytest.mark.asyncio
async def test_cache_failure_does_not_hide_committed_draft_and_audit(draft_input, monkeypatch):
    db, arguments = draft_input
    monkeypatch.setattr(write_tools.RedisCacheManager, "invalidate_version_cache",
                        AsyncMock(side_effect=RuntimeError("injected cache failure")))
    result = await write_tools.publish_schedule(db, **arguments)
    assert result["status"] == "draft"
    assert result["persistence_status"] == "COMMITTED"
    assert result["publication_status"] == "DRAFT"
    assert result["warnings"]
    version = await db.get(TimetableVersion, result["version_id"])
    assert version is not None and not version.is_current
    actions = (await db.execute(select(AgentAction).where(AgentAction.tool_name == "publish_schedule"))).scalars().all()
    assert len(actions) == 1 and actions[0].result["version_id"] == version.id
    assert actions[0].result["publication_status"] == "DRAFT"
    assert len((await db.execute(select(TimetableEntry))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_initial_draft_persists_the_exact_supplied_calendar_snapshot(draft_input):
    db, arguments = draft_input
    source = await db.get(TimetableVersion, arguments["source_version_id"])
    snapshot = source.period_config_snapshot
    arguments = {key: value for key, value in arguments.items() if key != "source_version_id"}

    result = await write_tools.publish_schedule(
        db,
        **arguments,
        period_config_snapshot=snapshot,
    )

    assert result["persistence_status"] == "COMMITTED"
    created = await db.get(TimetableVersion, result["version_id"])
    assert created.academic_year_id == snapshot["academic_year_id"]
    assert created.period_config_snapshot["teaching_slots"] == snapshot["teaching_slots"]
    assert created.period_config_snapshot["blocked_intervals"][0]["slot_name"] == "LUNCH"
    assert created.period_config_snapshot["blocked_intervals"][0]["start_time"] == "12:40"
    assert created.period_config_snapshot["blocked_intervals"][0]["end_time"] == "13:40"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["audit", "commit"])
async def test_audit_and_commit_failure_roll_back_draft(draft_input, monkeypatch, failure):
    db, arguments = draft_input
    if failure == "audit":
        monkeypatch.setattr(ToolRegistry, "log_action", AsyncMock(side_effect=RuntimeError("injected audit failure")))
    else:
        monkeypatch.setattr(db, "commit", AsyncMock(side_effect=RuntimeError("injected commit failure")))
    with pytest.raises(RuntimeError, match="injected"):
        await write_tools.publish_schedule(db, **arguments)
    versions = (await db.execute(select(TimetableVersion))).scalars().all()
    assert [v.version_label for v in versions] == ["P01-SOURCE"]
    assert not (await db.execute(select(TimetableEntry))).scalars().all()
    assert not (await db.execute(select(AgentAction))).scalars().all()


@pytest.mark.asyncio
async def test_commit_ack_loss_recovers_by_solver_run_without_duplicate(draft_input, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession

    db, arguments = draft_input
    original_commit = AsyncSession.commit
    lost_ack: bool = False

    async def commit_then_lose_ack(session, *args, **kwargs):
        nonlocal lost_ack
        await original_commit(session, *args, **kwargs)
        if session is db and not lost_ack:
            lost_ack = True
            raise RuntimeError("injected post-commit acknowledgement loss")

    monkeypatch.setattr(AsyncSession, "commit", commit_then_lose_ack)
    recovered = await write_tools.publish_schedule(db, **arguments)
    assert lost_ack
    assert recovered["persistence_status"] == "COMMITTED"
    assert recovered["publication_status"] == "DRAFT"
    assert recovered["entries_written"] == 1
    assert "acknowledgement failed" in recovered["warnings"][0]

    versions = (await db.execute(select(TimetableVersion))).scalars().all()
    assert len([row for row in versions if row.solver_run_id == arguments["solver_run_id"]]) == 1
    retried = await write_tools.publish_schedule(db, **arguments)
    assert retried["version_id"] == recovered["version_id"]
    assert retried["entries_written"] == recovered["entries_written"]
    assert len([row for row in (await db.execute(select(TimetableEntry))).scalars().all()
                if row.timetable_version_id == recovered["version_id"]]) == 1
