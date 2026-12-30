import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import openpyxl
import pytest
from fastapi import HTTPException


class _ScalarResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _RowsResult:
    def __init__(self, rows):
        self.rows = list(rows)

    def all(self):
        return self.rows


@pytest.mark.asyncio
async def test_year_excel_export_rejects_a_version_with_no_scheduled_sections():
    from app.services.export_service import ExportService

    version = SimpleNamespace(id=91, academic_year_id=620)
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            _ScalarResult(version),
            _RowsResult([]),
        ]),
    )

    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_year_excel(db=db, year_level="YEAR_2", version_id=91)

    assert exc_info.value.status_code == 404
    assert db.execute.await_count == 2


@pytest.mark.asyncio
async def test_year_excel_export_rejects_sections_without_version_entries():
    from app.services.export_service import ExportService

    version = SimpleNamespace(id=91, academic_year_id=620)
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            _ScalarResult(version),
            _RowsResult([(501, "Year Two Section", 2)]),
            _RowsResult([]),
        ]),
    )

    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_year_excel(db=db, year_level="YEAR_2", version_id=91)

    assert exc_info.value.status_code == 404
    assert db.execute.await_count == 3


@pytest.mark.asyncio
async def test_year_excel_export_accepts_a_persisted_year_level_above_five():
    from app.services.export_service import ExportService

    version = SimpleNamespace(id=91, academic_year_id=620)
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            _ScalarResult(version),
            _RowsResult([(606, "Year Six Section", 6)]),
            _RowsResult([]),
        ]),
    )

    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_year_excel(db=db, year_level="YEAR_6", version_id=91)

    assert exc_info.value.status_code == 404
    section_query = db.execute.await_args_list[1].args[0]
    assert "sections.year_level =" in str(section_query)
    assert 6 in section_query.compile().params.values()
    assert db.execute.await_count == 3


@pytest.mark.parametrize(
    ("value", "expected"),
    [("YEAR_6", 6), ("9TH YEAR", 9), ("VI", 6), ("YEAR VI", 6), ("SIXTH YEAR", 6), ("SECOND", 2), ("YEAR_0", None), ("11ST", None)],
)
def test_configured_year_level_parser_has_no_fixed_upper_bound(value, expected):
    from app.services.export_service import ExportService

    assert ExportService._parse_configured_year_level(value) == expected


@pytest.mark.asyncio
async def test_year_pdf_export_passes_a_generic_ordinal_level(monkeypatch):
    from app.services.export_service import ExportService

    render = AsyncMock(return_value=b"pdf")
    monkeypatch.setattr(ExportService, "generate_section_pdfs", render)
    database = object()

    result = await ExportService.generate_year_pdf(db=database, year_level="9TH YEAR", version_id=91)

    assert result == b"pdf"
    render.assert_awaited_once_with(database, version_id=91, target_year_level=9)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("year_level", "section_id", "numeric_year", "master_sheet"),
    [("YEAR_2", 501, 2, "Year II Master View"), ("YEAR_6", 601, 6, "Year 6 Master View")],
)
async def test_year_excel_uses_numeric_section_year_and_version_bound_rows(
    monkeypatch, year_level, section_id, numeric_year, master_sheet,
):
    from app.services.export_service import ExportService
    from app.services.timetable_service import TimetableService

    version = SimpleNamespace(id=91, academic_year_id=620)
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            _ScalarResult(version),
            _RowsResult([(section_id, "Unique Tenant Section", numeric_year)]),
            _RowsResult([(9001, section_id, "EVENING")]),
        ]),
    )
    calendar = {
        "shift_calendars": {
            "EVENING": {
                "operating_days": ["MON"],
                "time_slots": [{"day": "MON", "period": 1, "start_time": "08:00", "end_time": "09:00"}],
            },
        },
        "title_banner": "Tenant Timetable",
    }
    monkeypatch.setattr(ExportService, "_load_tenant_calendar_layout", AsyncMock(return_value=calendar))
    monkeypatch.setattr(
        TimetableService,
        "get_version_timetable",
        AsyncMock(return_value={
            "institution_id": 42,
            "version_id": 91,
            "entries": [{
                "id": 9001,
                "section_id": section_id,
                "section": "Stale Display Name Is Ignored",
                "day": "MON",
                "period": 1,
                "subject": "Version Course",
                "room": "R101",
                "faculty": ["Faculty One"],
                "entry_type": "L",
            }],
        }),
    )

    workbook_bytes = await ExportService.generate_year_excel(db=db, year_level=year_level, version_id=91)
    workbook = openpyxl.load_workbook(io.BytesIO(workbook_bytes), data_only=True)

    assert master_sheet in workbook.sheetnames
    assert "Unique Tenant Section" in workbook.sheetnames
    section_values = {cell.value for row in workbook["Unique Tenant Section"].iter_rows() for cell in row}
    assert any("Version Course" in str(value) for value in section_values)
    query = db.execute.await_args_list[1].args[0]
    assert "sections.year_level =" in str(query)
    assert isinstance(TimetableService.get_version_timetable, AsyncMock)
    timetable_call = TimetableService.get_version_timetable.await_args
    assert timetable_call is not None
    assert timetable_call.kwargs["version_id"] == 91
    assert timetable_call.kwargs["bypass_cache"] is True


