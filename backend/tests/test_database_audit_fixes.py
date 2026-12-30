"""Focused regressions for the Phase-0/Phase-1 database audit repairs."""

import ast
import importlib.util
import inspect
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import event
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects import sqlite
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

from app.core.seed_full_database import (
    build_parser,
    seed_database,
)
from app.core.seed_safety import authorize_forced_seed, database_target_identity
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.base import BaseModel
from app.models.campus import AcademicRegulation, Building, Campus, Program, RoomProfile, SectionProfile
from app.models.department import Department
from app.models.institution import Institution
from app.models.room import Room
from app.models.section import Section
from app.models.timetable import TimetableEntry
from app.services import seed_service
from app.services import studio_qualifications
from app.services.concurrent_write_engine import ConcurrentWriteEngine
from app.services.seed_service import (
    SeedService,
    _section_anchor_room_update,
    _unset_current_timetable_versions,
)


pytestmark = pytest.mark.no_db


def test_seed_cli_is_non_destructive_by_default_and_force_is_explicit():
    args = build_parser().parse_args([])
    assert args.force is False
    assert args.institution_id == 1
    assert inspect.signature(seed_database).parameters["force"].default is False

    forced = build_parser().parse_args(["--force"])
    assert forced.force is True
    assert forced.force_target_confirmation is None

    script_path = Path(__file__).resolve().parents[1] / "app" / "core" / "seed_full_database.py"
    tree = ast.parse(script_path.read_text(encoding="utf-8"))
    assert not any(
        isinstance(node, ast.Attribute)
        and node.attr == "create_all"
        for node in ast.walk(tree)
    )


class _RecordingSession:
    def __init__(self):
        self.statements = []
        self.commits = 0

    async def execute(self, statement):
        if getattr(statement, "__visit_name__", None) == "delete":
            self.statements.append(statement)
            return None
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))

    async def flush(self):
        return None

    async def commit(self):
        self.commits += 1


@pytest.mark.asyncio
async def test_empty_default_seed_reset_issues_no_deletes():
    session = _RecordingSession()
    deleted = await SeedService._clear_seed_rows_if_forced(
        session,
        force=False,
        institution_id=1,
    )
    assert deleted is False
    assert session.statements == []
    assert session.commits == 0


def test_forced_seed_requires_allowlisted_exact_credential_free_target():
    target_url = make_url("postgresql+asyncpg://seed_user:do-not-show@db.internal:5544/disposable")
    identity = database_target_identity(target_url)
    assert identity == "postgresql+asyncpg://seed_user@db.internal:5544/disposable"
    assert "seed_user" in identity
    assert "do-not-show" not in identity
    with pytest.raises(RuntimeError, match="query options"):
        database_target_identity(make_url(
            "postgresql+asyncpg://user:password@db.internal/disposable?options=-csearch_path%3Dtenant"
        ))

    with pytest.raises(RuntimeError, match="not on the disposable-target allowlist"):
        authorize_forced_seed(target_url, confirmation=identity, allowlist="")
    with pytest.raises(RuntimeError, match="exact configured target identity"):
        authorize_forced_seed(target_url, confirmation=None, allowlist=identity)
    assert authorize_forced_seed(target_url, confirmation=identity, allowlist=identity) == identity


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg:///seed_db",
        "postgresql+asyncpg://seed_user@db.internal/seed_db",
        "postgresql+asyncpg://seed_user@db.internal:5432",
    ],
)
def test_forced_seed_rejects_url_components_inherited_from_environment(url):
    with pytest.raises(RuntimeError, match="requires explicit database URL components"):
        database_target_identity(make_url(url))


@pytest.mark.asyncio
async def test_forced_seed_rejects_unallowlisted_target_before_database_setup(monkeypatch):
    from app.core import seed_full_database

    async def unexpected_database_setup():
        raise AssertionError("unsafe forced seed reached database setup")

    monkeypatch.setattr(seed_full_database, "ensure_database", unexpected_database_setup)
    monkeypatch.delenv(seed_full_database.DISPOSABLE_TARGET_ALLOWLIST_ENV, raising=False)
    with pytest.raises(RuntimeError, match="not on the disposable-target allowlist"):
        await seed_full_database.seed_database(force=True)


