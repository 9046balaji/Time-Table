from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from app.services.export_service import ExportService


class _EmptyScalarRows:
    def scalars(self):
        return self

    def all(self):
        return []

    def scalar_one_or_none(self):
        return None


@pytest.mark.asyncio
async def test_room_export_uses_empty_tenant_result_without_seed_fallback(monkeypatch):
    import app.core.seed_cache as seed_cache

    monkeypatch.setattr(seed_cache, "get_seed_data", lambda: (_ for _ in ()).throw(AssertionError("seed fallback used")))
    monkeypatch.setattr(ExportService, "_scope_tenant", lambda statement, _model, _db: statement)
    db = SimpleNamespace(info={"institution_id": 42}, execute=AsyncMock(return_value=_EmptyScalarRows()))

    with pytest.raises(HTTPException) as exc_info:
        await ExportService._load_export_room_records(db, {"institution_id": 42, "entries": []})
    assert exc_info.value.status_code == 404


@pytest.mark.asyncio
async def test_room_export_reports_database_failure_instead_of_seed_fallback():
    db = SimpleNamespace(info={"institution_id": 42}, execute=AsyncMock(side_effect=RuntimeError("db unavailable")))

    with pytest.raises(RuntimeError, match="db unavailable"):
        await ExportService._load_export_room_records(db, {"institution_id": 42, "entries": []})


@pytest.mark.asyncio
@pytest.mark.parametrize("method_name", ["generate_faculty_pdfs", "generate_all_faculty_excel"])
async def test_faculty_export_rejects_empty_tenant_instead_of_using_seed(monkeypatch, method_name):
    import app.core.seed_cache as seed_cache

    monkeypatch.setattr(seed_cache, "get_seed_data", lambda: (_ for _ in ()).throw(AssertionError("seed fallback used")))
    monkeypatch.setattr(ExportService, "_scope_tenant", lambda statement, _model, _db: statement)
    monkeypatch.setattr(ExportService, "_require_legacy_6x8_export_calendar", AsyncMock())
    db = SimpleNamespace(info={"institution_id": 42}, execute=AsyncMock(return_value=_EmptyScalarRows()))

    method = getattr(ExportService, method_name)
    with pytest.raises(HTTPException) as exc_info:
        await method(db=db, version_id=1)

    assert exc_info.value.status_code == 404
