"""Isolated route-to-database proof for fresh mixed-shift generation."""
from datetime import datetime, time, timedelta
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient


@pytest.mark.asyncio
async def test_fresh_mixed_shift_generation_persists_scoped_v2_calendars(wizard_persistence_prerequisites):
    from sqlalchemy import select

    from app.core.database import async_session_factory
    from app.models.academic_year import AcademicYear
    from app.models.campus import SectionProfile
    from app.models.institution_config import InstitutionPeriodConfig
    from app.models.section import Section
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.services.wizard_generation_provenance import verify_period_config_snapshot
    from backend.main import app
    from wizard_persistence_support import configure_wizard_source_demand

    section_names = ["II AIML-A", "II AIML-B"]
    shift_calendar = {"MORNING": time(8, 0), "EVENING": time(15, 30)}
    working_days = ["MON", "WED", "SAT"]
    periods_per_day = 8

    async with async_session_factory() as db:
        year = await db.scalar(select(AcademicYear).where(AcademicYear.year == 2026))
        assert year is not None
        sections = (await db.execute(
            select(Section).where(Section.name.in_(section_names))
        )).scalars().all()
        assert {section.name for section in sections} == set(section_names)
        section_ids = {section.name: int(section.id) for section in sections}

        for section, shift in zip(sorted(sections, key=lambda row: row.name), ["MORNING", "EVENING"]):
            db.add(SectionProfile(
                institution_id=1, section_id=section.id, shift_code=shift,
            ))

        for shift, shift_start in shift_calendar.items():
            for day in working_days:
                cursor = datetime(2000, 1, 1, shift_start.hour, shift_start.minute)
                for period in range(1, periods_per_day + 1):
                    if period == 5:
                        break_start = cursor.time()
                        cursor += timedelta(minutes=15)
                        db.add(InstitutionPeriodConfig(
                            institution_id=1,
                            academic_year_id=year.id,
                            shift_id=shift,
                            day=day,
                            period=0,
                            slot_label=f"{shift} {day} BREAK",
                            start_time=break_start,
                            end_time=cursor.time(),
                            duration_minutes=15,
                            is_blocked=True,
                            block_reason="MEAL_INTERVAL:Shift break",
                        ))
                    start = cursor.time()
                    cursor += timedelta(minutes=50)
                    db.add(InstitutionPeriodConfig(
                        institution_id=1,
                        academic_year_id=year.id,
                        shift_id=shift,
                        day=day,
                        period=period,
                        slot_label=f"P{period}",
                        start_time=start,
                        end_time=cursor.time(),
                        duration_minutes=50,
                        is_blocked=False,
                    ))
        await db.commit()

    bell_policy = {
        "shift_calendars": {
            shift: {
                "working_days": working_days,
                "daily_periods": periods_per_day,
                "periods": [
                    {"day": day, "period": period}
                    for day in working_days
                    for period in range(1, periods_per_day + 1)
                ],
            }
            for shift in shift_calendar
        },
    }
    await configure_wizard_source_demand(
        section_names=section_names,
        assignments=[{
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "faculty_name": "Dr. Faculty A",
            "weekly_hours": 1,
            "continuous_slots": 1,
        }],
        policy_overrides={
            "BELL_TIMES": bell_policy,
            "LIBRARY": {
                "required_periods_by_section": {str(section_id): 1 for section_id in section_ids.values()},
                "allowed_days": ["WED"],
                "allowed_periods": [3, 4, 5],
            },
        },
    )

    test_client = TestClient(app)
    response = test_client.post("/api/v1/solve/generate-from-wizard", json={
        "branch": "AIML",
        "year_level": "II Year",
        "sections": section_names,
        "preferred_block": "Block-VI (601-619)",
        "generation_mode": "fresh",
        "is_incremental": False,
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [{
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "faculty_name": "Dr. Faculty A",
            "weekly_hours": 1,
            "continuous_slots": 1,
        }],
    })

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    version_id = result["version_id"]
    certificate_response = test_client.get(
        f"/api/v1/institutions/1/versions/{version_id}/certificate"
    )
    assert certificate_response.status_code == 200, certificate_response.text
    certificate = certificate_response.json()
    assert certificate["shift_codes"] == ["EVENING", "MORNING"]
    assert certificate["entries_count"] == result["entries_count"]
    assert certificate["is_verified_conflict_free"] is True

    export_response = test_client.get(f"/api/v1/export/excel/version/{version_id}")
    assert export_response.status_code == 200, export_response.text
    assert export_response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert export_response.content[:2] == b"PK"

    async with async_session_factory() as db:
        version = await db.get(TimetableVersion, version_id)
        assert version is not None
        snapshot = version.period_config_snapshot
        assert snapshot["schema_version"] == 2
        assert verify_period_config_snapshot(snapshot)
        assert set(snapshot["shift_calendars"]) == {"MORNING", "EVENING"}
        tampered_snapshot = deepcopy(snapshot)
        tampered_snapshot["shift_calendars"]["MORNING"]["teaching_slots"][0]["end_time"] = "23:59"
        assert not verify_period_config_snapshot(tampered_snapshot)
        morning = snapshot["shift_calendars"]["MORNING"]
        evening = snapshot["shift_calendars"]["EVENING"]
        assert {row["slot_name"] for row in morning["blocked_intervals"]} >= {
            "MORNING MON BREAK", "MORNING WED BREAK", "MORNING SAT BREAK",
        }
        assert {row["slot_name"] for row in evening["blocked_intervals"]} >= {
            "EVENING MON BREAK", "EVENING WED BREAK", "EVENING SAT BREAK",
        }

        entries = (await db.execute(
            select(TimetableEntry, Section.name, TimeSlot.shift_code, TimeSlot.start_time)
            .join(Section, Section.id == TimetableEntry.section_id)
            .join(TimeSlot, TimeSlot.id == TimetableEntry.time_slot_id)
            .where(TimetableEntry.timetable_version_id == version_id)
        )).all()
        assert entries
        expected_shift = {"II AIML-A": "MORNING", "II AIML-B": "EVENING"}
        assert {section_name for _entry, section_name, _shift, _start in entries} == set(section_names)
        assert all(expected_shift[section_name] == shift for _entry, section_name, shift, _start in entries)
        assert len({entry.time_slot_id for entry, *_rest in entries}) == len(entries)
        starts_by_section = {
            section_name: {start for _entry, name, _shift, start in entries if name == section_name}
            for section_name in section_names
        }
        assert max(starts_by_section["II AIML-A"]) < min(starts_by_section["II AIML-B"])

        from app.services.version_calendar_slots import resolve_version_calendar_time_slots
        with pytest.raises(ValueError, match="multiple shifts.*select a shift explicitly"):
            await resolve_version_calendar_time_slots(
                db, institution_id=1, version_id=version_id,
            )
        for shift in ("MORNING", "EVENING"):
            resolved_slots = await resolve_version_calendar_time_slots(
                db, institution_id=1, version_id=version_id, shift_code=shift,
            )
            assert resolved_slots
            assert {slot.shift_code for slot in resolved_slots} == {shift}

    # Increment only the morning section into a branched version. The existing
    # evening rows and its distinct clock/break calendar must survive the merge.
    original_snapshot = deepcopy(snapshot)
    incremental_response = test_client.post("/api/v1/solve/generate-from-wizard", json={
        "branch": "AIML",
        "year_level": "II Year",
        "sections": ["II AIML-A"],
        "preferred_block": "Block-VI (601-619)",
        "generation_mode": "incremental",
        "is_incremental": True,
        "target_version_id": version_id,
        "branch_new_version": True,
        "max_daily_teaching_hours": 5,
        "max_classes_per_teacher_per_day": 5,
        "assignments": [{
            "subject_code": "DS",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "faculty_name": "Dr. Faculty A",
            "weekly_hours": 1,
            "continuous_slots": 1,
        }],
    })
    assert incremental_response.status_code == 200, incremental_response.text
    incremental_result = incremental_response.json()
    incremental_version_id = incremental_result["version_id"]
    assert incremental_version_id != version_id

    async with async_session_factory() as db:
        incremental_version = await db.get(TimetableVersion, incremental_version_id)
        assert incremental_version is not None
        assert incremental_version.period_config_snapshot == original_snapshot
        incremental_entries = (await db.execute(
            select(TimetableEntry, Section.name, TimeSlot.shift_code, TimeSlot.start_time)
            .join(Section, Section.id == TimetableEntry.section_id)
            .join(TimeSlot, TimeSlot.id == TimetableEntry.time_slot_id)
            .where(TimetableEntry.timetable_version_id == incremental_version_id)
        )).all()
        assert {section_name for _entry, section_name, _shift, _start in incremental_entries} == set(section_names)
        assert {shift for _entry, _section, shift, _start in incremental_entries} == {"MORNING", "EVENING"}
        evening_starts = {start for _entry, section_name, _shift, start in incremental_entries if section_name == "II AIML-B"}
        assert evening_starts and min(evening_starts) >= time(15, 30)

