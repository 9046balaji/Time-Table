import pytest
from sqlalchemy import select


@pytest.mark.no_db
def test_multi_shift_export_binds_sections_to_saved_version_slot_shifts():
    from app.services.export_service import ExportService

    assert ExportService._version_section_shift_map(
        [(10, "morning"), (10, "MORNING"), (20, "EVENING")],
        [10, 20],
    ) == {10: "MORNING", 20: "EVENING"}


@pytest.mark.no_db
@pytest.mark.parametrize(
    ("rows", "section_ids", "message"),
    [
        ([(10, "MORNING"), (10, "EVENING")], [10], "multiple shifts"),
        ([(10, "MORNING")], [10, 20], "cannot resolve saved shift"),
        ([(99, "MORNING")], [10], "invalid section or shift"),
    ],
)
def test_multi_shift_export_rejects_unbound_or_conflicting_section_shift(rows, section_ids, message):
    from app.services.export_service import ExportService

    with pytest.raises(ValueError, match=message):
        ExportService._version_section_shift_map(rows, section_ids)


@pytest.mark.asyncio
async def test_export_layout_days_come_from_version_calendar_snapshot(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.institution import Institution
    from app.models.timetable import TimetableVersion
    from app.services.export_service import ExportService
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    institution = (await async_db_session.execute(
        select(Institution).where(Institution.id == 1)
    )).scalar_one()
    institution.working_days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    year = AcademicYear(institution_id=1, year=2030, semester=1, label="Export calendar test")
    async_db_session.add(year)
    await async_db_session.flush()
    snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        shift_code="EVENING",
        calendar_status="DYNAMIC",
        teaching_slots=[
            {
                "day": "SUN", "period": 9, "shift_id": "EVENING",
                "start_time": "18:00", "end_time": "18:50",
                "start_minutes": 1080, "end_minutes": 1130,
            },
            {
                "day": "WED", "period": 1, "shift_id": "EVENING",
                "start_time": "18:00", "end_time": "18:50",
                "start_minutes": 1080, "end_minutes": 1130,
            },
        ],
        blocked_intervals=[],
    )
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="EXPORT-DYNAMIC-CALENDAR",
        source="TEST",
        is_current=False,
        period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    layout = await ExportService._load_tenant_calendar_layout(async_db_session, version_id=version.id)
    assert layout["operating_days"] == ["SUN", "WED"]
    assert [(slot["day"], slot["period"]) for slot in layout["time_slots"]] == [("SUN", 9), ("WED", 1)]

    from io import BytesIO
    from openpyxl import load_workbook
    from parser.excel_exporter import ExcelTimetableExporter

    workbook_bytes = ExcelTimetableExporter().export_timetable({
        "operating_days": layout["operating_days"],
        "time_slots": layout["time_slots"],
        "sections": [{"name": "SUNDAY-9", "shift_code": "EVENING"}],
        "slots": [{
            "section": "SUNDAY-9",
            "shift_code": "EVENING",
            "day": "SUN",
            "period": 9,
            "subject": "Late Period Course",
            "room": "E901",
            "faculty": "Synthetic Faculty",
        }],
    })
    workbook = load_workbook(BytesIO(workbook_bytes), data_only=True)
    sunday_sheet = workbook["SUNDAY-9"]
    assert sunday_sheet.cell(row=5, column=3).value == "9"
    assert sunday_sheet.cell(row=6, column=3).value == "18:00-18:50"
    assert sunday_sheet.cell(row=7, column=1).value == "SUN"
    cell_value = sunday_sheet.cell(row=7, column=3).value
    assert isinstance(cell_value, str) and cell_value.startswith("Late Period Course")
import pytest
from fastapi import HTTPException
from datetime import time


@pytest.mark.asyncio
async def test_year_pdf_routes_to_numeric_section_metadata(monkeypatch):
    from app.services.export_service import ExportService

    captured = {}

    async def capture_section_export(db, *, version_id, target_year_level):
        captured.update(db=db, version_id=version_id, target_year_level=target_year_level)
        return b"pdf"

    monkeypatch.setattr(ExportService, "generate_section_pdfs", capture_section_export)
    result = await ExportService.generate_year_pdf(object(), year_level="YEAR_4", version_id=71)

    assert result == b"pdf"
    assert captured["version_id"] == 71
    assert captured["target_year_level"] == 4


