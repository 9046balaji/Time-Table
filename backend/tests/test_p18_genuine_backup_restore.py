"""P18 genuine PostgreSQL backup/restore check using isolated temporary names.

The source database is read only. Every destination name is unique to this test,
and cleanup only removes a destination database after this test created it.
"""
import subprocess
import time
import uuid
import pytest


def restored_service_probe(database_name: str) -> str:
    """Build an app-service probe constrained to this drill's unique restore."""
    if not database_name.startswith("timetable_p18_restore_") or not database_name.removeprefix("timetable_p18_restore_").isalnum():
        raise ValueError("Refusing probe outside an owned restore database")
    return f'''
import asyncio, json
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from app.core.config import settings
from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
from app.services.timetable_service import TimetableService
from app.core.redis_cache import RedisCacheManager

async def main():
    # The restored database must not populate the live Redis namespace.
    async def no_cache(*args, **kwargs):
        return None
    RedisCacheManager.get_version_timetable = no_cache
    RedisCacheManager.set_version_timetable = no_cache
    url = make_url(settings.DATABASE_URL).set(drivername="postgresql+asyncpg", host="vfstr_postgres", port=5432, database={database_name!r})
    engine = create_async_engine(url, connect_args={{"server_settings": {{"default_transaction_read_only": "on"}}}})
    token = set_current_institution_id(1)
    try:
        async with async_sessionmaker(engine)() as session:
            session.info["institution_id"] = 1
            await session.execute(text("SELECT set_config('app.current_institution_id', '1', true)"))
            assert await session.scalar(text("SELECT current_database()")) == {database_name!r}
            result = await TimetableService.get_version_timetable(session, version_id=262, section_name="ALL", bypass_cache=True)
            assert int(result["version_id"]) == 262, result.get("version_id")
            assert len(result["entries"]) == 1618, len(result["entries"])
            print(json.dumps({{"service_readback": "PASS", "entries": len(result["entries"])}}))
    finally:
        reset_current_institution_id(token)
        await engine.dispose()
asyncio.run(main())
'''


