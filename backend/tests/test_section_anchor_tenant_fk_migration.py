"""Schema and migration contract for tenant-owned section anchor rooms."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def _load_migration():
    backend = Path(__file__).resolve().parents[1]
    path = backend / "alembic" / "versions" / "20261203_section_anchor_tenant.py"
    spec = importlib.util.spec_from_file_location("section_anchor_tenant", path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    return backend, migration


def test_section_anchor_tenant_migration_is_in_single_head_and_reversible(monkeypatch):
    backend, migration = _load_migration()
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    scripts = ScriptDirectory.from_config(config)

    assert migration.down_revision == "20261203_tenant_idx_dedup"
    assert len(migration.revision) <= 32
    assert scripts.get_revision(migration.down_revision) is not None
    assert len(scripts.get_heads()) == 1
    assert migration.revision in {rev.revision for rev in scripts.walk_revisions()}

    statements: list[str] = []
    created: list[tuple] = []
    dropped: list[tuple] = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    monkeypatch.setattr(migration.op, "create_foreign_key", lambda *args, **kwargs: created.append((args, kwargs)))
    monkeypatch.setattr(migration.op, "drop_constraint", lambda *args, **kwargs: dropped.append((args, kwargs)))

    migration.upgrade()
    preflight = "\n".join(statements)
    assert "section.institution_id <> room.institution_id" in preflight
    assert "Refusing section anchor tenant constraint" in preflight
    assert created == [((
        "fk_sections_anchor_room_tenant",
        "sections",
        "rooms",
        ["institution_id", "anchor_room_id"],
        ["institution_id", "id"],
    ), {"ondelete": "RESTRICT"})]

    migration.downgrade()
    assert dropped == [(("fk_sections_anchor_room_tenant", "sections"), {"type_": "foreignkey"})]
