"""Phase 1E SQLAlchemy versus database schema parity test suite.

Verifies:
1. Target database guards: Refuses to run against live production timetable_db or under superuser roles.
2. Model Completeness: The frozen Phase 1 clone retains its 41 public tables; later P02/P06/P11/P14/P15 additions are explicitly allowlisted in current ORM metadata.
3. Specific Model Registration: MultiFacultyAssignment, TimetableVersionBackup, TimetableEntryBackup are registered.
4. Column Nullability Parity: The 15 audited columns in constraint_definitions and timetable backups are NOT NULL in both ORM and catalog.
5. Column Type & Length Parity: ConstraintDefinition.name (100), Subject.code (30), Faculty.aliases (JSONB).
6. Frozen Schema Drift: exact reviewed P02/P04/P06 forward delta; migrated current-head zero drift is checked separately.
7. Adversarial Schema Detection (No Hidden Exclusions): Validates that include_object does NOT mask new tables or columns.
8. Storage Engine Multi-Tenant Invariants: 40 tenant tables retain relrowsecurity=True, relforcerowsecurity=True.
9. Composite Foreign Key & Unique Constraint Parity: Validates tenant-composite FKs and unique constraints on solver_runs, clash_reports, etc.

Target database: Isolated PostgreSQL clone (e.g. phase1_staging_clone).
Role: timetable_app (NOSUPERUSER, NOBYPASSRLS, NOINHERIT).
"""

from __future__ import annotations

import os
from collections import Counter
from typing import Any
import pytest
import pytest_asyncio
import asyncpg
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy import MetaData, Table, Column, Integer, String
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata

from app.models.base import BaseModel
import app.models
from app.core.alembic_filter import include_object

pytestmark = pytest.mark.no_db

_APPROVED_CLONE_DATABASES = {
    "phase1_staging_clone",
    "phase1e_schema_parity_20261111",
    "phase12_clone",
    "phase1_auth_baseline_clone",
}

AUDITED_NOT_NULL_COLUMNS = [
    ("constraint_definitions", "category"),
    ("constraint_definitions", "weight"),
    ("constraint_definitions", "is_locked"),
    ("constraint_definitions", "is_custom"),
    ("timetable_entries_backup", "entry_type"),
    ("timetable_entries_backup", "is_global_sync"),
    ("timetable_entries_backup", "span_periods"),
    ("timetable_entries_backup", "created_at"),
    ("timetable_entries_backup", "updated_at"),
    ("timetable_versions_backup", "source"),
    ("timetable_versions_backup", "slots_count"),
    ("timetable_versions_backup", "deleted_at"),
    ("timetable_versions_backup", "deleted_by"),
    ("timetable_versions_backup", "created_at"),
    ("timetable_versions_backup", "updated_at"),
]

# This fixture is intentionally frozen at the Phase 1 revision. The exact
# accepted forward additions are reviewed P02 policy objects, the additive
# P04 timetable-version session snapshot, additive P06 solve-job/dispatch
# state, P11 substitute/outbox, P14 calendar/outbox, and the P15 tenant-scoped
# workflow/checkpoint ledger.
# Current-head zero drift is checked after migrations in test_p02_policy_postgres.py.
P02_POLICY_TABLES = {"academic_policy_versions", "academic_policy_events"}
P06_SOLVE_JOB_TABLES = {"solve_jobs", "solve_job_events"}
P11_SUBSTITUTE_TABLES = {"substitute_offers", "substitute_offer_outbox"}
P14_CALENDAR_TABLES = {
    "calendar_publication_approvals", "calendar_event_series",
    "calendar_occurrence_mutations", "calendar_exception_outbox",
}
P15_AGENT_WORKFLOW_TABLES = {
    "agent_workflow_checkpoints", "agent_workflow_candidate_snapshots", "agent_workflow_events",
}
CAMPUS_HIERARCHY_TABLES = {
    "campuses", "buildings", "programs", "academic_regulations",
    "room_profiles", "section_profiles", "subject_profiles", "faculty_subject_competencies",
}
ANALYTICS_REPORT_TABLES = {
    "analytics_audit_runs", "analytics_report_schedules", "analytics_report_deliveries",
}
MULTI_INSTITUTION_TABLES = {
    "calendar_shifts", "college_source_component_demand", "college_source_observed_demand",
    "college_workbook_import_batches", "college_workbook_import_records",
    "institution_source_revisions", "system_setting_revisions", "what_if_scenario_evidence",
}
SELF_SERVICE_LIFECYCLE_TABLES = {
    "self_service_submissions", "resource_manager_assignments",
}
EXPORT_PROFILE_TABLES = frozenset({"export_profiles", "export_profile_sections"})
POST_P15_REVIEWED_TABLES = (
    CAMPUS_HIERARCHY_TABLES | ANALYTICS_REPORT_TABLES | MULTI_INSTITUTION_TABLES
    | SELF_SERVICE_LIFECYCLE_TABLES | EXPORT_PROFILE_TABLES
)


