"""Routing and evidence guards; no Docker or provider calls in these unit tests."""
import asyncio
import importlib
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest

from pytest_environment_router import canonical_nodeid, is_timetable_checkout, pytest_collection_modifyitems, route_for

pytestmark = pytest.mark.no_db


def _runner():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("timetable_pytest_runner")


def _retained_target_environment():
    return {
        "TIMETABLE_P08_RETAINED_TARGET": "1",
        "TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": (
            "postgresql+asyncpg://p08_retained_owner:owner-secret@db.test.example:55432/p08_retained_acse"
        ),
        "TIMETABLE_P08_RETAINED_POSTGRES_APP_URL": (
            "postgresql+asyncpg://p08_retained_app:app-secret@db.test.example:55432/p08_retained_acse"
        ),
        "TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL": (
            "postgresql+asyncpg://p08_bootstrap:migration-secret@db.test.example:55432/p08_retained_acse"
        ),
        "TIMETABLE_P08_RETAINED_REDIS_URL": "redis://cache.test.example:56379/7",
        "TIMETABLE_P08_RETAINED_OWNERSHIP_TOKEN": "0123456789abcdef0123456789abcdef",
    }


@pytest.mark.parametrize("missing", [
    "TIMETABLE_P08_RETAINED_TARGET",
    "TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL",
    "TIMETABLE_P08_RETAINED_POSTGRES_APP_URL",
    "TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL",
    "TIMETABLE_P08_RETAINED_REDIS_URL",
    "TIMETABLE_P08_RETAINED_OWNERSHIP_TOKEN",
])
def test_retained_target_requires_every_explicit_setting(missing):
    from p08_retained_target import validate_retained_target_environment

    environment = _retained_target_environment()
    environment.pop(missing)
    with pytest.raises(ValueError, match="requires explicit settings"):
        validate_retained_target_environment(environment)


@pytest.mark.parametrize("change,expected_error", [
    ({"TIMETABLE_P08_RETAINED_TARGET": "0"}, "opt into"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": ""}, "requires explicit settings"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": "postgresql://p08_retained_owner:x@postgres:55432/p08_retained_acse"}, "protected compose service"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": "postgresql://p08_retained_owner:x@db.test.example:5432/p08_retained_acse"}, "dedicated port"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": "postgresql://p08_retained_owner:x@db.test.example:55432/timetable_db"}, "p08_retained_ prefix"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": "not-a-url"}, "malformed"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL": "postgresql://other_owner:x@db.test.example:55432/p08_retained_acse"}, "p08_retained_owner"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_APP_URL": "postgresql://timetable_app:x@db.test.example:55432/p08_retained_acse"}, "p08_retained_app"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL": "postgresql://p08_retained_owner:x@db.test.example:55432/p08_retained_acse"}, "p08_bootstrap"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL": "postgresql://p08_bootstrap:x@postgres:55432/p08_retained_acse"}, "protected compose service"),
    ({"TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL": "postgresql://p08_bootstrap:x@db.test.example:55433/p08_retained_acse"}, "same dedicated database"),
    ({"TIMETABLE_P08_RETAINED_REDIS_URL": "redis://redis:56379/7"}, "protected compose service"),
    ({"TIMETABLE_P08_RETAINED_REDIS_URL": "redis://cache.test.example:6379/7"}, "dedicated port"),
    ({"TIMETABLE_P08_RETAINED_REDIS_URL": "redis://cache.test.example:56379/1"}, "index must be 2 or higher"),
    ({"TIMETABLE_P08_RETAINED_OWNERSHIP_TOKEN": "too-short"}, "at least 32"),
])
def test_retained_target_configuration_fails_closed_without_network(change, expected_error):
    from p08_retained_target import validate_retained_target_environment

    environment = _retained_target_environment()
    environment.update(change)
    with pytest.raises(ValueError, match=expected_error):
        validate_retained_target_environment(environment)


def test_retained_target_requires_postgres_urls_for_the_same_database():
    from p08_retained_target import validate_retained_target_environment

    environment = _retained_target_environment()
    environment["TIMETABLE_P08_RETAINED_POSTGRES_APP_URL"] = (
        "postgresql+asyncpg://p08_retained_app:app-secret@db.test.example:55432/p08_retained_other"
    )
    with pytest.raises(ValueError, match="same dedicated database"):
        validate_retained_target_environment(environment)


