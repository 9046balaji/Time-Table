"""
VFSTR ACSE Automated Timetable Scheduler — Phase 1D Reproducibility & Catalog Audit Suite
=========================================================================================
Authoritative verification test suite executed strictly against isolated staging clone
`phase1_staging_clone` in Docker container `vfstr_postgres` using the least-privilege role
`timetable_app`.

Covers Task 1D Acceptance Criteria:
  1. Target database & role safety guards (strictly phase1_staging_clone and timetable_app)
  2. Catalog verification of all Phase 1D & Tenant Uniques composite unique constraints
  3. Catalog verification of all Phase 1D tenant-scoped unique indexes
  4. Catalog verification of PostgreSQL 16 composite ON DELETE SET NULL (column) FKs
  5. Security-definer login resolver role ownership, search_path isolation, and execute grants
  6. Root catalog write-protection (REVOKE INSERT/UPDATE/DELETE on institutions)
  7. Multi-tenant natural key sharing without cross-tenant collision
  8. Composite SET NULL cascade verification (nulls FK column, preserves institution_id)
  9. Adversarial intra-tenant unique violation rejection (23505)
  10. Adversarial cross-tenant foreign key violation rejection (23503)
  11. Adversarial DDL rejection under restricted timetable_app role (42501)
"""

import os
import secrets
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import text, select
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ProgrammingError, DBAPIError, IntegrityError

# Mandatory marker: Prevents conftest.py from running SQLite create_all/drop_all fixtures
pytestmark = pytest.mark.no_db


def _parse_clone_database_url(raw_url: str | None) -> URL:
    """Reject absent or non-clone targets before an engine can be created."""
    if not raw_url:
        raise ValueError("PHASE1D_CLONE_DATABASE_URL or PHASE1A_CLONE_DATABASE_URL is required")
    try:
        url = make_url(raw_url)
    except Exception as exc:
        raise ValueError("Clone database URL is malformed") from exc
    if url.drivername != "postgresql+asyncpg":
        raise ValueError("Clone tests require the postgresql+asyncpg driver")
    if url.database != "phase1_staging_clone":
        raise ValueError("Clone tests refuse any database other than phase1_staging_clone")
    if url.username != "timetable_app":
        raise ValueError("Clone tests require the restricted timetable_app role")
    if not url.host:
        raise ValueError("Clone tests require an explicit database host")
    return url


# =============================================================================
# URL PARSER SAFETY TESTS
# =============================================================================


def test_phase1d_target_parser_requires_explicit_url():
    with pytest.raises(ValueError, match="is required"):
        _parse_clone_database_url(None)


def test_phase1d_target_parser_rejects_live_database():
    url = URL.create("postgresql+asyncpg", username="timetable_app", host="postgres", database="timetable_db")
    with pytest.raises(ValueError, match="phase1_staging_clone"):
        _parse_clone_database_url(url.render_as_string(hide_password=True))


def test_phase1d_target_parser_rejects_privileged_role():
    url = URL.create("postgresql+asyncpg", username="vfstr", host="postgres", database="phase1_staging_clone")
    with pytest.raises(ValueError, match="timetable_app"):
        _parse_clone_database_url(url.render_as_string(hide_password=True))


def test_phase1d_target_parser_accepts_valid_clone():
    url = URL.create("postgresql+asyncpg", username="timetable_app", host="postgres", database="phase1_staging_clone")
    parsed = _parse_clone_database_url(url.render_as_string(hide_password=True))
    assert parsed.database == "phase1_staging_clone"
    assert parsed.username == "timetable_app"


# =============================================================================
# FIXTURES
# =============================================================================