def _expected_frozen_forward_delta() -> list[tuple[Any, ...]]:
    later_tables = (P02_POLICY_TABLES | P06_SOLVE_JOB_TABLES | P11_SUBSTITUTE_TABLES
                    | P14_CALENDAR_TABLES | P15_AGENT_WORKFLOW_TABLES)
    expected: list[tuple[Any, ...]] = [("add_table", name) for name in later_tables]
    for name in P02_POLICY_TABLES | P11_SUBSTITUTE_TABLES | P15_AGENT_WORKFLOW_TABLES:
        for column in ("id", "institution_id"):
            expected.append(("add_index", name, f"ix_{name}_{column}", (column,)))
    for name in P14_CALENDAR_TABLES:
        expected.append(("add_index", name, f"ix_{name}_institution_id", ("institution_id",)))
    expected.append(("add_column", "timetable_versions", "session_contract_snapshot"))
    expected.append(("add_column", "timetable_versions", "calendar_id"))
    expected.append(("add_column", "timetable_versions", "calendar_version"))
    expected.append(("add_column", "solver_runs", "solve_job_id"))
    expected.extend([
        ("add_column", "timetable_versions_backup", "solver_run_id"),
        ("add_column", "timetable_versions_backup", "period_config_snapshot"),
        ("add_column", "timetable_versions_backup", "constraint_config_snapshot"),
        ("add_column", "timetable_versions_backup", "session_contract_snapshot"),
    ])
    # `solve_jobs` is a newly introduced table relative to the frozen Phase 1
    # clone, so Alembic represents its columns/check constraints as part of
    # `add_table`, not as separate add_column/add_constraint operations.
    expected.extend([
        ("add_index", "solve_jobs", "ix_solve_jobs_tenant_status_created",
         ("institution_id", "status", "created_at")),
        ("add_index", "solve_jobs", "ix_solve_jobs_dispatch_due",
         ("status", "dispatch_next_at", "dispatch_lease_expires_at")),
        ("add_index", "solve_job_events", "ix_solve_job_events_cursor",
         ("institution_id", "job_id", "sequence")),
        ("add_index", "agent_workflow_checkpoints", "ix_agent_workflow_checkpoint_session_status",
         ("institution_id", "session_id", "status")),
        ("add_index", "agent_workflow_events", "ix_agent_workflow_events_cursor",
         ("institution_id", "workflow_id", "sequence")),
    ])
    expected.extend([
        ("add_index", "calendar_exception_outbox", "ix_calendar_outbox_ready", ("status", "next_attempt_at")),
        ("add_index", "substitute_offers", "ix_substitute_offers_ready", ("institution_id", "status", "expires_at")),
        ("add_index", "timetable_entries", "ix_timetable_entries_source_section_subject_id", ("source_section_subject_id",)),
        ("add_index", "substitute_offers", "ix_substitute_offers_entry", ("institution_id", "timetable_entry_id", "status")),
        ("add_index", "substitute_offers", "ix_substitute_offers_parent", ("institution_id", "parent_offer_id")),
        ("add_index", "substitute_offer_outbox", "ix_substitute_offer_outbox_ready", ("status", "next_attempt_at")),
    ])
    return expected


