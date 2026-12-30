"""Fail-closed guards and bootstrap steps for the retained P08 target."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import secrets
from urllib.parse import unquote

from sqlalchemy.engine import make_url


_FORBIDDEN_HOSTS = {
    "postgres", "vfstr_postgres", "pgbouncer", "vfstr_pgbouncer",
    "redis", "vfstr_redis", "laya_cpu", "vfstr_laya_cpu", "laya_gpu", "vfstr_laya_gpu",
}
_FORBIDDEN_POSTGRES_PORTS = {5432, 6432, 15433}
_FORBIDDEN_REDIS_PORTS = {6379, 16379}
_REQUIRED_ENV = (
    "TIMETABLE_P08_RETAINED_TARGET",
    "TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL",
    "TIMETABLE_P08_RETAINED_POSTGRES_APP_URL",
    "TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL",
    "TIMETABLE_P08_RETAINED_REDIS_URL",
    "TIMETABLE_P08_RETAINED_OWNERSHIP_TOKEN",
)
_P08_REQUIRED_APP_PRIVILEGES = (
    ("table", "solve_jobs", "SELECT"),
    ("table", "solve_jobs", "INSERT"),
    ("table", "solve_jobs", "UPDATE"),
    ("table", "solve_job_events", "SELECT"),
    ("table", "solve_job_events", "INSERT"),
    ("sequence", "solve_job_events_id_seq", "USAGE"),
    ("function", "resolve_login_user(text)", "EXECUTE"),
)
_AUTH_LOOKUP_LOCAL_ACL_COUNT_SQL = """
    SELECT count(*) FROM pg_shdepend
     WHERE refclassid='pg_authid'::regclass
       AND refobjid=(SELECT oid FROM pg_roles WHERE rolname='timetable_auth_lookup')
       AND deptype='a'
       AND dbid=(SELECT oid FROM pg_database WHERE datname=current_database())