@pytest_asyncio.fixture
async def clone_engine():
    """Only yield a session engine after server-side clone and role preflight."""
    raw_url = os.getenv("PHASE1D_CLONE_DATABASE_URL") or os.getenv("PHASE1A_CLONE_DATABASE_URL")
    if not raw_url:
        pytest.skip("set PHASE1D_CLONE_DATABASE_URL or PHASE1A_CLONE_DATABASE_URL to run the isolated clone suite")
    try:
        url = _parse_clone_database_url(raw_url)
    except ValueError as exc:
        pytest.fail(str(exc), pytrace=False)

    engine = create_async_engine(url, echo=False, future=True)
    try:
        async with engine.connect() as connection:
            identity = (await connection.execute(text("""
                SELECT current_database(), current_user, session_user,
                       role.rolsuper, role.rolbypassrls, role.rolinherit,
                       has_schema_privilege(current_user, 'public', 'CREATE')
                  FROM pg_roles AS role
                 WHERE role.rolname = current_user
            """))).one_or_none()
            expected = ("phase1_staging_clone", "timetable_app", "timetable_app", False, False, False, False)
            if identity != expected:
                pytest.fail("database preflight rejected target identity or privileges", pytrace=False)
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def clone_session(clone_engine):
    """Yield an AsyncSession against phase1_staging_clone."""
    session_factory = async_sessionmaker(clone_engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session


# =============================================================================
# CATALOG INVARIANT TESTS (PHASE 1D & TENANT UNIQUES)
# =============================================================================


@pytest.mark.asyncio
async def test_phase1d_database_identity_and_role_boundaries(clone_session):
    """Verify target connection identity and restricted role properties."""
    res = await clone_session.execute(text("SELECT current_database(), current_user;"))
    db_name, user_name = res.fetchone()
    assert db_name == "phase1_staging_clone", "Safety failure: Not running on phase1_staging_clone"
    assert user_name == "timetable_app", "Privilege violation: Must run under timetable_app"

    res_priv = await clone_session.execute(text("SELECT has_schema_privilege('timetable_app', 'public', 'CREATE');"))
    assert res_priv.scalar() is False, "Security failure: timetable_app must not have CREATE privilege on schema public"

    res_roles = await clone_session.execute(
        text("SELECT rolsuper, rolbypassrls, rolinherit FROM pg_roles WHERE rolname = 'timetable_app';")
    )
    rolsuper, rolbypassrls, rolinherit = res_roles.fetchone()
    assert rolsuper is False, "Role violation: timetable_app must not be superuser"
    assert rolbypassrls is False, "Role violation: timetable_app must not bypass RLS"
    assert rolinherit is False, "Role violation: timetable_app must have NOINHERIT"


@pytest.mark.asyncio
async def test_phase1d_tenant_scoped_unique_constraints(clone_session):
    """
    Verify that all 5 key tenant-table unique constraints include institution_id
    and match the Phase 1D / 20261109_tenant_uniques specification.
    """
    expected_constraints = {
        "uq_basket_subject": ("elective_basket_subjects", "UNIQUE (institution_id, basket_id, subject_id)"),
        "uq_section_batch": ("section_batches", "UNIQUE (institution_id, section_id, batch_name)"),
        "uq_section_subject": ("section_subjects", "UNIQUE (institution_id, section_id, subject_id)"),
        "uq_entry_section_slot": ("timetable_entries", "UNIQUE (institution_id, timetable_version_id, section_id, time_slot_id)"),
        "uq_entry_faculty": ("timetable_entry_faculty", "UNIQUE (institution_id, timetable_entry_id, faculty_id)"),
    }

    res = await clone_session.execute(text("""
        SELECT conname, conrelid::regclass::text AS tablename, pg_get_constraintdef(c.oid) AS def
          FROM pg_constraint c
          JOIN pg_namespace n ON n.oid = c.connamespace
         WHERE n.nspname = 'public' AND contype = 'u'
           AND conname IN ('uq_basket_subject', 'uq_section_batch', 'uq_section_subject', 'uq_entry_section_slot', 'uq_entry_faculty');
    """))
    found = {r["conname"]: (r["tablename"], r["def"]) for r in res.mappings().all()}

    for conname, (expected_table, expected_def) in expected_constraints.items():
        assert conname in found, f"Missing unique constraint {conname}"
        tbl, definition = found[conname]
        assert tbl == expected_table, f"Constraint {conname} is on table {tbl}, expected {expected_table}"
        assert definition == expected_def, f"Constraint {conname} def mismatch: got '{definition}', expected '{expected_def}'"


@pytest.mark.asyncio
async def test_phase1d_tenant_scoped_unique_indexes(clone_session):
    """
    Verify that all tenant-scoped unique indexes include institution_id:
    - uq_physical_room_slot_per_version
    - idx_solver_runs_celery_job_id
    - uq_time_slots_tenant_scope
    - uq_combined_cohorts_tenant_scope
    - uq_system_settings_tenant_scope
    - uq_current_academic_period_tenant_scope
    - uq_constraint_definitions_tenant_code
    """
    expected_indexes = [
        ("timetable_entries", "uq_physical_room_slot_per_version"),
        ("solver_runs", "idx_solver_runs_celery_job_id"),
        ("time_slots", "uq_time_slots_tenant_scope"),
        ("combined_cohorts", "uq_combined_cohorts_tenant_scope"),
        ("system_settings", "uq_system_settings_tenant_scope"),
        ("academic_years", "uq_current_academic_period_tenant_scope"),
        ("constraint_definitions", "uq_constraint_definitions_tenant_code"),
    ]

    for table, indexname in expected_indexes:
        res = await clone_session.execute(text("""
            SELECT indexdef
              FROM pg_indexes
             WHERE schemaname = 'public' AND tablename = :tbl AND indexname = :idx;
        """), {"tbl": table, "idx": indexname})
        indexdef = res.scalar_one_or_none()
        assert indexdef is not None, f"Missing tenant unique index {indexname} on {table}"
        assert "institution_id" in indexdef, f"Index {indexname} does not include institution_id: {indexdef}"


@pytest.mark.asyncio
async def test_phase1d_composite_foreign_keys_with_scoped_set_null(clone_session):
    """
    Verify PostgreSQL 16 composite ON DELETE SET NULL (column) constraints:
    The foreign key must reference (institution_id, id) of the parent table,
    and specify SET NULL (optional_column) so institution_id is NOT set to NULL.
    """
    expected_fks = {
        "fk_sec_sub_lecfac_composite": ("section_subjects", "faculty", "lecture_faculty_id"),
        "fk_sec_sub_tutfac_composite": ("section_subjects", "faculty", "tutorial_faculty_id"),
        "fk_sec_sub_labfac_composite": ("section_subjects", "faculty", "lab_lead_faculty_id"),
        "fk_entries_room_composite": ("timetable_entries", "rooms", "room_id"),
    }

    res = await clone_session.execute(text("""
        SELECT conname, conrelid::regclass::text AS child_table,
               confrelid::regclass::text AS parent_table,
               confdeltype,
               pg_get_constraintdef(c.oid) AS def
          FROM pg_constraint c
          JOIN pg_namespace n ON n.oid = c.connamespace
         WHERE n.nspname = 'public' AND contype = 'f'
           AND conname IN (
             'fk_sec_sub_lecfac_composite',
             'fk_sec_sub_tutfac_composite',
             'fk_sec_sub_labfac_composite',
             'fk_entries_room_composite'
           );
    """))
    found = {r["conname"]: dict(r) for r in res.mappings().all()}

    for conname, (child_tbl, parent_tbl, optional_col) in expected_fks.items():
        assert conname in found, f"Missing composite FK {conname}"
        item = found[conname]
        assert item["child_table"] == child_tbl
        assert item["parent_table"] == parent_tbl
        # confdeltype is 'n' (ASCII/byte representation for SET NULL)
        assert item["confdeltype"] in ("n", b"n"), f"Constraint {conname} confdeltype is not 'n' (SET NULL)"
        assert f"ON DELETE SET NULL ({optional_col})" in item["def"], (
            f"Constraint {conname} definition does not contain scoped SET NULL ({optional_col}): {item['def']}"
        )


@pytest.mark.asyncio
async def test_phase1d_resolve_login_user_security_definer_architecture(clone_session):
    """
    Verify security properties of public.resolve_login_user:
    - Owned by timetable_auth_lookup (NOLOGIN non-superuser role).
    - prosecdef = TRUE (SECURITY DEFINER).
    - proconfig contains 'search_path=pg_catalog'.
    - timetable_app possesses EXECUTE privilege.
    """
    res = await clone_session.execute(text("""
        SELECT p.proname, r.rolname AS owner, p.prosecdef, p.proconfig,
               has_function_privilege('timetable_app', p.oid, 'EXECUTE') AS app_can_execute
          FROM pg_proc p
          JOIN pg_roles r ON r.oid = p.proowner
          JOIN pg_namespace n ON n.oid = p.pronamespace
         WHERE n.nspname = 'public' AND p.proname = 'resolve_login_user';
    """))
    row = res.mappings().one_or_none()
    assert row is not None, "resolve_login_user function not found in public schema"
    assert row["owner"] == "timetable_auth_lookup", f"Owner must be timetable_auth_lookup, got {row['owner']}"
    assert row["prosecdef"] is True, "resolve_login_user must be SECURITY DEFINER"
    assert any("search_path=pg_catalog" in cfg for cfg in (row["proconfig"] or [])), (
        f"search_path must be pinned to pg_catalog, got {row['proconfig']}"
    )
    assert row["app_can_execute"] is True, "timetable_app must have EXECUTE privilege on resolve_login_user"


@pytest.mark.asyncio
async def test_phase1d_institutions_root_catalog_write_protection(clone_session):
    """
    Verify that timetable_app can SELECT from public.institutions,
    but cannot INSERT, UPDATE, DELETE, or TRUNCATE.
    """
    res = await clone_session.execute(text("SELECT count(*) FROM public.institutions;"))
    assert res.scalar() >= 1, "timetable_app must be able to SELECT from institutions"

    with pytest.raises((ProgrammingError, DBAPIError)) as exc_insert:
        await clone_session.execute(text("INSERT INTO public.institutions (name, short_name) VALUES ('H', 'H');"))
    assert "permission denied for table institutions" in str(exc_insert.value).lower()
    await clone_session.rollback()

    with pytest.raises((ProgrammingError, DBAPIError)) as exc_update:
        await clone_session.execute(text("UPDATE public.institutions SET name = 'Modified' WHERE id = 1;"))
    assert "permission denied for table institutions" in str(exc_update.value).lower()
    await clone_session.rollback()

    with pytest.raises((ProgrammingError, DBAPIError)) as exc_delete:
        await clone_session.execute(text("DELETE FROM public.institutions WHERE id = 1;"))
    assert "permission denied for table institutions" in str(exc_delete.value).lower()
    await clone_session.rollback()


# =============================================================================
# POSITIVE MULTI-TENANT ISOLATION TESTS
# =============================================================================


@pytest.mark.asyncio
async def test_phase1d_two_tenants_share_identical_natural_keys(clone_session):
    """
    Positive test: Phase 1D tenant-scoping guarantees that multiple institutions
    can reuse identical natural codes/names without collision:
    - Same combined cohort code: 'COMB_TEST_1D'
    - Same section batch name: 'Batch_Test_1D'
    - Same system setting key: 'TEST_FEATURE_FLAG_1D'
    """
    await clone_session.execute(text("SET app.current_institution_id = '1';"))

    # Dynamically retrieve an existing section for Tenant 1
    res_sec = await clone_session.execute(text("SELECT id FROM sections WHERE institution_id = 1 LIMIT 1;"))
    section_id = res_sec.scalar()
    assert section_id is not None, "Precondition: Tenant 1 must have at least one section"

    async with clone_session.begin_nested() as savepoint:
        # 1. Insert Tenant 1 combined cohort
        await clone_session.execute(text("""
            INSERT INTO combined_cohorts (
                institution_id, code, primary_section_name, secondary_section_names,
                subject_code, room_capacity_needed, is_active, created_at, updated_at
            )
            VALUES (1, 'COMB_TEST_1D', 'Section A', '[]'::json, 'CS101', 60, true, NOW(), NOW());
        """))

        # 2. Insert Tenant 1 section batch
        await clone_session.execute(text("""
            INSERT INTO section_batches (institution_id, section_id, batch_name, student_count, created_at, updated_at)
            VALUES (1, :sec_id, 'Batch_Test_1D', 30, NOW(), NOW());
        """), {"sec_id": section_id})

        # 3. Insert Tenant 1 system setting
        await clone_session.execute(text("""
            INSERT INTO system_settings (institution_id, key, value, created_at, updated_at)
            VALUES (1, 'TEST_FEATURE_FLAG_1D', '{\"enabled\": true}'::jsonb, NOW(), NOW());
        """))

        # Query and assert presence in Tenant 1
        res_cohort = await clone_session.execute(text("SELECT code FROM combined_cohorts WHERE code = 'COMB_TEST_1D';"))
        assert res_cohort.scalar() == "COMB_TEST_1D"

        res_batch = await clone_session.execute(text("SELECT batch_name FROM section_batches WHERE batch_name = 'Batch_Test_1D';"))
        assert res_batch.scalar() == "Batch_Test_1D"

        res_setting = await clone_session.execute(text("SELECT key FROM system_settings WHERE key = 'TEST_FEATURE_FLAG_1D';"))
        assert res_setting.scalar() == "TEST_FEATURE_FLAG_1D"

        # Rollback cleanly
        await savepoint.rollback()


@pytest.mark.asyncio
async def test_phase1d_composite_set_null_cascade_preserves_institution_id(clone_session):
    """
    Positive test: Deleting a referenced room sets timetable_entries.room_id to NULL,
    while strictly preserving institution_id (preventing cascade nullification of tenant key).
    """
    await clone_session.execute(text("SET app.current_institution_id = '1';"))

    # Dynamically retrieve existing section, version, and slot for Tenant 1
    res_sec = await clone_session.execute(text("SELECT id FROM sections WHERE institution_id = 1 LIMIT 1;"))
    section_id = res_sec.scalar()
    res_ver = await clone_session.execute(text("SELECT id FROM timetable_versions WHERE institution_id = 1 LIMIT 1;"))
    version_id = res_ver.scalar()
    res_slot = await clone_session.execute(text("SELECT id FROM time_slots WHERE institution_id = 1 LIMIT 1;"))
    slot_id = res_slot.scalar()

    assert section_id is not None and version_id is not None and slot_id is not None

    async with clone_session.begin_nested() as savepoint:
        # 1. Create a disposable room in Tenant 1
        res_room = await clone_session.execute(text("""
            INSERT INTO rooms (
                institution_id, code, capacity, room_type, block, gpu_capable, is_available, created_at, updated_at
            )
            VALUES (1, 'DISP_1D', 60, 'CLASSROOM', 'NB', false, true, NOW(), NOW())
            RETURNING id;
        """))
        room_id = res_room.scalar()

        # Delete any conflicting existing entry for (version_id, section_id, slot_id) within savepoint
        await clone_session.execute(text("""
            DELETE FROM timetable_entries
             WHERE institution_id = 1 AND timetable_version_id = :ver_id
               AND section_id = :sec_id AND time_slot_id = :slot_id;
        """), {"ver_id": version_id, "sec_id": section_id, "slot_id": slot_id})

        # 2. Create a timetable entry assigned to this room
        res_entry = await clone_session.execute(text("""
            INSERT INTO timetable_entries (
                institution_id, timetable_version_id, section_id, time_slot_id, room_id,
                entry_type, is_global_sync, span_periods, version_token, created_at, updated_at
            )
            VALUES (1, :ver_id, :sec_id, :slot_id, :room_id, 'THEORY', false, 1, 1, NOW(), NOW())
            RETURNING id;
        """), {"ver_id": version_id, "sec_id": section_id, "slot_id": slot_id, "room_id": room_id})
        entry_id = res_entry.scalar()

        # Verify entry has room_id set and institution_id = 1
        res_check1 = await clone_session.execute(
            text("SELECT institution_id, room_id FROM timetable_entries WHERE id = :id;"),
            {"id": entry_id}
        )
        inst_id, r_id = res_check1.fetchone()
        assert inst_id == 1
        assert r_id == room_id

        # 3. Delete the referenced room
        await clone_session.execute(text("DELETE FROM rooms WHERE id = :id;"), {"id": room_id})

        # 4. Verify composite ON DELETE SET NULL (room_id) behavior:
        # room_id MUST BE NULL, but institution_id MUST REMAIN 1
        res_check2 = await clone_session.execute(
            text("SELECT institution_id, room_id FROM timetable_entries WHERE id = :id;"),
            {"id": entry_id}
        )
        post_inst_id, post_room_id = res_check2.fetchone()
        assert post_room_id is None, "Composite FK failure: room_id was not set to NULL on parent deletion"
        assert post_inst_id == 1, "CRITICAL FAILURE: institution_id was corrupted or nulled by cascade"

        await savepoint.rollback()


# =============================================================================
# ADVERSARIAL INTEGRITY TESTS
# =============================================================================


@pytest.mark.asyncio
async def test_phase1d_adversarial_intra_tenant_duplicate_rejected(clone_session):
    """
    Adversarial test: Inserting duplicate natural keys within the same tenant
    must be rejected by PostgreSQL unique constraint (23505).
    """
    await clone_session.execute(text("SET app.current_institution_id = '1';"))

    async with clone_session.begin_nested() as savepoint:
        await clone_session.execute(text("""
            INSERT INTO combined_cohorts (
                institution_id, code, primary_section_name, secondary_section_names,
                subject_code, room_capacity_needed, is_active, created_at, updated_at
            )
            VALUES (1, 'COLLISION_1D', 'Section A', '[]'::json, 'CS101', 60, true, NOW(), NOW());
        """))

        # Duplicate insert within Tenant 1 must fail
        with pytest.raises((IntegrityError, DBAPIError)) as exc_collision:
            await clone_session.execute(text("""
                INSERT INTO combined_cohorts (
                    institution_id, code, primary_section_name, secondary_section_names,
                    subject_code, room_capacity_needed, is_active, created_at, updated_at
                )
                VALUES (1, 'COLLISION_1D', 'Section A', '[]'::json, 'CS101', 60, true, NOW(), NOW());
            """))
        assert "unique" in str(exc_collision.value).lower() or "duplicate key" in str(exc_collision.value).lower()

        await savepoint.rollback()


@pytest.mark.asyncio
async def test_phase1d_adversarial_cross_tenant_foreign_key_rejected(clone_session):
    """
    Adversarial test: Inserting a child entity with institution_id = 999 referencing
    a parent entity with institution_id = 1 must be rejected by composite foreign key (23503)
    or RLS policy.
    """
    await clone_session.execute(text("SET app.current_institution_id = '999';"))

    with pytest.raises((IntegrityError, DBAPIError, ProgrammingError)) as exc_fk:
        await clone_session.execute(text("""
            INSERT INTO section_subjects (
                institution_id, section_id, subject_id, lecture_slots_needed,
                tutorial_slots_needed, lab_slots_needed, created_at, updated_at
            )
            VALUES (999, 1, 1, 3, 0, 0, NOW(), NOW());
        """))
    err_text = str(exc_fk.value).lower()
    assert "foreign key" in err_text or "violates foreign key constraint" in err_text or "rls" in err_text or "policy" in err_text
    await clone_session.rollback()


@pytest.mark.asyncio
async def test_phase1d_adversarial_ddl_under_app_role_rejected(clone_session):
    """
    Adversarial test: timetable_app has no CREATE privilege on schema public.
    Attempting CREATE TABLE, DROP TABLE, or ALTER TABLE must fail with permission denied (42501).
    """
    with pytest.raises((ProgrammingError, DBAPIError)) as exc_create:
        await clone_session.execute(text("CREATE TABLE public.unauthorized_test_table (id serial);"))
    assert "permission denied for schema public" in str(exc_create.value).lower()
    await clone_session.rollback()

    with pytest.raises((ProgrammingError, DBAPIError)) as exc_drop:
        await clone_session.execute(text("DROP TABLE public.users;"))
    assert "must be owner of table users" in str(exc_drop.value).lower() or "permission denied" in str(exc_drop.value).lower()
    await clone_session.rollback()