@pytest.mark.asyncio
async def test_direct_forced_seed_service_call_requires_same_target_authorization(monkeypatch):
    from app.core.seed_safety import DISPOSABLE_TARGET_ALLOWLIST_ENV

    monkeypatch.delenv(DISPOSABLE_TARGET_ALLOWLIST_ENV, raising=False)
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with AsyncSession(engine) as session:
            session.info["institution_id"] = 1
            with pytest.raises(RuntimeError, match="not on the disposable-target allowlist"):
                await SeedService.auto_seed_if_empty(
                    session,
                    force=True,
                    institution_id=1,
                    force_target_confirmation="sqlite:///:memory:",
                )
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_reset_fails_closed_before_any_global_delete(monkeypatch):
    session = _RecordingSession()
    monkeypatch.setattr(seed_service, "_SEED_RESET_MODELS", (Institution,))

    with pytest.raises(RuntimeError, match="without institution_id"):
        await SeedService._clear_seed_rows_if_forced(
            session,
            force=True,
            institution_id=1,
        )
    assert session.statements == []
    assert session.commits == 0


@pytest.mark.asyncio
async def test_forced_reset_scopes_every_delete_to_the_selected_tenant():
    session = _RecordingSession()
    deleted = await SeedService._clear_seed_rows_if_forced(
        session,
        force=True,
        institution_id=17,
    )
    assert deleted is True
    assert len(session.statements) == len(seed_service._SEED_RESET_MODELS)
    assert session.commits == 0
    for statement in session.statements:
        assert statement.whereclause is not None
        sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
        assert ".institution_id = 17" in sql


def test_seed_section_and_version_updates_include_tenant_scope():
    section_sql = str(_section_anchor_room_update(8, 21, 17).compile(
        compile_kwargs={"literal_binds": True}
    ))
    version_sql = str(_unset_current_timetable_versions(4, 17).compile(
        compile_kwargs={"literal_binds": True}
    ))
    assert "sections.institution_id = 17" in section_sql
    assert "sections.id = 8" in section_sql
    assert "timetable_versions.institution_id = 17" in version_sql
    assert "timetable_versions.academic_year_id = 4" in version_sql


def test_program_department_fk_is_tenant_scoped_and_selectively_nulls_department():
    table = BaseModel.metadata.tables["programs"]
    fk = next(
        constraint for constraint in table.foreign_key_constraints
        if constraint.name == "fk_programs_department_tenant"
    )
    assert [element.parent.name for element in fk.elements] == ["institution_id", "dept_id"]
    assert [element.target_fullname for element in fk.elements] == [
        "departments.institution_id", "departments.id",
    ]
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert "ON DELETE SET NULL (dept_id)" in ddl


@pytest.mark.asyncio
async def test_program_cannot_reference_another_tenants_department():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)

    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            session.add_all([
                Institution(id=1, short_name="T1", name="Tenant One"),
                Institution(id=2, short_name="T2", name="Tenant Two"),
            ])
            await session.commit()

            session.info["institution_id"] = 2
            foreign_department = Department(
                institution_id=2,
                code="ACSE",
                name="Tenant Two Department",
            )
            session.add(foreign_department)
            await session.commit()

            session.info["institution_id"] = 1
            session.add(Program(
                institution_id=1,
                dept_id=foreign_department.id,
                code="P1",
                name="Tenant One Program",
            ))
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_forced_seed_failure_rolls_back_reset_and_never_commits_partial_seed(monkeypatch):
    class FailingSeedSession:
        def __init__(self):
            self.info = {}
            self.bind = SimpleNamespace(url=make_url("sqlite+aiosqlite:///:memory:"))
            self.delete_count = 0
            self.commit_count = 0
            self.rollback_count = 0

        async def execute(self, statement):
            if getattr(statement, "__visit_name__", None) == "delete":
                self.delete_count += 1
                return None
            if "timetable_versions" in str(statement):
                return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))
            raise RuntimeError("injected failure after reset deletes")

        async def flush(self):
            return None

        async def commit(self):
            self.commit_count += 1

        async def rollback(self):
            self.rollback_count += 1

    monkeypatch.setattr(seed_service, "authorize_forced_seed", lambda *args, **kwargs: "ok")
    session = FailingSeedSession()

    with pytest.raises(RuntimeError, match="injected failure"):
        await SeedService.auto_seed_if_empty(session, force=True, institution_id=1)

    assert session.delete_count == len(seed_service._SEED_RESET_MODELS)
    assert session.commit_count == 0
    assert session.rollback_count == 1