@pytest.mark.asyncio
async def test_faculty_excel_uses_custom_day_period_and_isolates_shift_calendars(monkeypatch):
    from io import BytesIO
    from openpyxl import load_workbook
    from app.services.export_service import ExportService

    context = {
        "institution_id": 8,
        "version_id": 71,
        "version_label": "Custom shifts",
        "title_banner": "Example Institution Timetable",
        "shift_calendars": {
            "EVENING": {
                "operating_days": ["MON"],
                "time_slots": [{
                    "day": "MON", "period": 1,
                    "start_time": "14:00", "end_time": "14:50",
                    "is_blocked": False, "slot_label": "P1",
                }],
            },
            "NIGHT": {
                "operating_days": ["SUN"],
                "time_slots": [{
                    "day": "SUN", "period": 9,
                    "start_time": "18:00", "end_time": "18:50",
                    "is_blocked": False, "slot_label": "P9",
                }],
            },
        },
        "entries": [
            {
                "id": 1, "faculty_ids": [41], "shift_code": "EVENING",
                "day": "MON", "period": 1, "subject": "Evening Course",
                "section": "Branch A Year 2", "room": "Room 2",
            },
            {
                "id": 2, "faculty_ids": [41], "shift_code": "NIGHT",
                "day": "SUN", "period": 9, "subject": "Night Course",
                "section": "Branch B Year 4", "room": "Room 9",
            },
        ],
    }

    async def load_context(cls, db, version_id):
        return context

    async def load_faculty(cls, db, export_context):
        return {41: {
            "id": 41, "name": "Faculty Example", "designation": "Professor",
            "max_hours_per_week": 18,
        }}

    monkeypatch.setattr(ExportService, "_load_version_export_context", classmethod(load_context))
    monkeypatch.setattr(ExportService, "_load_export_faculty_records", classmethod(load_faculty))

    payload = await ExportService.generate_single_faculty_excel(object(), faculty_id=41, version_id=71)
    workbook = load_workbook(BytesIO(payload), data_only=True)

    evening = workbook["Faculty 41 EVENING"]
    night = workbook["Faculty 41 NIGHT"]
    assert evening["B5"].value == "1"
    assert evening["B6"].value == "14:00-14:50"
    assert evening["A7"].value == "MON"
    assert evening["B7"].value.startswith("Evening Course")
    assert night["B5"].value == "9"
    assert night["B6"].value == "18:00-18:50"
    assert night["A7"].value == "SUN"
    assert night["B7"].value.startswith("Night Course")


@pytest.mark.no_db
def test_dynamic_resource_export_fails_when_shift_calendar_is_unavailable():
    from openpyxl import Workbook
    from app.services.export_service import ExportService

    workbook = Workbook()
    with pytest.raises(HTTPException) as exc_info:
        ExportService._export_excel_grid_sheet(
            workbook,
            "Faculty 41 NIGHT",
            "NIGHT",
            [],
            {"shift_calendars": {"EVENING": {"operating_days": ["MON"], "time_slots": []}}},
            purpose="faculty",
        )
    assert exc_info.value.status_code == 422


@pytest.mark.asyncio
async def test_all_faculty_excel_rejects_empty_tenant_entries_without_seed_fallback(monkeypatch):
    from app.services.export_service import ExportService

    async def load_empty_context(cls, db, version_id):
        return {"institution_id": 8, "version_id": version_id, "entries": []}

    monkeypatch.setattr(ExportService, "_load_version_export_context", classmethod(load_empty_context))

    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_all_faculty_excel(object(), version_id=71)
    assert exc_info.value.status_code == 404
    assert "faculty assignments" in str(exc_info.value.detail).lower()