def test_retained_target_valid_configuration_and_child_environment_are_explicit():
    from p08_retained_target import validate_retained_target_environment

    environment = _retained_target_environment()
    target = validate_retained_target_environment(environment)
    assert target.database == "p08_retained_acse"
    assert target.admin_user == "p08_retained_owner"
    assert target.app_user == "p08_retained_app"
    assert target.migration_user == "p08_bootstrap"
    assert target.redis_db == 7
    assert target.ownership_marker.endswith(environment["TIMETABLE_P08_RETAINED_OWNERSHIP_TOKEN"])
    child = target.child_environment()
    assert child["TIMETABLE_P08_RETAINED_TARGET"] == "1"
    assert child["TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL"] == environment["TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL"]
    assert child["TIMETABLE_P08_RETAINED_POSTGRES_APP_URL"] == environment["TIMETABLE_P08_RETAINED_POSTGRES_APP_URL"]
    assert child["TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL"] == environment["TIMETABLE_P08_RETAINED_POSTGRES_MIGRATION_URL"]
    assert child["TIMETABLE_P08_RETAINED_REDIS_URL"] == environment["TIMETABLE_P08_RETAINED_REDIS_URL"]
    assert child["MASTER_TEST_POSTGRES_URL"] == environment["TIMETABLE_P08_RETAINED_POSTGRES_ADMIN_URL"]
    assert child["MIGRATION_DATABASE_URL"].startswith("postgresql+asyncpg://p08_bootstrap:")
    assert child["DATABASE_URL"].startswith("postgresql+asyncpg://p08_retained_owner:")
    assert child["TIMETABLE_APP_PASSWORD"] == ""
    assert child["P08_RETAINED_APP_DATABASE_URL"] == environment["TIMETABLE_P08_RETAINED_POSTGRES_APP_URL"]
    assert child["REDIS_URL"] == environment["TIMETABLE_P08_RETAINED_REDIS_URL"]
    assert child["CELERY_BROKER_URL"] == child["CELERY_RESULT_BACKEND"] == child["REDIS_URL"]
    assert child["TIMETABLE_P08_RETAINED_TARGET"] == "1"
    assert child["DECISION_ENGINE_BACKEND"] == child["DECISION_MODEL_BACKEND"] == child["LAYA_BACKEND"] == "disabled"
    assert child["LAYA_SERVICE_URL"] == "http://127.0.0.1:9"
    for credential in (
        "HF_TOKEN", "HUGGINGFACEHUB_API_TOKEN", "HUGGINGFACE_TOKEN", "GEMINI_API_KEY",
        "GOOGLE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "LAYA_API_KEY",
    ):
        assert child[credential] == ""


def test_asyncpg_url_is_normalized_without_network_access():
    from p08_retained_target import _asyncpg_url

    normalized = _asyncpg_url(
        "postgresql+asyncpg://p08_retained_owner:owner-secret@db.test.example:55432/p08_retained_acse"
    )
    assert normalized.startswith("postgresql://")
    assert "owner-secret" in normalized


def test_retained_sqlalchemy_async_urls_use_asyncpg_without_network_access():
    from p08_retained_target import _sqlalchemy_async_url

    normalized = _sqlalchemy_async_url(
        "postgresql://p08_bootstrap:migration-secret@db.test.example:55432/p08_retained_acse"
    )
    assert normalized.startswith("postgresql+asyncpg://p08_bootstrap:")
    assert _sqlalchemy_async_url(normalized) == normalized


def test_retained_bootstrap_checks_ownership_before_baseline_or_migration():
    from p08_retained_target import bootstrap_retained_database, validate_retained_target_environment

    target = validate_retained_target_environment(_retained_target_environment())
    events = []
    baseline = {"objects": {"tables": []}}

    async def verify(_target):
        events.append("ownership")

    async def load(url):
        assert url == target.admin_url
        events.append("empty_check_and_frozen_baseline")
        return baseline

    async def role_preflight(_target):
        events.append("baseline_role_prerequisite")

    async def state_check(_target):
        events.append("baseline_state")
        return {"state": "empty", "manifest": None}

    async def migrate(_target, manifest, state):
        assert manifest is baseline
        assert state == "empty"
        events.append("stamp_and_upgrade")
        return {
            "baseline_revision": "20261111_tenant_fk_integrity",
            "status": "upgraded_to_head",
        }

    result = asyncio.run(bootstrap_retained_database(
        target,
        ownership_verifier=verify,
        baseline_state_checker=state_check,
        role_prerequisite_verifier=role_preflight,
        baseline_loader=load,
        migration_runner=migrate,
    ))
    assert events == ["ownership", "baseline_state", "baseline_role_prerequisite",
                      "empty_check_and_frozen_baseline", "stamp_and_upgrade"]
    assert result["status"] == "upgraded_to_head"


def test_retained_bootstrap_stops_before_baseline_if_owner_marker_fails():
    from p08_retained_target import bootstrap_retained_database, validate_retained_target_environment

    target = validate_retained_target_environment(_retained_target_environment())
    events = []

    async def verify(_target):
        events.append("ownership")
        raise RuntimeError("ownership mismatch")

    async def unexpected(*_args):
        events.append("unsafe_followup")
        raise AssertionError("must not reach baseline or migration")

    with pytest.raises(RuntimeError, match="ownership mismatch"):
        asyncio.run(bootstrap_retained_database(
            target,
            ownership_verifier=verify,
            baseline_loader=unexpected,
            migration_runner=unexpected,
        ))
    assert events == ["ownership"]


