"""Opt-in PostgreSQL checks restricted to the disposable task database."""
import asyncio
import os
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from uuid import uuid4

from app.core.config import settings
from app.core.database import get_db, establish_tenant_context
from app.core.auth import get_current_user
from app.services.configure_service import ConfigureService
from main import app

pytestmark = [pytest.mark.no_db, pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied")]


@pytest.mark.asyncio
async def test_postgres_migration_and_concurrent_editor_preconditions(monkeypatch):
    url = os.environ["MASTER_TEST_POSTGRES_URL"]
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1"} and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433")) and parsed.database == "master_test" and parsed.username == "codex", "This test only permits the disposable task database."
    engine = create_async_engine(url)
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(ConfigureService, "_invalidate_entity_caches", AsyncMock())
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    # This lane starts from the provenance-checked frozen clone. Exercise the
    # latest migration's downgrade/upgrade, rather than inventing a pre-tenancy
    # schema with current ORM metadata and expecting obsolete global indexes.
    migration_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    migration_config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    scripts = ScriptDirectory.from_config(migration_config)
    head = scripts.get_current_head()
    previous = scripts.get_revision(head).down_revision
    async with engine.connect() as connection:
        source_revision = (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
        assert source_revision in {"20261111_tenant_fk_integrity", head}, (
            "Expected the frozen fixture supplied by the isolated audit harness"
        )
    await asyncio.to_thread(command.upgrade, migration_config, head)
    await asyncio.to_thread(command.downgrade, migration_config, previous)
    await asyncio.to_thread(command.upgrade, migration_config, head)

    async def database():
        async with sessions() as session:
            session.info["institution_id"] = 1
            yield session

    prior_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = database
    identity = {"sub": "disposable-test@local.test", "role": "ADMIN", "dept_id": 1, "institution_id": 1}
    app.dependency_overrides[get_current_user] = lambda: identity
    async def tenant_context():
        yield
    app.dependency_overrides[establish_tenant_context] = tenant_context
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
            await create("academic-years", {"year": 2096, "semester": 1, "is_current": True})
            await asyncio.gather(*[create("academic-years", {"year": year, "semester": 1, "is_current": True}) for year in (2097, 2098)])
            periods = (await client.get("/api/v1/configure/academic-years")).json()
            assert sum(period["is_current"] for period in periods) == 1

            # Exercise the PostgreSQL triggers introduced by the shift-owner
            # migration, not only their SQL text or a SQLite approximation.
            year = next(period for period in periods if period["year"] == 2096)
            code = f"OWN_{uuid4().hex[:8].upper()}"
            async with engine.begin() as connection:
                shift_id = (await connection.execute(text("""
                    INSERT INTO calendar_shifts (
                        institution_id, academic_year_id, code, name, start_time,
                        end_time, is_default, is_active, created_at, updated_at
                    ) VALUES (
                        1, :year_id, :code, 'Shift owner trigger regression',
                        '08:00', '17:00', false, true, now(), now()
                    ) RETURNING id
                """), {"year_id": year["id"], "code": code})).scalar_one()
                period_config_id = (await connection.execute(text("""
                    INSERT INTO institution_period_config (
                        institution_id, academic_year_id, shift_id, day, period,
                        slot_label, start_time, end_time, duration_minutes,
                        is_blocked, block_reason, created_at, updated_at
                    ) VALUES (
                        1, :year_id, :code, 'MON', 1, 'P1',
                        '08:00', '08:45', 45, false, NULL, now(), now()
                    ) RETURNING id
                """), {"year_id": year["id"], "code": code})).scalar_one()

            with pytest.raises(IntegrityError) as delete_last_owner:
                async with engine.begin() as connection:
                    await connection.execute(text(
                        "DELETE FROM calendar_shifts WHERE id = :shift_id"),
                        {"shift_id": shift_id},
                    )
            assert getattr(delete_last_owner.value.orig, "sqlstate", None) == "23503"

            with pytest.raises(IntegrityError) as change_last_owner:
                async with engine.begin() as connection:
                    await connection.execute(text(
                        "UPDATE calendar_shifts SET code = :new_code WHERE id = :shift_id"),
                        {"new_code": f"REN_{uuid4().hex[:8].upper()}", "shift_id": shift_id},
                    )
            assert getattr(change_last_owner.value.orig, "sqlstate", None) == "23503"

            # An inherited global owner permits removal of the exact-year
            # metadata row without orphaning its calendar configuration.
            async with engine.begin() as connection:
                global_shift_id = (await connection.execute(text("""
                    INSERT INTO calendar_shifts (
                        institution_id, academic_year_id, code, name, start_time,
                        end_time, is_default, is_active, created_at, updated_at
                    ) VALUES (
                        1, NULL, :code, 'Inherited shift trigger regression',
                        '08:00', '17:00', false, true, now(), now()
                    ) RETURNING id
                """), {"code": code})).scalar_one()
                await connection.execute(text(
                    "DELETE FROM calendar_shifts WHERE id = :shift_id"),
                    {"shift_id": shift_id},
                )
                assert (await connection.execute(text("""
                    SELECT shift_id FROM institution_period_config WHERE id = :id
                """), {"id": period_config_id})).scalar_one() == code

            with pytest.raises(IntegrityError) as delete_global_owner:
                async with engine.begin() as connection:
                    await connection.execute(text(
                        "DELETE FROM calendar_shifts WHERE id = :shift_id"),
                        {"shift_id": global_shift_id},
                    )
            assert getattr(delete_global_owner.value.orig, "sqlstate", None) == "23503"

            async with engine.connect() as connection:
                names = set((await connection.execute(text("SELECT indexname FROM pg_indexes WHERE indexname IN ('uq_academic_years_tenant_scope','uq_current_academic_period_tenant_scope','uq_branches_tenant_scope')"))).scalars().all())
                assert len(names) == 3
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar() == head
                assert (await connection.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name='sections' AND column_name='whatsapp_chat_id'"))).first()
                assert (await connection.execute(text("SELECT to_regclass('public.timetable_change_sets')"))).scalar() == "timetable_change_sets"
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prior_overrides)
        await engine.dispose()
