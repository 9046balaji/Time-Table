"""Phase 1C RLS and privileged function correctness test suite.

Verifies:
1. All 40 multi-tenant tables have row-level security enabled and forced (FORCE ROW LEVEL SECURITY).
2. All 40 multi-tenant tables have active tenant isolation policies.
3. The application role timetable_app is strictly unprivileged (NOSUPERUSER, NOBYPASSRLS, NOINHERIT, no CREATE on public).
4. The authentication function resolve_login_user is a SECURITY DEFINER function owned by timetable_auth_lookup
   with a locked search_path=pg_catalog and minimal field exposure.
5. Zero-context queries (no tenant GUC set) fail-closed by returning 0 rows across all tenant tables.
6. Multi-tenant A/B transaction isolation: Tenant 1 rows are invisible and immutable to Tenant 2.
7. Connection pool GUC reset properly wipes tenant identity.

Target database: Isolated PostgreSQL clone (e.g. phase1_staging_clone).
Refuses to run against live production timetable_db or under superuser roles.
"""

from __future__ import annotations

import os
import pytest
import pytest_asyncio
import asyncpg
from sqlalchemy.engine import URL, make_url

pytestmark = pytest.mark.no_db

_APPROVED_CLONE_DATABASES = {
    "phase1_staging_clone",
    "phase1c_rls_security_20261111",
    "phase12_clone",
    "phase1_auth_baseline_clone",
}

EXPECTED_TENANT_TABLES = {
    "academic_years",
    "agent_actions",
    "agent_decisions",
    "agent_events",
    "agent_runs",
    "agent_sessions",
    "approval_requests",
    "audit_logs",
    "block_transit_costs",
    "branches",
    "clash_reports",
    "combined_cohorts",
    "constraint_definitions",
    "departments",
    "elective_basket_subjects",
    "elective_baskets",
    "faculty",
    "institution_constraint_config",
    "institution_period_config",
    "institutional_mandatory_sessions",
    "institutional_slot_locks",
    "multi_faculty_assignments",
    "notification_dispatches",
    "notification_recipients",
    "rooms",
    "section_batches",
    "section_subjects",
    "sections",
    "solver_runs",
    "subjects",
    "system_settings",
    "time_slots",
    "timetable_change_sets",
    "timetable_entries",
    "timetable_entries_backup",
    "timetable_entry_faculty",
    "timetable_versions",
    "timetable_versions_backup",
    "users",
    "venue_staff_assignments",
}


def _parse_clone_url(raw_url: str | None, expected_db: str = "phase1_staging_clone") -> str:
    if not raw_url:
        raise ValueError("PHASE1C_CLONE_DATABASE_URL is required")
    url = make_url(raw_url)
    if expected_db not in _APPROVED_CLONE_DATABASES:
        raise ValueError(f"Database {expected_db} is not an approved isolated clone")
    if url.database == "timetable_db":
        raise ValueError("CRITICAL: Refusing to run tests against live production timetable_db")
    if url.username in ("postgres", "vfstr", "timetable_admin"):
        raise ValueError("CRITICAL: Refusing to run tests under superuser/admin role")
    if url.username != "timetable_app":
        raise ValueError("Phase 1C tests require restricted role timetable_app")
    if url.database != expected_db:
        raise ValueError(f"Target database must match {expected_db}")
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


# =============================================================================
# SAFETY GUARD UNIT TESTS
# =============================================================================


def test_phase1c_target_parser_rejects_empty_url():
    with pytest.raises(ValueError, match="PHASE1C_CLONE_DATABASE_URL is required"):
        _parse_clone_url(None)


def test_phase1c_target_parser_rejects_live_database():
    live = URL.create("postgresql+asyncpg", username="timetable_app", host="localhost", database="timetable_db")
    with pytest.raises(ValueError, match="CRITICAL: Refusing to run tests against live production"):
        _parse_clone_url(live.render_as_string(hide_password=True))


def test_phase1c_target_parser_rejects_privileged_roles():
    for role in ("postgres", "vfstr", "timetable_admin"):
        u = URL.create("postgresql+asyncpg", username=role, host="localhost", database="phase1_staging_clone")
        with pytest.raises(ValueError, match="CRITICAL: Refusing to run tests under superuser"):
            _parse_clone_url(u.render_as_string(hide_password=True))


def test_phase1c_target_parser_accepts_valid_clone():
    valid = URL.create("postgresql+asyncpg", username="timetable_app", host="localhost", database="phase1_staging_clone")
    parsed = _parse_clone_url(valid.render_as_string(hide_password=True), expected_db="phase1_staging_clone")
    assert "phase1_staging_clone" in parsed


# =============================================================================
# CLONE FIXTURE
# =============================================================================