def test_retained_bootstrap_reuses_verified_baseline_without_reloading_it():
    from p08_retained_target import bootstrap_retained_database, validate_retained_target_environment

    target = validate_retained_target_environment(_retained_target_environment())
    manifest = {"objects": {"tables": [["public", "synthetic"]]}}
    events = []

    async def verify(_target):
        events.append("ownership")

    async def state_check(_target):
        events.append("manifest_readback")
        return {"state": "baseline", "manifest": manifest}

    async def role_preflight(_target):
        events.append("role_preflight")

    async def unexpected_loader(_url):
        raise AssertionError("must not load the baseline twice")

    async def migrate(_target, checked_manifest, state):
        assert checked_manifest is manifest
        assert state == "baseline"
        events.append("upgrade_only")
        return {"baseline_revision": "20261111_tenant_fk_integrity", "status": "upgraded_to_head"}

    asyncio.run(bootstrap_retained_database(
        target,
        ownership_verifier=verify,
        baseline_state_checker=state_check,
        role_prerequisite_verifier=role_preflight,
        baseline_loader=unexpected_loader,
        migration_runner=migrate,
    ))
    assert events == ["ownership", "manifest_readback", "role_preflight", "upgrade_only"]


def test_retained_bootstrap_reuses_clean_alembic_head_without_ddl_or_reseed():
    from p08_retained_target import bootstrap_retained_database, validate_retained_target_environment

    target = validate_retained_target_environment(_retained_target_environment())
    manifest = {"objects": {"relations": []}}
    events = []

    async def verify(_target):
        events.append("ownership")

    async def state_check(_target):
        events.append("head_and_empty_rows_verified")
        return {"state": "head", "manifest": manifest}

    async def role_preflight(_target):
        events.append("role_preflight")

    async def unexpected_loader(_url):
        raise AssertionError("must not reload a baseline at Alembic head")

    async def already_at_head(_target, checked_manifest, state):
        assert checked_manifest is manifest
        assert state == "head"
        events.append("read_only_head_verification")
        return {"baseline_revision": "20261111_tenant_fk_integrity", "status": "already_at_head"}

    result = asyncio.run(bootstrap_retained_database(
        target,
        ownership_verifier=verify,
        baseline_state_checker=state_check,
        role_prerequisite_verifier=role_preflight,
        baseline_loader=unexpected_loader,
        migration_runner=already_at_head,
    ))
    assert events == ["ownership", "head_and_empty_rows_verified", "role_preflight", "read_only_head_verification"]
    assert result["status"] == "already_at_head"


def test_retained_head_state_rejects_wrong_revision_or_any_fixture_rows():
    from p08_retained_target import validate_retained_head_state

    validate_retained_head_state(["head"], ["head"], {})
    with pytest.raises(RuntimeError, match="unsupported revision"):
        validate_retained_head_state(["older"], ["head"], {})
    with pytest.raises(RuntimeError, match="refusing to reseed"):
        validate_retained_head_state(["head"], ["head"], {"sections": 44})


def test_retained_bootstrap_rejects_migrated_or_reused_target_before_changes():
    from p08_retained_target import bootstrap_retained_database, validate_retained_target_environment

    target = validate_retained_target_environment(_retained_target_environment())
    events = []

    async def verify(_target):
        events.append("ownership")

    async def state_check(_target):
        events.append("state")
        return {"state": "unsupported", "manifest": None}

    async def unexpected(*_args):
        events.append("unsafe_followup")
        raise AssertionError("must fail before role checks, baseline, or migrations")

    with pytest.raises(RuntimeError, match="cannot be reused"):
        asyncio.run(bootstrap_retained_database(
            target,
            ownership_verifier=verify,
            baseline_state_checker=state_check,
            role_prerequisite_verifier=unexpected,
            baseline_loader=unexpected,
            migration_runner=unexpected,
        ))
    assert events == ["ownership", "state"]


def test_auth_lookup_role_prerequisite_is_nologin_nonprivileged_and_ungranted():
    from p08_retained_target import validate_auth_lookup_role_prerequisite

    role = {
        "rolcanlogin": False,
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "rolbypassrls": False,
        "rolinherit": False,
    }
    validate_auth_lookup_role_prerequisite(role, membership_count=0, acl_grant_count=0)
    with pytest.raises(RuntimeError, match="must have no role memberships"):
        validate_auth_lookup_role_prerequisite(role, membership_count=1, acl_grant_count=0)
    with pytest.raises(RuntimeError, match="no object ACL grants"):
        validate_auth_lookup_role_prerequisite(role, membership_count=0, acl_grant_count=1)
    unsafe = dict(role, rolcanlogin=True)
    with pytest.raises(RuntimeError, match="role flags are unsafe"):
        validate_auth_lookup_role_prerequisite(unsafe, membership_count=0, acl_grant_count=0)


def test_auth_lookup_acl_preflight_is_scoped_to_current_database_without_network():
    from p08_retained_target import _AUTH_LOOKUP_LOCAL_ACL_COUNT_SQL

    assert "FROM pg_shdepend" in _AUTH_LOOKUP_LOCAL_ACL_COUNT_SQL
    assert "deptype='a'" in _AUTH_LOOKUP_LOCAL_ACL_COUNT_SQL
    assert "dbid=(SELECT oid FROM pg_database WHERE datname=current_database())" in _AUTH_LOOKUP_LOCAL_ACL_COUNT_SQL


