"""Verified schema-only baseline loader shared by disposable acceptance lanes.

The SQL and manifest are frozen at Alembic revision
``20261111_tenant_fk_integrity``. This module imports schema objects only; it
refuses row data, role/ACL statements, and non-empty targets.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

import asyncpg


BACKEND = Path(__file__).resolve().parents[2]
BASELINE = BACKEND / "alembic" / "bootstrap" / "phase1_clone_20261111_schema.sql"
MANIFEST = BACKEND / "alembic" / "bootstrap" / "phase1_clone_20261111_manifest.json"
SOURCE_REVISION = "20261111_tenant_fk_integrity"
BASELINE_SHA256 = "32d0ee0fe7cc02c7dc8d855b9c39b86838443107a592c7458feae16fa1b8c2a2"


MANIFEST_SQL = r"""
SELECT jsonb_build_object(
  'server_version', current_setting('server_version'),
  'objects', jsonb_build_object(
    'schemas', (SELECT coalesce(jsonb_agg(nspname ORDER BY nspname), '[]'::jsonb)
                FROM pg_namespace WHERE nspname NOT IN ('pg_catalog','information_schema')
                  AND nspname NOT LIKE 'pg_toast%'),
    'relations', (SELECT coalesce(jsonb_agg(jsonb_build_array(n.nspname,c.relname,c.relkind,
                    c.relpersistence,c.relrowsecurity,c.relforcerowsecurity,c.reloptions)
                    ORDER BY n.nspname,c.relname), '[]'::jsonb)
                  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                  WHERE n.nspname NOT IN ('pg_catalog','information_schema')
                    AND n.nspname NOT LIKE 'pg_toast%' AND c.relkind IN ('r','p','v','m','S','f')),
    'columns', (SELECT coalesce(jsonb_agg(jsonb_build_array(table_schema,table_name,column_name,
                    ordinal_position,data_type,udt_schema,udt_name,is_nullable,column_default,
                    character_maximum_length,numeric_precision,numeric_scale,is_identity,
                    identity_generation,is_generated,generation_expression)
                    ORDER BY table_schema,table_name,ordinal_position), '[]'::jsonb)
                FROM information_schema.columns
                WHERE table_schema NOT IN ('pg_catalog','information_schema')
                  AND table_schema NOT LIKE 'pg_toast%'),
    'constraints', (SELECT coalesce(jsonb_agg(jsonb_build_array(n.nspname,t.relname,c.conname,
                    c.contype,c.condeferrable,c.condeferred,c.convalidated,
                    pg_get_constraintdef(c.oid,true)) ORDER BY n.nspname,t.relname,c.conname), '[]'::jsonb)
                    FROM pg_constraint c JOIN pg_class t ON t.oid=c.conrelid
                    JOIN pg_namespace n ON n.oid=t.relnamespace
                    WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'),
    'indexes', (SELECT coalesce(jsonb_agg(jsonb_build_array(schemaname,tablename,indexname,indexdef)
                    ORDER BY schemaname,tablename,indexname), '[]'::jsonb)
                FROM pg_indexes WHERE schemaname NOT IN ('pg_catalog','information_schema')
                  AND schemaname NOT LIKE 'pg_toast%'),
    'functions', (SELECT coalesce(jsonb_agg(jsonb_build_array(n.nspname,p.proname,
                    pg_get_function_identity_arguments(p.oid),pg_get_function_result(p.oid),
                    l.lanname,p.prokind,p.prosecdef,p.provolatile,p.proconfig,
                    md5(pg_get_functiondef(p.oid))) ORDER BY n.nspname,p.proname,
                    pg_get_function_identity_arguments(p.oid)), '[]'::jsonb)
                  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                  JOIN pg_language l ON l.oid=p.prolang
                  WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'),
    'views', (SELECT coalesce(jsonb_agg(jsonb_build_array(n.nspname,c.relname,c.relkind,
                    pg_get_viewdef(c.oid,true)) ORDER BY n.nspname,c.relname), '[]'::jsonb)
              FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
              WHERE n.nspname NOT IN ('pg_catalog','information_schema')
                AND c.relkind IN ('v','m')),
    'triggers', (SELECT coalesce(jsonb_agg(jsonb_build_array(n.nspname,t.relname,g.tgname,
                    g.tgenabled,pg_get_triggerdef(g.oid,true)) ORDER BY n.nspname,t.relname,g.tgname), '[]'::jsonb)
                 FROM pg_trigger g JOIN pg_class t ON t.oid=g.tgrelid
                 JOIN pg_namespace n ON n.oid=t.relnamespace
                 WHERE NOT g.tgisinternal AND n.nspname NOT IN ('pg_catalog','information_schema')
                   AND n.nspname NOT LIKE 'pg_toast%'),
    'policies', (SELECT coalesce(jsonb_agg(jsonb_build_array(schemaname,tablename,policyname,
                    permissive,roles,cmd,qual,with_check) ORDER BY schemaname,tablename,policyname), '[]'::jsonb)
                 FROM pg_policies WHERE schemaname NOT IN ('pg_catalog','information_schema')
                   AND schemaname NOT LIKE 'pg_toast%'),
    'types', (SELECT coalesce(jsonb_agg(jsonb_build_array(n.nspname,t.typname,t.typtype,
                    CASE WHEN t.typtype='e' THEN (SELECT jsonb_agg(e.enumlabel ORDER BY e.enumsortorder)
                                                  FROM pg_enum e WHERE e.enumtypid=t.oid) ELSE NULL END)
                    ORDER BY n.nspname,t.typname), '[]'::jsonb)
              FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
              WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'
                AND t.typtype IN ('e','d','c','r')),
    'extensions', (SELECT coalesce(jsonb_agg(jsonb_build_array(e.extname,e.extversion,n.nspname)
                    ORDER BY e.extname), '[]'::jsonb)
                   FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace)
  )
)::text
"""


def load_sql() -> str:
    content = BASELINE.read_text(encoding="utf-8")
    actual = hashlib.sha256(BASELINE.read_bytes()).hexdigest()
    if actual != BASELINE_SHA256:
        raise RuntimeError(f"P07 baseline checksum mismatch: {actual}")
    # Remove only pg_dump's psql-only guard lines; execute the remaining SQL.
    lines = [line for line in content.splitlines() if not re.fullmatch(r"\\(?:un)?restrict [A-Za-z0-9]+", line)]
    sql = "\n".join(lines)
    if re.search(r"(?im)^\s*(?:COPY\s|INSERT\s+INTO\s|CREATE\s+(?:ROLE|USER|DATABASE)\b|ALTER\s+(?:ROLE|USER|DEFAULT\s+PRIVILEGES)\b|GRANT\s|REVOKE\s|SECURITY\s+LABEL\b|SET\s+SESSION\s+AUTHORIZATION\b)", sql):
        raise RuntimeError("P07 baseline contains data or role/privilege statements")
    return sql


def asyncpg_url(raw_url: str) -> str:
    from sqlalchemy.engine import make_url

    url = make_url(raw_url)
    if url.drivername == "postgresql+asyncpg":
        url = url.set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


async def assert_empty(
    connection: asyncpg.Connection,
    *,
    allowed_extensions: dict[str, tuple[str, str]] | None = None,
) -> None:
    allowed_extensions = allowed_extensions or {}
    if allowed_extensions:
        installed = await connection.fetch("""
            SELECT e.extname, e.extversion, n.nspname AS schema_name
              FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace
             WHERE e.extname <> 'plpgsql' ORDER BY e.extname
        """)
        actual_extensions = {
            row["extname"]: (row["extversion"], row["schema_name"])
            for row in installed
        }
        if actual_extensions != allowed_extensions:
            raise RuntimeError(
                "Refusing bootstrap: preinstalled extensions differ from the exact allowlist "
                f"(expected {allowed_extensions}, found {actual_extensions})"
            )
    extension_names = sorted(allowed_extensions)
    extension_filter = ""
    if extension_names:
        extension_filter = """
            AND NOT EXISTS (
              SELECT 1 FROM pg_depend d
               WHERE d.classid='pg_class'::regclass AND d.objid=c.oid
                 AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
                 AND d.refobjid IN (SELECT oid FROM pg_extension WHERE extname=ANY($1::text[]))
            )
        """
    occupied = await connection.fetchval(f"""
        SELECT EXISTS (
          SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
          WHERE n.nspname NOT IN ('pg_catalog','information_schema')
            AND n.nspname NOT LIKE 'pg_toast%' AND c.relkind IN ('r','p','v','m','S','f')
            {extension_filter}
        ) OR EXISTS (
          SELECT 1 FROM pg_namespace WHERE nspname NOT IN ('pg_catalog','information_schema','public')
            AND nspname NOT LIKE 'pg_toast%'
        ) OR EXISTS (
          SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
          WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'
            AND NOT EXISTS (
              SELECT 1 FROM pg_depend d
               WHERE d.classid='pg_proc'::regclass AND d.objid=p.oid
                 AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
                 AND d.refobjid IN (SELECT oid FROM pg_extension WHERE extname=ANY($1::text[]))
            )
        ) OR EXISTS (
          SELECT 1 FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace
          WHERE n.nspname NOT IN ('pg_catalog','information_schema') AND n.nspname NOT LIKE 'pg_toast%'
            AND t.typtype IN ('e','d','c','r')
            AND NOT EXISTS (
              SELECT 1 FROM pg_depend d
               WHERE d.classid='pg_type'::regclass AND d.objid=t.oid
                 AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
                 AND d.refobjid IN (SELECT oid FROM pg_extension WHERE extname=ANY($1::text[]))
            )
            AND NOT EXISTS (
              SELECT 1 FROM pg_class ec JOIN pg_depend d ON d.classid='pg_class'::regclass AND d.objid=ec.oid
               WHERE ec.oid=t.typrelid AND d.refclassid='pg_extension'::regclass AND d.deptype='e'
                 AND d.refobjid IN (SELECT oid FROM pg_extension WHERE extname=ANY($1::text[]))
            )
        )
    """, extension_names)
    if occupied:
        raise RuntimeError("Refusing bootstrap: target has user schema objects; expected an empty disposable database")


async def schema_manifest(connection: asyncpg.Connection) -> dict:
    # The frozen pg_dump source starts with `SET search_path = ''`. Several
    # introspection functions deparse defaults, constraints, triggers, and
    # views differently under a caller's default search_path, even when the
    # underlying schema is identical. Normalize this connection-local setting
    # so post-load verification is stable on a fresh connection too.
    await connection.execute("SET search_path = ''")
    row = await connection.fetchval(MANIFEST_SQL)
    return json.loads(row)


async def load_baseline(
    url: str,
    *,
    preinstalled_extensions: dict[str, tuple[str, str]] | None = None,
) -> dict:
    connection = await asyncpg.connect(asyncpg_url(url))
    try:
        await assert_empty(connection, allowed_extensions=preinstalled_extensions)
        await connection.execute(load_sql())
        actual_manifest = await schema_manifest(connection)
    finally:
        await connection.close()

    expected = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if actual_manifest != expected:
        expected_objects = expected.get("objects", {})
        actual_objects = actual_manifest.get("objects", {})
        differences = {"server_version": {
            "expected": expected.get("server_version"), "actual": actual_manifest.get("server_version")
        }} if expected.get("server_version") != actual_manifest.get("server_version") else {}
        for category in sorted(set(expected_objects) | set(actual_objects)):
            expected_rows = {json.dumps(row, sort_keys=True, separators=(",", ":")) for row in expected_objects.get(category, [])}
            actual_rows = {json.dumps(row, sort_keys=True, separators=(",", ":")) for row in actual_objects.get(category, [])}
            if expected_rows != actual_rows:
                differences[category] = {
                    "expected_count": len(expected_rows),
                    "actual_count": len(actual_rows),
                    "missing_from_target": [json.loads(row) for row in sorted(expected_rows - actual_rows)[:8]],
                    "unexpected_in_target": [json.loads(row) for row in sorted(actual_rows - expected_rows)[:8]],
                }
        raise RuntimeError("Loaded baseline schema differs from frozen source manifest: "
                           + json.dumps(differences, sort_keys=True))
    return expected


def expected_extension(name: str) -> tuple[str, str]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    matches = [row for row in manifest.get("objects", {}).get("extensions", []) if row[0] == name]
    if len(matches) != 1:
        raise RuntimeError(f"Frozen baseline must contain exactly one {name} extension entry")
    return matches[0][1], matches[0][2]


# Private aliases preserve the pre-refactor P07 script's internal imports.
_asyncpg_url = asyncpg_url
_is_empty = assert_empty
_load_baseline = load_baseline
_load_sql = load_sql
_schema_manifest = schema_manifest
