"""Focused tests for read-only calendar completeness, section-shift profile, and snapshot audit."""

from datetime import time
import pytest

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import CalendarShift, SectionProfile
from app.models.department import Department
from app.models.institution_config import InstitutionPeriodConfig
from app.models.section import Section
from app.models.timetable import TimetableVersion
from app.models.timetable_backup import TimetableVersionBackup
from app.services.calendar_completeness_service import CalendarCompletenessService
from app.services.wizard_generation_provenance import build_period_config_snapshot


@pytest.mark.asyncio
async def test_calendar_completeness_detects_partial_override_overlap_and_unprofiled_sections(async_db_session):
    dept = Department(institution_id=1, code="CALD", name="Calendar Audit Dept")
    year = AcademicYear(institution_id=1, year=2035, semester=1, label="Calendar Audit AY")
    async_db_session.add_all([dept, year])
    await async_db_session.flush()

    branch = Branch(institution_id=1, code="CALB", name="Calendar Branch", dept_id=dept.id)
    async_db_session.add(branch)
    await async_db_session.flush()

    sec_profiled = Section(institution_id=1, name="CAL-SEC-1", label="A", year_level=2, branch_id=branch.id, academic_year_id=year.id, strength=60, is_active=True)
    sec_defaulted = Section(institution_id=1, name="CAL-SEC-2", label="B", year_level=2, branch_id=branch.id, academic_year_id=year.id, strength=60, is_active=True)
    async_db_session.add_all([sec_profiled, sec_defaulted])
    await async_db_session.flush()

    async_db_session.add(
        SectionProfile(institution_id=1, section_id=sec_profiled.id, shift_code="EVENING")
    )
    async_db_session.add_all([
        CalendarShift(
            institution_id=1,
            academic_year_id=year.id,
            code="REGULAR",
            name="Regular scope with explicit expectations",
            expected_working_days=["MON", "TUE"],
            expected_periods_by_day={"MON": [1], "TUE": [1]},
        ),
        CalendarShift(
            institution_id=1,
            academic_year_id=year.id,
            code="UNCONFIGURED",
            name="Registered shift without period rows",
            is_active=True,
        ),
    ])

    # The explicit manifest expects MON and TUE, while only MON is configured.
    async_db_session.add(
        InstitutionPeriodConfig(
            institution_id=1,
            academic_year_id=year.id,
            shift_id="REGULAR",
            day="MON",
            period=1,
            slot_label="P1",
            start_time=time(8, 15),
            end_time=time(9, 5),
            duration_minutes=50,
            is_blocked=False,
        )
    )
    # Overlapping clock in EVENING shift (09:50-10:10 overlaps 09:05-09:55)
    async_db_session.add_all([
        InstitutionPeriodConfig(
            institution_id=1,
            academic_year_id=year.id,
            shift_id="EVENING",
            day="MON",
            period=2,
            slot_label="P2",
            start_time=time(9, 5),
            end_time=time(9, 55),
            duration_minutes=50,
            is_blocked=False,
        ),
        InstitutionPeriodConfig(
            institution_id=1,
            academic_year_id=year.id,
            shift_id="EVENING",
            day="MON",
            period=0,
            slot_label="BREAK",
            start_time=time(9, 50),
            end_time=time(10, 10),
            duration_minutes=20,
            is_blocked=True,
        ),
    ])

    ver_no_snap = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="CAL-NO-SNAP",
        source="MANUAL",
        is_current=False,
    )
    valid_snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        shift_code="REGULAR",
        calendar_status="READY",
        teaching_slots=[{"day": "MON", "period": 1, "start_time": "08:15", "end_time": "09:05"}],
        blocked_intervals=[],
    )
    ver_valid_snap = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="CAL-VALID-SNAP",
        source="MANUAL",
        is_current=False,
        period_config_snapshot=valid_snapshot,
    )
    ver_wrong_binding = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="CAL-WRONG-BINDING",
        source="MANUAL",
        is_current=False,
        period_config_snapshot=build_period_config_snapshot(
            institution_id=1,
            academic_year_id=year.id + 1,
            shift_code="REGULAR",
            calendar_status="READY",
            teaching_slots=[{"day": "MON", "period": 1, "start_time": "08:15", "end_time": "09:05"}],
            blocked_intervals=[],
        ),
    )
    backup_no_snap = TimetableVersionBackup(
        institution_id=1,
        original_version_id=999999,
        version_label="CAL-ARCHIVED-NO-SNAP",
        academic_year_id=year.id,
        source="MANUAL",
        period_config_snapshot=None,
    )
    async_db_session.add_all([ver_no_snap, ver_valid_snap, ver_wrong_binding, backup_no_snap])
    await async_db_session.flush()

    report = await CalendarCompletenessService.audit_institution_calendars(async_db_session, 1)

    regular_cal = next(c for c in report["calendars"] if c["academic_year_id"] == year.id and c["shift_id"] == "REGULAR")
    assert regular_cal["status"] == "PARTIAL_EXPECTED_COVERAGE"
    assert regular_cal["coverage_status"] == "PARTIAL"
    assert regular_cal["expected_days"] == ["MON", "TUE"]
    assert regular_cal["expected_days_source"] == "calendar_shift_manifest"
    assert regular_cal["expectation_manifest_status"] == "VALID"
    assert regular_cal["missing_days"] == ["TUE"]
    assert regular_cal["period_gaps"] == [{"day": "TUE", "missing_periods": [1], "extra_periods": []}]

    unconfigured = next(c for c in report["calendars"] if c["academic_year_id"] == year.id and c["shift_id"] == "UNCONFIGURED")
    assert unconfigured["status"] == "EMPTY"

    evening_cal = next(c for c in report["calendars"] if c["academic_year_id"] == year.id and c["shift_id"] == "EVENING")
    assert evening_cal["status"] == "CLOCK_OVERLAP"
    assert len(evening_cal["overlapping_clocks"]) == 1
    assert any(
        row["is_blocked"] and row["slot_label"] == "BREAK" and row["start_time"] == "09:50" and row["end_time"] == "10:10"
        for row in evening_cal["intervals"]
    )

    assert report["section_shift_audit"]["defaulting_to_regular_count"] >= 1
    assert any(s["section_id"] == sec_defaulted.id for s in report["section_shift_audit"]["unprofiled_sections"])
    bindings = report["section_shift_audit"]["calendar_bindings"]
    evening_binding = next(binding for binding in bindings if binding["section_id"] == sec_profiled.id)
    assert evening_binding["shift_status"] == "SHIFT_NOT_REGISTERED"
    assert evening_binding["calendar_status"] == "CLOCK_OVERLAP"
    assert any(v["version_id"] == ver_no_snap.id for v in report["historical_snapshot_audit"]["versions_missing_period_snapshot"])
    assert report["historical_snapshot_audit"]["current_versions"]["VERIFIED_DIGEST_AND_BINDING"] >= 1
    assert report["historical_snapshot_audit"]["current_versions"]["INVALID_BINDING"] >= 1
    assert report["historical_snapshot_audit"]["archived_versions"]["MISSING"] >= 1


