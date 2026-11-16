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
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services import write_tools
from app.services.tool_registry import ToolRegistry


@pytest_asyncio.fixture
async def draft_input(async_db_session, monkeypatch):
    db = async_db_session
    section = Section(name="II P01", label="P", branch_id=1, academic_year_id=1, year_level=2)
    room = Room(code="P01", capacity=60, room_type="classroom")
    subject = Subject(code="P01", full_name="Persistence test", slot_type="L")
    slot = TimeSlot(day="TUE", period=3, start_time=time(10, 10), end_time=time(11))
    faculty = Faculty(name="P01 Instructor", designation="Assistant Professor", max_hours_per_week=16)
    source = TimetableVersion(academic_year_id=1, version_label="P01-SOURCE", is_current=False)
    session = AgentSession(goal="P01 outcome tests", status="active")
    db.add_all([section, room, subject, slot, faculty, source, session])
    await db.flush()
    db.add(SectionSubject(institution_id=1, section_id=section.id, subject_id=subject.id,
                          lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0))
    await db.commit()
    monkeypatch.setattr(write_tools.ConflictChecker, "generate_constraint_satisfaction_matrix",
                        lambda *args, **kwargs: {"is_valid": True, "rules": {}})
    monkeypatch.setattr(write_tools.TimetableService, "get_version_timetable", AsyncMock(return_value={}))
    monkeypatch.setattr(write_tools.RedisCacheManager, "invalidate_version_cache", AsyncMock())
    return db, {"session_id": session.id, "source_version_id": source.id,
                "version_label": "P01-DRAFT", "entries": [{
                    "section": section.name, "subject": subject.code, "subject_code": subject.code,
                    "day": slot.day, "period": slot.period, "room": room.code,
                    "faculty_ids": [faculty.id], "entry_type": "L"}]}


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
