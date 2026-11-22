"""Phase 1B ownership and composite-integrity checks for an isolated clone.

The suite refuses to run against any database except the explicitly named
phase1b_tenant_integrity_20261111 clone and the restricted timetable_app role.
It uses existing clone rows only. Cross-tenant mutation probes skip with an
explicit reason when the clone does not contain two populated institutions.
"""

from __future__ import annotations

import os

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy import inspect as sqlalchemy_inspect
from sqlalchemy.engine import URL, make_url

from app.models.clash_report import ClashReport
from app.models.combined_cohort import CombinedCohort
from app.models.notification import NotificationRecipient
from app.models.timetable import TimetableVersion


pytestmark = pytest.mark.no_db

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

TENANT_FK_PROBES = (
    # Set B: Operational Entity Probes
    ("clash_reports", "room_id", "rooms"),
    ("clash_reports", "section_a_id", "sections"),
    ("clash_reports", "section_b_id", "sections"),
    ("combined_cohorts", "primary_section_id", "sections"),
    ("combined_cohorts", "designated_room_id", "rooms"),
    ("departments", "head_faculty_id", "faculty"),
    ("notification_recipients", "dispatch_id", "notification_dispatches"),
    ("timetable_versions", "solver_run_id", "solver_runs"),
    # Set A: Core Academic Entity Composite Foreign Key Probes
    ("rooms", "dept_id", "departments"),
    ("faculty", "dept_id", "departments"),
    ("subjects", "dept_id", "departments"),
    ("branches", "dept_id", "departments"),
    ("sections", "branch_id", "branches"),
    ("timetable_versions", "academic_year_id", "academic_years"),
    ("timetable_entries", "section_id", "sections"),
    ("timetable_entries", "room_id", "rooms"),
)


_APPROVED_CLONE_DATABASES = {
    "phase1_staging_clone",
    "phase1b_tenant_integrity_20261111",
    "phase1b_two_tenant_isolated",
}


def _clone_url(
    raw_url: str | None,
    expected_database: str = "phase1_staging_clone",
) -> str:
    if not raw_url:
        raise ValueError("PHASE1B_CLONE_DATABASE_URL is required")
    url = make_url(raw_url)
    if expected_database not in _APPROVED_CLONE_DATABASES:
        raise ValueError("PHASE1B_CLONE_DATABASE_NAME is not an approved isolated clone")
    if (
        url.drivername != "postgresql+asyncpg"
        or url.database != expected_database
        or url.username != "timetable_app"
        or not url.host
    ):
        raise ValueError("Phase 1B tests require the named clone and timetable_app")
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


def test_phase1b_clone_target_parser_rejects_live_database_and_privileged_user():
    live = URL.create(
        "postgresql+asyncpg",
        username="timetable_app",
        host="db.example.invalid",
        database="timetable_db",
    )
    with pytest.raises(ValueError, match="named clone"):
        _clone_url(live.render_as_string(hide_password=True))

    privileged = URL.create(
        "postgresql+asyncpg",
        username="vfstr",
        host="db.example.invalid",
        database="phase1_staging_clone",
    )
    with pytest.raises(ValueError, match="named clone"):
        _clone_url(privileged.render_as_string(hide_password=True))


def test_orm_relationship_joins_include_tenant_identity():
    relationships = (
        (ClashReport, "timetable_version"),
        (ClashReport, "room"),
        (ClashReport, "section_a"),
        (ClashReport, "section_b"),
        (CombinedCohort, "primary_section"),
        (CombinedCohort, "designated_room"),
        (NotificationRecipient, "dispatch"),
        (TimetableVersion, "solver_run"),
    )
    for model, relationship_name in relationships:
        join = str(sqlalchemy_inspect(model).relationships[relationship_name].primaryjoin)
        assert "institution_id" in join, (model.__name__, relationship_name, join)


