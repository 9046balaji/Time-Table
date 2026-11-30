"""Migration and narrow RLS enumerator verification on routed disposable PostgreSQL only."""
import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import settings

pytestmark = [pytest.mark.no_db, pytest.mark.asyncio, pytest.mark.skipif(
    not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"
)]


async def test_scheduled_report_migration_and_enumerator_work_under_application_role(monkeypatch):
    url = os.environ["MASTER_TEST_POSTGRES_URL"]
    parsed = make_url(url)
    assert (parsed.host in {"127.0.0.1", "localhost"} and parsed.port == 15433
            and parsed.database == "master_test" and parsed.username == "codex"), "Only routed disposable PostgreSQL is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    # Verify the scheduled-report migration and its immediately chained what-if
    # migration; stop before unrelated later revisions.
    await asyncio.to_thread(command.upgrade, config, "20261129_whatif_run")

    admin = create_async_engine(url)
    try:
        async with admin.connect() as conn:
            metadata = (await conn.execute(text("""
                SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner)
                FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = current_schema() AND p.proname = 'poll_due_analytics_report_tenants'
            """))).one()
            assert metadata.prosecdef is True
            assert any("row_security=off" in setting for setting in metadata.proconfig or [])
            assert "search_path=pg_catalog, public" in (metadata.proconfig or [])
            what_if_security = (await conn.execute(text("""
                SELECT c.relrowsecurity, c.relforcerowsecurity,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'SELECT') AS can_select,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'INSERT') AS can_insert,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'UPDATE') AS can_update,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'DELETE') AS can_delete,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'TRUNCATE') AS can_truncate
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = 'what_if_scenario_evidence'
            """))).one()
            assert what_if_security.relrowsecurity and what_if_security.relforcerowsecurity
            assert what_if_security.can_select and what_if_security.can_insert
            assert not what_if_security.can_update and not what_if_security.can_delete and not what_if_security.can_truncate
            trigger_count = (await conn.execute(text("""
                SELECT count(*) FROM pg_trigger t
                JOIN pg_class c ON c.oid = t.tgrelid
                WHERE c.relname = 'what_if_scenario_evidence' AND NOT t.tgisinternal
                  AND t.tgname IN ('what_if_evidence_immutable', 'what_if_evidence_no_truncate')
            """))).scalar_one()
            assert trigger_count == 2
        restricted = create_async_engine(parsed.set(username="timetable_app"))
        try:
            async with restricted.connect() as conn:
                # The app may observe tenant identifiers only through this bounded
                # function; FORCE RLS remains enabled on both report tables.
                ids = (await conn.execute(text("SELECT institution_id FROM poll_due_analytics_report_tenants()"))).scalars().all()
                assert len(ids) <= 500
                states = (await conn.execute(text("""
                    SELECT relname, relrowsecurity, relforcerowsecurity
                    FROM pg_class WHERE relname IN ('analytics_report_schedules', 'analytics_report_deliveries')
                """))).all()
                assert len(states) == 2 and all(row.relrowsecurity and row.relforcerowsecurity for row in states)
        finally:
            await restricted.dispose()
    finally:
        await admin.dispose()