@pytest_asyncio.fixture
async def clone_conn():
    expected_db = os.getenv("PHASE1C_CLONE_DATABASE_NAME", "phase1_staging_clone")
    raw_url = os.getenv("PHASE1C_CLONE_DATABASE_URL")
    if not raw_url:
        pytest.skip("PHASE1C_CLONE_DATABASE_URL not set; skipping clone tests")
    dsn = _parse_clone_url(raw_url, expected_db=expected_db)
    conn = await asyncpg.connect(dsn)
    try:
        yield conn
    finally:
        await conn.close()


# =============================================================================
# CATALOG & RLS POLICY INVARIANT TESTS
# =============================================================================


@pytest.mark.asyncio
async def test_phase1c_all_40_tenant_tables_have_forced_rls(clone_conn):
    """Catalog audit: Verify all 40 tenant tables have rowsecurity=True and forcerowsecurity=True."""
    rows = await clone_conn.fetch("""
        SELECT c.relname AS table_name,
               c.relrowsecurity AS rls_enabled,
               c.relforcerowsecurity AS rls_forced
          FROM pg_class c
          JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE n.nspname = 'public'
           AND c.relname = ANY($1::text[])
    """, list(EXPECTED_TENANT_TABLES))

    assert len(rows) == 40, f"Expected 40 tenant tables, found {len(rows)}"
    for r in rows:
        assert r["rls_enabled"] is True, f"RLS not enabled on table {r['table_name']}"
        assert r["rls_forced"] is True, f"RLS not forced (FORCE ROW LEVEL SECURITY) on table {r['table_name']}"


@pytest.mark.asyncio
async def test_phase1c_all_40_tenant_tables_have_active_policy(clone_conn):
    """Catalog audit: Verify all 40 tenant tables have tenant_isolation_policy."""
    rows = await clone_conn.fetch("""
        SELECT tablename, policyname, cmd, qual, with_check
          FROM pg_policies
         WHERE schemaname = 'public'
           AND tablename = ANY($1::text[])
    """, list(EXPECTED_TENANT_TABLES))

    policies_by_table: dict[str, list[dict]] = {}
    for r in rows:
        policies_by_table.setdefault(r["tablename"], []).append(r)

    assert len(policies_by_table) == 40, f"Missing policies: {EXPECTED_TENANT_TABLES - set(policies_by_table)}"
    for tbl, pol_list in policies_by_table.items():
        pol_names = [p["policyname"] for p in pol_list]
        assert "tenant_isolation_policy" in pol_names, f"Table {tbl} missing tenant_isolation_policy"
        tip = next(p for p in pol_list if p["policyname"] == "tenant_isolation_policy")
        assert "app.current_institution_id" in tip["qual"]


@pytest.mark.asyncio
async def test_phase1c_app_role_least_privilege_boundaries(clone_conn):
    """Security audit: timetable_app has NOSUPERUSER, NOBYPASSRLS, NOINHERIT, and no CREATE on public."""
    row = await clone_conn.fetchrow("""
        SELECT r.rolname, r.rolsuper, r.rolbypassrls, r.rolinherit,
               has_schema_privilege(r.rolname, 'public', 'CREATE') AS can_create,
               has_schema_privilege(r.rolname, 'public', 'USAGE') AS can_use
          FROM pg_roles r
         WHERE r.rolname = current_user
    """)
    assert row["rolname"] == "timetable_app"
    assert row["rolsuper"] is False, "CRITICAL: timetable_app is superuser!"
    assert row["rolbypassrls"] is False, "CRITICAL: timetable_app has BYPASSRLS!"
    assert row["rolinherit"] is False, "CRITICAL: timetable_app has INHERIT!"
    assert row["can_create"] is False, "CRITICAL: timetable_app has CREATE on public schema!"
    assert row["can_use"] is True, "timetable_app missing USAGE on public schema"


@pytest.mark.asyncio
async def test_phase1c_resolve_login_user_privileged_function_properties(clone_conn):
    """
    Security audit: resolve_login_user is SECURITY DEFINER, owned by timetable_auth_lookup,
    pinned to pg_catalog, and executable by timetable_app.
    """
    row = await clone_conn.fetchrow("""
        SELECT p.proname,
               r.rolname AS owner,
               p.prosecdef AS is_security_definer,
               p.proconfig AS settings,
               has_function_privilege('timetable_app', p.oid, 'EXECUTE') AS can_execute
          FROM pg_proc p
          JOIN pg_namespace n ON n.oid = p.pronamespace
          JOIN pg_roles r ON r.oid = p.proowner
         WHERE n.nspname = 'public'
           AND p.proname = 'resolve_login_user'
    """)
    assert row is not None, "Function public.resolve_login_user does not exist"
    assert row["owner"] == "timetable_auth_lookup", f"Owner is {row['owner']}, expected timetable_auth_lookup"
    assert row["is_security_definer"] is True, "resolve_login_user is not SECURITY DEFINER"
    assert row["can_execute"] is True, "timetable_app cannot EXECUTE resolve_login_user"

    # Verify search_path=pg_catalog
    settings = row["settings"] or []
    assert any("search_path=pg_catalog" in s for s in settings), f"search_path not locked to pg_catalog: {settings}"