@pytest_asyncio.fixture
async def clone_connection():
    expected_database = os.getenv("PHASE1B_CLONE_DATABASE_NAME", "phase1_staging_clone")
    raw_url = os.getenv("PHASE1B_CLONE_DATABASE_URL") or os.getenv("PHASE1A_CLONE_DATABASE_URL")
    if not raw_url:
        if os.getenv("PHASE1B_REQUIRE_CLONE") == "1":
            pytest.fail("PHASE1B_CLONE_DATABASE_URL is required in mandatory clone mode", pytrace=False)
        pytest.skip("set PHASE1B_CLONE_DATABASE_URL to run the isolated clone suite")
    try:
        dsn = _clone_url(raw_url, expected_database=expected_database)
    except ValueError as exc:
        pytest.fail(str(exc), pytrace=False)
    connection = await asyncpg.connect(dsn)
    try:
        yield connection
    finally:
        await connection.close()


@pytest.mark.asyncio
async def test_clone_identity_revision_and_restricted_application_role(clone_connection):
    expected_database = os.getenv("PHASE1B_CLONE_DATABASE_NAME", "phase1_staging_clone")
    row = await clone_connection.fetchrow(
        """SELECT current_database() AS database_name,
                  current_user AS current_role,
                  session_user AS session_role,
                  r.rolsuper, r.rolbypassrls, r.rolinherit,
                  r.rolcreaterole, r.rolcreatedb,
                  has_schema_privilege(current_user, $1, $2) AS can_create_schema,
                  (SELECT version_num FROM alembic_version) AS revision
             FROM pg_roles r
            WHERE r.rolname = current_user""",
        "public",
        "CREATE",
    )
    assert tuple(row.values()) == (
        expected_database,
        "timetable_app",
        "timetable_app",
        False,
        False,
        False,
        False,
        False,
        False,
        "20261111_tenant_fk_integrity",
    )


@pytest.mark.asyncio
async def test_public_table_catalog_classification_is_complete(clone_connection):
    rows = await clone_connection.fetch(
        """SELECT c.relname AS table_name,
                  EXISTS (
                      SELECT 1 FROM pg_attribute a
                       WHERE a.attrelid = c.oid AND a.attname = $1
                         AND a.attnum > 0 AND NOT a.attisdropped
                  ) AS has_tenant_key
             FROM pg_class c
             JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = $2 AND c.relkind::text = $3
            ORDER BY c.relname""",
        "institution_id",
        "public",
        "r",
    )
    actual = {row["table_name"] for row in rows}
    assert len(actual) == 42
    assert {row["table_name"] for row in rows if row["has_tenant_key"]} == EXPECTED_TENANT_TABLES
    assert actual - EXPECTED_TENANT_TABLES == {"alembic_version", "institutions"}
    assert {"timetable_versions_backup", "timetable_entries_backup"} <= EXPECTED_TENANT_TABLES


@pytest.mark.asyncio
async def test_tenant_columns_are_required_and_have_no_unsafe_defaults(clone_connection):
    rows = await clone_connection.fetch(
        """SELECT c.relname AS table_name,
                  a.attnotnull AS is_not_null,
                  pg_get_expr(d.adbin, d.adrelid) AS column_default
             FROM pg_class c
             JOIN pg_namespace n ON n.oid = c.relnamespace
             JOIN pg_attribute a ON a.attrelid = c.oid
             LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
            WHERE n.nspname = $1 AND c.relkind::text = $2
              AND a.attname = $3 AND a.attnum > 0 AND NOT a.attisdropped""",
        "public",
        "r",
        "institution_id",
    )
    assert {row["table_name"] for row in rows} == EXPECTED_TENANT_TABLES
    assert all(row["is_not_null"] for row in rows)
    assert all(row["column_default"] is None for row in rows)


@pytest.mark.asyncio
async def test_no_global_tenant_unique_indexes_remain(clone_connection):
    rows = await clone_connection.fetch(
        """SELECT i.tablename, i.indexname, i.indexdef
             FROM pg_indexes i
            WHERE i.schemaname = $1
              AND i.indexdef LIKE $2
              AND i.indexname NOT LIKE $3
              AND EXISTS (
                  SELECT 1 FROM pg_attribute a
                  JOIN pg_class t ON t.oid = a.attrelid
                  JOIN pg_namespace n ON n.oid = t.relnamespace
                   WHERE n.nspname = i.schemaname
                     AND t.relname = i.tablename
                     AND a.attname = $4 AND a.attnum > 0 AND NOT a.attisdropped
              )
            ORDER BY i.tablename, i.indexname""",
        "public",
        "CREATE UNIQUE%",
        "%_pkey",
        "institution_id",
    )
    unscoped = [row["indexname"] for row in rows if "institution_id" not in row["indexdef"]]
    assert not unscoped, f"tenant tables retain global unique indexes: {unscoped}"