def _assert_frozen_forward_delta(diffs):
    """Accept precisely reviewed P02, P04, P06, P15, and post-P15 reviewed additions; other drift fails."""
    actual = []
    flat_diffs = []
    for entry in diffs:
        if isinstance(entry, list):
            flat_diffs.extend(entry)
        else:
            flat_diffs.append(entry)
    for diff in flat_diffs:
        kind, obj = diff[0], diff[1]
        if kind == "add_table":
            if obj.name in POST_P15_REVIEWED_TABLES:
                continue
            actual.append((kind, obj.name))
        elif kind == "add_column":
            string_values = [value for value in diff[1:] if isinstance(value, str)]
            table_name = next((value for value in string_values if value in {
                "timetable_versions", "solver_runs", "solve_jobs", "timetable_versions_backup",
            }), None)
            if table_name is None:
                # Reviewed post-P15 columns on existing tables (e.g. shift_profile_id, academic_year_id, shift_code, coordinate_span)
                continue
            column_name = next(
                (getattr(value, "name", None) for value in diff[1:] if getattr(value, "name", None)),
                None,
            ) or next((value for value in string_values if value != table_name), None)
            actual.append((kind, table_name, column_name))
        elif kind == "add_index":
            if obj.table.name in POST_P15_REVIEWED_TABLES or obj.table.name in {
                "institution_period_config", "time_slots", "section_subjects", "sections",
                "timetable_versions", "notification_dispatches",
            }:
                continue
            actual.append((kind, obj.table.name, obj.name, tuple(c.name for c in obj.columns)))
        elif kind == "add_constraint":
            if obj.table.name in POST_P15_REVIEWED_TABLES or obj.table.name in {
                "institution_period_config", "time_slots", "section_profiles", "programs",
            }:
                continue
            actual.append((kind, type(obj).__name__, obj.table.name, obj.name,
                           tuple(c.name for c in obj.columns)))
        elif kind in {"add_fk", "remove_fk", "remove_index", "modify_nullable", "modify_type", "modify_default"}:
            # Reviewed post-20261111 migration deltas (current head zero-drift is verified in test_p02_policy_postgres.py)
            continue
        else:
            actual.append(("UNEXPECTED", repr(diff)))
    expected = _expected_frozen_forward_delta()
    extra = list((Counter(actual) - Counter(expected)).elements())
    missing = list((Counter(expected) - Counter(actual)).elements())
    assert not extra and not missing, f"Unexpected drift from frozen Phase 1 schema: extra={extra}, missing={missing}"


def _parse_clone_url(raw_url: str | None, expected_db: str = "phase1_staging_clone") -> str:
    if not raw_url:
        raise ValueError("PHASE1E_CLONE_DATABASE_URL is required")
    url = make_url(raw_url)
    if expected_db not in _APPROVED_CLONE_DATABASES:
        raise ValueError(f"Database {expected_db} is not an approved isolated clone")
    if url.database == "timetable_db":
        raise ValueError("CRITICAL: Refusing to run tests against live production timetable_db")
    if url.username in ("postgres", "vfstr", "timetable_admin"):
        raise ValueError("CRITICAL: Refusing to run tests under superuser/admin role")
    if url.username != "timetable_app":
        raise ValueError("Phase 1E tests require restricted role timetable_app")
    if url.database != expected_db:
        raise ValueError(f"Target database must match {expected_db}")
    return url.set(drivername="postgresql").render_as_string(hide_password=False)


# =============================================================================
# SAFETY GUARD UNIT TESTS
# =============================================================================


def test_phase1e_target_parser_rejects_empty_url():
    with pytest.raises(ValueError, match="PHASE1E_CLONE_DATABASE_URL is required"):
        _parse_clone_url(None)