def test_qualification_upsert_is_tenant_key_scoped_for_supported_dialects():
    from sqlalchemy.dialects import postgresql, sqlite

    value = [{"faculty_id": 5, "subject": "CS101"}]
    pg_stmt = studio_qualifications._qualification_upsert_statement(17, value, "postgresql")
    sqlite_stmt = studio_qualifications._qualification_upsert_statement(17, value, "sqlite")
    for stmt, dialect in ((pg_stmt, postgresql.dialect()), (sqlite_stmt, sqlite.dialect())):
        sql = str(stmt.compile(dialect=dialect)).replace('"key"', "key")
        assert "ON CONFLICT (institution_id, key) DO UPDATE" in sql
        assert "institution_id" in sql
        assert "value" in sql


@pytest.mark.asyncio
async def test_qualification_save_fails_closed_without_tenant_context(monkeypatch):
    class NoTenantSession:
        info = {}

    monkeypatch.setattr(studio_qualifications, "current_institution_id", lambda: None)
    with pytest.raises(ValueError, match="Authenticated institution context is required"):
        await studio_qualifications.save_qualifications(NoTenantSession(), [])


@pytest.mark.asyncio
async def test_qualification_read_returns_empty_without_query_when_tenant_is_missing(monkeypatch):
    class NoTenantSession:
        info = {}

        async def scalar(self, statement):
            raise AssertionError("tenantless qualification read must not query the database")

    monkeypatch.setattr(studio_qualifications, "current_institution_id", lambda: None)
    assert await studio_qualifications.read_qualifications(NoTenantSession()) == []


@pytest.mark.asyncio
async def test_concurrent_write_engine_rejects_duplicate_mutation_ids_before_reads():
    db = AsyncMock()
    with patch(
        "app.services.timetable_service.TimetableService.get_version_timetable",
        new_callable=AsyncMock,
    ) as get_timetable:
        with pytest.raises(ValueError, match="Duplicate timetable entry IDs"):
            await ConcurrentWriteEngine.apply_batch_changes_safe(
                db,
                version_id=12,
                mutations=[{"id": 9, "period": 2}, {"id": 9, "period": 3}],
            )
    get_timetable.assert_not_awaited()
    db.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_concurrent_write_engine_locks_version_before_fresh_conflict_validation():
    from app.models.timetable import TimetableVersion

    db = AsyncMock()
    db.info = {"institution_id": 17}
    db.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))
    events = []
    statements = []
    version_row = SimpleNamespace(id=12, institution_id=17, is_current=False)
    entry_row = SimpleNamespace(
        id=9,
        version_token=1,
        time_slot=SimpleNamespace(day="MON", period=1),
        time_slot_id=1,
        room_id=None,
        faculty_ids=[],
    )

    async def execute(statement, *args, **kwargs):
        statements.append(statement)
        entities = [d["entity"] for d in getattr(statement, "column_descriptions", [])]
        if TimetableVersion in entities or not entities:
            events.append("version_lock")
            return SimpleNamespace(scalar_one_or_none=lambda: version_row, scalars=lambda: SimpleNamespace(all=lambda: [version_row]))
        events.append("entry_lock")
        return SimpleNamespace(scalar_one_or_none=lambda: version_row, scalars=lambda: SimpleNamespace(all=lambda: [entry_row]))

    async def fresh_schedule(*args, **kwargs):
        events.append("fresh_schedule")
        assert kwargs["bypass_cache"] is True
        return {"entries": [{"id": 9, "day": "MON", "period": 1}]}

    class ConflictCheckerProbe:
        def detect(self, entries):
            events.append("conflict_validation")
            return SimpleNamespace(total_hard_violations=0)

    db.execute.side_effect = execute
    db.commit.side_effect = lambda: events.append("commit")
    with patch(
        "app.services.timetable_service.TimetableService.get_version_timetable",
        side_effect=fresh_schedule,
    ), patch(
        "app.services.concurrent_write_engine.ConflictChecker",
        ConflictCheckerProbe,
    ), patch(
        "app.services.write_tools.resolve_lookup_maps",
        new_callable=AsyncMock,
        return_value={"slots": {}, "rooms": {}, "faculty_by_name": {}, "faculty_by_key": {}},
    ), patch(
        "app.core.redis_cache.RedisCacheManager.invalidate_version_cache",
        new_callable=AsyncMock,
    ):
        await ConcurrentWriteEngine.apply_batch_changes_safe(
            db,
            version_id=12,
            mutations=[{"id": 9}],
        )

    version_lock_stmts = [
        s for s in statements
        if hasattr(s, "column_descriptions") and TimetableVersion in [d["entity"] for d in s.column_descriptions]
    ]
    assert version_lock_stmts
    assert any(s._for_update_arg is not None for s in version_lock_stmts)
    assert version_lock_stmts[-1].whereclause is not None
    assert "timetable_versions.institution_id = 17" in str(
        statements[0].compile(compile_kwargs={"literal_binds": True})
    )
    assert events.index("version_lock") < events.index("fresh_schedule")
    assert events.index("fresh_schedule") < events.index("conflict_validation")
    assert events.index("conflict_validation") < events.index("entry_lock")
    assert events.index("entry_lock") < events.index("commit")