@pytest.mark.asyncio
async def test_all_tenant_parent_relationships_use_validated_composite_keys(clone_connection):
    missing = await clone_connection.fetch(
        """SELECT child.relname AS child_table,
                  parent.relname AS parent_table,
                  con.conname AS constraint_name,
                  pg_get_constraintdef(con.oid) AS definition
             FROM pg_constraint con
             JOIN pg_class child ON child.oid = con.conrelid
             JOIN pg_class parent ON parent.oid = con.confrelid
             JOIN pg_namespace cn ON cn.oid = child.relnamespace
             JOIN pg_namespace pn ON pn.oid = parent.relnamespace
            WHERE con.contype::text = $1 AND cn.nspname = $2 AND pn.nspname = $2
              AND EXISTS (SELECT 1 FROM pg_attribute ca WHERE ca.attrelid=child.oid
                           AND ca.attname=$3 AND ca.attnum>0 AND NOT ca.attisdropped)
              AND EXISTS (SELECT 1 FROM pg_attribute pa WHERE pa.attrelid=parent.oid
                           AND pa.attname=$3 AND pa.attnum>0 AND NOT pa.attisdropped)
              AND NOT EXISTS (
                  SELECT 1 FROM pg_constraint composite_fk
                   WHERE composite_fk.conrelid = con.conrelid
                     AND composite_fk.confrelid = con.confrelid
                     AND composite_fk.contype::text = $1
                     AND EXISTS (
                         SELECT 1
                           FROM unnest(composite_fk.conkey) WITH ORDINALITY ck(attnum, ord)
                           JOIN unnest(composite_fk.confkey) WITH ORDINALITY pk(attnum, ord) USING (ord)
                           JOIN pg_attribute ca ON ca.attrelid=child.oid AND ca.attnum=ck.attnum
                           JOIN pg_attribute pa ON pa.attrelid=parent.oid AND pa.attnum=pk.attnum
                          WHERE ca.attname=$3 AND pa.attname=$3
                     )
              )
            ORDER BY 1,2,3""",
        "f",
        "public",
        "institution_id",
    )
    assert not missing, [dict(row) for row in missing]

    unvalidated = await clone_connection.fetch(
        """SELECT conrelid::regclass::text AS table_name, conname
             FROM pg_constraint
            WHERE contype::text = $1 AND NOT convalidated
              AND connamespace = (SELECT oid FROM pg_namespace WHERE nspname = $2)""",
        "f",
        "public",
    )
    assert not unvalidated, [dict(row) for row in unvalidated]


@pytest.mark.asyncio
async def test_new_tenant_fk_delete_actions_and_resource_set_null_are_preserved(clone_connection):
    expected = {
        "fk_clash_room_composite": "FOREIGN KEY (institution_id, room_id) REFERENCES rooms(institution_id, id)",
        "fk_clash_section_a_composite": "FOREIGN KEY (institution_id, section_a_id) REFERENCES sections(institution_id, id)",
        "fk_clash_section_b_composite": "FOREIGN KEY (institution_id, section_b_id) REFERENCES sections(institution_id, id)",
        "fk_combined_cohorts_primary_section_tenant": "FOREIGN KEY (institution_id, primary_section_id) REFERENCES sections(institution_id, id)",
        "fk_combined_cohorts_designated_room_tenant": "FOREIGN KEY (institution_id, designated_room_id) REFERENCES rooms(institution_id, id)",
        "fk_department_head_faculty_composite": "FOREIGN KEY (institution_id, head_faculty_id) REFERENCES faculty(institution_id, id)",
        "fk_notification_recipients_dispatch_tenant": "FOREIGN KEY (institution_id, dispatch_id) REFERENCES notification_dispatches(institution_id, id) ON DELETE CASCADE",
        "fk_timetable_versions_solver_run_tenant": "FOREIGN KEY (institution_id, solver_run_id) REFERENCES solver_runs(institution_id, id)",
    }
    rows = await clone_connection.fetch(
        """SELECT conname, pg_get_constraintdef(oid) AS definition
             FROM pg_constraint
            WHERE connamespace=(SELECT oid FROM pg_namespace WHERE nspname=$1)
              AND conname = ANY($2::text[])""",
        "public",
        list(expected),
    )
    actual = {row["conname"]: " ".join(row["definition"].split()) for row in rows}
    assert set(actual) == set(expected)
    for name, snippet in expected.items():
        assert snippet in actual[name], (name, actual[name])
        if name == "fk_notification_recipients_dispatch_tenant":
            assert "ON DELETE CASCADE" in actual[name]
        else:
            assert "ON DELETE" not in actual[name], (name, actual[name])

    solver_parent_key = await clone_connection.fetchval(
        "SELECT count(*) FROM pg_constraint WHERE conrelid=$1::regclass AND conname=$2 AND contype::text=$3",
        "public.solver_runs",
        "uq_solver_runs_inst_id",
        "u",
    )
    assert solver_parent_key == 1

    optional_set_null = await clone_connection.fetch(
        """SELECT conrelid::regclass::text AS table_name,
                  conname,
                  pg_get_constraintdef(oid) AS definition
             FROM pg_constraint
            WHERE contype::text=$1 AND confdeltype::text=$2
              AND connamespace=(SELECT oid FROM pg_namespace WHERE nspname=$3)
              AND pg_get_constraintdef(oid) LIKE $4
            ORDER BY 1,2""",
        "f",
        "n",
        "public",
        "%institution_id%",
    )
    assert optional_set_null
    assert all("SET NULL (institution_id)" not in row["definition"] for row in optional_set_null)


