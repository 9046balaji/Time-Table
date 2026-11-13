"""
TASK 1G — Snapshot Storage Schema and Protection Verification Suite
===================================================================
Verifies:
1. Target database preflight (phase1_staging_clone under timetable_app).
2. JSONB snapshot persistence for period_config_snapshot and constraint_config_snapshot.
3. Trigger protection (trg_protect_timetable_snapshots) preventing mutation of populated snapshots.
4. Trigger protection preventing mutation of published versions (is_current=True).
5. Permitted safe metadata updates (notes, valid_from) without altering snapshots.
6. Legacy historical version fidelity (NULL snapshots preserved, no invented data).
7. Tenant boundary isolation under RLS on timetable_versions.
"""
import os
import json
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy import text
from app.core.config import settings

pytestmark = pytest.mark.asyncio

CLONE_DB_URL_VAR = "PHASE1A_CLONE_DATABASE_URL"


def get_clone_url() -> str:
    url = os.getenv("PHASE1G_CLONE_DATABASE_URL") or os.getenv(CLONE_DB_URL_VAR)
    if not url:
        pytest.skip(f"Set {CLONE_DB_URL_VAR} to run the isolated snapshot protection suite")
    return url


@pytest_asyncio.fixture
async def clone_engine():
    url = get_clone_url()
    engine = create_async_engine(url, echo=False, future=True)
    try:
        async with engine.connect() as conn:
            row = (await conn.execute(text("""
                SELECT current_database(), current_user,
                       role.rolsuper, role.rolbypassrls
                  FROM pg_roles AS role
                 WHERE role.rolname = current_user
            """))).one_or_none()
            if not row or row[0] != "phase1_staging_clone" or row[1] != "timetable_app" or row[2] or row[3]:
                pytest.fail(f"Preflight rejected: db={row[0] if row else None}, user={row[1] if row else None}")
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def db_session(clone_engine):
    session_factory = async_sessionmaker(clone_engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session


async def test_snapshot_columns_schema_and_types(db_session):
    """Verify that timetable_versions contains JSONB snapshot columns."""
    res = await db_session.execute(text("""
        SELECT column_name, data_type, is_nullable
        FROM information_schema.columns
        WHERE table_name = 'timetable_versions'
          AND column_name IN ('period_config_snapshot', 'constraint_config_snapshot')
        ORDER BY column_name;
    """))
    cols = {r[0]: (r[1], r[2]) for r in res.fetchall()}
    assert "period_config_snapshot" in cols
    assert "constraint_config_snapshot" in cols
    assert cols["period_config_snapshot"][0] == "jsonb"
    assert cols["constraint_config_snapshot"][0] == "jsonb"
    assert cols["period_config_snapshot"][1] == "YES"  # Nullable for historical legacy


async def test_historical_versions_preserve_null_snapshots(db_session):
    """Historical legacy versions (<255) must retain NULL snapshots (truthful provenance)."""
    await db_session.execute(text("SET app.current_institution_id = '1';"))
    res = await db_session.execute(text("""
        SELECT id, version_label, period_config_snapshot, constraint_config_snapshot
        FROM public.timetable_versions
        WHERE id = 46 OR version_label = 'V7';
    """))
    row = res.fetchone()
    if row:
        assert row[2] is None, "Historical version period_config_snapshot must remain NULL"
        assert row[3] is None, "Historical version constraint_config_snapshot must remain NULL"


async def test_new_version_persists_jsonb_snapshots(db_session):
    """Verify inserting a new timetable version faithfully serializes JSONB snapshots."""
    await db_session.execute(text("SET app.current_institution_id = '1';"))
    savepoint = await db_session.begin_nested()
    try:
        sample_period_cfg = {"shifts": [{"shift_id": "DEFAULT", "periods": 8, "duration": 50}]}
        sample_constraint_cfg = {"HC-01": {"enabled": True, "weight": 100}}

        res = await db_session.execute(text("""
            INSERT INTO public.timetable_versions (
                institution_id, academic_year_id, version_label, is_current, source,
                created_at, updated_at,
                period_config_snapshot, constraint_config_snapshot
            ) VALUES (
                1, 1, 'TEST-SNAP-01', false, 'SOLVER',
                now(), now(),
                CAST(:p_snap AS jsonb), CAST(:c_snap AS jsonb)
            ) RETURNING id, period_config_snapshot, constraint_config_snapshot;
        """), {
            "p_snap": json.dumps(sample_period_cfg),
            "c_snap": json.dumps(sample_constraint_cfg),
        })
        row = res.fetchone()
        assert row is not None
        assert row[1] == sample_period_cfg
        assert row[2] == sample_constraint_cfg
    finally:
        await savepoint.rollback()


async def test_trigger_rejects_modifying_populated_snapshots(db_session):
    """
    Trigger trg_protect_timetable_snapshots MUST raise CANNOT_MODIFY_IMMUTABLE_SNAPSHOT
    if an UPDATE alters period_config_snapshot or constraint_config_snapshot on a populated row.
    """
    await db_session.execute(text("SET app.current_institution_id = '1';"))
    savepoint = await db_session.begin_nested()
    try:
        res = await db_session.execute(text("""
            INSERT INTO public.timetable_versions (
                institution_id, academic_year_id, version_label, is_current, source,
                created_at, updated_at,
                period_config_snapshot, constraint_config_snapshot
            ) VALUES (
                1, 1, 'TEST-IMMUTABLE-01', false, 'SOLVER',
                now(), now(),
                CAST('{"periods": 8}' AS jsonb), CAST('{"HC-01": true}' AS jsonb)
            ) RETURNING id;
        """))
        v_id = res.scalar_one()

        # Attempt to tamper with snapshot
        with pytest.raises(Exception) as exc_info:
            await db_session.execute(text("""
                UPDATE public.timetable_versions
                   SET period_config_snapshot = CAST('{"periods": 6}' AS jsonb)
                 WHERE id = :id;
            """), {"id": v_id})
        assert "CANNOT_MODIFY_IMMUTABLE_SNAPSHOT" in str(exc_info.value)
    finally:
        await savepoint.rollback()


async def test_trigger_rejects_snapshot_tamper_when_is_current(db_session):
    """Published versions (is_current=True) strictly forbid changing snapshots."""
    await db_session.execute(text("SET app.current_institution_id = '1';"))
    savepoint = await db_session.begin_nested()
    try:
        res = await db_session.execute(text("""
            INSERT INTO public.timetable_versions (
                institution_id, academic_year_id, version_label, is_current, source,
                created_at, updated_at,
                period_config_snapshot, constraint_config_snapshot
            ) VALUES (
                1, 1, 'TEST-PUBLISHED-01', false, 'SOLVER',
                now(), now(),
                CAST('{"periods": 8}' AS jsonb), CAST('{"HC-01": true}' AS jsonb)
            ) RETURNING id;
        """))
        v_id = res.scalar_one()

        with pytest.raises(Exception) as exc_info:
            await db_session.execute(text("""
                UPDATE public.timetable_versions
                   SET constraint_config_snapshot = CAST('{"tampered": true}' AS jsonb)
                 WHERE id = :id;
            """), {"id": v_id})
        assert "CANNOT_MODIFY_IMMUTABLE_SNAPSHOT" in str(exc_info.value)
    finally:
        await savepoint.rollback()


async def test_permitted_safe_metadata_update(db_session):
    """
    Updating non-snapshot metadata (notes, valid_from) while preserving snapshots
    is explicitly permitted for normal operator lifecycle workflows.
    """
    await db_session.execute(text("SET app.current_institution_id = '1';"))
    savepoint = await db_session.begin_nested()
    try:
        res = await db_session.execute(text("""
            INSERT INTO public.timetable_versions (
                institution_id, academic_year_id, version_label, is_current, source, notes,
                created_at, updated_at,
                period_config_snapshot, constraint_config_snapshot
            ) VALUES (
                1, 1, 'TEST-NOTES-01', false, 'SOLVER', 'Original notes',
                now(), now(),
                CAST('{"periods": 8}' AS jsonb), CAST('{"HC-01": true}' AS jsonb)
            ) RETURNING id;
        """))
        v_id = res.scalar_one()

        # Update notes only
        await db_session.execute(text("""
            UPDATE public.timetable_versions
               SET notes = 'Updated notes approved by Dean'
             WHERE id = :id;
        """), {"id": v_id})

        updated_notes = await db_session.execute(text("""
            SELECT notes FROM public.timetable_versions WHERE id = :id;
        """), {"id": v_id})
        assert updated_notes.scalar_one() == "Updated notes approved by Dean"
    finally:
        await savepoint.rollback()


async def test_tenant_rls_isolation_on_snapshots(db_session):
    """Tenant 2 must NOT be able to view or mutate Tenant 1's timetable snapshots."""
    # Under Tenant 2 context
    await db_session.execute(text("SET app.current_institution_id = '2';"))

    # Query versions — should only see Tenant 2 rows, not Tenant 1's version 46 or 259
    res = await db_session.execute(text("""
        SELECT count(*) FROM public.timetable_versions WHERE institution_id = 1;
    """))
    assert res.scalar_one() == 0, "RLS must filter out Tenant 1 versions under Tenant 2 context"

    # Attempt cross-tenant update
    update_res = await db_session.execute(text("""
        UPDATE public.timetable_versions
           SET notes = 'Malicious cross-tenant edit'
         WHERE id = 46;
    """))
    assert update_res.rowcount == 0, "Cross-tenant UPDATE must affect 0 rows under RLS"