@pytest.mark.parametrize(
    ("table_name", "constraint_name", "nullable_column"),
    [
        ("academic_regulations", "fk_regulations_program_composite", "program_id"),
        ("room_profiles", "fk_room_profiles_campus_composite", "campus_id"),
        ("room_profiles", "fk_room_profiles_building_composite", "building_id"),
        ("section_profiles", "fk_section_profiles_campus_composite", "campus_id"),
        ("section_profiles", "fk_section_profiles_program_composite", "program_id"),
        ("section_profiles", "fk_section_profiles_regulation_composite", "regulation_id"),
    ],
)
def test_optional_tenant_fk_ddl_preserves_institution_id(table_name, constraint_name, nullable_column):
    table = BaseModel.metadata.tables[table_name]
    ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert f"CONSTRAINT {constraint_name}" in ddl
    assert f"ON DELETE SET NULL ({nullable_column})" in ddl
    sqlite_ddl = str(CreateTable(table).compile(dialect=sqlite.dialect()))
    assert f"CONSTRAINT {constraint_name}" in sqlite_ddl
    assert "ON DELETE RESTRICT" in sqlite_ddl
    assert "ON DELETE SET NULL" not in sqlite_ddl


@pytest.mark.asyncio
async def test_sqlite_metadata_parent_deletes_are_restricted_for_all_optional_tenant_fks():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_sqlite_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)

    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            session.info["institution_id"] = 1
            session.add(Institution(id=1, short_name="TENANT", name="Tenant"))
            await session.flush()
            department = Department(institution_id=1, code="D", name="Department")
            academic_year = AcademicYear(
                institution_id=1, year=2026, semester=1, label="2026-27 S1"
            )
            campus = Campus(institution_id=1, code="C", name="Campus")
            session.add_all([department, academic_year, campus])
            await session.flush()

            branch = Branch(
                institution_id=1, code="B", name="Branch", dept_id=department.id
            )
            session.add(branch)
            await session.flush()
            building = Building(
                institution_id=1, campus_id=campus.id, code="BLD", name="Building"
            )
            program = Program(
                institution_id=1, dept_id=department.id, code="P", name="Program"
            )
            room = Room(
                institution_id=1,
                dept_id=department.id,
                code="R1",
                room_type="classroom",
                capacity=30,
                block="A",
            )
            session.add_all([building, program, room])
            await session.flush()
            regulation = AcademicRegulation(
                institution_id=1,
                program_id=program.id,
                code="REG",
                name="Regulation",
            )
            section = Section(
                institution_id=1,
                branch_id=branch.id,
                academic_year_id=academic_year.id,
                year_level=2,
                label="A",
                name="II CS-A",
                strength=30,
            )
            session.add_all([regulation, section])
            await session.flush()

            room_profile = RoomProfile(
                institution_id=1,
                room_id=room.id,
                campus_id=campus.id,
                building_id=building.id,
            )
            section_profile = SectionProfile(
                institution_id=1,
                section_id=section.id,
                campus_id=campus.id,
                program_id=program.id,
                regulation_id=regulation.id,
            )
            session.add_all([room_profile, section_profile])
            await session.commit()

            # Each delete is blocked by its profile reference. This verifies
            # SQLite's metadata-created schema never nulls institution_id.
            for model, row_id in (
                (AcademicRegulation, regulation.id),
                (Building, building.id),
                (Campus, campus.id),
                (Program, program.id),
            ):
                parent = await session.get(model, row_id)
                await session.delete(parent)
                with pytest.raises(IntegrityError):
                    await session.commit()
                await session.rollback()
    finally:
        await engine.dispose()