@pytest.mark.asyncio
async def test_single_section_export_rejects_partial_name_matches(monkeypatch):
    from app.services.export_service import ExportService
    from app.services.timetable_service import TimetableService

    version = SimpleNamespace(id=91, academic_year_id=620)
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            _ScalarResult(version),
            _RowsResult([(501, "II CSE-A")]),
        ]),
    )
    read_timetable = AsyncMock()
    monkeypatch.setattr(TimetableService, "get_version_timetable", read_timetable)

    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_single_section_excel(
            db=db,
            section_id="II CSE",
            version_id=91,
        )

    assert exc_info.value.status_code == 404
    read_timetable.assert_not_awaited()


@pytest.mark.asyncio
async def test_single_section_export_rejects_duplicate_exact_names_with_stable_id_hint(monkeypatch):
    from app.services.export_service import ExportService
    from app.services.timetable_service import TimetableService

    version = SimpleNamespace(id=91, academic_year_id=620)
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            _ScalarResult(version),
            _RowsResult([(501, "Shared Name"), (502, "Shared Name")]),
        ]),
    )
    read_timetable = AsyncMock()
    monkeypatch.setattr(TimetableService, "get_version_timetable", read_timetable)

    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_single_section_excel(
            db=db,
            section_id="Shared Name",
            version_id=91,
        )

    assert exc_info.value.status_code == 409
    detail = exc_info.value.detail
    assert isinstance(detail, dict)
    assert detail["section_ids"] == [501, 502]
    read_timetable.assert_not_awaited()


@pytest.mark.asyncio
async def test_single_section_export_uses_exact_section_id_and_version_rows(monkeypatch):
    from app.services.export_service import ExportService
    from app.services.timetable_service import TimetableService

    version = SimpleNamespace(id=91, academic_year_id=620)
    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(side_effect=[
            _ScalarResult(version),
            _RowsResult([(501, "Shared Name")]),
            _RowsResult([(9001, 501, "EVENING")]),
        ]),
    )
    calendar = {
        "shift_calendars": {
            "EVENING": {
                "operating_days": ["MON"],
                "time_slots": [{"day": "MON", "period": 1, "start_time": "08:00", "end_time": "09:00"}],
            },
        },
        "title_banner": "Tenant Timetable",
    }
    monkeypatch.setattr(ExportService, "_load_tenant_calendar_layout", AsyncMock(return_value=calendar))
    monkeypatch.setattr(
        TimetableService,
        "get_version_timetable",
        AsyncMock(return_value={
            "institution_id": 42,
            "version_id": 91,
            "entries": [{
                "id": 9001,
                "section_id": 501,
                "section": "Another Display Label",
                "day": "MON",
                "period": 1,
                "subject": "Selected Version Course",
                "room": "R101",
                "faculty": ["Faculty One"],
                "entry_type": "L",
            }],
        }),
    )

    workbook_bytes = await ExportService.generate_single_section_excel(db=db, section_id=501, version_id=91)
    workbook = openpyxl.load_workbook(io.BytesIO(workbook_bytes), data_only=True)

    assert workbook.sheetnames[0] == "Shared Name"
    values = {cell.value for row in workbook["Shared Name"].iter_rows() for cell in row}
    assert any("Selected Version Course" in str(value) for value in values)
    assert "Another Display Label" not in values
    assert isinstance(TimetableService.get_version_timetable, AsyncMock)
    assert TimetableService.get_version_timetable.await_args is not None
    assert TimetableService.get_version_timetable.await_args.kwargs["bypass_cache"] is True


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_single_section_and_year_exports_require_tenant_context():
    from app.services.export_service import ExportService

    with pytest.raises(HTTPException) as section_error:
        await ExportService.generate_single_section_excel(section_id="Section A", version_id=91)
    with pytest.raises(HTTPException) as year_error:
        await ExportService.generate_year_excel(year_level="YEAR_2", version_id=91)

    assert section_error.value.status_code == 401
    assert year_error.value.status_code == 401


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_year_excel_export_rejects_missing_or_foreign_tenant_version(monkeypatch):
    from app.services.export_service import ExportService
    from app.services.timetable_service import TimetableService

    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(return_value=_ScalarResult(None)),
    )
    read_timetable = AsyncMock()
    monkeypatch.setattr(TimetableService, "get_version_timetable", read_timetable)

    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_year_excel(db=db, year_level="YEAR_2", version_id=91)

    assert exc_info.value.status_code == 404
    query = db.execute.await_args.args[0]
    assert "timetable_versions.institution_id =" in str(query)
    assert 42 in query.compile().params.values()
    read_timetable.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_database_export_rejects_missing_authenticated_tenant(monkeypatch):
    from app.services.export_service import ExportService

    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: None)
    db = SimpleNamespace(info={}, execute=AsyncMock())

    with pytest.raises(HTTPException) as exc_info:
        await ExportService._require_legacy_6x8_export_calendar(db, 91)

    assert exc_info.value.status_code == 401
    db.execute.assert_not_awaited()