def _is_postgres_container_running() -> bool:
    try:
        res = subprocess.run(
            ["docker", "inspect", "--format", "{{.State.Running}}", "vfstr_postgres"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return res.returncode == 0 and res.stdout.strip() == "true"
    except Exception:
        return False


@pytest.mark.skipif(
    not _is_postgres_container_running(),
    reason="vfstr_postgres Docker container must be running for genuine backup/restore test",
)
def test_genuine_pg_dump_and_pg_restore():
    """Dump live PostgreSQL, restore into an owned disposable DB, compare counts."""
    run_id = uuid.uuid4().hex
    dump_path = f"/tmp/p18_test_{run_id}.dump"
    test_db = f"timetable_p18_restore_{run_id}"
    dump_path_owned = False
    test_db_created = False

    try:
        # Avoid overwriting any pre-existing file, even in the astronomically
        # unlikely event of a generated-name collision.
        path_check = subprocess.run(
            ["docker", "exec", "vfstr_postgres", "test", "!", "-e", dump_path],
            capture_output=True, text=True, timeout=5,
        )
        assert path_check.returncode == 0, (
            f"Generated backup path already exists or could not be checked: {dump_path}; "
            f"{path_check.stderr}"
        )
        dump_path_owned = True

        # Step 1: Execute pg_dump
        dump_cmd = [
            "docker", "exec", "vfstr_postgres",
            "pg_dump", "-U", "vfstr", "-F", "c", "-f", dump_path, "timetable_db"
        ]
        dump_res = subprocess.run(dump_cmd, capture_output=True, text=True, timeout=60)
        assert dump_res.returncode == 0, f"pg_dump failed: {dump_res.stderr}"

        # Step 2: Create temporary restore database
        create_cmd = ["docker", "exec", "vfstr_postgres", "createdb", "-U", "vfstr", test_db]
        create_res = subprocess.run(create_cmd, capture_output=True, text=True, timeout=15)
        assert create_res.returncode == 0, f"createdb failed: {create_res.stderr}"
        test_db_created = True

        # This measures restore-command duration only, not end-to-end RTO.
        # RPO requires backup age and a recovery-point/data-loss measurement.
        restore_start = time.monotonic()
        restore_cmd = [
            "docker", "exec", "vfstr_postgres",
            "pg_restore", "-U", "vfstr", "-d", test_db, "--no-owner", "--role=vfstr",
            "--exit-on-error", dump_path,
        ]
        restore_res = subprocess.run(restore_cmd, capture_output=True, text=True, timeout=60)
        restore_duration_seconds = time.monotonic() - restore_start
        assert restore_res.returncode == 0, (
            f"pg_restore failed with exit code {restore_res.returncode}: "
            f"{restore_res.stderr}"
        )
        assert restore_duration_seconds < 45.0, f"Restore command exceeded test budget: {restore_duration_seconds:.2f}s >= 45s"

        # Step 4: Compare row counts across critical tables
        tables = [
            "sections",
            "faculty",
            "subjects",
            "section_subjects",
            "academic_years",
            "combined_cohorts",
            "timetable_versions",
            "timetable_entries",
            "timetable_entry_faculty",
            "solve_jobs",
            "solver_runs",
        ]
        for tbl in tables:
            q = f"SELECT count(*) FROM {tbl};"
            cnt_prod_res = subprocess.run(
                ["docker", "exec", "vfstr_postgres", "psql", "-U", "vfstr", "-d", "timetable_db", "-t", "-c", q],
                capture_output=True, text=True, timeout=10,
            )
            cnt_rest_res = subprocess.run(
                ["docker", "exec", "vfstr_postgres", "psql", "-U", "vfstr", "-d", test_db, "-t", "-c", q],
                capture_output=True, text=True, timeout=10,
            )
            assert cnt_prod_res.returncode == 0
            assert cnt_rest_res.returncode == 0
            cnt_prod = int(cnt_prod_res.stdout.strip())
            cnt_rest = int(cnt_rest_res.stdout.strip())
            assert cnt_prod == cnt_rest, f"Row count mismatch for {tbl}: prod={cnt_prod}, restored={cnt_rest}"

        # Compare definitions as well as row counts. A restore that lost a
        # foreign key or an index must not be accepted merely because it has
        # the same number of rows.
        catalog_queries = {
            "constraints": "SELECT n.nspname,c.relname,k.conname,k.contype,k.condeferrable,k.condeferred,k.convalidated,k.conkey,k.confkey,k.confupdtype,k.confdeltype,k.confmatchtype,COALESCE(ref.relname,'') FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace LEFT JOIN pg_class ref ON ref.oid=k.confrelid WHERE n.nspname='public' ORDER BY 1,2,3",
            "indexes": "SELECT schemaname,tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY 1,2,3,4",
            "sequences": "SELECT schemaname,sequencename,data_type,start_value,min_value,max_value,increment_by,cycle,cache_size,last_value FROM pg_sequences WHERE schemaname='public' ORDER BY 1,2",
        }
        def _normalize_pg_indexdef(raw: str) -> str:
            import re

            def _canon_array(match: re.Match[str]) -> str:
                body = match.group(1)
                body = re.sub(r"\('([^']+)'::character varying\)::text", r"'\1'::text", body)
                body = re.sub(r"'([^']+)'::character varying", r"'\1'::text", body)
                return f"ARRAY[{body}]"

            normalized = re.sub(r"\(ARRAY\[([^\]]+)\]\)::text\[\]", _canon_array, raw)
            normalized = re.sub(r"ARRAY\[([^\]]+)\]", _canon_array, normalized)
            return normalized

        for label, query in catalog_queries.items():
            values = []
            for database in ("timetable_db", test_db):
                result = subprocess.run(
                    ["docker", "exec", "vfstr_postgres", "psql", "-X", "-v", "ON_ERROR_STOP=1", "-U", "vfstr", "-d", database, "-t", "-A", "-c", query],
                    capture_output=True, text=True, timeout=15,
                )
                assert result.returncode == 0, result.stderr
                out = result.stdout.strip()
                if label == "indexes":
                    out = _normalize_pg_indexdef(out)
                values.append(out)
            assert values[0] == values[1], f"Restored {label} differ from source"

        # Step 5: SQL readback, followed by the actual application service.
        readback_check = subprocess.run(
            [
                "docker", "exec", "vfstr_postgres", "psql", "-U", "vfstr", "-d", test_db, "-t", "-c",
                "SELECT v.id, v.version_label, count(e.id) FROM timetable_versions v JOIN timetable_entries e ON e.timetable_version_id = v.id WHERE v.id = 262 GROUP BY v.id, v.version_label;"
            ],
            capture_output=True, text=True, timeout=10,
        )
        assert readback_check.returncode == 0, f"SQL readback failed: {readback_check.stderr}"
        readback_parts = readback_check.stdout.strip().split("|")
        assert len(readback_parts) == 3, f"Unexpected readback format: {readback_check.stdout}"
        assert readback_parts[0].strip() == "262"
        assert int(readback_parts[2].strip()) == 1618

        # Step 6: Migrate ONLY the isolated restored copy to Alembic head so working-tree ORM
        # columns (e.g. 20261226_p04_bindings) are verified against real historical data
        # without ever modifying live timetable_db.
        from sqlalchemy.engine import make_url as _make_url
        _live_url = _make_url(
            subprocess.run(
                ["docker", "exec", "vfstr_backend", "python", "-c", "from app.core.config import settings; print(settings.DATABASE_URL)"],
                capture_output=True, text=True, timeout=15, check=True,
            ).stdout.strip()
        )
        _pg_pw = subprocess.run(
            ["docker", "exec", "vfstr_postgres", "printenv", "POSTGRES_PASSWORD"],
            capture_output=True, text=True, timeout=10, check=True,
        ).stdout.strip()
        _test_mig_url = _live_url.set(
            username="postgres", password=_pg_pw, host="vfstr_postgres", port=5432, database=test_db
        ).render_as_string(hide_password=False)
        mig_res = subprocess.run(
            ["docker", "exec", "-e", f"DATABASE_URL={_test_mig_url}", "-w", "/app", "vfstr_backend", "alembic", "upgrade", "head"],
            capture_output=True, text=True, timeout=120,
        )
        assert mig_res.returncode == 0, f"Isolated restore migration failed: {mig_res.stderr or mig_res.stdout}"

        app_readback = subprocess.run(
            ["docker", "exec", "vfstr_backend", "python", "-c", restored_service_probe(test_db)],
            capture_output=True, text=True, timeout=45,
        )
        assert app_readback.returncode == 0, f"Restored application-service readback failed: {app_readback.stderr}"
        assert '"service_readback": "PASS"' in app_readback.stdout


    finally:
        # Delete only the unique resources this invocation owns. In particular,
        # never drop a database whose createdb command did not succeed.
        if test_db_created:
            subprocess.run(
                ["docker", "exec", "vfstr_postgres", "dropdb", "-U", "vfstr", test_db],
                capture_output=True, text=True, timeout=15,
            )
        if dump_path_owned:
            subprocess.run(
                ["docker", "exec", "vfstr_postgres", "rm", "-f", dump_path],
                capture_output=True, text=True, timeout=10,
            )
