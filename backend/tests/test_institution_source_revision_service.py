from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.services.institution_source_revision_service import get_institution_source_revision
from app.models.institution_source_revision import InstitutionSourceRevision


pytestmark = pytest.mark.no_db


MIGRATION = (
    Path(__file__).parents[1]
    / "alembic"
    / "versions"
    / "20261130_institution_source_revision.py"
)


class _Session:
    def __init__(self, dialect_name: str, value):
        self.bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect_name))
        self.value = value

    async def scalar(self, _statement):
        return self.value


@pytest.mark.asyncio
async def test_missing_revision_uses_zero_only_for_sqlite_model_fixtures():
    assert await get_institution_source_revision(_Session("sqlite", None), 1) == 0


@pytest.mark.asyncio
async def test_missing_postgres_revision_fails_closed():
    with pytest.raises(HTTPException) as raised:
        await get_institution_source_revision(_Session("postgresql", None), 1)
    assert raised.value.status_code == 503
    assert "SOLVER_SOURCE_REVISION_MISSING" in raised.value.detail


@pytest.mark.asyncio
async def test_existing_revision_is_returned_for_any_supported_database():
    assert await get_institution_source_revision(_Session("postgresql", 19), 1) == 19


def test_revision_ledger_model_has_no_parent_fk_that_can_break_delete_cascades():
    assert not InstitutionSourceRevision.__table__.foreign_keys


def test_institution_delete_advances_source_revision_ledger():
    source = MIGRATION.read_text(encoding="utf-8")
    assert (
        '"AFTER INSERT OR UPDATE OR DELETE ON public.institutions "'
        in source
    )