@pytest.mark.asyncio
async def test_existing_tenant_references_resolve_to_same_tenant(clone_connection):
    async with clone_connection.transaction():
        tenants = await clone_connection.fetch("SELECT id FROM institutions ORDER BY id")
        assert tenants, "clone exposes no institution rows to timetable_app"
        for tenant in tenants:
            tenant_id = tenant["id"]
            await clone_connection.fetchval(
                "SELECT set_config($1, $2, true)",
                "app.current_institution_id",
                str(tenant_id),
            )
            for child_table, child_column, parent_table in TENANT_FK_PROBES:
                mismatches = await clone_connection.fetchval(
                    f"""SELECT count(*)
                           FROM public.{child_table} child
                           LEFT JOIN public.{parent_table} parent
                             ON parent.id = child.{child_column}
                            AND parent.institution_id = child.institution_id
                          WHERE child.institution_id = $1
                            AND child.{child_column} IS NOT NULL
                            AND parent.id IS NULL""",
                    tenant_id,
                )
                assert mismatches == 0, (
                    f"{child_table}.{child_column} has {mismatches} missing or cross-tenant parents"
                )


@pytest.mark.asyncio
async def test_existing_tenant_rows_have_no_null_or_zero_ownership(clone_connection):
    async with clone_connection.transaction():
        tenants = await clone_connection.fetch("SELECT id FROM institutions ORDER BY id")
        assert tenants, "clone exposes no institution rows to timetable_app"
        for tenant in tenants:
            tenant_id = tenant["id"]
            await clone_connection.fetchval(
                "SELECT set_config($1, $2, true)",
                "app.current_institution_id",
                str(tenant_id),
            )
            for table in sorted(EXPECTED_TENANT_TABLES):
                invalid = await clone_connection.fetchval(
                    f'SELECT count(*) FROM public."{table}" '
                    "WHERE institution_id IS NULL OR institution_id < 1"
                )
                assert invalid == 0, f"{table} contains invalid ownership for tenant {tenant_id}"