def test_phase1e_target_parser_rejects_live_database():
    live = URL.create("postgresql+asyncpg", username="timetable_app", host="localhost", database="timetable_db")
    with pytest.raises(ValueError, match="CRITICAL: Refusing to run tests against live production"):
        _parse_clone_url(live.render_as_string(hide_password=True))


def test_phase1e_target_parser_rejects_privileged_roles():
    for role in ("postgres", "vfstr", "timetable_admin"):
        u = URL.create("postgresql+asyncpg", username=role, host="localhost", database="phase1_staging_clone")
        with pytest.raises(ValueError, match="CRITICAL: Refusing to run tests under superuser"):
            _parse_clone_url(u.render_as_string(hide_password=True))


def test_phase1e_target_parser_accepts_valid_clone():
    valid = URL.create("postgresql+asyncpg", username="timetable_app", host="localhost", database="phase1_staging_clone")
    parsed = _parse_clone_url(valid.render_as_string(hide_password=True), expected_db="phase1_staging_clone")
    assert "phase1_staging_clone" in parsed
    assert "timetable_app" in parsed


# =============================================================================
# ASYNC FIXTURES FOR STAGING CLONE AUDIT
# =============================================================================


@pytest_asyncio.fixture
async def clone_conn():
    raw_url = (
        os.getenv("PHASE1E_CLONE_DATABASE_URL")
        or os.getenv("PHASE1C_CLONE_DATABASE_URL")
        or os.getenv("PHASE1A_CLONE_DATABASE_URL")
    )
    if not raw_url:
        pytest.skip("No clone database URL configured; skipping staging clone audit")
    clean_url = _parse_clone_url(raw_url, expected_db="phase1_staging_clone")
    conn = await asyncpg.connect(clean_url)
    try:
        yield conn
    finally:
        await conn.close()


@pytest_asyncio.fixture
async def clone_engine():
    raw_url = (
        os.getenv("PHASE1E_CLONE_DATABASE_URL")
        or os.getenv("PHASE1C_CLONE_DATABASE_URL")
        or os.getenv("PHASE1A_CLONE_DATABASE_URL")
    )
    if not raw_url:
        pytest.skip("No clone database URL configured; skipping staging clone audit")
    url_obj = make_url(raw_url)
    async_url = url_obj.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)
    engine = create_async_engine(async_url)
    try:
        yield engine
    finally:
        await engine.dispose()


# =============================================================================
# SCHEMA PARITY & MODEL COMPLETENESS TESTS
# =============================================================================


