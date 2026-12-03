from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest


def _load_migration():
    backend_root = Path(__file__).resolve().parents[1]
    migration_path = (
        backend_root / "alembic" / "versions" / "20261203_notif_retention_intent.py"
    )
    spec = importlib.util.spec_from_file_location("notification_retention_intent", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return migration


@pytest.mark.no_db
def test_notification_retention_downgrade_refuses_to_drop_archived_snapshots(monkeypatch):
    migration = _load_migration()
    statements = []

    class FakeBind:
        dialect = SimpleNamespace(name="postgresql")

        @staticmethod
        def execute(_statement):
            return SimpleNamespace(scalar_one=lambda: 1)

    monkeypatch.setattr(migration.op, "get_bind", lambda: FakeBind())
    monkeypatch.setattr(migration.op, "execute", statements.append)
    monkeypatch.setattr(migration.op, "alter_column", statements.append)
    monkeypatch.setattr(migration.op, "drop_column", statements.append)

    with pytest.raises(RuntimeError, match="NULL version_id rely on version_snapshot"):
        migration.downgrade()

    # The guard must run before removing the FK or changing/dropping any data-bearing schema.
    assert statements == []
