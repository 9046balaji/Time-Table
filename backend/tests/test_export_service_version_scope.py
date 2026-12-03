import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import openpyxl
import pytest


@pytest.mark.asyncio
async def test_year_excel_export_does_not_fall_back_to_v7_for_empty_database_version(monkeypatch):
    from app.services.export_service import ExportService
    from app.services.timetable_service import TimetableService

    async def empty_version(*args, **kwargs):
        return {"entries": []}

    class ExistingVersion:
        id = 91
        period_config_snapshot = None

    class ExistingVersionResult:
        @staticmethod
        def scalar_one_or_none():
            return ExistingVersion()

    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(return_value=ExistingVersionResult()),
    )

    monkeypatch.setattr(TimetableService, "get_version_timetable", empty_version)

    workbook_bytes = await ExportService.generate_year_excel(
        db=db, year_level="YEAR_2", version_id=91,
    )
    workbook = openpyxl.load_workbook(io.BytesIO(workbook_bytes), data_only=True)

    assert workbook.sheetnames == ["Year II Master View"]
    assert all(cell.value is None for row in workbook.active.iter_rows() for cell in row)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_year_excel_export_rejects_missing_or_foreign_tenant_version(monkeypatch):
    from fastapi import HTTPException
    from app.services.export_service import ExportService
    from app.services.timetable_service import TimetableService

    class MissingVersion:
        @staticmethod
        def scalar_one_or_none():
            return None

    db = SimpleNamespace(
        info={"institution_id": 42},
        execute=AsyncMock(return_value=MissingVersion()),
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
    from fastapi import HTTPException
    from app.services.export_service import ExportService

    monkeypatch.setattr("app.core.tenant_context.current_institution_id", lambda: None)
    db = SimpleNamespace(info={}, execute=AsyncMock())

    with pytest.raises(HTTPException) as exc_info:
        await ExportService._require_legacy_6x8_export_calendar(db, 91)

    assert exc_info.value.status_code == 401
    db.execute.assert_not_awaited()
