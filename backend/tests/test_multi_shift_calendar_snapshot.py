from datetime import time

import pytest


@pytest.mark.asyncio
async def test_multi_shift_snapshot_resolves_same_coordinate_only_after_shift_selection(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion
    from app.services.version_calendar_slots import resolve_version_calendar_time_slots
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2033, semester=1, label="Multi-shift calendar test")
    async_db_session.add(year)
    await async_db_session.flush()
    morning = TimeSlot(
        institution_id=1, academic_year_id=year.id, shift_code="MORNING",
        day="MON", period=1, slot_label="P1", start_time=time(8, 0), end_time=time(8, 50),
    )
    evening = TimeSlot(
        institution_id=1, academic_year_id=year.id, shift_code="EVENING",
        day="MON", period=1, slot_label="P1", start_time=time(14, 0), end_time=time(14, 50),
    )
    async_db_session.add_all([morning, evening])
    await async_db_session.flush()
    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        calendar_status="DYNAMIC",
        shift_calendars={
            "MORNING": {"teaching_slots": [{
                "shift_id": "MORNING", "day": "MON", "period": 1,
                "start_time": "08:00", "end_time": "08:50",
            }], "blocked_intervals": []},
            "EVENING": {"teaching_slots": [{
                "shift_id": "EVENING", "day": "MON", "period": 1,
                "start_time": "14:00", "end_time": "14:50",
            }], "blocked_intervals": []},
        },
    )
    version = TimetableVersion(
        institution_id=1, academic_year_id=year.id,
        version_label="MULTI-SHIFT-SNAPSHOT-TEST", source="TEST",
        is_current=False, period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    with pytest.raises(ValueError, match="select a shift explicitly"):
        await resolve_version_calendar_time_slots(
            async_db_session, institution_id=1, version_id=version.id,
        )

    morning_rows = await resolve_version_calendar_time_slots(
        async_db_session, institution_id=1, version_id=version.id, shift_code="morning",
    )
    evening_rows = await resolve_version_calendar_time_slots(
        async_db_session, institution_id=1, version_id=version.id, shift_code="EVENING",
    )
    assert [(row.id, row.shift_code, row.start_time) for row in morning_rows] == [
        (morning.id, "MORNING", time(8, 0)),
    ]
    assert [(row.id, row.shift_code, row.start_time) for row in evening_rows] == [
        (evening.id, "EVENING", time(14, 0)),
    ]


@pytest.mark.asyncio
async def test_multi_shift_snapshot_resolver_rejects_tampered_shift_map(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.timetable import TimetableVersion
    from app.services.version_calendar_slots import resolve_version_calendar_time_slots
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2034, semester=1, label="Tampered shift snapshot test")
    async_db_session.add(year)
    await async_db_session.flush()
    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        calendar_status="DYNAMIC",
        shift_calendars={"MORNING": {"teaching_slots": [{
            "shift_id": "MORNING", "day": "MON", "period": 1,
            "start_time": "08:00", "end_time": "08:50",
        }], "blocked_intervals": []}},
    )
    snapshot["shift_calendars"]["MORNING"]["teaching_slots"][0]["start_time"] = "09:00"
    version = TimetableVersion(
        institution_id=1, academic_year_id=year.id,
        version_label="TAMPERED-SHIFT-SNAPSHOT-TEST", source="TEST",
        is_current=False, period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    with pytest.raises(ValueError, match="integrity check failed"):
        await resolve_version_calendar_time_slots(
            async_db_session, institution_id=1, version_id=version.id, shift_code="MORNING",
        )