@pytest.mark.asyncio
async def test_fixed_export_guard_preserves_legacy_six_by_eight_versions(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.timetable import TimetableVersion
    from app.services.export_service import ExportService
    from app.services.wizard_generation_provenance import build_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2032, semester=1, label="Legacy export guard")
    async_db_session.add(year)
    await async_db_session.flush()
    days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    snapshot = build_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        shift_code="REGULAR",
        calendar_status="DYNAMIC",
        teaching_slots=[
            {
                "day": day, "period": period, "shift_id": "REGULAR",
                "start_time": "08:00", "end_time": "08:50",
                "start_minutes": 480, "end_minutes": 530,
            }
            for day in days for period in range(1, 9)
        ],
        blocked_intervals=[],
    )
    version = TimetableVersion(
        institution_id=1,
        academic_year_id=year.id,
        version_label="LEGACY-FIXED-EXPORT-GUARD",
        source="TEST",
        period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()
    await ExportService._require_legacy_6x8_export_calendar(async_db_session, version.id)


@pytest.mark.asyncio
async def test_multi_shift_snapshot_loads_shift_layouts_and_stays_blocked_in_fixed_templates(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.timetable import TimetableVersion
    from app.services.export_service import ExportService
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2035, semester=1, label="Multi-shift export guard")
    async_db_session.add(year)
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
        institution_id=1, academic_year_id=year.id,
        version_label="MULTI-SHIFT-EXPORT-GUARD", source="TEST",
        is_current=False, period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    with pytest.raises(HTTPException) as exc_info:
        await ExportService._require_legacy_6x8_export_calendar(async_db_session, version.id)
    assert exc_info.value.status_code == 422
    assert isinstance(exc_info.value.detail, dict)
    assert exc_info.value.detail["code"] == "MULTI_SHIFT_EXPORT_UNSUPPORTED"

    layout = await ExportService._load_tenant_calendar_layout(async_db_session, version.id)
    assert set(layout["shift_calendars"]) == {"MORNING", "EVENING"}
    assert layout["shift_calendars"]["MORNING"]["time_slots"][0]["start_time"] == "08:00"
    assert layout["shift_calendars"]["EVENING"]["time_slots"][0]["start_time"] == "14:00"


@pytest.mark.asyncio
async def test_single_shift_v2_snapshot_is_accepted_by_export_layout_and_legacy_grid_guard(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.timetable import TimetableVersion
    from app.services.export_service import ExportService
    from app.services.wizard_generation_provenance import build_multi_shift_period_config_snapshot

    year = AcademicYear(institution_id=1, year=2036, semester=1, label="Single-shift v2 export")
    async_db_session.add(year)
    await async_db_session.flush()
    days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
    snapshot = build_multi_shift_period_config_snapshot(
        institution_id=1,
        academic_year_id=year.id,
        calendar_status="DYNAMIC",
        shift_calendars={"MORNING": {
            "teaching_slots": [{
                "shift_id": "MORNING", "day": day, "period": period,
                "start_time": f"{7 + period:02d}:00", "end_time": f"{7 + period:02d}:50",
            } for day in days for period in range(1, 9)],
            "blocked_intervals": [],
        }},
    )
    version = TimetableVersion(
        institution_id=1, academic_year_id=year.id,
        version_label="SINGLE-SHIFT-V2-EXPORT", source="TEST",
        is_current=False, period_config_snapshot=snapshot,
    )
    async_db_session.add(version)
    await async_db_session.flush()

    await ExportService._require_legacy_6x8_export_calendar(async_db_session, version.id)
    layout = await ExportService._load_tenant_calendar_layout(async_db_session, version.id)
    assert layout["operating_days"] == list(days)
    assert len(layout["time_slots"]) == 48
    assert layout["time_slots"][0]["start_time"] == "08:00"


@pytest.mark.asyncio
async def test_tenant_version_export_layout_matches_solver_year_then_global_fallback(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.institution import Institution
    from app.models.institution_config import InstitutionPeriodConfig
    from app.models.timetable import TimetableVersion
    from app.services.export_service import ExportService
    from app.services.solver_calendar_inputs import load_tenant_solver_calendar_inputs

    institution = Institution(
        name="Calendar Fallback Test Institution",
        short_name="CAL-FALLBACK",
        working_days=["MON"],
        daily_periods=3,
    )
    async_db_session.add(institution)
    await async_db_session.flush()
    async_db_session.info["institution_id"] = int(institution.id)
    year_specific = AcademicYear(
        institution_id=institution.id, year=2040, semester=1, label="Year specific",
    )
    global_fallback_year = AcademicYear(
        institution_id=institution.id, year=2041, semester=1, label="Global fallback",
    )
    async_db_session.add_all([year_specific, global_fallback_year])
    await async_db_session.flush()

    def config(year_id, period):
        return InstitutionPeriodConfig(
            institution_id=institution.id,
            academic_year_id=year_id,
            shift_id="REGULAR",
            day="MON",
            period=period,
            slot_label=f"P{period}",
            start_time=time(9 + period - 1, 0),
            end_time=time(9 + period - 1, 50),
            duration_minutes=50,
            is_blocked=False,
            block_reason="TEACHING_PERIOD",
        )

    async_db_session.add_all([
        config(None, 1), config(None, 2),
        config(year_specific.id, 1), config(year_specific.id, 2), config(year_specific.id, 3),
    ])
    versions = [
        TimetableVersion(
            institution_id=institution.id,
            academic_year_id=year.id,
            version_label=f"V-{year.year}",
            source="TEST",
        )
        for year in (year_specific, global_fallback_year)
    ]
    async_db_session.add_all(versions)
    await async_db_session.flush()

    for version, expected_periods in zip(versions, ([1, 2, 3], [1, 2])):
        layout = await ExportService._load_tenant_calendar_layout(
            async_db_session, version_id=version.id,
        )
        solver_calendar = await load_tenant_solver_calendar_inputs(
            async_db_session,
            int(institution.id),
            shift_id="REGULAR",
            academic_year_id=int(version.academic_year_id),
            allow_dynamic=True,
        )
        export_coordinates = [
            (slot["day"], int(slot["period"]))
            for slot in layout["time_slots"]
            if slot["period"] is not None and int(slot["period"]) > 0
        ]
        solver_coordinates = [
            (slot["day"], int(slot["period"])) for slot in solver_calendar.teaching_slots
        ]
        assert [period for _, period in export_coordinates] == expected_periods
        assert export_coordinates == solver_coordinates


@pytest.mark.asyncio
async def test_non_default_tenant_version_export_fails_closed_without_calendar(async_db_session):
    from app.models.academic_year import AcademicYear
    from app.models.institution import Institution
    from app.models.timetable import TimetableVersion
    from app.services.export_service import ExportService

    institution = Institution(
        name="Missing Calendar Test Institution",
        short_name="NO-CALENDAR",
        working_days=["MON", "TUE"],
        daily_periods=7,
    )
    async_db_session.add(institution)
    await async_db_session.flush()
    async_db_session.info["institution_id"] = int(institution.id)
    year = AcademicYear(
        institution_id=institution.id, year=2042, semester=1, label="No calendar",
    )
    async_db_session.add(year)
    await async_db_session.flush()
    version = TimetableVersion(
        institution_id=institution.id,
        academic_year_id=year.id,
        version_label="NO-CALENDAR",
        source="TEST",
    )
    async_db_session.add(version)
    await async_db_session.flush()
    async_db_session.info["institution_id"] = int(institution.id)

    with pytest.raises(HTTPException) as exc_info:
        await ExportService._load_tenant_calendar_layout(
            async_db_session, version_id=version.id,
        )

    assert exc_info.value.status_code == 422
    assert isinstance(exc_info.value.detail, dict)
    assert exc_info.value.detail["code"] == "EXPORT_CALENDAR_UNAVAILABLE"

    with pytest.raises(HTTPException) as guard_error:
        await ExportService._require_legacy_6x8_export_calendar(async_db_session, version.id)
    assert guard_error.value.status_code == 422
    assert isinstance(guard_error.value.detail, dict)
    assert guard_error.value.detail["code"] == "EXPORT_CALENDAR_UNAVAILABLE"


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_calendar_layout_wraps_unexpected_database_errors_as_service_unavailable():
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app.services.export_service import ExportService

    async def fail_execute(_statement):
        raise RuntimeError("synthetic calendar database failure")

    db = SimpleNamespace(info={"institution_id": 42}, execute=fail_execute)

    with pytest.raises(HTTPException) as exc_info:
        await ExportService._load_tenant_calendar_layout(db, version_id=91)

    assert exc_info.value.status_code == 503
    assert exc_info.value.detail == "The institution calendar could not be resolved for this export."
