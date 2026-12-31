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
    MANIFEST_SQL,
    SOURCE_REVISION,
    _asyncpg_url,
    _is_empty,
    _load_baseline,
    _load_sql,
    _schema_manifest,
)


AUTH_LOOKUP_ROLE = "timetable_auth_lookup"
AUTH_LOOKUP_ROLE_FLAGS = {
    "rolcanlogin": False,
    "rolsuper": False,
    "rolcreatedb": False,
    "rolcreaterole": False,
    "rolbypassrls": False,
    "rolinherit": False,
    "rolreplication": False,
    "rolconnlimit": -1,
}
APP_ROLE_FLAGS = {
    "rolcanlogin": True,
    "rolsuper": False,
    "rolcreatedb": False,
    "rolcreaterole": False,
    "rolbypassrls": False,
    "rolinherit": False,
    "rolreplication": False,
    "rolconnlimit": -1,
}


async def _ensure_auth_lookup_role(connection) -> bool:
    """Prepare the role referenced by the frozen schema's RLS policy.

    The schema-only dump intentionally excludes cluster roles. Since this
    bootstrap stamps past the migration that normally creates the role,
    provision only its empty least-privilege identity before loading the dump.
    Later migrations establish database-scoped grants and policies. Never
    repair an existing role here: unexpected attributes/memberships fail closed.
    """
    role = await connection.fetchrow(
        """SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole,
                  rolbypassrls, rolinherit, rolreplication, rolconnlimit
             FROM pg_roles WHERE rolname=$1""",
        AUTH_LOOKUP_ROLE,
    )
    created = role is None
    if created:
        await connection.execute(
            "CREATE ROLE timetable_auth_lookup NOLOGIN NOSUPERUSER NOCREATEDB "
            "NOCREATEROLE NOBYPASSRLS NOINHERIT NOREPLICATION"
        )
        role = await connection.fetchrow(
            """SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole,
                      rolbypassrls, rolinherit, rolreplication, rolconnlimit
                 FROM pg_roles WHERE rolname=$1""",
            AUTH_LOOKUP_ROLE,
        )
    actual = dict(role) if role is not None else {}
    if actual != AUTH_LOOKUP_ROLE_FLAGS:
        raise RuntimeError(
            "Refusing bootstrap: timetable_auth_lookup is absent or has unsafe role attributes"
        )
    memberships = await connection.fetchval(
        """SELECT count(*) FROM pg_auth_members
             WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname=$1)
                OR member=(SELECT oid FROM pg_roles WHERE rolname=$1)""",
        AUTH_LOOKUP_ROLE,
    )
    if memberships:
        raise RuntimeError("Refusing bootstrap: timetable_auth_lookup has role memberships")
    return created


def _validate_app_password(password: str) -> None:
    if len(password) < 32 or not password.isascii() or not password.isalnum():
        raise RuntimeError(
            "TIMETABLE_APP_PASSWORD must be a random ASCII alphanumeric secret of at least 32 characters"
        )


async def _ensure_app_role(connection, app_password: str | None = None) -> bool:
    """Create the restricted runtime login identity.

    The stamped schema (20261111_tenant_fk_integrity) predates the role-creation
    and password-setting migrations (20261106_phase1c_rls and
    20261107_phase1d_compatibility). When ``app_password`` is supplied (as in
    ``_bootstrap()``), assign it only when creating the role for the first time
    so existing cluster credentials are never silently rotated. Unexpected
    attributes or memberships fail closed.
    """
    if app_password is not None:
        _validate_app_password(app_password)
    role = await connection.fetchrow(
        """SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole,
                  rolbypassrls, rolinherit, rolreplication, rolconnlimit
             FROM pg_roles WHERE rolname=$1""",
        "timetable_app",
    )
    created = role is None
    if created:
        password_clause = f"PASSWORD '{app_password}' " if app_password is not None else ""
        await connection.execute(
            f"CREATE ROLE timetable_app LOGIN {password_clause}"
            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT NOREPLICATION"
        )
        role = await connection.fetchrow(
            """SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole,
                      rolbypassrls, rolinherit, rolreplication, rolconnlimit
                 FROM pg_roles WHERE rolname=$1""",
            "timetable_app",
        )
    actual = dict(role) if role is not None else {}
    if actual != APP_ROLE_FLAGS:
        raise RuntimeError("Refusing bootstrap: timetable_app is absent or has unsafe role attributes")
    memberships = await connection.fetchval(
        """SELECT count(*) FROM pg_auth_members
             WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname=$1)
                OR member=(SELECT oid FROM pg_roles WHERE rolname=$1)""",
        "timetable_app",
    )
    if memberships:
        raise RuntimeError("Refusing bootstrap: timetable_app has role memberships")
    return created