def test_auth_lookup_post_migration_grants_are_exact_and_fail_closed():
    from p08_retained_target import validate_auth_lookup_head_grants

    role = {
        "rolcanlogin": False,
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "rolbypassrls": False,
        "rolinherit": False,
    }
    expected = [
        {"table_schema": "public", "table_name": "users", "column_name": "id",
         "privilege_type": "SELECT", "is_grantable": "NO"},
        {"table_schema": "public", "table_name": "users", "column_name": "institution_id",
         "privilege_type": "SELECT", "is_grantable": "NO"},
        {"table_schema": "public", "table_name": "users", "column_name": "email",
         "privilege_type": "SELECT", "is_grantable": "NO"},
        {"table_schema": "public", "table_name": "users", "column_name": "password_hash",
         "privilege_type": "SELECT", "is_grantable": "NO"},
        {"table_schema": "public", "table_name": "users", "column_name": "role",
         "privilege_type": "SELECT", "is_grantable": "NO"},
        {"table_schema": "public", "table_name": "users", "column_name": "is_active",
         "privilege_type": "SELECT", "is_grantable": "NO"},
        {"table_schema": "public", "table_name": "institutions", "column_name": "id",
         "privilege_type": "SELECT", "is_grantable": "NO"},
        {"table_schema": "public", "table_name": "institutions", "column_name": "is_active",
         "privilege_type": "SELECT", "is_grantable": "NO"},
    ]
    validate_auth_lookup_head_grants(role, 0, expected, [], schema_usage=True)
    with pytest.raises(RuntimeError, match="ACLs differ"):
        validate_auth_lookup_head_grants(role, 0, expected + [dict(expected[0], column_name="unexpected")], [], schema_usage=True)
    with pytest.raises(RuntimeError, match="ACLs differ"):
        validate_auth_lookup_head_grants(role, 0, expected[:-1], [], schema_usage=True)
    with pytest.raises(RuntimeError, match="ACLs differ"):
        validate_auth_lookup_head_grants(role, 0, expected, [{"table_name": "users"}], schema_usage=True)
    with pytest.raises(RuntimeError, match="ACLs differ"):
        validate_auth_lookup_head_grants(role, 0, expected, [], schema_usage=False)
    with pytest.raises(RuntimeError, match="role memberships"):
        validate_auth_lookup_head_grants(role, 1, expected, [], schema_usage=True)


def test_login_resolver_contract_checks_definer_owner_search_path_and_exec_acl():
    from p08_retained_target import validate_login_resolver_contract

    contract = {
        "function_owner": "timetable_auth_lookup",
        "security_definer": True,
        "configuration": ["search_path=pg_catalog"],
        "explicit_execute_roles": ["timetable_app"],
        "app_grant_option": False,
        "app_runtime_execute": True,
    }
    validate_login_resolver_contract(**contract)
    for change, message in [
        ({"function_owner": "p08_retained_owner"}, "owned by timetable_auth_lookup"),
        ({"security_definer": False}, "SECURITY DEFINER"),
        ({"configuration": ["search_path=public"]}, "pin search_path"),
        ({"explicit_execute_roles": ["PUBLIC", "timetable_app"]}, "only to timetable_app"),
        ({"explicit_execute_roles": ["timetable_auth_lookup", "timetable_app"]}, "only to timetable_app"),
        ({"app_grant_option": True}, "must not be able to regrant"),
        ({"app_runtime_execute": False}, "must inherit timetable_app EXECUTE"),
    ]:
        with pytest.raises(RuntimeError, match=message):
            validate_login_resolver_contract(**(contract | change))


def test_login_resolver_repair_migration_is_additive_and_contains_exact_ddl(monkeypatch):
    import importlib.util
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    migration_path = (Path(__file__).resolve().parents[1] / "alembic" / "versions"
                      / "20261118_login_resolver_acl_repair.py")
    spec = importlib.util.spec_from_file_location("p08_login_resolver_acl_repair", migration_path)
    assert spec is not None
    assert spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    script = ScriptDirectory.from_config(config)
    assert len(script.get_heads()) == 1
    assert "20261203_tenant_idx_dedup" in {rev.revision for rev in script.walk_revisions()}
    assert script.get_revision(migration.revision).down_revision == "20261118_calendar_pk_indexes"
    assert script.get_revision("20261118_runtime_app_acl").down_revision == migration.revision
    statements = []
    monkeypatch.setattr(migration.op, "execute", statements.append)

    migration.upgrade()
    sql = "\n".join(str(statement) for statement in statements)
    assert migration.down_revision == "20261118_calendar_pk_indexes"
    assert "ALTER ROLE timetable_auth_lookup" in sql
    assert "NOBYPASSRLS NOINHERIT" in sql
    assert "ALTER ROLE timetable_app" in sql
    assert "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT" in sql
    assert "WHERE member=(SELECT oid FROM pg_roles WHERE rolname='timetable_app')" in sql
    assert "GRANT SELECT (id, institution_id, email, password_hash, role, is_active)" in sql
    assert "GRANT SELECT (id, is_active)" in sql
    assert "ALTER FUNCTION public.resolve_login_user(text) SECURITY DEFINER" in sql
    assert "ALTER FUNCTION public.resolve_login_user(text) SET search_path TO pg_catalog" in sql
    assert "ALTER FUNCTION public.resolve_login_user(text) OWNER TO timetable_auth_lookup" in sql
    assert "REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM PUBLIC" in sql
    assert "REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM timetable_auth_lookup" in sql
    assert "REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM timetable_app" in sql
    assert "CROSS JOIN LATERAL aclexplode(p.proacl) acl" in sql
    assert "acl.grantee <> p.proowner" in sql
    assert "acl.grantee <> (SELECT oid FROM pg_roles WHERE rolname='timetable_app')" in sql
    assert "GRANT EXECUTE ON FUNCTION public.resolve_login_user(text) TO timetable_app" in sql
    assert "GRANT timetable_app TO" not in sql


