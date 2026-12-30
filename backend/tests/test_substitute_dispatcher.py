import pytest
import datetime
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.substitute_dispatcher import SubstituteDispatcher


@pytest.mark.asyncio
async def test_find_candidate_substitutes(async_db_session):
    # Candidate ranking needs an actual version, impacted slot, and trusted
    # curriculum competency evidence. Seed a minimal, internally consistent
    # one-demand schedule instead of relying on nonexistent fixture IDs.
    absent = Faculty(
        name="Dr. S. Srikantha Reddy", designation="Professor",
        max_hours_per_week=12,
    )
    substitute = Faculty(
        name="Dr. Synthetic DS Substitute", designation="Assistant Professor",
        max_hours_per_week=16,
    )
    section = Section(
        name="II DS TEST A", label="A", branch_id=1,
        academic_year_id=1, year_level=2,
    )
    room = Room(code="SUB-TEST-601", capacity=60, room_type="classroom")
    subject = Subject(code="DS", full_name="Data Structures", slot_type="L")
    slot = TimeSlot(
        academic_year_id=1, shift_code="REGULAR", day="MON", period=1,
        start_time=datetime.time(8, 15), end_time=datetime.time(9, 5), coordinate_span=1,
    )
    version = TimetableVersion(
        academic_year_id=1, version_label="SUB-TEST", is_current=True,
    )
    async_db_session.add_all([absent, substitute, section, room, subject, slot, version])
    await async_db_session.flush()
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    version.period_config_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=1,
        shift_code="REGULAR",
        calendar_status="ACTIVE",
        teaching_slots=[{
            "id": slot.id, "day": "MON", "period": 1, "slot_name": "P1",
            "start_time": "08:15", "end_time": "09:05", "duration_minutes": 50,
            "coordinate_span": 1, "is_blocked": False,
        }],
        blocked_intervals=[],
    )
    async_db_session.add_all([
        SectionSubject(
            section_id=section.id, subject_id=subject.id,
            lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0,
            lecture_faculty_id=absent.id,
            tutorial_faculty_id=substitute.id,
            lab_lead_faculty_id=substitute.id,
        ),
        TimetableEntry(
            timetable_version_id=version.id, section_id=section.id,
            subject_id=subject.id, room_id=room.id, time_slot_id=slot.id,
            faculty_ids=[absent.id], entry_type="L",
        ),
    ])
    await async_db_session.commit()

    result = await SubstituteDispatcher.find_candidate_substitutes(
        db=async_db_session,
        faculty_name="Dr. S. Srikantha Reddy",
        day="MON",
        period=1,
        subject_code="DS",
        version_id=version.id
    )
    assert "candidates" in result
    assert result["total_candidates"] > 0
    assert result["absent_faculty"] == "Dr. S. Srikantha Reddy"
    # Verify candidate structure
    top = result["candidates"][0]
    assert "id" in top
    assert "name" in top
    assert "suitability_score" in top
    assert "is_eligible" in top
    assert top["suitability_score"] >= 0


@pytest.mark.asyncio
async def test_substitute_dispatch_validation(async_db_session):
    # Test invalid entry id raises error
    with pytest.raises(ValueError, match="not found"):
        await SubstituteDispatcher.dispatch_substitute(
            db=async_db_session,
            session_id=1,
            entry_id=999999,
            substitute_faculty_id=1,
            reason="Test"
        )