def test_phase3_tables_inherit_timezone_aware_utc_timestamp_columns():
    phase3_tables = (
        "campuses", "buildings", "programs", "academic_regulations",
        "calendar_shifts", "room_profiles", "section_profiles", "subject_profiles",
    )
    for table_name in phase3_tables:
        table = BaseModel.metadata.tables[table_name]
        assert table.c.created_at.type.timezone is True
        assert table.c.updated_at.type.timezone is True


def test_timetable_entry_metadata_does_not_duplicate_section_slot_index():
    indexes = [
        tuple(str(expr) for expr in index.expressions)
        for index in TimetableEntry.__table__.indexes
    ]
    section_slot_key = (
        "timetable_entries.timetable_version_id",
        "timetable_entries.section_id",
        "timetable_entries.time_slot_id",
    )
    assert indexes.count(section_slot_key) == 1
    assert any(
        index.name == "idx_tt_entries_covering"
        and tuple(str(expr) for expr in index.expressions) == section_slot_key
        for index in TimetableEntry.__table__.indexes
    )


def test_forward_migration_is_current_head_and_contains_guarded_repairs(monkeypatch):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend_root = Path(__file__).resolve().parents[1]
    migration_path = (
        backend_root / "alembic" / "versions" / "20261130_phase3_schema_integrity.py"
    )
    spec = importlib.util.spec_from_file_location("phase3_schema_integrity", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert migration.down_revision == "20261130_year_calendars"
    assert scripts.get_revision("20261130_source_revision").down_revision == migration.revision
    assert scripts.get_revision("20261130_time_slot_scope").down_revision == "20261130_source_revision"
    assert len(scripts.get_heads()) == 1
    assert "20261203_tenant_idx_dedup" in {rev.revision for rev in scripts.walk_revisions()}

    statements = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    migration.upgrade()
    sql = "\n".join(str(statement) for statement in statements)
    assert "AT TIME ZONE %L" in sql and "'UTC'" in sql
    assert "cross-tenant references exist" in sql
    assert "FOREIGN KEY (institution_id, dept_id)" in sql
    assert "ON DELETE SET NULL (dept_id)" in sql
    assert "idx_tt_entries_section_slot" in sql
    assert "idx_tt_entries_covering" in sql
    assert "indkey::TEXT" in sql
    assert "indpred" in sql
    assert "indisunique" in sql
    assert "Cannot remove idx_tt_entries_section_slot" in sql


def test_notification_simulated_migration_creates_missing_enum_before_alter(monkeypatch):
    backend_root = Path(__file__).resolve().parents[1]
    migration_path = (
        backend_root / "alembic" / "versions" / "20261130_notification_simulated_status.py"
    )
    spec = importlib.util.spec_from_file_location("notification_simulated_status", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    statements = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    migration.upgrade()

    sql = "\n".join(str(statement) for statement in statements)
    assert "to_regtype('notificationstatus') IS NULL" in sql
    assert "CREATE TYPE notificationstatus AS ENUM" in sql
    assert "'PENDING', 'DELIVERED', 'FAILED', 'ACKNOWLEDGED'" in sql
    assert "ALTER TYPE notificationstatus ADD VALUE IF NOT EXISTS 'SIMULATED'" in sql