def test_runtime_app_acl_migration_restores_p10_baseline_and_protected_revokes(monkeypatch):
    import importlib.util
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    versions = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    migration_path = versions / "20261118_runtime_app_acl.py"
    spec = importlib.util.spec_from_file_location("runtime_app_acl_migration", migration_path)
    assert spec is not None
    assert spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    backend = Path(__file__).resolve().parents[1]
    config = Config(str(backend / "alembic.ini"))
    config.set_main_option("script_location", str(backend / "alembic"))
    scripts = ScriptDirectory.from_config(config)
    assert len(scripts.get_heads()) == 1
    assert "20261203_tenant_idx_dedup" in {rev.revision for rev in scripts.walk_revisions()}
    assert migration.down_revision == "20261118_login_resolver_acl"

    statements = []
    monkeypatch.setattr(migration.op, "execute", statements.append)
    migration.upgrade()
    sql = "\n".join(str(statement) for statement in statements)

    assert "GRANT USAGE ON SCHEMA public TO timetable_app" in sql
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO timetable_app" in sql
    assert "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO timetable_app" in sql
    assert "ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public" in sql
    assert "SELECT 'codex'::name AS role_name" in sql
    assert "SELECT current_user::name" in sql
    assert "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO timetable_app" in sql
    assert "GRANT USAGE, SELECT ON SEQUENCES TO timetable_app" in sql
    assert "REVOKE CREATE ON SCHEMA public FROM timetable_app" in sql

    for statement in (
        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.solve_jobs FROM timetable_app",
        "REVOKE UPDATE, DELETE, TRUNCATE ON public.solve_job_events FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.agent_workflow_checkpoints FROM timetable_app",
        "REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_candidate_snapshots FROM timetable_app",
        "REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_events FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.academic_policy_versions FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.academic_policy_events FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.substitute_offers FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.substitute_offer_outbox FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.calendar_publication_approvals FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.calendar_event_series FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.calendar_occurrence_mutations FROM timetable_app",
        "REVOKE DELETE, TRUNCATE ON public.calendar_exception_outbox FROM timetable_app",
    ):
        assert statement in sql

    assert "REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM PUBLIC" in sql
    assert "GRANT EXECUTE ON FUNCTION public.resolve_login_user(text) TO timetable_app" in sql
    assert "p.proowner=lookup_oid AND p.prosecdef" in sql
    assert "search_path=pg_catalog" in sql
    assert "NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole" in sql
    assert "acl.grantee NOT IN (p.proowner, app_oid)" in sql
    assert "acl.grantee <> p.proowner" in sql
    assert any("Runtime ACL restoration is forward-only" in value
               for value in migration.downgrade.__code__.co_consts if isinstance(value, str))


def test_runtime_timetable_app_role_contract_is_nonprivileged():
    from p08_retained_target import validate_timetable_app_role_flags, validate_timetable_app_memberships

    role = {
        "rolcanlogin": True,
        "rolsuper": False,
        "rolcreatedb": False,
        "rolcreaterole": False,
        "rolbypassrls": False,
        "rolinherit": False,
    }
    validate_timetable_app_role_flags(role)
    with pytest.raises(RuntimeError, match="role flags are unsafe"):
        validate_timetable_app_role_flags(dict(role, rolsuper=True))
    with pytest.raises(RuntimeError, match="missing"):
        validate_timetable_app_role_flags(None)

    # The runtime role itself must not inherit from another role. It may have
    # restricted app clients granted membership in it, as the retained P08
    # target does.
    validate_timetable_app_memberships([{
        "granted_role": "timetable_app",
        "member": "p08_retained_app",
    }])
    with pytest.raises(RuntimeError, match="must not inherit"):
        validate_timetable_app_memberships([{
            "granted_role": "unrelated_role",
            "member": "timetable_app",
        }])


