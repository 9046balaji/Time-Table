from datetime import time
from types import SimpleNamespace

import pytest

from app.core.exceptions import ConflictException
from app.services.dashboard_service import DashboardService
from app.services.version_calendar_scope import resolve_all_version_calendar_slots
from app.services.analytics_service import AnalyticsService


@pytest.mark.asyncio
async def test_lookup_maps_resolves_default_calendar_without_snapshot_or_version(async_db_session):
    from app.services.write_tools import resolve_lookup_maps

    maps = await resolve_lookup_maps(async_db_session, institution_id=1)

    assert isinstance(maps["slots"], dict)
    assert isinstance(maps["slot_by_id"], dict)


@pytest.mark.no_db
def test_calendar_snapshot_preserves_and_validates_composite_coordinate_span():
    from app.services.wizard_generation_provenance import (
        build_multi_shift_period_config_snapshot,
        verify_period_config_snapshot,
    )

    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=42,
        calendar_status="DYNAMIC",
        shift_calendars={"SHIFT-Y4-01": {
            "teaching_slots": [{
                "day": "MON", "period": 1, "slot_name": "P1-P2",
                "start_time": "08:30", "end_time": "10:30", "coordinate_span": 2,
            }],
            "blocked_intervals": [],
        }},
    )

    assert snapshot["shift_calendars"]["SHIFT-Y4-01"]["teaching_slots"][0]["coordinate_span"] == 2
    assert verify_period_config_snapshot(snapshot)
    with pytest.raises(ValueError, match="coordinate_span"):
        build_multi_shift_period_config_snapshot(
            institution_id=1,
            academic_year_id=42,
            calendar_status="DYNAMIC",
            shift_calendars={"SHIFT-Y4-01": {
                "teaching_slots": [{
                    "day": "MON", "period": 1, "start_time": "08:30",
                    "end_time": "10:30", "coordinate_span": True,
                }],
                "blocked_intervals": [],
            }},
        )