"""
# The Alembic revisions after the frozen schema create objects and functions
# but do not insert application rows. The only permitted row in an already-at-
# head retained target before the synthetic fixture starts is alembic_version.
_HEAD_STATIC_MIGRATION_ROWS: dict[str, dict[str, int]] = {}


@dataclass(frozen=True)
class RetainedTarget:
    admin_url: str
    app_url: str
    migration_url: str
    redis_url: str
    database: str
    admin_user: str
    app_user: str
    migration_user: str
    redis_db: int
    ownership_token: str
    ownership_marker: str
    redis_marker_key: str = "timetable:p08-retained:ownership"

    def child_environment(self) -> dict[str, str]:
        """Return only explicit P08 target variables; callers must not fallback."""
        return {
            "TIMETABLE_P08_RETAINED_TARGET": "1",
            "TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": self.admin_url,
            "TIMETABLE_P08_RETAINED_POSTGRES_APP_URL": self.app_url,
            "TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL": self.migration_url,
            "TIMETABLE_P08_RETAINED_REDIS_URL": self.redis_url,
            "MASTER_TEST_POSTGRES_URL": self.admin_url,
            # The application and Alembic both create SQLAlchemy async
            # engines. A plain postgresql:// URL selects psycopg2, which is
            # intentionally absent from this async-only runtime image.
            "DATABASE_URL": _sqlalchemy_async_url(self.admin_url),
            "MIGRATION_DATABASE_URL": _sqlalchemy_async_url(self.migration_url),
            # Alembic creates/updates the synthetic timetable_app role with a
            # fresh ephemeral password. Never inherit a live app credential.
            "TIMETABLE_APP_PASSWORD": "",
            "P08_RETAINED_APP_DATABASE_URL": self.app_url,
            "REDIS_URL": self.redis_url,
            "CELERY_BROKER_URL": self.redis_url,
            "CELERY_RESULT_BACKEND": self.redis_url,
            "TIMETABLE_P08_RETAINED_OWNERSHIP_TOKEN": self.ownership_token,
            "TIMETABLE_P08_RETAINED_OWNERSHIP_MARKER": self.ownership_marker,
            "TIMETABLE_P08_RETAINED_REDIS_MARKER_KEY": self.redis_marker_key,
            # Test-module imports happen before the test function can build its
            # isolated Celery environment. Disable every model route at process
            # start so collection/import cannot contact the live Laya service.
            "DECISION_ENGINE_BACKEND": "disabled",
            "DECISION_MODEL_BACKEND": "disabled",
            "LAYA_BACKEND": "disabled",
            "LAYA_SERVICE_URL": "http://127.0.0.1:9",
            "HF_TOKEN": "",
            "HUGGINGFACEHUB_API_TOKEN": "",
            "HUGGINGFACE_TOKEN": "",
            "GEMINI_API_KEY": "",
            "GOOGLE_API_KEY": "",
            "ANTHROPIC_API_KEY": "",
            "OPENAI_API_KEY": "",
            "LAYA_API_KEY": "",
        }


def validate_retained_target_environment(environment: dict[str, str]) -> RetainedTarget:
    """Validate explicit target URLs without opening any network connection."""
    missing = [key for key in _REQUIRED_ENV if not environment.get(key)]
    if missing:
        raise ValueError("Retained P08 lane requires explicit settings: " + ", ".join(missing))
    if environment["TIMETABLE_P08_RETAINED_TARGET"] != "1":
        raise ValueError("Set TIMETABLE_P08_RETAINED_TARGET=1 to opt into the retained P08 lane")

    admin_raw = environment["TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL"]
    app_raw = environment["TIMETABLE_P08_RETAINED_POSTGRES_APP_URL"]
    migration_raw = environment["TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL"]
    redis_raw = environment["TIMETABLE_P08_RETAINED_REDIS_URL"]
    try:
        admin = make_url(admin_raw)
        app = make_url(app_raw)
        migration = make_url(migration_raw)
        redis = make_url(redis_raw)
    except Exception as exc:
        raise ValueError("Retained target URL is malformed") from exc

    for label, url in (("PostgreSQL admin", admin), ("PostgreSQL app", app),
                       ("PostgreSQL migration executor", migration)):
        if url.drivername not in {"postgresql", "postgresql+asyncpg"}:
            raise ValueError(f"{label} URL must use PostgreSQL or PostgreSQL+asyncpg")
        host = (url.host or "").lower()
        if host in _FORBIDDEN_HOSTS:
            raise ValueError(f"{label} target resolves to a protected compose service")
        if not host or url.port is None or url.port in _FORBIDDEN_POSTGRES_PORTS:
            raise ValueError(f"{label} target must use an explicit non-compose host and dedicated port")
        if not url.database or not url.database.startswith("p08_retained_"):
            raise ValueError(f"{label} database must have the dedicated p08_retained_ prefix")
        if not url.username or not url.password:
            raise ValueError(f"{label} URL must include its dedicated database role credentials")

    if (admin.host, admin.port, admin.database) != (app.host, app.port, app.database):
        raise ValueError("PostgreSQL admin and app URLs must target the same dedicated database")
    if (admin.host, admin.port, admin.database) != (migration.host, migration.port, migration.database):
        raise ValueError("PostgreSQL migration executor must target the same dedicated database")
    if admin.username != "p08_retained_owner":
        raise ValueError("PostgreSQL admin URL must use the p08_retained_owner role")
    if app.username != "p08_retained_app":
        raise ValueError("PostgreSQL app URL must use the p08_retained_app role")
    if migration.username != "p08_bootstrap":
        raise ValueError("PostgreSQL migration executor URL must use the p08_bootstrap role")
    if len({admin.username, app.username, migration.username}) != 3:
        raise ValueError("PostgreSQL admin, app, and migration executor roles must be distinct")

    if redis.drivername not in {"redis", "rediss"}:
        raise ValueError("Retained Redis URL must use redis:// or rediss://")
    redis_host = (redis.host or "").lower()
    if redis_host in _FORBIDDEN_HOSTS:
        raise ValueError("Redis target resolves to a protected compose service")
    if not redis_host or redis.port is None or redis.port in _FORBIDDEN_REDIS_PORTS:
        raise ValueError("Redis target must use an explicit non-compose host and dedicated port")
    try:
        redis_db = int((redis.database or "").lstrip("/"))
    except ValueError as exc:
        raise ValueError("Retained Redis URL must select an explicit dedicated database index") from exc
    if redis_db < 2:
        raise ValueError("Retained Redis database index must be 2 or higher (0/1 are app broker/result DBs)")

    token = environment["TIMETABLE_P08_RETAINED_OWNERSHIP_TOKEN"]
    if len(token) < 32 or any(char.isspace() for char in token):
        raise ValueError("Ownership token must contain at least 32 non-whitespace characters")
    marker = "TIMETABLE_P08_RETAINED_TEST_ONLY:" + token
    return RetainedTarget(
        admin_url=admin_raw,
        app_url=app_raw,
        migration_url=migration_raw,
        redis_url=redis_raw,
        database=unquote(admin.database),
        admin_user=admin.username,
        app_user=app.username,
        migration_user=migration.username,
        redis_db=redis_db,
        ownership_token=token,
        ownership_marker=marker,
    )


async def verify_retained_target_ownership(target: RetainedTarget) -> None:
    """Read ownership markers and authenticated identities before any write."""
    import asyncpg
    from redis.asyncio import Redis

    connection = await asyncpg.connect(_asyncpg_url(target.admin_url), timeout=5)
    try:
        identity = await connection.fetchrow("""
            SELECT current_database() AS database, current_user AS username,
                   shobj_description(d.oid, 'pg_database') AS marker
              FROM pg_database d WHERE d.datname = current_database()
        """)
        if not identity or identity["database"] != target.database or identity["username"] != target.admin_user:
            raise RuntimeError("Retained PostgreSQL admin identity does not match the explicit URL")
        if identity["marker"] != target.ownership_marker:
            raise RuntimeError("Retained PostgreSQL database ownership marker mismatch; refusing all writes")
    finally:
        await connection.close()

    app_connection = await asyncpg.connect(_asyncpg_url(target.app_url), timeout=5)
    try:
        identity = await app_connection.fetchrow("SELECT current_database() AS database, current_user AS username")
        if identity["database"] != target.database or identity["username"] != target.app_user:
            raise RuntimeError("Retained PostgreSQL app identity does not match the explicit URL")
    finally:
        await app_connection.close()

    client = Redis.from_url(target.redis_url, decode_responses=True, socket_connect_timeout=5,
                            socket_timeout=5)
    try:
        marker = await client.get(target.redis_marker_key)
        if marker != target.ownership_marker:
            raise RuntimeError("Retained Redis ownership marker mismatch; refusing all writes")
    finally:
        await client.aclose()


def validate_auth_lookup_role_prerequisite(role_row, membership_count: int, acl_grant_count: int) -> None:
    """Validate the sole non-built-in role referenced by the frozen policy."""
    validate_auth_lookup_role_flags(role_row, membership_count)
    if acl_grant_count:
        raise RuntimeError("timetable_auth_lookup must have no object ACL grants before migrations")


def validate_auth_lookup_role_flags(role_row, membership_count: int) -> None:
    """Require the login-definer role to remain a non-login isolated role."""
    if role_row is None:
        raise RuntimeError("Frozen schema requires the NOLOGIN timetable_auth_lookup policy role")
    expected_flags = {
        "rolcanlogin": False,
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "rolbypassrls": False,
        "rolinherit": False,
    }
    mismatches = {name: role_row[name] for name, expected in expected_flags.items()
                  if bool(role_row[name]) is not expected}
    if mismatches:
        raise RuntimeError(f"timetable_auth_lookup role flags are unsafe: {mismatches}")
    if membership_count:
        raise RuntimeError("timetable_auth_lookup must have no role memberships")


def validate_timetable_app_role_flags(role_row) -> None:
    """Require the runtime app role to remain login-only and nonprivileged."""
    if role_row is None:
        raise RuntimeError("Required runtime role timetable_app is missing")
    expected_flags = {
        "rolcanlogin": True,
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "rolbypassrls": False,
        "rolinherit": False,
    }
    mismatches = {name: role_row[name] for name, expected in expected_flags.items()
                  if bool(role_row[name]) is not expected}
    if mismatches:
        raise RuntimeError(f"timetable_app role flags are unsafe: {mismatches}")


def validate_timetable_app_memberships(memberships) -> None:
    """Reject roles granted to timetable_app, but allow members of timetable_app."""
    inherited_from = [dict(row) for row in memberships if row["member"] == "timetable_app"]
    if inherited_from:
        raise RuntimeError(f"timetable_app must not inherit from other roles: {inherited_from}")


def validate_auth_lookup_head_grants(role_row, membership_count: int, column_grants, table_grants, schema_usage: bool) -> None:
    """Check the exact eight-column auth lookup privilege set."""
    validate_auth_lookup_role_flags(role_row, membership_count)
    expected = {
        ("public", "users", "id", "SELECT", "NO"),
        ("public", "users", "institution_id", "SELECT", "NO"),
        ("public", "users", "email", "SELECT", "NO"),
        ("public", "users", "password_hash", "SELECT", "NO"),
        ("public", "users", "role", "SELECT", "NO"),
        ("public", "users", "is_active", "SELECT", "NO"),
        ("public", "institutions", "id", "SELECT", "NO"),
        ("public", "institutions", "is_active", "SELECT", "NO"),
    }
    actual = {
        (row["table_schema"], row["table_name"], row["column_name"], row["privilege_type"], row["is_grantable"])
        for row in column_grants
    }
    if actual != expected or table_grants or not schema_usage:
        raise RuntimeError("timetable_auth_lookup ACLs differ from the exact post-baseline migration grants")


def validate_login_resolver_contract(
    *, function_owner: str, security_definer: bool, configuration,
    explicit_execute_roles, app_grant_option: bool, app_runtime_execute: bool,
) -> None:
    """Require the restricted definer and exact function EXECUTE ACL contract."""
    if function_owner != "timetable_auth_lookup":
        raise RuntimeError("resolve_login_user must be owned by timetable_auth_lookup")
    if not security_definer:
        raise RuntimeError("resolve_login_user must remain SECURITY DEFINER")
    settings = set(configuration or ())
    if settings != {"search_path=pg_catalog"}:
        raise RuntimeError("resolve_login_user must pin search_path to pg_catalog")
    if set(explicit_execute_roles) != {"timetable_app"}:
        raise RuntimeError("resolve_login_user EXECUTE must be granted explicitly only to timetable_app")
    if app_grant_option:
        raise RuntimeError("timetable_app must not be able to regrant resolve_login_user EXECUTE")
    if not app_runtime_execute:
        raise RuntimeError("p08_retained_app must inherit timetable_app EXECUTE on resolve_login_user")


def migration_role_privilege_gaps(privilege_checks: list[tuple[str, str, str, bool, bool]]) -> list[tuple[str, str, str]]:
    """Return missing app-role rights only when timetable_app can supply them."""
    gaps = []
    for kind, name, privilege, app_has, migration_role_has in privilege_checks:
        if app_has:
            continue
        if not migration_role_has:
            raise RuntimeError(f"Required P08 privilege missing for both roles: {privilege} on public.{name}")
        gaps.append((kind, name, privilege))
    return gaps


def validate_p08_app_membership_graph(memberships, membership_added: bool) -> None:
    """Allow no app-role membership or the one non-admin, non-SET inherited role."""
    rows = [dict(row) for row in memberships]
    unexpected = [row["granted_role"] for row in rows if row["granted_role"] != "timetable_app"]
    if unexpected or len(rows) > 1 or (membership_added and not rows):
        raise RuntimeError(f"Retained app role has unexpected memberships: {unexpected or rows}")
    if rows:
        membership = rows[0]
        if not membership["inherit_option"] or membership["set_option"] or membership["admin_option"]:
            raise RuntimeError("Retained app migration-role membership is not least-privilege")


def validate_retained_head_state(revisions, expected_heads, nonempty_tables) -> None:
    """Permit reuse only at current Alembic heads and before fixture data exists."""
    if sorted(revisions) != sorted(expected_heads):
        raise RuntimeError("Retained P08 target is already migrated or has an unsupported revision")
    unexpected = {
        table: count for table, count in nonempty_tables.items()
        if count > _HEAD_STATIC_MIGRATION_ROWS.get(table, {}).get("rows", 0)
    }
    if unexpected:
        raise RuntimeError(
            "Retained P08 target already contains rows; refusing to reseed synthetic fixture data: "
            + json.dumps(unexpected, sort_keys=True)
        )


def _alembic_heads() -> list[str]:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    return sorted(ScriptDirectory.from_config(config).get_heads())


async def verify_frozen_schema_role_prerequisites(target: RetainedTarget) -> None:
    """Read-only check for the one NOLOGIN role named by the frozen SQL policy."""
    import asyncpg

    connection = await asyncpg.connect(_asyncpg_url(target.admin_url), timeout=5)
    try:
        app_roles = await connection.fetch("""
            SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles WHERE rolname = ANY($1::text[])
        """, [target.admin_user, target.app_user])
        by_name = {row["rolname"]: row for row in app_roles}
        for role_name in (target.admin_user, target.app_user):
            row = by_name.get(role_name)
            if row is None or not row["rolcanlogin"] or row["rolsuper"] or row["rolcreatedb"] \
                    or row["rolcreaterole"] or row["rolbypassrls"] or row["rolinherit"]:
                raise RuntimeError(f"Retained {role_name} role flags are not restricted")
        role = await connection.fetchrow("""
            SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles WHERE rolname='timetable_auth_lookup'
        """)
        memberships = await connection.fetchval("""
            SELECT count(*) FROM pg_auth_members
             WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname='timetable_auth_lookup')
                OR member=(SELECT oid FROM pg_roles WHERE rolname='timetable_auth_lookup')
        """)
        acl_grants = await connection.fetchval(_AUTH_LOOKUP_LOCAL_ACL_COUNT_SQL)
        validate_auth_lookup_role_prerequisite(role, memberships, acl_grants)
    finally:
        await connection.close()


async def verify_retained_head_role_prerequisites(target: RetainedTarget) -> None:
    """Read-only role/ACL check for a target already at current Alembic heads."""
    import asyncpg

    connection = await asyncpg.connect(_asyncpg_url(target.migration_url), timeout=5)
    try:
        retained_roles = await connection.fetch("""
            SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles WHERE rolname=ANY($1::text[])
        """, [target.admin_user, target.app_user])
        by_name = {row["rolname"]: row for row in retained_roles}
        for role_name in (target.admin_user, target.app_user):
            row = by_name.get(role_name)
            if row is None or not row["rolcanlogin"] or row["rolsuper"] or row["rolcreatedb"] \
                    or row["rolcreaterole"] or row["rolbypassrls"] or row["rolinherit"]:
                raise RuntimeError(f"Retained {role_name} role flags are not restricted")
        auth_role = await connection.fetchrow("""
            SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles WHERE rolname='timetable_auth_lookup'
        """)
        memberships = await connection.fetchval("""
            SELECT count(*) FROM pg_auth_members
             WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname='timetable_auth_lookup')
                OR member=(SELECT oid FROM pg_roles WHERE rolname='timetable_auth_lookup')
        """)
        column_grants = await connection.fetch("""
            SELECT table_schema, table_name, column_name, privilege_type, is_grantable
              FROM information_schema.column_privileges
             WHERE grantee='timetable_auth_lookup'
                AND table_schema='public' AND table_name IN ('users','institutions')
             ORDER BY table_schema, table_name, column_name, privilege_type
        """)
        table_grants = await connection.fetch("""
            SELECT table_schema, table_name, privilege_type
              FROM information_schema.table_privileges
             WHERE grantee='timetable_auth_lookup'
        """)
        schema_usage = await connection.fetchval(
            "SELECT has_schema_privilege('timetable_auth_lookup', 'public', 'USAGE')"
        )
        validate_auth_lookup_head_grants(
            auth_role, memberships, column_grants, table_grants, bool(schema_usage)
        )
        app_role = await connection.fetchrow("""
            SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles WHERE rolname='timetable_app'
        """)
        validate_timetable_app_role_flags(app_role)
        resolver = await connection.fetchrow("""
            SELECT pg_get_userbyid(p.proowner) AS function_owner,
                   p.prosecdef AS security_definer,
                   p.proconfig AS configuration,
                   has_function_privilege('p08_retained_app', p.oid, 'EXECUTE') AS app_runtime_execute
              FROM pg_proc p WHERE p.oid='public.resolve_login_user(text)'::regprocedure
        """)
        explicit_execute_roles = await connection.fetch("""
            SELECT DISTINCT CASE WHEN acl.grantee=0 THEN 'PUBLIC' ELSE role.rolname END AS role_name
              FROM pg_proc p
              CROSS JOIN LATERAL aclexplode(p.proacl) acl
              LEFT JOIN pg_roles role ON role.oid=acl.grantee
             WHERE p.oid='public.resolve_login_user(text)'::regprocedure
               AND acl.privilege_type='EXECUTE'
               AND acl.grantee <> p.proowner
             ORDER BY role_name
        """)
        app_grant_option = await connection.fetchval("""
            SELECT EXISTS (
                SELECT 1 FROM pg_proc p
                CROSS JOIN LATERAL aclexplode(p.proacl) acl
                WHERE p.oid='public.resolve_login_user(text)'::regprocedure
                  AND acl.grantee=(SELECT oid FROM pg_roles WHERE rolname='timetable_app')
                  AND acl.privilege_type='EXECUTE' AND acl.is_grantable
            )
        """)
        validate_login_resolver_contract(
            function_owner=resolver["function_owner"],
            security_definer=resolver["security_definer"],
            configuration=resolver["configuration"],
            explicit_execute_roles=[row["role_name"] for row in explicit_execute_roles],
            app_grant_option=bool(app_grant_option),
            app_runtime_execute=resolver["app_runtime_execute"],
        )
    finally:
        await connection.close()


async def inspect_retained_baseline_state(target: RetainedTarget) -> dict:
    """Read-only classify empty, exact frozen baseline, clean current head, or unsupported state."""
    import asyncpg

    from app.testing import frozen_schema_bootstrap as frozen

    connection = await asyncpg.connect(_asyncpg_url(target.migration_url), timeout=5)
    try:
        has_version_table = await connection.fetchval("SELECT to_regclass('public.alembic_version') IS NOT NULL")
        if not has_version_table:
            await frozen.assert_empty(
                connection,
                allowed_extensions={"pg_stat_statements": frozen.expected_extension("pg_stat_statements")},
            )
            return {"state": "empty", "manifest": None}

        revision_rows = await connection.fetch("SELECT version_num FROM alembic_version ORDER BY version_num")
        revisions = [row["version_num"] for row in revision_rows]
        if revisions != [frozen.SOURCE_REVISION]:
            expected_heads = _alembic_heads()
            if sorted(revisions) != expected_heads:
                raise RuntimeError(
                    "Retained P08 target is already migrated or has an unsupported revision; "
                    "refusing to reload its baseline or reseed it"
                )
            row_counts = {}
            tables = await connection.fetch("""
                SELECT schemaname, tablename FROM pg_tables
                 WHERE schemaname='public' AND tablename <> 'alembic_version'
                 ORDER BY tablename
            """)
            for row in tables:
                schema = row["schemaname"].replace('"', '""')
                table = row["tablename"].replace('"', '""')
                count = await connection.fetchval(f'SELECT count(*) FROM "{schema}"."{table}"')
                if count:
                    row_counts[row["tablename"]] = int(count)
            validate_retained_head_state(revisions, expected_heads, row_counts)
            expected = json.loads(frozen.MANIFEST.read_text(encoding="utf-8"))
            return {"state": "head", "manifest": expected}
        expected = json.loads(frozen.MANIFEST.read_text(encoding="utf-8"))
        actual = await frozen.schema_manifest(connection)
        if actual != expected:
            raise RuntimeError("Retained P08 baseline revision exists but its schema differs from frozen manifest")
        return {"state": "baseline", "manifest": expected}
    finally:
        await connection.close()


def _validate_synthetic_timetable_app_password(password: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9]{32,}", password):
        raise ValueError("Synthetic TIMETABLE_APP_PASSWORD must be random ASCII alphanumeric and at least 32 characters")


async def _ensure_synthetic_timetable_app_role(target: RetainedTarget, password: str) -> dict:
    """Provision only the isolated migration role with the bootstrap executor."""
    import asyncpg

    _validate_synthetic_timetable_app_password(password)
    connection = await asyncpg.connect(_asyncpg_url(target.migration_url), timeout=5)
    try:
        identity = await connection.fetchrow("""
            SELECT current_database() AS database, current_user AS username,
                   r.rolsuper, r.rolcanlogin
              FROM pg_roles r WHERE r.rolname=current_user
        """)
        if (identity is None or identity["database"] != target.database
                or identity["username"] != target.migration_user or not identity["rolsuper"]):
            raise RuntimeError("Migration executor is not the dedicated P08 bootstrap superuser")
        role = await connection.fetchrow("""
            SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles WHERE rolname='timetable_app'
        """)
        if role is not None:
            expected = {
                "rolcanlogin": True, "rolsuper": False, "rolcreatedb": False,
                "rolcreaterole": False, "rolbypassrls": False, "rolinherit": False,
            }
            mismatches = {key: role[key] for key, value in expected.items() if bool(role[key]) is not value}
            memberships = await connection.fetch("""
                SELECT parent.rolname AS granted_role, member.rolname AS member
                  FROM pg_auth_members m
                  JOIN pg_roles parent ON parent.oid=m.roleid
                  JOIN pg_roles member ON member.oid=m.member
                 WHERE parent.rolname='timetable_app' OR member.rolname='timetable_app'
                 ORDER BY member.rolname, parent.rolname
            """)
            try:
                validate_timetable_app_memberships(memberships)
            except RuntimeError as exc:
                raise RuntimeError(
                    f"Existing synthetic timetable_app role is unsafe: flags={mismatches}; {exc}"
                ) from exc
            if mismatches:
                raise RuntimeError(
                    f"Existing synthetic timetable_app role is unsafe: flags={mismatches}"
                )
            await connection.execute(
                "ALTER ROLE timetable_app WITH LOGIN PASSWORD '" + password
                + "' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT"
            )
        else:
            await connection.execute(
                "CREATE ROLE timetable_app WITH LOGIN PASSWORD '" + password
                + "' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT"
            )
        role = await connection.fetchrow("""
            SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles WHERE rolname='timetable_app'
        """)
        return {key: role[key] for key in role.keys()}
    finally:
        await connection.close()


async def _ensure_p08_app_inherits_required_runtime_privileges(connection, target: RetainedTarget) -> dict:
    """Grant only the timetable_app membership needed by the P08 runtime path."""
    checks = []
    for kind, name, privilege in _P08_REQUIRED_APP_PRIVILEGES:
        qualified = f"public.{name}"
        if kind == "table":
            app_has = await connection.fetchval(
                "SELECT has_table_privilege($1, $2, $3)", target.app_user, qualified, privilege
            )
            migration_role_has = await connection.fetchval(
                "SELECT has_table_privilege('timetable_app', $1, $2)", qualified, privilege
            )
        elif kind == "sequence":
            app_has = await connection.fetchval(
                "SELECT has_sequence_privilege($1, $2, $3)", target.app_user, qualified, privilege
            )
            migration_role_has = await connection.fetchval(
                "SELECT has_sequence_privilege('timetable_app', $1, $2)", qualified, privilege
            )
        else:
            app_has = await connection.fetchval(
                "SELECT has_function_privilege($1, $2, $3)", target.app_user, qualified, privilege
            )
            migration_role_has = await connection.fetchval(
                "SELECT has_function_privilege('timetable_app', $1, $2)", qualified, privilege
            )
        checks.append((kind, name, privilege, bool(app_has), bool(migration_role_has)))
    missing = migration_role_privilege_gaps(checks)

    if missing:
        await connection.execute("GRANT timetable_app TO p08_retained_app WITH INHERIT TRUE, SET FALSE")

    memberships = await connection.fetch("""
        SELECT parent.rolname AS granted_role, membership.admin_option,
               membership.inherit_option, membership.set_option
          FROM pg_auth_members membership
          JOIN pg_roles parent ON parent.oid=membership.roleid
          JOIN pg_roles member ON member.oid=membership.member
         WHERE member.rolname=$1 ORDER BY parent.rolname
    """, target.app_user)
    validate_p08_app_membership_graph(memberships, bool(missing))
    if missing:
        for kind, name, privilege in missing:
            qualified = f"public.{name}"
            if kind == "table":
                effective = await connection.fetchval(
                    "SELECT has_table_privilege($1, $2, $3)", target.app_user, qualified, privilege
                )
            elif kind == "sequence":
                effective = await connection.fetchval(
                    "SELECT has_sequence_privilege($1, $2, $3)", target.app_user, qualified, privilege
                )
            else:
                effective = await connection.fetchval(
                    "SELECT has_function_privilege($1, $2, $3)", target.app_user, qualified, privilege
                )
            if not effective:
                raise RuntimeError(f"Retained app did not inherit {privilege} on {qualified}")
    return {
        "membership_added": bool(missing),
        "missing_direct_privileges_before_membership": [list(item) for item in missing],
        "memberships": [dict(row) for row in memberships],
    }


async def _apply_retained_schema_migrations(
    target: RetainedTarget,
    baseline_manifest: dict,
    baseline_state: str,
) -> dict:
    """Upgrade the verified P08 target with its isolated migration superuser."""
    import asyncpg
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from app.testing import frozen_schema_bootstrap as frozen

    if baseline_state not in {"empty", "baseline", "head"}:
        raise RuntimeError(f"Refusing Alembic upgrade from unsupported retained state {baseline_state!r}")
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    timetable_app_flags = None
    if baseline_state != "head":
        password = secrets.token_hex(32)
        _validate_synthetic_timetable_app_password(password)
        timetable_app_flags = await _ensure_synthetic_timetable_app_role(target, password)
        old_migration_url = os.environ.get("MIGRATION_DATABASE_URL")
        old_app_password = os.environ.get("TIMETABLE_APP_PASSWORD")
        os.environ["MIGRATION_DATABASE_URL"] = _sqlalchemy_async_url(target.migration_url)
        os.environ["TIMETABLE_APP_PASSWORD"] = password
        try:
            if baseline_state == "empty":
                await asyncio.to_thread(command.stamp, config, frozen.SOURCE_REVISION)
            await asyncio.to_thread(command.upgrade, config, "head")
        finally:
            if old_migration_url is None:
                os.environ.pop("MIGRATION_DATABASE_URL", None)
            else:
                os.environ["MIGRATION_DATABASE_URL"] = old_migration_url
            if old_app_password is None:
                os.environ.pop("TIMETABLE_APP_PASSWORD", None)
            else:
                os.environ["TIMETABLE_APP_PASSWORD"] = old_app_password

    connection = await asyncpg.connect(_asyncpg_url(target.migration_url), timeout=10)
    try:
        revision_rows = await connection.fetch("SELECT version_num FROM alembic_version ORDER BY version_num")
        revisions = [row["version_num"] for row in revision_rows]
        expected_heads = ScriptDirectory.from_config(config).get_heads()
        if sorted(revisions) != sorted(expected_heads):
            raise RuntimeError(f"Retained P08 migrations did not reach Alembic heads: {revisions}")

        membership_evidence = await _ensure_p08_app_inherits_required_runtime_privileges(connection, target)
        role_flags = await connection.fetch("""
            SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
              FROM pg_roles
             WHERE rolname IN ('p08_retained_app','p08_retained_owner','p08_bootstrap','timetable_app')
             ORDER BY rolname
        """)

        schema_usage = await connection.fetchval("SELECT has_schema_privilege($1, 'public', 'USAGE')", target.app_user)
        table_privileges = await connection.fetch("""
            SELECT c.relname,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname=$1)
                              AND a.privilege_type='SELECT') AS direct_select,
                   has_table_privilege($1, c.oid, 'SELECT') AS can_select,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname='timetable_app')
                              AND a.privilege_type='SELECT') AS timetable_app_select,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname=$1)
                              AND a.privilege_type='INSERT') AS direct_insert,
                   has_table_privilege($1, c.oid, 'INSERT') AS can_insert,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname='timetable_app')
                              AND a.privilege_type='INSERT') AS timetable_app_insert,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname=$1)
                              AND a.privilege_type='UPDATE') AS direct_update,
                   has_table_privilege($1, c.oid, 'UPDATE') AS can_update,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname='timetable_app')
                              AND a.privilege_type='UPDATE') AS timetable_app_update,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname=$1)
                              AND a.privilege_type='DELETE') AS direct_delete,
                   has_table_privilege($1, c.oid, 'DELETE') AS can_delete
              FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
             WHERE n.nspname='public' AND c.relkind IN ('r','p') ORDER BY c.relname
        """, target.app_user)
        sequence_privileges = await connection.fetch("""
            SELECT c.relname,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname=$1)
                              AND a.privilege_type='USAGE') AS direct_usage,
                   has_sequence_privilege($1, c.oid, 'USAGE') AS can_use,
                   EXISTS (SELECT 1 FROM aclexplode(c.relacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname='timetable_app')
                              AND a.privilege_type='USAGE') AS timetable_app_usage,
                   has_sequence_privilege($1, c.oid, 'SELECT') AS can_select,
                   has_sequence_privilege($1, c.oid, 'UPDATE') AS can_update
              FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
             WHERE n.nspname='public' AND c.relkind='S' ORDER BY c.relname
        """, target.app_user)
        function_privileges = await connection.fetch("""
            SELECT p.oid::regprocedure::text AS function_name,
                   EXISTS (SELECT 1 FROM aclexplode(p.proacl) a
                            WHERE a.grantee=(SELECT oid FROM pg_roles WHERE rolname=$1)
                              AND a.privilege_type='EXECUTE') AS direct_execute,
                   has_function_privilege($1, p.oid, 'EXECUTE') AS can_execute
              FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='public' ORDER BY function_name
        """, target.app_user)
        if timetable_app_flags is None:
            role = await connection.fetchrow("""
                SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolbypassrls, rolinherit
                  FROM pg_roles WHERE rolname='timetable_app'
            """)
            if role is None:
                raise RuntimeError("Current Alembic head lacks the expected synthetic timetable_app role")
            expected_role_flags = {
                "rolcanlogin": True, "rolsuper": False, "rolcreatedb": False,
                "rolcreaterole": False, "rolbypassrls": False, "rolinherit": False,
            }
            mismatches = {key: role[key] for key, value in expected_role_flags.items() if bool(role[key]) is not value}
            if mismatches:
                raise RuntimeError(f"Synthetic timetable_app role is unsafe at Alembic head: {mismatches}")
            timetable_app_flags = {key: role[key] for key in role.keys()}
        return {
            "database": await connection.fetchval("SELECT current_database()"),
            "baseline_revision": frozen.SOURCE_REVISION,
            "alembic_revisions": revisions,
            "alembic_heads": expected_heads,
            "baseline_sha256": frozen.BASELINE_SHA256,
            "manifest_object_groups": {key: len(value) for key, value in baseline_manifest["objects"].items()},
            "app_role": target.app_user,
            "migration_executor_role": target.migration_user,
            "migration_executor_scope": ("Alembic plus isolated role/membership setup and privilege evidence"
                                          if baseline_state != "head" else "read-only state and privilege evidence"),
            "timetable_app_password_ephemeral": baseline_state != "head",
            "timetable_app_role_flags": timetable_app_flags,
            "role_flags": [dict(row) for row in role_flags],
            "app_migration_role_membership": membership_evidence,
            "app_schema_usage": bool(schema_usage),
            "app_table_privileges": [dict(row) for row in table_privileges],
            "app_sequence_privileges": [dict(row) for row in sequence_privileges],
            "app_function_privileges": [dict(row) for row in function_privileges],
            "status": "already_at_head" if baseline_state == "head" else "upgraded_to_head",
        }
    finally:
        await connection.close()


async def bootstrap_retained_database(
    target: RetainedTarget,
    *,
    ownership_verifier=None,
    role_prerequisite_verifier=None,
    baseline_state_checker=None,
    baseline_loader=None,
    migration_runner=None,
    evidence_dir: Path | None = None,
) -> dict:
    """Safely initialize an owned, empty retained DB from the frozen schema.

    Dependency parameters exist for no-network ordering tests. Ownership is
    always checked before the empty-target baseline loader can issue DDL.
    """
    from app.testing import frozen_schema_bootstrap as frozen

    ownership_verifier = ownership_verifier or verify_retained_target_ownership
    baseline_state_checker = baseline_state_checker or inspect_retained_baseline_state
    injected_role_preflight = role_prerequisite_verifier
    if baseline_loader is None:
        expected_pg_stat = frozen.expected_extension("pg_stat_statements")

        async def baseline_loader(url: str) -> dict:
            return await frozen.load_baseline(
                url,
                preinstalled_extensions={"pg_stat_statements": expected_pg_stat},
            )
    migration_runner = migration_runner or _apply_retained_schema_migrations

    await ownership_verifier(target)
    state = await baseline_state_checker(target)
    if state["state"] not in {"empty", "baseline", "head"}:
        raise RuntimeError(f"Retained P08 target cannot be reused from state {state['state']!r}")
    if injected_role_preflight is not None:
        await injected_role_preflight(target)
    elif state["state"] == "head":
        await verify_retained_head_role_prerequisites(target)
    else:
        await verify_frozen_schema_role_prerequisites(target)
    if state["state"] == "empty":
        baseline_manifest = await baseline_loader(target.admin_url)
    else:
        baseline_manifest = state["manifest"]
    evidence = await migration_runner(target, baseline_manifest, state["state"])
    if evidence.get("baseline_revision") != frozen.SOURCE_REVISION:
        raise RuntimeError("Retained P08 bootstrap evidence has an unexpected baseline revision")
    if evidence.get("status") not in {"upgraded_to_head", "already_at_head"}:
        raise RuntimeError("Retained P08 bootstrap did not confirm Alembic head")

    if evidence_dir is not None:
        evidence_dir.mkdir(parents=True, exist_ok=True)
        evidence_path = evidence_dir / f"p08-retained-bootstrap-{os.urandom(8).hex()}.json"
        payload = {
            **evidence,
            "database": target.database,
            "admin_role": target.admin_user,
            "redis_database": target.redis_db,
            "ownership_marker_verified": True,
            "baseline_schema_verified": True,
            "baseline_was_already_loaded": state["state"] in {"baseline", "head"},
            "rows_imported": 0,
            "roles_or_acls_imported": 0,
            "preinstalled_extension_allowlist": {
                "pg_stat_statements": frozen.expected_extension("pg_stat_statements"),
            },
            "evidence_path": str(evidence_path),
        }
        with evidence_path.open("x", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
        return payload
    return evidence


def _asyncpg_url(raw_url: str) -> str:
    """Convert SQLAlchemy's asyncpg driver URL to asyncpg's native URL form."""
    url = make_url(raw_url)
    if url.drivername == "postgresql+asyncpg":
        url = url.set(drivername="postgresql")
    return url.render_as_string(hide_password=False)


def _sqlalchemy_async_url(raw_url: str) -> str:
    """Normalize native PostgreSQL URLs for SQLAlchemy's async engine."""
    url = make_url(raw_url)
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+asyncpg")
    if url.drivername != "postgresql+asyncpg":
        raise ValueError("Retained target requires SQLAlchemy's asyncpg PostgreSQL driver")
    return url.render_as_string(hide_password=False)