def _target_url() -> str:
    raw = os.environ.get("P07_BOOTSTRAP_DATABASE_URL", "")
    if not raw:
        raise RuntimeError("Set P07_BOOTSTRAP_DATABASE_URL to the explicitly named fresh disposable database")
    url = make_url(raw)
    configured_port = os.environ.get("TIMETABLE_TEST_POSTGRES_PORT", "15433")
    try:
        local_test_port = int(configured_port)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("TIMETABLE_TEST_POSTGRES_PORT must be a designated loopback test port") from exc
    if local_test_port not in {15433, 15434, 16433}:
        raise RuntimeError("TIMETABLE_TEST_POSTGRES_PORT must be a designated loopback test port")
    local_lane = url.host in {"127.0.0.1", "localhost"} and url.port == local_test_port
    p10_internal_lane = (
        url.host == "p10-postgres"
        and url.port == 5432
        and bool(re.fullmatch(r"\d{8}T\d{6}-[0-9a-f]{10}", os.environ.get("P07_BOOTSTRAP_P10_NETWORK", "")))
    )
    if (url.drivername != "postgresql+asyncpg" or not (local_lane or p10_internal_lane)
            or not re.fullmatch(r"p07_fresh_[0-9a-f]{12}", url.database or "")
            or url.username not in {"codex", "postgres"}):
        raise RuntimeError(
            f"Refusing bootstrap: target must be a local PostgreSQL test DB on port {local_test_port} "
            "or a P10-labelled p10-postgres target on the isolated container network, "
            "named p07_fresh_<12 hex>"
        )
    return raw



def _bootstrap() -> dict:
    url = _target_url()
    app_password = os.environ.get("TIMETABLE_APP_PASSWORD", "")
    _validate_app_password(app_password)
    # Keep the asyncpg portions outside Alembic's sync entry points: env.py uses
    # asyncio.run() itself when Alembic opens an async PostgreSQL connection.
    async def prepare_role_baseline() -> dict[str, bool]:
        connection = await asyncpg.connect(_asyncpg_url(url))
        try:
            # Do not create a cluster-wide role until the guarded target has
            # been proven empty. The frozen schema loader repeats this check.
            await _is_empty(connection)
            auth_created = await _ensure_auth_lookup_role(connection)
            app_created = await _ensure_app_role(connection, app_password)
            return {"timetable_auth_lookup": auth_created, "timetable_app": app_created}
        finally:
            await connection.close()

    roles_created = asyncio.run(prepare_role_baseline())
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
            app_url = make_url(url).set(
                drivername="postgresql",
                username="timetable_app",
                password=app_password,
            ).render_as_string(hide_password=False)
            app_conn = await asyncpg.connect(app_url)
            try:
                app_login_user = await app_conn.fetchval("SELECT current_user")
                if app_login_user != "timetable_app":
                    raise RuntimeError(f"Expected timetable_app login identity, got {app_login_user!r}")
            finally:
                await app_conn.close()
            return {
                "database": (await connection.fetchval("SELECT current_database()")),
                "baseline_revision": SOURCE_REVISION,
                "alembic_revisions": [row["version_num"] for row in revisions],
                "baseline_sha256": BASELINE_SHA256,
                "baseline_roles_created": roles_created,
                "app_role_login_verified": True,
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