def test_timetable_app_migration_password_is_ephemeral_alphanumeric():
    import secrets
    from p08_retained_target import _validate_synthetic_timetable_app_password

    password = secrets.token_hex(32)
    _validate_synthetic_timetable_app_password(password)
    assert len(password) == 64 and password.isalnum()
    with pytest.raises(ValueError, match="at least 32"):
        _validate_synthetic_timetable_app_password("short")
    with pytest.raises(ValueError, match="ASCII alphanumeric"):
        _validate_synthetic_timetable_app_password("unsafe-password-with-punctuation-!!!!!!!!")


def test_migration_role_membership_is_selected_only_for_missing_required_privileges():
    from p08_retained_target import migration_role_privilege_gaps

    checks = [
        ("table", "solve_jobs", "INSERT", False, True),
        ("table", "solve_job_events", "INSERT", True, True),
    ]
    assert migration_role_privilege_gaps(checks) == [("table", "solve_jobs", "INSERT")]
    with pytest.raises(RuntimeError, match="missing for both roles"):
        migration_role_privilege_gaps([("table", "solve_jobs", "INSERT", False, False)])


def test_p08_app_role_graph_allows_only_the_required_non_admin_inherited_membership():
    from p08_retained_target import validate_p08_app_membership_graph

    validate_p08_app_membership_graph([], membership_added=False)
    validate_p08_app_membership_graph([{
        "granted_role": "timetable_app",
        "admin_option": False,
        "inherit_option": True,
        "set_option": False,
    }], membership_added=True)
    validate_p08_app_membership_graph([{
        "granted_role": "timetable_app",
        "admin_option": False,
        "inherit_option": True,
        "set_option": False,
    }], membership_added=False)
    with pytest.raises(RuntimeError, match="membership is not least-privilege"):
        validate_p08_app_membership_graph([{
            "granted_role": "timetable_app",
            "admin_option": False,
            "inherit_option": True,
            "set_option": True,
        }], membership_added=True)
    with pytest.raises(RuntimeError, match="unexpected memberships"):
        validate_p08_app_membership_graph([{
            "granted_role": "unrelated_role",
            "admin_option": False,
            "inherit_option": True,
            "set_option": False,
        }], membership_added=True)


def test_frozen_schema_loader_checks_checksum_and_contains_no_row_or_acl_imports():
    from app.testing import frozen_schema_bootstrap as frozen

    sql = frozen.load_sql()
    assert frozen.SOURCE_REVISION == "20261111_tenant_fk_integrity"
    assert len(frozen.BASELINE_SHA256) == 64
    assert not __import__("re").search(
        r"(?im)^\s*(?:COPY\s|INSERT\s+INTO\s|CREATE\s+(?:ROLE|USER|DATABASE)\b|"
        r"ALTER\s+(?:ROLE|USER|DEFAULT\s+PRIVILEGES)\b|GRANT\s|REVOKE\s)",
        sql,
    )


def test_frozen_schema_manifest_uses_dump_search_path_without_network():
    from app.testing.frozen_schema_bootstrap import schema_manifest

    class FakeConnection:
        def __init__(self):
            self.statements = []

        async def execute(self, statement):
            self.statements.append(statement)

        async def fetchval(self, query):
            assert "current_setting('server_version')" in query
            return '{"objects":{},"server_version":"16.14"}'

    connection = FakeConnection()
    result = asyncio.run(schema_manifest(connection))
    assert connection.statements == ["SET search_path = ''"]
    assert result["server_version"] == "16.14"


def test_frozen_schema_empty_check_rejects_occupied_target_without_network():
    from app.testing.frozen_schema_bootstrap import assert_empty

    class FakeConnection:
        def __init__(self, occupied):
            self.occupied = occupied

        async def fetchval(self, _query, *_args):
            return self.occupied

    asyncio.run(assert_empty(FakeConnection(False)))
    with pytest.raises(RuntimeError, match="expected an empty disposable database"):
        asyncio.run(assert_empty(FakeConnection(True)))


def test_p08_empty_check_allows_only_exact_pg_stat_statements_extension():
    from app.testing.frozen_schema_bootstrap import assert_empty

    class FakeConnection:
        async def fetch(self, _query):
            return [{"extname": "pg_stat_statements", "extversion": "1.10", "schema_name": "public"}]

        async def fetchval(self, query, extension_names):
            assert "pg_depend" in query
            assert "t.typrelid" in query
            assert extension_names == ["pg_stat_statements"]
            return False

    asyncio.run(assert_empty(
        FakeConnection(),
        allowed_extensions={"pg_stat_statements": ("1.10", "public")},
    ))


def test_p08_empty_check_rejects_extension_version_or_schema_drift():
    from app.testing.frozen_schema_bootstrap import assert_empty

    class FakeConnection:
        async def fetch(self, _query):
            return [{"extname": "pg_stat_statements", "extversion": "1.11", "schema_name": "public"}]

        async def fetchval(self, *_args):
            raise AssertionError("must reject extension drift before schema inspection")

    with pytest.raises(RuntimeError, match="preinstalled extensions differ"):
        asyncio.run(assert_empty(
            FakeConnection(),
            allowed_extensions={"pg_stat_statements": ("1.10", "public")},
        ))