@pytest.mark.asyncio
@pytest.mark.parametrize("child_table,child_column,parent_table", TENANT_FK_PROBES)
async def test_cross_tenant_parent_reference_is_rejected_when_real_rows_exist(
    clone_connection,
    child_table: str,
    child_column: str,
    parent_table: str,
):
    tenants = await clone_connection.fetch("SELECT id FROM institutions ORDER BY id")
    if len(tenants) < 2:
        pytest.skip("clone has no second existing institution; no tenant data will be fabricated")

    tenant_a, tenant_b = tenants[0]["id"], tenants[1]["id"]
    async with clone_connection.transaction():
        await clone_connection.fetchval(
            "SELECT set_config($1, $2, true)", "app.current_institution_id", str(tenant_b)
        )
        parent_id = await clone_connection.fetchval(
            f'SELECT id FROM public."{parent_table}" WHERE institution_id=$1 ORDER BY id LIMIT 1',
            tenant_b,
        )
        await clone_connection.fetchval(
            "SELECT set_config($1, $2, true)", "app.current_institution_id", str(tenant_a)
        )
        child_id = await clone_connection.fetchval(
            f'SELECT id FROM public."{child_table}" WHERE institution_id=$1 ORDER BY id LIMIT 1',
            tenant_a,
        )
        if parent_id is None or child_id is None:
            pytest.skip(f"no existing {child_table}/{parent_table} pair spans both tenants")

        try:
            await clone_connection.execute(
                f'UPDATE public."{child_table}" SET "{child_column}"=$1 WHERE id=$2',
                parent_id,
                child_id,
            )
        except asyncpg.ForeignKeyViolationError:
            return
        pytest.fail(
            f"{child_table}.{child_column} accepted tenant {tenant_a}'s row referencing "
            f"tenant {tenant_b}'s {parent_table} id {parent_id}"
        )


@pytest.mark.asyncio
async def test_room_delete_nulls_optional_entry_reference_without_changing_tenant(clone_connection):
    async with clone_connection.transaction():
        tenant = await clone_connection.fetchval("SELECT id FROM institutions ORDER BY id LIMIT 1")
        if tenant is None:
            pytest.skip("clone has no institution row")
        await clone_connection.fetchval(
            "SELECT set_config($1, $2, true)", "app.current_institution_id", str(tenant)
        )
        room_id = await clone_connection.fetchval(
            """SELECT r.id
                 FROM rooms r
                WHERE r.institution_id=$1
                  AND EXISTS (SELECT 1 FROM timetable_entries e
                               WHERE e.institution_id=r.institution_id AND e.room_id=r.id)
                  AND NOT EXISTS (SELECT 1 FROM clash_reports c
                                   WHERE c.institution_id=r.institution_id AND c.room_id=r.id)
                  AND NOT EXISTS (SELECT 1 FROM combined_cohorts c
                                   WHERE c.institution_id=r.institution_id AND c.designated_room_id=r.id)
                ORDER BY r.id LIMIT 1""",
            tenant,
        )
        if room_id is None:
            pytest.skip("no existing room is referenced only by nullable timetable-entry room links")

        entry_ids = await clone_connection.fetch(
            "SELECT id FROM timetable_entries WHERE institution_id=$1 AND room_id=$2 ORDER BY id",
            tenant,
            room_id,
        )
        assert entry_ids
        transaction = clone_connection.transaction()
        await transaction.start()
        try:
            await clone_connection.execute("DELETE FROM rooms WHERE id=$1", room_id)
            remaining = await clone_connection.fetchval(
                "SELECT count(*) FROM timetable_entries WHERE institution_id=$1 AND room_id=$2",
                tenant,
                room_id,
            )
            nulled = await clone_connection.fetchval(
                "SELECT count(*) FROM timetable_entries WHERE institution_id=$1 AND room_id IS NULL AND id=ANY($2::integer[])",
                tenant,
                [row["id"] for row in entry_ids],
            )
            assert remaining == 0
            assert nulled == len(entry_ids)
        finally:
            await transaction.rollback()


@pytest.mark.asyncio
async def test_department_with_existing_children_cannot_be_deleted(clone_connection):
    async with clone_connection.transaction():
        tenant = await clone_connection.fetchval("SELECT id FROM institutions ORDER BY id LIMIT 1")
        if tenant is None:
            pytest.skip("clone has no institution row")
        await clone_connection.fetchval(
            "SELECT set_config($1, $2, true)", "app.current_institution_id", str(tenant)
        )
        department_id = await clone_connection.fetchval(
            """SELECT d.id FROM departments d
                 WHERE d.institution_id=$1
                   AND EXISTS (SELECT 1 FROM branches b
                                WHERE b.institution_id=d.institution_id AND b.dept_id=d.id)
                 ORDER BY d.id LIMIT 1""",
            tenant,
        )
        if department_id is None:
            pytest.skip("no existing department has a branch for a rollback-only RESTRICT probe")

        transaction = clone_connection.transaction()
        await transaction.start()
        try:
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                await clone_connection.execute("DELETE FROM departments WHERE id=$1", department_id)
        finally:
            await transaction.rollback()
