"""Opt-in PostgreSQL checks restricted to the disposable task database."""
import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.database import get_db
from app.models.base import BaseModel
from app.services.configure_service import ConfigureService
from main import app

pytestmark = [pytest.mark.no_db, pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied")]


@pytest.mark.asyncio
async def test_postgres_migration_and_concurrent_editor_preconditions(monkeypatch):
    url = os.environ["MASTER_TEST_POSTGRES_URL"]
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1"} and parsed.port == 15433 and parsed.database == "master_test" and parsed.username == "codex", "This test only permits the disposable task database."
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(ConfigureService, "_invalidate_entity_caches", AsyncMock())
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.drop_all)
        await connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
        await connection.run_sync(BaseModel.metadata.create_all)
        for name in ("uq_academic_period", "uq_current_academic_period", "uq_branch_code_normalized"):
            await connection.execute(text(f"DROP INDEX {name}"))
    await asyncio.to_thread(command.upgrade, Config(str(Path(__file__).resolve().parents[1] / "alembic.ini")), "head")

    async def database():
        async with sessions() as session:
            yield session

    app.dependency_overrides[get_db] = database
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            async def create(resource, body):
                response = await client.post(f"/api/v1/configure/{resource}", json=body)
                assert response.status_code in (200, 201), response.text
                return response.json()
            department = await create("departments", {"code": "PG", "name": "PostgreSQL verification"})
            course = await create("subjects", {"code": "PG101", "full_name": "Original title", "dept_id": department["id"]})
            responses = await asyncio.gather(*[
                client.put(f"/api/v1/configure/subjects/{course['id']}", json={"full_name": title, "expected_updated_at": course["updated_at"]})
                for title in ("First editor", "Second editor")
            ])
            assert sorted(response.status_code for response in responses) == [200, 409]
            history = (await client.get(f"/api/v1/configure/history?entity_type=subjects&entity_id={course['id']}")).json()
            assert [row["action"] for row in history] == ["MASTER_UPDATE", "MASTER_CREATE"]
            await create("academic-years", {"year": 2026, "semester": 1, "is_current": True})
            await asyncio.gather(*[create("academic-years", {"year": year, "semester": 1, "is_current": True}) for year in (2027, 2028)])
            periods = (await client.get("/api/v1/configure/academic-years")).json()
            assert sum(period["is_current"] for period in periods) == 1
            async with engine.connect() as connection:
                names = set((await connection.execute(text("SELECT indexname FROM pg_indexes WHERE indexname IN ('uq_academic_period','uq_current_academic_period','uq_branch_code_normalized')"))).scalars().all())
                assert len(names) == 3
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar() == "20261106_change_notifications"
                assert (await connection.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name='sections' AND column_name='whatsapp_chat_id'")).first())
                assert (await connection.execute(text("SELECT to_regclass('public.timetable_change_sets')"))).scalar() == "timetable_change_sets"
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()
