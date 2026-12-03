from datetime import time

import pytest


async def _version_with_shifts(db, *, year_number, shifts):
    from app.models.academic_year import AcademicYear
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    year = AcademicYear(
        institution_id=1,
        year=year_number,
        semester=1,
        label=f"Calendar consumers {year_number}",
    )
    db.add(year)
    await db.flush()
    calendars = {}
    for index, (shift, start, end) in enumerate(shifts, start=1):
        slot = TimeSlot(
            institution_id=1,
            academic_year_id=year.id,
            shift_code=shift,
            day="MON",
            period=1,
            slot_label="P1",
            start_time=time.fromisoformat(start),
            end_time=time.fromisoformat(end),
        )
        db.add(slot)
        calendars[shift] = {
            "teaching_slots": [{
                "shift_id": shift,
                "day": "MON",
                "period": 1,
                "start_time": start,
                "end_time": end,
            }],
            "blocked_intervals": [],
        }
    await db.flush()
    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        calendar_status="DYNAMIC",
        shift_calendars=calendars,
    )
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label=f"CONSUMER-{year_number}",
        source="TEST",
        is_current=False,
        period_config_snapshot=snapshot,
    )
    db.add(version)
    await db.flush()
    return version


@pytest.mark.asyncio
async def test_tool_registry_availability_resolves_explicit_shift_on_v2_snapshot(async_db_session):
    from app.services.tool_registry import ToolRegistry

    version = await _version_with_shifts(
        async_db_session,
        year_number=2041,
        shifts=[("MORNING", "08:00", "08:50")],
    )
    rows = await ToolRegistry._resolve_availability_calendar_slots(
        async_db_session,
        institution_id=1,
        version_id=version.id,
        shift_code="morning",
    )
    assert [(row.shift_code, row.start_time) for row in rows] == [("MORNING", time(8, 0))]


@pytest.mark.asyncio
async def test_tool_registry_availability_resolves_shared_clock_overlap_across_shifts(async_db_session):
    from app.services.tool_registry import ToolRegistry
    from app.services.version_calendar_scope import resolve_all_version_calendar_slots

    version = await _version_with_shifts(
        async_db_session,
        year_number=2042,
        shifts=[
            ("MORNING", "08:00", "08:50"),
            ("EVENING", "08:30", "09:20"),
        ],
    )
    selected = await ToolRegistry._resolve_availability_calendar_slots(
        async_db_session,
        institution_id=1,
        version_id=version.id,
        shift_code="MORNING",
    )
    assert [row.shift_code for row in selected] == ["MORNING"]
    all_slots = await resolve_all_version_calendar_slots(
        async_db_session, institution_id=1, version_id=version.id
    )
    overlapping_ids = ToolRegistry._availability_overlap_slot_ids(
        all_slots, day="MON", period=1, shift_code="MORNING"
    )
    assert set(overlapping_ids) == {row.id for row in all_slots}


@pytest.mark.asyncio
async def test_tool_registry_availability_rejects_missing_requested_coordinate(async_db_session):
    from app.services.tool_registry import ToolRegistry
    from app.services.version_calendar_scope import resolve_all_version_calendar_slots

    version = await _version_with_shifts(
        async_db_session,
        year_number=2045,
        shifts=[("MORNING", "08:00", "08:50"), ("EVENING", "14:00", "14:50")],
    )
    all_slots = await resolve_all_version_calendar_slots(
        async_db_session, institution_id=1, version_id=version.id
    )
    with pytest.raises(ValueError, match="does not resolve to exactly one"):
        ToolRegistry._availability_overlap_slot_ids(
            all_slots, day="TUE", period=1, shift_code="MORNING"
        )


@pytest.mark.asyncio
async def test_substitute_calendar_uses_the_saved_entry_shift(async_db_session):
    from app.services.substitute_dispatcher import SubstituteDispatcher

    version = await _version_with_shifts(
        async_db_session,
        year_number=2043,
        shifts=[("EVENING", "14:00", "14:50")],
    )
    rows = await SubstituteDispatcher._resolve_substitute_conflict_calendar_slots(
        async_db_session,
        institution_id=1,
        version_id=version.id,
        shift_code="evening",
    )
    assert [(row.shift_code, row.start_time) for row in rows] == [("EVENING", time(14, 0))]


