import pytest
from fastapi import HTTPException

from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.services.timetable_output_integrity import (
    assert_timetable_output_matches_snapshot,
    build_timetable_output_snapshot,
    verify_timetable_output_snapshot,
)


@pytest.mark.asyncio
async def test_output_snapshot_detects_entry_and_faculty_link_changes(async_db_session):
    session = async_db_session
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=1,
        version_label="V_OUTPUT_HASH",
        source="SOLVER",
        is_current=False,
    )
    session.add(version)
    await session.flush()
    entry = TimetableEntry(
        institution_id=1,
        timetable_version_id=version.id,
        section_id=1,
        subject_id=11,
        room_id=21,
        time_slot_id=31,
        entry_type="L",
        faculty_ids=[41],
    )
    session.add(entry)
    await session.flush()
    faculty_link = TimetableEntryFaculty(
        institution_id=1,
        timetable_entry_id=entry.id,
        faculty_id=41,
        role_type="LEAD",
    )
    session.add(faculty_link)
    await session.flush()

    snapshot = await build_timetable_output_snapshot(
        session, institution_id=1, version_id=version.id,
    )
    assert verify_timetable_output_snapshot(
        snapshot, institution_id=1, version_id=version.id,
    )
    await assert_timetable_output_matches_snapshot(
        session,
        institution_id=1,
        version_id=version.id,
        snapshot=snapshot,
    )

    entry.room_id = 22
    faculty_link.role_type = "CO_INSTRUCTOR"
    await session.flush()
    with pytest.raises(HTTPException) as raised:
        await assert_timetable_output_matches_snapshot(
            session,
            institution_id=1,
            version_id=version.id,
            snapshot=snapshot,
        )
    assert raised.value.status_code == 409
    assert isinstance(raised.value.detail, dict)
    assert raised.value.detail["code"] == "TIMETABLE_OUTPUT_STALE"
