"""Guard PostgreSQL Alembic revision identifiers against its varchar(32) limit."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory


def test_revision_ids_fit_alembic_version_and_settings_migration_stays_chained():
    backend_root = Path(__file__).resolve().parents[1]
    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "alembic"))
    script = ScriptDirectory.from_config(config)

    revisions = list(script.walk_revisions())
    assert revisions
    assert all(len(revision.revision) <= 32 for revision in revisions)

    settings_revision = script.get_revision("20261129_settings_hist")
    assert settings_revision.down_revision == "20261129_whatif_run"
    assert len(script.get_heads()) == 1
