from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import sqlite

from app.repositories.faculty_repository import FacultyRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.section_repository import SectionRepository
from app.repositories.subject_repository import SubjectRepository


class _EmptyResult:
    def scalars(self):
        return self

    def all(self):
        return []

    def scalar_one_or_none(self):
        return None


@pytest.mark.parametrize(
    ("repository_type", "method_name", "kwargs"),
    [
        (FacultyRepository, "find_by_filters", {}),
        (FacultyRepository, "get_by_employee_id", {"employee_id": "EMP-7"}),
        (RoomRepository, "find_by_filters", {}),
        (RoomRepository, "get_by_code", {"code": "R-7"}),
        (SubjectRepository, "find_by_filters", {}),
        (SubjectRepository, "get_by_code", {"code": "SUB-7"}),
        (SectionRepository, "find_by_filters", {}),
        (SectionRepository, "get_by_name", {"name": "II CSE-A"}),
    ],
)
@pytest.mark.asyncio
@pytest.mark.no_db
async def test_master_repository_read_lookup_is_tenant_scoped(repository_type, method_name, kwargs):
    tenant_id = 73
    db = SimpleNamespace(
        info={"institution_id": tenant_id},
        execute=AsyncMock(return_value=_EmptyResult()),
    )
    repository = repository_type(db)

    await getattr(repository, method_name)(**kwargs)

    statement = db.execute.await_args.args[0]
    compiled = statement.compile(dialect=sqlite.dialect())
    assert "institution_id" in str(compiled)
    assert tenant_id in compiled.params.values()