@pytest.mark.parametrize("node,fixtures,lane", [
    ("tests/test_phase1a_tenant_isolation_clone.py::test_target_guard", [], "backend"),
    ("tests/test_phase1a_tenant_isolation_clone.py::test_query", ["clone_engine"], "clone"),
    ("tests/test_master_configuration_postgres.py::test_migration", [], "master"),
    ("tests/test_p02_policy_postgres.py::test_approval_lifecycle", [], "master"),
    ("tests/test_p11_substitute_offer_postgres.py::test_offer_outbox_rls", [], "master"),
    ("tests/test_p00_evidence_register.py::test_register_coverage", [], "host"),
    ("tests/test_p07_bootstrap_target_guard.py::test_target_guard_keeps_loopback_15433_bootstrap_lane", [], "host"),
    ("tests/test_logging_system.py::test_docker_session_logger_naming", [], "host"),
    ("tests/test_laya_service_live.py::test_real_laya_service_decision", [], "services"),
])
def test_routes_by_prerequisite_without_moving_plain_guard_tests(node, fixtures, lane):
    assert route_for(node, fixtures) == lane


def test_live_service_exclusion_records_only_service_lane_nodes(tmp_path, monkeypatch):
    import types

    from pytest_environment_router import pytest_collection_modifyitems

    monkeypatch.setenv("TIMETABLE_EXCLUDE_LIVE_SERVICE_TESTS", "1")
    manifest = tmp_path / "excluded_services.json"
    monkeypatch.setenv("TIMETABLE_EXCLUDED_SERVICE_MANIFEST", str(manifest))
    monkeypatch.delenv("TIMETABLE_SELECTED_NODEIDS", raising=False)
    items = [
        types.SimpleNamespace(nodeid="tests/test_laya_service_live.py::test_live", fixturenames=[]),
        types.SimpleNamespace(nodeid="tests/test_gemini_agent_integration.py::test_gemini_system2_live_connection", fixturenames=[]),
        types.SimpleNamespace(nodeid="tests/test_api_routes.py::test_offline", fixturenames=[]),
    ]
    config = types.SimpleNamespace(hook=types.SimpleNamespace(pytest_deselected=lambda **_kwargs: None))

    pytest_collection_modifyitems(config, items)

    assert [item.nodeid for item in items] == ["tests/test_api_routes.py::test_offline"]
    assert json.loads(manifest.read_text(encoding="utf-8")) == [
        "tests/test_laya_service_live.py::test_live",
        "tests/test_gemini_agent_integration.py::test_gemini_system2_live_connection",
    ]


def test_p08_full44_retained_lane_is_explicitly_opt_in(monkeypatch):
    node = (
        "tests/test_p08_synthetic_full44_postgres.py::"
        "test_p08_synthetic_full44_authenticated_wizard_celery_uses_digest_bound_policies"
    )
    monkeypatch.delenv("TIMETABLE_P08_RETAINED_TARGET", raising=False)
    assert route_for(node, []) == "master"
    monkeypatch.setenv("TIMETABLE_P08_RETAINED_TARGET", "1")
    assert route_for(node, []) == "retained_p08"
    assert route_for(
        "tests/test_p08_synthetic_full44_postgres.py::test_p08_worker_env_disables_all_laya_backends_and_credentials", []
    ) == "master"


def test_windows_and_container_nodeids_have_same_identity():
    assert canonical_nodeid(r"backend\tests\test_example.py::test_case[value]") == "tests/test_example.py::test_case[value]"


def test_non_backend_targets_are_rejected(tmp_path):
    root = tmp_path / "checkout"
    with pytest.raises(ValueError, match="backend/tests"):
        _runner().docker_targets(["../other_project/test_data.py"], root, root)


def test_checkout_detection_uses_runner_files_not_root_agents_manifest(tmp_path):
    root = tmp_path / "checkout"
    (root / "backend").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "backend" / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (root / "scripts" / "timetable_pytest_runner.py").write_text("", encoding="utf-8")

    assert is_timetable_checkout(root)
    assert not (root / "AGENTS.md").exists()
    assert not is_timetable_checkout(tmp_path / "unrelated")


def _xml(path, nodes):
    root = ET.Element("testsuites")
    suite = ET.SubElement(root, "testsuite", tests=str(len(nodes)))
    for node in nodes:
        case = ET.SubElement(suite, "testcase", name=node.rsplit("::", 1)[-1])
        properties = ET.SubElement(case, "properties")
        ET.SubElement(properties, "property", name="timetable_nodeid", value=node)
    ET.ElementTree(root).write(path, encoding="utf-8")
    return path


def test_merged_report_reconciles_exactly_once_across_lanes(tmp_path):
    first, second = "tests/test_a.py::test_one", "tests/test_b.py::test_two"
    paths = [_xml(tmp_path / "backend.xml", [first]), _xml(tmp_path / "clone.xml", [second])]
    merged = _runner().merge_results(paths, [first, second])
    assert _runner().summarize(merged) == {"tests": 2, "failed": 0, "errors": 0, "skipped": 0, "passed": 2}