@pytest.mark.no_db
def test_calendar_row_audit_detects_nested_overlaps_and_allows_touching_boundaries():
    rows = [
        InstitutionPeriodConfig(day="MON", period=1, slot_label="P1", start_time=time(9), end_time=time(12), duration_minutes=180, is_blocked=False),
        InstitutionPeriodConfig(day="MON", period=2, slot_label="P2", start_time=time(10), end_time=time(10, 30), duration_minutes=30, is_blocked=False),
        InstitutionPeriodConfig(day="MON", period=3, slot_label="P3", start_time=time(11), end_time=time(11, 30), duration_minutes=30, is_blocked=False),
        InstitutionPeriodConfig(day="MON", period=0, slot_label="BREAK", start_time=time(12), end_time=time(12, 15), duration_minutes=15, is_blocked=True),
    ]

    result = CalendarCompletenessService._audit_calendar_rows(
        rows=rows,
        expected_days=None,
        expected_periods_per_day=None,
    )

    assert result["status"] == "CLOCK_OVERLAP"
    assert result["overlap_count"] == 2
    assert result["invalid_row_count"] == 0


@pytest.mark.no_db
def test_calendar_row_audit_reports_invalid_intervals_and_unknown_scope_coverage():
    rows = [
        InstitutionPeriodConfig(day="MON", period=1, slot_label="P1", start_time=time(10), end_time=time(9), duration_minutes=50, is_blocked=False),
        InstitutionPeriodConfig(day="FUNDAY", period=2, slot_label="P2", start_time=time(9), end_time=time(10), duration_minutes=60, is_blocked=False),
    ]

    result = CalendarCompletenessService._audit_calendar_rows(
        rows=rows,
        expected_days=None,
        expected_periods_per_day=None,
    )

    assert result["status"] == "INVALID_ROWS"
    assert result["invalid_row_count"] == 2
    assert result["coverage_status"] == "UNKNOWN"
    assert result["period_coverage_status"] == "UNKNOWN"