@pytest.mark.asyncio
async def test_substitute_mutation_resolves_cross_shift_clock_conflicts(async_db_session):
    from app.services.substitute_dispatcher import SubstituteDispatcher

    version = await _version_with_shifts(
        async_db_session,
        year_number=2044,
        shifts=[
            ("MORNING", "08:00", "08:50"),
            ("EVENING", "08:30", "09:20"),
        ],
    )
    slots = await SubstituteDispatcher._resolve_substitute_conflict_calendar_slots(
        async_db_session,
        institution_id=1,
        version_id=version.id,
        shift_code="MORNING",
    )
    assert set(SubstituteDispatcher._shared_clock_conflicting_slot_ids(
        slots,
        shift_code="MORNING",
        day="MON",
        period=1,
    )) == {slot.id for slot in slots}


@pytest.mark.asyncio
async def test_substitute_candidate_lookup_rejects_day_period_only_for_multi_shift(async_db_session):
    from app.services.substitute_dispatcher import SubstituteDispatcher

    version = await _version_with_shifts(
        async_db_session,
        year_number=2046,
        shifts=[("MORNING", "08:00", "08:50"), ("EVENING", "08:30", "09:20")],
    )
    with pytest.raises(ValueError, match="requires a section or shift_code"):
        await SubstituteDispatcher.find_candidate_substitutes(
            async_db_session,
            faculty_name="Absent Faculty",
            day="MON",
            period=1,
            subject_code="CS101",
            version_id=version.id,
        )


@pytest.mark.no_db
def test_substitute_candidate_ranking_detects_overlapping_clock_from_other_shift(monkeypatch):
    from app.services import substitute_dispatcher
    from app.services.substitute_dispatcher import SubstituteDispatcher

    monkeypatch.setattr(
        substitute_dispatcher,
        "match_subject",
        lambda _requested, _taught: ("EXACT", ["CS101"]),
    )
    ranked = SubstituteDispatcher.rank_substitute_candidates(
        all_faculty=[{
            "id": 91,
            "name": "Candidate",
            "designation": "Assistant Professor",
            "max_hours_per_week": 16,
            "max_daily_classes": 5,
            "relief_hours": 0,
        }],
        impacted_faculty_name="Absent",
        subject_name_or_code="CS101",
        day="MON",
        target_period=1,
        faculty_weekly_hours={},
        faculty_daily_hours={},
        faculty_taught_subjects={"candidate": {"CS101"}},
        faculty_busy_clock_intervals={"CANDIDATE": [("MON", 8 * 60 + 35, 9 * 60 + 10)]},
        target_clock_interval=(8 * 60 + 15, 9 * 60),
    )
    assert len(ranked) == 1
    assert ranked[0]["is_eligible"] is False
    assert any("Busy on MON P1" in reason for reason in ranked[0]["rejection_reasons"])


@pytest.mark.asyncio
async def test_write_tool_lookup_resolves_explicit_shift_coordinates(async_db_session):
    from app.services.write_tools import _slot_key, resolve_lookup_maps

    version = await _version_with_shifts(
        async_db_session,
        year_number=2047,
        shifts=[("MORNING", "08:00", "08:50"), ("EVENING", "14:00", "14:50")],
    )
    maps = await resolve_lookup_maps(async_db_session, version_id=version.id)
    assert maps["multi_shift_calendar"] is True
    assert maps["slots"][("MORNING", "MON", 1)]
    assert maps["slots"][("EVENING", "MON", 1)]
    assert _slot_key({"day": "MON", "period": 1, "shift_code": "EVENING"}, maps) == (
        "EVENING", "MON", 1,
    )
    with pytest.raises(ValueError, match="require an explicit or section-bound shift_code"):
        _slot_key({"day": "MON", "period": 1}, maps)


@pytest.mark.asyncio
async def test_write_tool_lookup_rejects_shift_conflicting_with_selected_section(async_db_session):
    from app.models.section import Section
    from app.models.campus import SectionProfile
    from app.services.write_tools import _slot_key, resolve_lookup_maps

    version = await _version_with_shifts(
        async_db_session,
        year_number=2048,
        shifts=[("MORNING", "08:00", "08:50"), ("EVENING", "14:00", "14:50")],
    )
    section = Section(
        institution_id=1,
        branch_id=1,
        name="MORNING-SECTION",
        label="A",
        year_level=1,
        academic_year_id=version.academic_year_id,
        is_active=True,
    )
    async_db_session.add(section)
    await async_db_session.flush()
    async_db_session.add(SectionProfile(
        institution_id=1,
        section_id=section.id,
        shift_code="MORNING",
    ))
    await async_db_session.flush()
    maps = await resolve_lookup_maps(async_db_session, version_id=version.id)
    with pytest.raises(ValueError, match="conflicts with its saved section/entry shift"):
        _slot_key({
            "section": section.name,
            "day": "MON",
            "period": 1,
            "shift_code": "EVENING",
        }, maps)