@pytest.mark.parametrize("executed,expected", [
    (["test_a", "test_a"], ["test_a"]),
    (["test_a"], ["test_a", "test_b"]),
    (["test_a", "unexpected"], ["test_a"]),
])
def test_duplicates_missing_and_unexpected_execution_cannot_report_success(tmp_path, executed, expected):
    with pytest.raises(ValueError, match="coverage mismatch"):
        _runner().merge_results([_xml(tmp_path / "results.xml", executed)], expected)


def test_preflight_failure_is_a_real_error_not_an_empty_green_run():
    result = _runner().summarize(_runner().preflight_error("Docker is unavailable"))
    assert result["errors"] == 1
    assert result["passed"] == 0


def test_preserved_fixture_dump_directory_retains_generated_dump(tmp_path):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from timetable_test_environments import fixture_dump_directory

    output = tmp_path / "logs"
    with fixture_dump_directory(output, preserve_artifacts=True) as directory:
        dump = directory / "fixture.dump"
        dump.write_bytes(b"disposable-clone-fixture")

    assert dump.is_file()
    assert dump.read_bytes() == b"disposable-clone-fixture"
    assert dump.parent.parent == output


def test_source_provenance_hashes_host_and_container_pytest_configuration(tmp_path):
    runner = _runner()
    root = tmp_path / "checkout"
    (root / "backend").mkdir(parents=True)
    (root / "pytest.ini").write_text("[pytest]\ntestpaths=backend/tests\n", encoding="utf-8")
    (root / "backend" / "pytest.ini").write_text("[pytest]\ntestpaths=tests\n", encoding="utf-8")

    before = runner.source_hashes(root)
    assert "pytest.ini" in before
    assert "backend/pytest.ini" in before

    (root / "backend" / "pytest.ini").write_text("[pytest]\ntestpaths=other\n", encoding="utf-8")
    after = runner.source_hashes(root)
    assert before["backend/pytest.ini"] != after["backend/pytest.ini"]


def test_setup_failure_preserves_completed_lane_results(tmp_path):
    result = _runner().partial_results([_xml(tmp_path / "backend.xml", ["test_a"])], "database setup failed")
    summary = _runner().summarize(result)
    assert summary["passed"] == 1
    assert summary["errors"] == 1


def test_failed_docker_start_stops_only_its_labelled_container(tmp_path, monkeypatch):
    _runner()
    resources = importlib.import_module("timetable_test_environments")
    calls = []
    marker = "a" * 32
    monkeypatch.setattr(resources.shutil, "which", lambda _name: "docker")
    monkeypatch.setattr(resources.uuid, "uuid4", lambda: SimpleNamespace(hex=marker))

    def fake_docker(*args, **kwargs):
        calls.append(args)
        if args[0] == "run":
            raise subprocess.CalledProcessError(125, ["docker", "run"])
        return SimpleNamespace(stdout="image-id\n", returncode=0)

    def fake_run(cmd, *args, **kwargs):
        if len(cmd) >= 4 and "State.Running" in cmd[4]:
            return SimpleNamespace(stdout="", returncode=1)
        return SimpleNamespace(stdout="shared\n", returncode=0)

    monkeypatch.setattr(resources, "docker", fake_docker)
    monkeypatch.setattr(resources.subprocess, "run", fake_run)
    with pytest.raises(subprocess.CalledProcessError):
        with resources.disposable_databases(tmp_path):
            pytest.fail("The failed setup must not yield a database environment")
    stops = [args for args in calls if args[0] == "stop"]
    removals = [args for args in calls if args[0] == "rm"]
    assert stops == [("stop", "timetable-test-pg-shared")]
    assert removals == []
    cleanup = json.loads((tmp_path / "cleanup.json").read_text())
    assert cleanup["created"] == ["timetable-test-pg-shared"]
    assert cleanup["stopped"] == ["timetable-test-pg-shared"]
    assert cleanup["removed"] == []
    assert cleanup["reusable_pool"] is True
    assert cleanup["dump_cleaned"] is False
    assert cleanup["lock_acquired"] is True
    assert cleanup["run_id"]
    assert cleanup["lock_path"]
    assert "CalledProcessError" in cleanup["error"]


def test_pool_file_lock_blocks_concurrent_holder_and_recovers(tmp_path):
    """Concurrent acquisition on the same lock times out; release allows immediate reuse."""
    _runner()
    resources = importlib.import_module("timetable_test_environments")
    lock_path = tmp_path / "timetable-test-pool-shared.lock"
    with resources._pool_file_lock(lock_path, timeout_seconds=1.0, run_id="run-1") as first:
        assert first["lock_acquired"] is True
        with pytest.raises(TimeoutError, match="waiting for test-pool lock"):
            with resources._pool_file_lock(lock_path, timeout_seconds=0.25, run_id="run-2"):
                pytest.fail("Concurrent lock acquisition must not succeed")
    # Lock must be cleanly released after exiting the context manager.
    with resources._pool_file_lock(lock_path, timeout_seconds=1.0, run_id="run-3") as third:
        assert third["lock_acquired"] is True
    assert "run_id=run-3" in lock_path.read_text(encoding="utf-8")
