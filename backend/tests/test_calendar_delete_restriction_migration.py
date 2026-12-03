from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_migration():
    backend = Path(__file__).resolve().parents[1]
    path = backend / "alembic" / "versions" / "20261201_restrict_academic_year_calendar_deletes.py"
    spec = importlib.util.spec_from_file_location("calendar_delete_restrict", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_calendar_delete_migration_restricts_each_year_scoped_calendar_table(monkeypatch):
    migration = _load_migration()
    statements: list[str] = []
    monkeypatch.setattr(migration.op, "execute", statements.append)

    migration.upgrade()

    sql = "\n".join(statements)
    assert migration.down_revision == "20261130_shift_owner"
    assert "fk_calendar_shifts_year_tenant" in sql
    assert "fk_period_config_year_tenant" in sql
    assert "fk_time_slots_year_tenant" in sql
    assert sql.count("ON DELETE RESTRICT") == 3
    assert "ON DELETE CASCADE" not in sql


def test_calendar_delete_migration_downgrade_does_not_restore_cascade(monkeypatch):
    migration = _load_migration()
    statements: list[str] = []
    monkeypatch.setattr(migration.op, "execute", statements.append)

    migration.downgrade()

    assert len(statements) == 1
    assert "Refusing to restore cascading academic-year calendar deletes" in statements[0]
