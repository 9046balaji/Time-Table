from __future__ import annotations

import importlib.util
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def _load_migration():
    backend = Path(__file__).resolve().parents[1]
    path = backend / "alembic" / "versions" / "20261202_calendar_pk_dedup.py"
    spec = importlib.util.spec_from_file_location("calendar_pk_dedup", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return backend, migration


def _load_tenant_index_migration():
    backend = Path(__file__).resolve().parents[1]
    path = backend / "alembic" / "versions" / "20261203_deduplicate_institution_indexes.py"
    spec = importlib.util.spec_from_file_location("tenant_index_dedup", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return backend, migration


def test_calendar_exception_models_do_not_declare_standalone_id_indexes():
    import app.models  # noqa: F401
    from app.models.base import BaseModel

    table_names = (
        "calendar_publication_approvals",
        "calendar_event_series",
        "calendar_occurrence_mutations",
        "calendar_exception_outbox",
    )
    for table_name in table_names:
        table = BaseModel.metadata.tables[table_name]
        assert table.c.id.primary_key
        id_only_indexes = [
            index.name for index in table.indexes
            if tuple(column.name for column in index.columns) == ("id",)
        ]
        assert id_only_indexes == [], f"{table_name} has redundant standalone id indexes: {id_only_indexes}"


def test_calendar_pk_dedup_migration_checks_catalog_and_restores_indexes_on_downgrade(monkeypatch):
    backend, migration = _load_migration()
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert migration.down_revision == "20261202_timeslot_shift_uq"
    assert scripts.get_revision(migration.down_revision) is not None
    assert len(scripts.get_heads()) == 1
    assert scripts.get_revision("20261202_faculty_preferences").down_revision == migration.revision

    statements: list[str] = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    migration.upgrade()
    sql = "\n".join(statements)
    for _table, index_name in migration._INDEXES:
        assert index_name in sql
    assert "pg_catalog.pg_index" in sql
    assert "idx.indisprimary" in sql
    assert "idx.indkey::text" in sql
    assert "idx.indclass::text" in sql
    assert "idx.indcollation::text" in sql
    assert "idx.indoption::text" in sql
    assert "DROP INDEX public.%I" in sql
    assert "expected table public.% is missing" in sql
    assert "index_name_count <> 1 OR expected_name_count <> 1" in sql
    assert "IF index_name_count = 0 THEN" in sql
    assert "index_name_count > 0 AND (index_name_count <> 1 OR expected_name_count <> 1)" in sql
    assert "named_index.is_unique" in sql
    assert "named_index.attribute_count <> 1" in sql
    assert "named_index.access_method <> 'btree'" in sql
    assert "named_index.key_vector <> primary_key_index.key_vector" in sql
    assert "Refusing to drop" in sql

    statements.clear()
    migration.downgrade()
    downgrade_sql = "\n".join(statements)
    for _table, index_name in migration._INDEXES:
        assert index_name in downgrade_sql
    assert "CREATE INDEX %I ON public.%I USING btree (id)" in downgrade_sql
    assert "expected table public.% is missing" in downgrade_sql
    assert "index_name_count <> 1 OR expected_name_count <> 1" in downgrade_sql
    assert "has_no_expressions" in downgrade_sql
    assert "IF index_name_count = 1 THEN" in downgrade_sql
    assert "IF NOT FOUND THEN" in downgrade_sql
    assert "named_index.is_unique" in downgrade_sql
    assert "named_index.attribute_count <> 1" in downgrade_sql
    assert "named_index.access_method <> 'btree'" in downgrade_sql
    assert "named_index.key_vector <> primary_key_index.key_vector" in downgrade_sql
    assert "named_index.first_key_name <> primary_key_index.first_key_name" in downgrade_sql
    assert "CONTINUE;" in downgrade_sql
    assert "CREATE INDEX %I ON public.%I USING btree (id)" in downgrade_sql
    assert "Refusing calendar index restore" in downgrade_sql


def test_tenant_index_dedup_migration_is_forward_only_in_chain_and_reversible(monkeypatch):
    backend, migration = _load_tenant_index_migration()
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert migration.down_revision == "20261203_calendar_scope"
    assert len(migration.revision) <= 32, "Alembic revision IDs must fit alembic_version.version_num"
    assert len(scripts.get_heads()) == 1
    assert migration.revision in {rev.revision for rev in scripts.walk_revisions()}
    assert scripts.get_revision(migration.down_revision) is not None

    import app.models  # noqa: F401
    from app.models.base import BaseModel

    expected_pairs = {
        "users": "idx_users_institution_id",
        "institution_period_config": "idx_period_config_institution_id",
        "institution_constraint_config": "idx_inst_constraint_institution_id",
        "institutional_mandatory_sessions": "idx_inst_mandatory_institution_id",
        "elective_baskets": "idx_elective_baskets_institution_id",
        "elective_basket_subjects": "idx_elective_basket_subjects_inst_id",
        "section_batches": "idx_section_batches_institution_id",
    }
    assert dict((table, name) for table, name in migration._DUPLICATE_TENANT_INDEXES) == expected_pairs
    for table_name in expected_pairs:
        table = BaseModel.metadata.tables[table_name]
        model_indexes = {
            index.name: tuple(column.name for column in index.columns)
            for index in table.indexes
        }
        assert model_indexes[f"ix_{table_name}_institution_id"] == ("institution_id",)
    from app.models.academic_year import AcademicYear

    assert "uq_academic_years_inst_id" in {
        constraint.name for constraint in AcademicYear.__table__.constraints
    }

    statements: list[str] = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    migration.upgrade()
    upgrade_sql = "\n".join(statements)
    for _table, index_name in migration._DUPLICATE_TENANT_INDEXES:
        assert f"DROP INDEX IF EXISTS public.{index_name}" in upgrade_sql
    assert "DROP CONSTRAINT IF EXISTS uq_academic_years_policy_tenant_id" in upgrade_sql
    assert "CASCADE" not in upgrade_sql

    statements.clear()
    migration.downgrade()
    downgrade_sql = "\n".join(statements)
    assert "uq_academic_years_policy_tenant_id" in downgrade_sql
    assert "UNIQUE (institution_id, id)" in downgrade_sql
    for table_name, index_name in migration._DUPLICATE_TENANT_INDEXES:
        assert f"CREATE INDEX IF NOT EXISTS {index_name} ON public.{table_name} (institution_id)" in downgrade_sql
