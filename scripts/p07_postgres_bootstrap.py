"""Guarded bootstrap for a fresh disposable PostgreSQL test database.

The checked-in schema-only dump is frozen at Alembic revision
20261111_tenant_fk_integrity. This utility loads that exact schema, records
only that exact revision, then applies later migrations. It never creates or
drops databases and refuses targets outside the labelled local test lane.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import asyncpg
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))
from app.testing.frozen_schema_bootstrap import (
    BASELINE,
    BASELINE_SHA256,
    MANIFEST,
    SOURCE_REVISION,
    _asyncpg_url,
    _is_empty,
    _load_baseline,
    _load_sql,
    _schema_manifest,
)


def _target_url() -> str:
    raw = os.environ.get("P07_BOOTSTRAP_DATABASE_URL", "")
    if not raw:
        raise RuntimeError("Set P07_BOOTSTRAP_DATABASE_URL to the explicitly named fresh disposable database")
    url = make_url(raw)
    local_lane = url.host in {"127.0.0.1", "localhost"} and url.port == 15433
    p10_internal_lane = (
        url.host == "p10-postgres"
        and url.port == 5432
        and bool(re.fullmatch(r"\d{8}T\d{6}-[0-9a-f]{10}", os.environ.get("P07_BOOTSTRAP_P10_NETWORK", "")))
    )
    if (url.drivername != "postgresql+asyncpg" or not (local_lane or p10_internal_lane)
            or not re.fullmatch(r"p07_fresh_[0-9a-f]{12}", url.database or "")
            or url.username not in {"codex", "postgres"}):
        raise RuntimeError(
            "Refusing bootstrap: target must be a local PostgreSQL test DB on port 15433 "
            "or a P10-labelled p10-postgres target on the isolated container network, "
            "named p07_fresh_<12 hex>"
        )
    return raw



def _bootstrap() -> dict:
    url = _target_url()
    # Keep the asyncpg portions outside Alembic's sync entry points: env.py uses
    # asyncio.run() itself when Alembic opens an async PostgreSQL connection.
    expected = asyncio.run(_load_baseline(url))
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    # alembic/env.py prioritizes MIGRATION_DATABASE_URL; isolate this invocation
    # from any application DATABASE_URL inherited from the shell.
    prior = os.environ.get("MIGRATION_DATABASE_URL")
    os.environ["MIGRATION_DATABASE_URL"] = url
    try:
        command.stamp(config, SOURCE_REVISION)
        command.upgrade(config, "head")
    finally:
        if prior is None:
            os.environ.pop("MIGRATION_DATABASE_URL", None)
        else:
            os.environ["MIGRATION_DATABASE_URL"] = prior

    async def revision_summary() -> dict:
        connection = await asyncpg.connect(_asyncpg_url(url))
        try:
            revisions = await connection.fetch("SELECT version_num FROM alembic_version ORDER BY version_num")
            from alembic.script import ScriptDirectory
            expected_heads = ScriptDirectory.from_config(config).get_heads()
            head_values = [row["version_num"] for row in revisions]
            if sorted(head_values) != sorted(expected_heads):
                raise RuntimeError(f"Expected Alembic heads {expected_heads}, found {head_values}")
            return {
                "database": (await connection.fetchval("SELECT current_database()")),
                "baseline_revision": SOURCE_REVISION,
                "alembic_revisions": [row["version_num"] for row in revisions],
                "baseline_sha256": BASELINE_SHA256,
                "manifest_object_groups": {key: len(value) for key, value in expected["objects"].items()},
                "head_count": len(head_values),
                "status": "upgraded_to_head" if head_values else "missing_revision",
            }
        finally:
            await connection.close()

    return asyncio.run(revision_summary())


def _capture_source_manifest() -> None:
    revision_sql = "SELECT version_num FROM alembic_version"
    revision = subprocess.run(
        ["docker", "exec", "vfstr_postgres", "psql", "-X", "-A", "-t", "-U", "vfstr",
         "-d", "phase1_staging_clone", "-c", revision_sql],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    if revision != SOURCE_REVISION:
        raise RuntimeError(f"Frozen source revision mismatch: expected {SOURCE_REVISION}, got {revision!r}")
    result = subprocess.run(
        ["docker", "exec", "-i", "vfstr_postgres", "psql", "-X", "-A", "-t", "-v",
         "ON_ERROR_STOP=1", "-U", "vfstr", "-d", "phase1_staging_clone", "-c",
         "SET search_path = '';\n" + MANIFEST_SQL],
        check=True, capture_output=True, text=True,
    )
    manifest = json.loads(result.stdout.strip().splitlines()[-1])
    if manifest["server_version"].split(".")[0] != "16":
        raise RuntimeError("Frozen source must be PostgreSQL 16")
    MANIFEST.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"source": "vfstr_postgres/phase1_staging_clone", "revision": revision,
                      "server_version": manifest["server_version"],
                      "manifest_object_groups": {key: len(value) for key, value in manifest["objects"].items()}}, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--capture-frozen-source-manifest", action="store_true",
                       help="read-only capture from the named, revision-guarded source clone")
    group.add_argument("--bootstrap", action="store_true",
                       help="load baseline and upgrade an explicitly guarded empty disposable DB")
    args = parser.parse_args()
    if args.capture_frozen_source_manifest:
        _capture_source_manifest()
    else:
        print(json.dumps(_bootstrap(), indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"P07 bootstrap failed closed: {exc}", file=sys.stderr)
        raise SystemExit(2)