@pytest.mark.asyncio
async def test_scope_helper_resolves_every_shift_without_flattening_duplicate_coordinates(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2037, semester=1, label="Consumer shift scope")
    async_db_session.add(year)
    await async_db_session.flush()
    slots = [
        TimeSlot(institution_id=1, academic_year_id=year.id, shift_code="MORNING", day="MON", period=1,
                 slot_label="P1", start_time=time(8, 0), end_time=time(8, 50)),
        TimeSlot(institution_id=1, academic_year_id=year.id, shift_code="EVENING", day="MON", period=1,
                 slot_label="P1", start_time=time(14, 0), end_time=time(14, 50)),
    ]
    async_db_session.add_all(slots)
    await async_db_session.flush()
    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        calendar_status="DYNAMIC",
        shift_calendars={
            shift: {"teaching_slots": [{
                "shift_id": shift, "day": "MON", "period": 1,
                "start_time": start, "end_time": end,
            }], "blocked_intervals": []}
            for shift, start, end in (
                ("MORNING", "08:00", "08:50"),
                ("EVENING", "14:00", "14:50"),
            )
        },
    )
    version = TimetableVersion(
        institution_id=1, academic_year_id=year.id, version_label="CONSUMER-SCOPE",
        source="TEST", is_current=False, period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    resolved = await resolve_all_version_calendar_slots(
        async_db_session, institution_id=1, version_id=version.id,
    )
    ids = await AnalyticsService._version_calendar_slot_ids(
        async_db_session, tenant_id=1, version_id=version.id,
    )
    assert {(row.id, row.shift_code, row.start_time) for row in resolved} == {
        (slots[0].id, "MORNING", time(8, 0)),
        (slots[1].id, "EVENING", time(14, 0)),
    }
    assert set(ids) == {slots[0].id, slots[1].id}

    # Lookup maps retain shift in the key. A consumer that receives only a
    # day/period coordinate must still fail closed at coordinate resolution.
    from app.services.write_tools import _slot_key, resolve_lookup_maps
    maps = await resolve_lookup_maps(
        async_db_session, institution_id=1, version_id=version.id,
    )
    assert maps["multi_shift_calendar"] is True
    assert maps["slots"][("MORNING", "MON", 1)] == slots[0].id
    assert maps["slots"][("EVENING", "MON", 1)] == slots[1].id
    with pytest.raises(ValueError, match="require an explicit or section-bound shift_code"):
        _slot_key({"day": "MON", "period": 1}, maps)

    from app.services.studio_faculty_cover import preview_faculty_cover
    with pytest.raises(ValueError, match="needs a saved shift or explicit shift_code"):
        await preview_faculty_cover(
            async_db_session, [{"id": 1, "section": "Ambiguous", "day": "MON", "period": 1,
                                "faculty": ["Absent"]}], [{"name": "Relief", "id": 999}], "Absent",
            {"strategy": "AUTO_SUBSTITUTE", "scope": "FULL_WEEK"},
            version.id,
        )


@pytest.mark.asyncio
async def test_version_calendar_snapshot_cannot_resolve_slots_from_another_academic_year(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion
    from app.services.version_calendar_slots import resolve_version_calendar_time_slots
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    calendar_year = AcademicYear(institution_id=1, year=2038, semester=1, label="Snapshot source year")
    owning_year = AcademicYear(institution_id=1, year=2039, semester=1, label="Version owning year")
    async_db_session.add_all([calendar_year, owning_year])
    await async_db_session.flush()
    slot = TimeSlot(
        institution_id=1, academic_year_id=calendar_year.id, shift_code="REGULAR",
        day="MON", period=1, slot_label="P1", start_time=time(8, 0), end_time=time(8, 50),
    )
    async_db_session.add(slot)
    await async_db_session.flush()
    snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=calendar_year.id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[{
            "day": "MON", "period": 1, "start_time": "08:00", "end_time": "08:50",
        }],
        blocked_intervals=[],
    )
    version = TimetableVersion(
        institution_id=1, academic_year_id=owning_year.id,
        version_label="MISMATCHED-CALENDAR", source="TEST", is_current=False,
        period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    with pytest.raises(ValueError, match="academic year does not match"):
        await resolve_version_calendar_time_slots(
            async_db_session, institution_id=1, version_id=version.id,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("binding_error", ["tampered_digest", "wrong_institution"])
async def test_version_calendar_resolver_rejects_unverified_or_cross_tenant_snapshot(
    async_db_session, binding_error,
):
    from app.models.academic_year import AcademicYear
    from app.models.timetable import TimetableVersion
    from app.services.version_calendar_slots import resolve_version_calendar_time_slots
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2041, semester=1, label=f"Snapshot {binding_error}")
    async_db_session.add(year)
    await async_db_session.flush()
    snapshot = build_period_config_snapshot(
        institution_id=(2 if binding_error == "wrong_institution" else 1),
        academic_year_id=year.id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[{
            "day": "MON", "period": 1, "shift_id": "REGULAR",
            "start_time": "08:00", "end_time": "08:50",
        }],
        blocked_intervals=[],
    )
    if binding_error == "tampered_digest":
        snapshot["teaching_slots"][0]["start_time"] = "09:00"
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label=f"UNSAFE-SNAPSHOT-{binding_error}",
        source="TEST",
        is_current=False,
        period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    expected = "integrity check failed" if binding_error == "tampered_digest" else "institution does not match"
    with pytest.raises(ValueError, match=expected):
        await resolve_version_calendar_time_slots(
            async_db_session, institution_id=1, version_id=version.id,
        )


@pytest.mark.asyncio
async def test_legacy_version_does_not_fall_back_to_mutable_global_calendar(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableVersion

    year = AcademicYear(institution_id=1, year=2040, semester=1, label="Legacy calendar test")
    async_db_session.add(year)
    await async_db_session.flush()
    # A current global calendar exists, but it cannot prove the legacy
    # version's original period or break times.
    async_db_session.add(TimeSlot(
        institution_id=1,
        academic_year_id=None,
        shift_code="REGULAR",
        day="MON",
        period=1,
        slot_label="P1",
        start_time=time(8, 0),
        end_time=time(8, 50),
    ))
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="LEGACY-NO-CALENDAR-SNAPSHOT",
        source="TEST",
        is_current=False,
        period_config_snapshot=None,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    with pytest.raises(ConflictException, match="historical calendar.*unavailable"):
        await resolve_all_version_calendar_slots(
            async_db_session,
            institution_id=1,
            version_id=version.id,
        )


@pytest.mark.no_db
def test_dashboard_counts_same_coordinate_separately_per_shift():
    room = SimpleNamespace(id=7, is_available=True, room_type="classroom")
    entries = [
        (SimpleNamespace(span_periods=1, subject_id=10), SimpleNamespace(id=1), None,
         SimpleNamespace(day="MON", period=1, shift_code="MORNING"), room),
        (SimpleNamespace(span_periods=1, subject_id=11), SimpleNamespace(id=2), None,
         SimpleNamespace(day="MON", period=1, shift_code="EVENING"), room),
    ]

    assert DashboardService._booked_room_periods(
        entries,
        {("MORNING", "MON", 1), ("EVENING", "MON", 1)},
    ) == 2