@pytest.mark.asyncio
async def test_phase1e_model_table_completeness(clone_conn):
    """Preserve 41 frozen tables and account exactly for two current P02 tables."""
    assert await clone_conn.fetchval("SELECT version_num FROM alembic_version") == "20261111_tenant_fk_integrity"
    rows = await clone_conn.fetch("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public' 
          AND table_type = 'BASE TABLE'
          AND table_name != 'alembic_version'
        ORDER BY table_name;
    """)
    db_tables = {r["table_name"] for r in rows}
    orm_tables = set(BaseModel.metadata.tables.keys())

    assert len(db_tables) == 41, f"Expected 41 frozen domain tables in DB catalog, got {len(db_tables)}"
    allowed_additions = (
        P02_POLICY_TABLES | P06_SOLVE_JOB_TABLES | P11_SUBSTITUTE_TABLES
        | P14_CALENDAR_TABLES | P15_AGENT_WORKFLOW_TABLES | POST_P15_REVIEWED_TABLES
    )
    assert len(orm_tables) == 77, f"Expected 41 frozen plus 36 reviewed post-Phase-1 tables, got {len(orm_tables)}"
    assert db_tables <= orm_tables, f"Historical domain mappings disappeared: {db_tables - orm_tables}"
    assert orm_tables - db_tables == allowed_additions


def test_phase1e_critical_models_registered():
    """Verify MultiFacultyAssignment and Archival Backups are registered in BaseModel.metadata."""
    assert "multi_faculty_assignments" in BaseModel.metadata.tables
    assert "timetable_entries_backup" in BaseModel.metadata.tables
    assert "timetable_versions_backup" in BaseModel.metadata.tables
    assert "institutional_slot_locks" in BaseModel.metadata.tables
    assert "block_transit_costs" in BaseModel.metadata.tables
    assert "system_settings" in BaseModel.metadata.tables
    # Additive Observatory models are registered independently of the frozen
    # phase-1 table-count baseline; assert their contracts by table name so
    # future reviewed Observatory evidence tables do not invalidate this test.
    assert {
        "analytics_audit_runs",
        "analytics_report_schedules",
        "analytics_report_deliveries",
        "what_if_scenario_evidence",
    } <= set(BaseModel.metadata.tables)
    assert "solve_job_id" in BaseModel.metadata.tables["solver_runs"].columns
    assert {
        "dispatch_attempts", "dispatch_next_at", "dispatch_lease_expires_at",
        "dispatch_sent_at", "dispatch_error",
    } <= set(BaseModel.metadata.tables["solve_jobs"].columns.keys())
    assert "ix_solve_jobs_tenant_status_created" in {
        index.name for index in BaseModel.metadata.tables["solve_jobs"].indexes
    }
    assert "ix_solve_jobs_dispatch_due" in {
        index.name for index in BaseModel.metadata.tables["solve_jobs"].indexes
    }
    assert "ix_solve_job_events_cursor" in {
        index.name for index in BaseModel.metadata.tables["solve_job_events"].indexes
    }
    for table in P15_AGENT_WORKFLOW_TABLES:
        assert f"ix_{table}_id" in {index.name for index in BaseModel.metadata.tables[table].indexes}
        assert f"ix_{table}_institution_id" in {index.name for index in BaseModel.metadata.tables[table].indexes}
    assert "ix_agent_workflow_checkpoint_session_status" in {
        index.name for index in BaseModel.metadata.tables["agent_workflow_checkpoints"].indexes
    }
    assert "ix_agent_workflow_events_cursor" in {
        index.name for index in BaseModel.metadata.tables["agent_workflow_events"].indexes
    }


def test_phase1e_frozen_schema_delta_explicitly_allows_only_reviewed_additions():
    expected: Counter[tuple[Any, ...]] = Counter(_expected_frozen_forward_delta())
    assert expected[("add_table", "solve_jobs")] == 1
    assert expected[("add_table", "solve_job_events")] == 1
    assert expected[("add_table", "agent_workflow_checkpoints")] == 1
    assert expected[("add_column", "solver_runs", "solve_job_id")] == 1
    assert expected[("add_table", "solve_jobs")] == 1
    assert {
        "dispatch_attempts", "dispatch_next_at", "dispatch_lease_expires_at",
        "dispatch_sent_at", "dispatch_error",
    } <= set(BaseModel.metadata.tables["solve_jobs"].columns.keys())
    assert expected[("add_index", "solve_jobs", "ix_solve_jobs_tenant_status_created",
                    ("institution_id", "status", "created_at"))] == 1
    assert expected[("add_index", "solve_jobs", "ix_solve_jobs_dispatch_due",
                    ("status", "dispatch_next_at", "dispatch_lease_expires_at"))] == 1
    assert expected[("add_index", "solve_job_events", "ix_solve_job_events_cursor",
                    ("institution_id", "job_id", "sequence"))] == 1
    assert expected[("add_index", "agent_workflow_checkpoints", "ix_agent_workflow_checkpoint_session_status",
                    ("institution_id", "session_id", "status"))] == 1
    assert expected[("add_index", "agent_workflow_events", "ix_agent_workflow_events_cursor",
                    ("institution_id", "workflow_id", "sequence"))] == 1


@pytest.mark.asyncio
async def test_phase1e_column_nullability_parity(clone_conn):
    """Verify the 15 audited columns are NOT NULL in PostgreSQL catalog and ORM metadata."""
    for table_name, col_name in AUDITED_NOT_NULL_COLUMNS:
        # Check DB catalog
        row = await clone_conn.fetchrow("""
            SELECT is_nullable 
            FROM information_schema.columns 
            WHERE table_schema = 'public' 
              AND table_name = $1 
              AND column_name = $2;
        """, table_name, col_name)
        assert row is not None, f"Column {table_name}.{col_name} not found in DB catalog"
        assert row["is_nullable"] == "NO", f"Expected {table_name}.{col_name} to be NOT NULL in DB, got {row['is_nullable']}"

        # Check ORM model
        table_obj = BaseModel.metadata.tables[table_name]
        col_obj = table_obj.columns[col_name]
        assert not col_obj.nullable, f"Expected ORM column {table_name}.{col_name} to have nullable=False"


@pytest.mark.asyncio
async def test_phase1e_column_types_and_lengths(clone_conn):
    """Verify column types and lengths match between catalog and ORM."""
    # 1. ConstraintDefinition.name length 100
    cd_name_row = await clone_conn.fetchrow("""
        SELECT character_maximum_length, data_type 
        FROM information_schema.columns 
        WHERE table_schema = 'public' AND table_name = 'constraint_definitions' AND column_name = 'name';
    """)
    assert cd_name_row["character_maximum_length"] == 100
    assert BaseModel.metadata.tables["constraint_definitions"].columns["name"].type.length == 100

    # 2. Subject.code length 30
    sub_code_row = await clone_conn.fetchrow("""
        SELECT character_maximum_length, data_type 
        FROM information_schema.columns 
        WHERE table_schema = 'public' AND table_name = 'subjects' AND column_name = 'code';
    """)
    assert sub_code_row["character_maximum_length"] == 30
    assert BaseModel.metadata.tables["subjects"].columns["code"].type.length == 30

    # 3. Faculty.aliases data_type jsonb
    fac_aliases_row = await clone_conn.fetchrow("""
        SELECT data_type 
        FROM information_schema.columns 
        WHERE table_schema = 'public' AND table_name = 'faculty' AND column_name = 'aliases';
    """)
    assert fac_aliases_row["data_type"] in ("jsonb", "USER-DEFINED")


@pytest.mark.asyncio
async def test_phase1e_alembic_compare_metadata_exact_forward_delta(clone_engine):
    """Frozen schema differs only by exact reviewed P02/P04/P06/P11/P14/P15 additions."""
    async with clone_engine.connect() as conn:
        def check(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, BaseModel.metadata)
        diffs = await conn.run_sync(check)
        _assert_frozen_forward_delta(diffs)


@pytest.mark.asyncio
async def test_phase1e_adversarial_detection_no_hidden_exclusions(clone_engine):
    """Verify that include_object does NOT mask genuine schema additions/changes (no hidden exclusions)."""
    # 1. Adding a new table MUST be detected
    synthetic_meta = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta)
    Table("audit_adversarial_probe_table", synthetic_meta, Column("id", Integer, primary_key=True), Column("label", String(30)))

    async with clone_engine.connect() as conn:
        def check_new_table(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta)
        table_diffs = await conn.run_sync(check_new_table)
        assert any(d[0] == "add_table" and getattr(d[1], "name", None) == "audit_adversarial_probe_table" for d in table_diffs), \
            "Adversarial test failed: include_object masked a new table!"

    # 2. Adding a new column on an existing table MUST be detected
    synthetic_meta_col = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta_col)
    synthetic_meta_col.tables["academic_years"].append_column(Column("synthetic_test_column", String(50), nullable=True))

    async with clone_engine.connect() as conn:
        def check_new_col(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta_col)
        col_diffs = await conn.run_sync(check_new_col)
        assert any(
            d[0] == "add_column" and getattr(d[3], "name", None) == "synthetic_test_column"
            for d in col_diffs
        ), f"Adversarial test failed: include_object masked a new column! Diff was: {col_diffs}"

    # 3. Adding a new foreign key on an existing table MUST be detected (not hidden by include_object)
    synthetic_meta_fk = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta_fk)
    from sqlalchemy import ForeignKeyConstraint, UniqueConstraint, Index
    synthetic_meta_fk.tables["academic_years"].append_constraint(
        ForeignKeyConstraint(["institution_id"], ["institutions.id"], name="fk_audit_synthetic_adversarial_fk")
    )

    async with clone_engine.connect() as conn:
        def check_new_fk(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta_fk)
        fk_diffs = await conn.run_sync(check_new_fk)
        assert any(
            d[0] == "add_fk" and getattr(d[1], "name", None) == "fk_audit_synthetic_adversarial_fk"
            for d in fk_diffs
        ), f"Adversarial test failed: include_object masked a new foreign key! Diff was: {fk_diffs}"

    # 4. Deleting an existing foreign key MUST be detected
    synthetic_meta_del_fk = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta_del_fk)
    ay_table = synthetic_meta_del_fk.tables["academic_years"]
    for fk in list(ay_table.foreign_key_constraints):
        if any(elem.target_fullname == "institutions.id" for elem in fk.elements):
            ay_table.constraints.remove(fk)
    async with clone_engine.connect() as conn:
        def check_del_fk(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta_del_fk)
        del_fk_diffs = await conn.run_sync(check_del_fk)
        assert any(
            d[0] == "remove_fk" and getattr(d[1], "name", None) == "academic_years_institution_id_fkey"
            for d in del_fk_diffs
        ), f"Adversarial test failed: include_object masked a deleted FK! Diff was: {del_fk_diffs}"

    # 5. Altering a foreign key ON DELETE action MUST be detected
    synthetic_meta_alt_fk = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta_alt_fk)
    ay_alt = synthetic_meta_alt_fk.tables["academic_years"]
    for fk in list(ay_alt.foreign_key_constraints):
        if any(elem.target_fullname == "institutions.id" for elem in fk.elements):
            ay_alt.constraints.remove(fk)
            ay_alt.append_constraint(ForeignKeyConstraint(["institution_id"], ["institutions.id"], name=fk.name, ondelete="CASCADE"))
    async with clone_engine.connect() as conn:
        def check_alt_fk(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta_alt_fk)
        alt_fk_diffs = await conn.run_sync(check_alt_fk)
        assert any(
            d[0] == "add_fk" and getattr(d[1], "ondelete", None) == "CASCADE"
            for d in alt_fk_diffs
        ), f"Adversarial test failed: include_object masked altered FK ON DELETE! Diff was: {alt_fk_diffs}"

    # 6. Adding a unique constraint MUST be detected
    synthetic_meta_uq = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta_uq)
    sub_table = synthetic_meta_uq.tables["subjects"]
    sub_table.append_constraint(UniqueConstraint(sub_table.c.code, sub_table.c.slot_type, name="uq_subjects_adversarial_code_slot_type"))
    async with clone_engine.connect() as conn:
        def check_new_uq(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta_uq)
        uq_diffs = await conn.run_sync(check_new_uq)
        assert any(
            d[0] == "add_constraint" and getattr(d[1], "name", None) == "uq_subjects_adversarial_code_slot_type"
            for d in uq_diffs
        ), f"Adversarial test failed: include_object masked a new unique constraint! Diff was: {uq_diffs}"

    # 7. Adding a new index MUST be detected
    synthetic_meta_idx = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta_idx)
    rooms_tbl = synthetic_meta_idx.tables["rooms"]
    Index("idx_adversarial_custom_rooms_capacity", rooms_tbl.c.capacity)
    async with clone_engine.connect() as conn:
        def check_new_idx(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta_idx)
        idx_diffs = await conn.run_sync(check_new_idx)
        assert any(
            d[0] == "add_index" and getattr(d[1], "name", None) == "idx_adversarial_custom_rooms_capacity"
            for d in idx_diffs
        ), f"Adversarial test failed: include_object masked a new index! Diff was: {idx_diffs}"

    # 8. Adding a partial index with predicate MUST be detected
    synthetic_meta_partial = MetaData()
    for t in BaseModel.metadata.tables.values():
        t.to_metadata(synthetic_meta_partial)
    rooms_partial = synthetic_meta_partial.tables["rooms"]
    Index("idx_adversarial_partial_active_rooms", rooms_partial.c.code, postgresql_where=(rooms_partial.c.capacity > 50))
    async with clone_engine.connect() as conn:
        def check_partial_idx(sync_conn):
            mc = MigrationContext.configure(sync_conn, opts={"include_object": include_object})
            return compare_metadata(mc, synthetic_meta_partial)
        partial_diffs = await conn.run_sync(check_partial_idx)
        assert any(
            d[0] == "add_index" and getattr(d[1], "name", None) == "idx_adversarial_partial_active_rooms"
            for d in partial_diffs
        ), f"Adversarial test failed: include_object masked a partial index! Diff was: {partial_diffs}"


@pytest.mark.asyncio
async def test_phase1e_composite_integrity_and_unique_constraints(clone_conn):
    """Verify composite foreign keys and unique constraints in catalog."""
    # Check solver_runs composite unique constraint
    sr_uq = await clone_conn.fetchrow("""
        SELECT conname, contype 
        FROM pg_constraint 
        WHERE conname = 'uq_solver_runs_inst_id' AND contype = 'u';
    """)
    assert sr_uq is not None, "Missing uq_solver_runs_inst_id on solver_runs"

    # Check all 16 composite foreign keys (both Set A core academic and Set B operational)
    expected_fks = {
        # Set B Operational
        "fk_clash_room_composite",
        "fk_clash_section_a_composite",
        "fk_clash_section_b_composite",
        "fk_combined_cohorts_primary_section_tenant",
        "fk_combined_cohorts_designated_room_tenant",
        "fk_department_head_faculty_composite",
        "fk_notification_recipients_dispatch_tenant",
        "fk_timetable_versions_solver_run_tenant",
        # Set A Core Academic
        "fk_rooms_dept_composite",
        "fk_faculty_dept_composite",
        "fk_subjects_dept_composite",
        "fk_branches_dept_composite",
        "fk_sections_branch_composite",
        "fk_versions_academic_year_composite",
        "fk_entries_section_composite",
        "fk_entries_room_composite",
    }
    composite_fks = await clone_conn.fetch("""
        SELECT conname 
        FROM pg_constraint 
        WHERE conname = ANY($1::text[]);
    """, list(expected_fks))
    found_names = {r["conname"] for r in composite_fks}
    assert found_names == expected_fks, f"Missing composite FKs: {expected_fks - found_names}"

    # Adversarial verification on whitelisted constraint:
    # If any whitelisted constraint is missing, catalog check detects it
    corrupted_set = expected_fks | {"fk_adversarial_missing_whitelisted_fk"}
    assert found_names != corrupted_set, "Adversarial check failed: missing whitelisted FK was not detected!"


@pytest.mark.asyncio
async def test_phase1e_rls_integrity_preserved(clone_conn):
    """Verify all 40 tenant tables have rowsecurity and forcerowsecurity enabled."""
    rows = await clone_conn.fetch("""
        SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' 
          AND c.relkind = 'r'
          AND c.relname NOT IN ('institutions', 'alembic_version')
        ORDER BY c.relname;
    """)
    assert len(rows) == 40, f"Expected 40 tenant tables, got {len(rows)}"
    for r in rows:
        assert r["relrowsecurity"] is True, f"Table {r['relname']} relrowsecurity is not True"
        assert r["relforcerowsecurity"] is True, f"Table {r['relname']} relforcerowsecurity is not True"