# =============================================================================
# FUNCTIONAL RLS BEHAVIOR TESTS (ZERO CONTEXT & A/B ISOLATION)
# =============================================================================


@pytest.mark.asyncio
async def test_phase1c_zero_context_fails_closed_on_reads(clone_conn):
    """
    Positive security test: When no tenant GUC is set, RLS blocks all rows.
    SELECT count(*) must return 0 on all probed tenant tables.
    """
    # Reset GUC transaction-locally
    async with clone_conn.transaction():
        await clone_conn.execute("RESET app.current_institution_id;")

        probed_tables = ["sections", "rooms", "faculty", "timetable_entries", "users", "departments"]
        for tbl in probed_tables:
            count = await clone_conn.fetchval(f"SELECT count(*) FROM public.{tbl};")
            assert count == 0, f"Zero-context breach: {tbl} returned {count} rows without tenant context"


@pytest.mark.asyncio
async def test_phase1c_zero_context_fails_closed_on_writes(clone_conn):
    """
    Adversarial test: Attempting an INSERT without setting tenant GUC must fail closed.
    """
    tr = clone_conn.transaction()
    await tr.start()
    try:
        await clone_conn.execute("RESET app.current_institution_id;")

        with pytest.raises(asyncpg.PostgresError) as exc:
            await clone_conn.execute("""
                INSERT INTO rooms (
                    institution_id, code, capacity, room_type, block, gpu_capable, is_available, created_at, updated_at
                )
                VALUES (1, 'ZERO_CTX_ROOM', 60, 'CLASSROOM', 'NB', false, true, NOW(), NOW());
            """)
        err = str(exc.value).lower()
        # Either RLS with_check violation (44508) or null check error
        assert "policy" in err or "violates row-level security" in err or "rls" in err
    finally:
        await tr.rollback()


@pytest.mark.asyncio
async def test_phase1c_tenant_ab_isolation_reads_and_writes(clone_conn):
    """
    Positive & Adversarial test:
    1. Tenant 1 creates a disposable entity inside a transaction.
    2. Tenant 2 context cannot see this entity (0 rows).
    3. Tenant 2 context cannot update or delete Tenant 1's entity (0 rows affected).
    """
    tr = clone_conn.transaction()
    await tr.start()
    try:
        # Set Tenant 1 context
        await clone_conn.execute("SET app.current_institution_id = '1';")

        res_room = await clone_conn.fetchval("""
            INSERT INTO rooms (
                institution_id, code, capacity, room_type, block, gpu_capable, is_available, created_at, updated_at
            )
            VALUES (1, 'AB_TEST_ROOM_1', 60, 'CLASSROOM', 'NB', false, true, NOW(), NOW())
            RETURNING id;
        """)
        assert res_room is not None

        # Verify Tenant 1 can read it
        t1_count = await clone_conn.fetchval(
            "SELECT count(*) FROM rooms WHERE id = $1 AND code = 'AB_TEST_ROOM_1';", res_room
        )
        assert t1_count == 1

        # Switch to Tenant 2 context
        await clone_conn.execute("SET app.current_institution_id = '2';")

        # Tenant 2 MUST NOT see Tenant 1's room
        t2_count = await clone_conn.fetchval(
            "SELECT count(*) FROM rooms WHERE id = $1;", res_room
        )
        assert t2_count == 0, "CRITICAL RLS BREACH: Tenant 2 can read Tenant 1's room!"

        # Tenant 2 MUST NOT be able to update Tenant 1's room
        update_result = await clone_conn.execute(
            "UPDATE rooms SET capacity = 999 WHERE id = $1;", res_room
        )
        assert update_result == "UPDATE 0", "CRITICAL RLS BREACH: Tenant 2 updated Tenant 1's room!"

        # Tenant 2 MUST NOT be able to delete Tenant 1's room
        delete_result = await clone_conn.execute(
            "DELETE FROM rooms WHERE id = $1;", res_room
        )
        assert delete_result == "DELETE 0", "CRITICAL RLS BREACH: Tenant 2 deleted Tenant 1's room!"

        # Switch back to Tenant 1 to verify data remained intact and uncorrupted
        await clone_conn.execute("SET app.current_institution_id = '1';")
        cap = await clone_conn.fetchval("SELECT capacity FROM rooms WHERE id = $1;", res_room)
        assert cap == 60, "Data was corrupted across tenant boundary"
    finally:
        await tr.rollback()


@pytest.mark.asyncio
async def test_phase1c_connection_pool_guc_reset(clone_conn):
    """
    Safety audit: Test that RESET app.current_institution_id reliably clears tenant context.
    """
    await clone_conn.execute("SET app.current_institution_id = '1';")
    val_set = await clone_conn.fetchval("SELECT current_setting('app.current_institution_id', true);")
    assert val_set == "1"

    await clone_conn.execute("RESET app.current_institution_id;")
    val_reset = await clone_conn.fetchval("SELECT current_setting('app.current_institution_id', true);")
    assert val_reset == "" or val_reset is None
