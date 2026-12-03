from __future__ import annotations

import importlib.util
from pathlib import Path


def test_time_slot_calendar_scope_migration_is_forward_and_preserves_legacy_rows(monkeypatch):
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend = Path(__file__).resolve().parents[1]
    path = backend / "alembic" / "versions" / "20261130_time_slot_calendar_scope.py"
    spec = importlib.util.spec_from_file_location("time_slot_calendar_scope", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert migration.down_revision == "20261130_source_revision"
    assert scripts.get_revision("20261130_notify_status").down_revision == migration.revision
    assert scripts.get_heads() == ["20261203_tenant_idx_dedup"]

    statements = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    migration.upgrade()
    sql = "\n".join(str(statement) for statement in statements)
    assert "DROP INDEX IF EXISTS uq_time_slots_tenant_scope" in sql
    assert "academic_year_id IS NULL AND period IS NOT NULL" in sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS uq_time_slots_year_shift_coordinate" in sql
    assert "uq_time_slots_year_shift_break_interval" in sql
    assert "DEFAULT 'REGULAR'" in sql

    from app.models.time_slot import TimeSlot
    coordinate_index = next(
        index for index in TimeSlot.__table__.indexes
        if index.name == "uq_time_slots_year_shift_coordinate"
    )
    assert [column.name for column in coordinate_index.columns] == [
        "institution_id", "academic_year_id", "shift_code", "day", "period",
    ]
