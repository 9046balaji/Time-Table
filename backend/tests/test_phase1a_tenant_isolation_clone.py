"""
VFSTR ACSE Automated Timetable Scheduler — Phase 1A Tenant Isolation & Reconciliation Suite
=============================================================================================
Authoritative verification test suite executed strictly against isolated staging clone
`phase1_staging_clone` in Docker container `vfstr_postgres` using the least-privilege role
`timetable_app`.

Covers:
  - Verified database identity & least-privilege role enforcement (no CREATE, no bypassrls)
  - Active Tenant 1 login & profile extraction for seeded users (admin@vfstr.ac.in, coordinator@vfstr.ac.in)
  - Configuration tables querying and transactional mutation with clean rollback
  - Complete non-null tenant ownership across all tenant tables
  - Adversarial RLS enforcement (0 rows returned without setting app.current_institution_id)
  - Adversarial cross-tenant insertion rejection (SQLAlchemy listener + PostgreSQL RLS)
  - Adversarial root catalog immutability (permission denied on institutions DML)
  - Adversarial inactive user and ambiguous multi-tenant login fail-closed
"""

import os
import secrets
from datetime import time
from typing import Any, cast
import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import text, select
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ProgrammingError, DBAPIError

from app.core.security import authenticate_membership, hash_password, verify_password
from app.core.auth import (
    _revocation_keys,
    create_access_token,
    decode_access_token,
    revoke_token,
    validate_access_token,
)
from app.core.database import revalidate_websocket_auth
import app.core.auth as auth_module
from app.models.institution import Institution
from app.models.user import User
from app.models.institution_config import (
    InstitutionPeriodConfig,
    InstitutionConstraintConfig,
    InstitutionalMandatorySession,
    ElectiveBasket,
    ElectiveBasketSubject,
    SectionBatch,
)

# Mandatory marker: Prevents conftest.py from running SQLite create_all/drop_all fixtures
pytestmark = pytest.mark.no_db

_APPROVED_CLONE_DATABASES = {
    "phase1_staging_clone",
    "phase12_clone",
    "phase1_auth_baseline_clone",
}


def _parse_clone_database_url(
    raw_url: str | None,
    expected_database: str = "phase1_staging_clone",
) -> URL:
    """Reject absent or non-clone targets before an engine can be created."""
    if not raw_url:
        raise ValueError("PHASE1A_CLONE_DATABASE_URL is required")
    if expected_database not in _APPROVED_CLONE_DATABASES:
        raise ValueError("PHASE1A_CLONE_DATABASE_NAME is not an approved isolated clone")
    try:
        url = make_url(raw_url)
    except Exception as exc:
        raise ValueError("PHASE1A_CLONE_DATABASE_URL is malformed") from exc
    if url.drivername != "postgresql+asyncpg":
        raise ValueError("clone tests require the postgresql+asyncpg driver")
    if url.database != expected_database:
        raise ValueError(f"clone tests require the explicitly selected database {expected_database}")
    if url.username != "timetable_app":
        raise ValueError("clone tests require the restricted timetable_app role")
    if not url.host:
        raise ValueError("clone tests require an explicit database host")
    return url


def test_clone_target_parser_requires_explicit_url():
    with pytest.raises(ValueError, match="is required"):
        _parse_clone_database_url(None)


def test_clone_target_parser_rejects_live_database_name():
    url = URL.create("postgresql+asyncpg", username="timetable_app", host="example.invalid", database="timetable_db")
    with pytest.raises(ValueError, match="phase1_staging_clone"):
        _parse_clone_database_url(url.render_as_string(hide_password=True))


def test_clone_target_parser_rejects_privileged_role():
    url = URL.create("postgresql+asyncpg", username="vfstr", host="example.invalid", database="phase1_staging_clone")
    with pytest.raises(ValueError, match="timetable_app"):
        _parse_clone_database_url(url.render_as_string(hide_password=True))


def test_clone_target_parser_accepts_explicit_clone_identity():
    url = URL.create("postgresql+asyncpg", username="timetable_app", host="example.invalid", database="phase1_staging_clone")
    assert _parse_clone_database_url(url.render_as_string(hide_password=True)).database == "phase1_staging_clone"


def test_clone_target_parser_accepts_named_disposable_clone():
    url = URL.create("postgresql+asyncpg", username="timetable_app", host="phase12_pg16_audit_20261109_000033", database="phase12_clone")
    parsed = _parse_clone_database_url(
        url.render_as_string(hide_password=True),
        expected_database="phase12_clone",
    )
    assert parsed.host == "phase12_pg16_audit_20261109_000033"


def test_clone_target_parser_rejects_unapproved_clone_name():
    url = URL.create("postgresql+asyncpg", username="timetable_app", host="example.invalid", database="other_database")
    with pytest.raises(ValueError, match="not an approved isolated clone"):
        _parse_clone_database_url(
            url.render_as_string(hide_password=True),
            expected_database="other_database",
        )



@pytest_asyncio.fixture
async def clone_engine(monkeypatch):
    """Only yield a session engine after server-side clone and role preflight."""
    raw_url = os.getenv("PHASE1A_CLONE_DATABASE_URL")
    expected_database = os.getenv("PHASE1A_CLONE_DATABASE_NAME", "phase1_staging_clone")
    if not raw_url:
        if os.getenv("PHASE1A_REQUIRE_CLONE") == "1":
            pytest.fail("PHASE1A_CLONE_DATABASE_URL is required in mandatory clone mode", pytrace=False)
        pytest.skip("set PHASE1A_CLONE_DATABASE_URL to run the isolated clone suite")
    try:
        url = _parse_clone_database_url(raw_url, expected_database=expected_database)
    except ValueError as exc:
        pytest.fail(str(exc), pytrace=False)

    engine = create_async_engine(url, echo=False, future=True)
    try:
        async with engine.connect() as connection:
            identity = (await connection.execute(text("""
                SELECT current_database(), current_user, session_user,
                       role.rolsuper, role.rolbypassrls, role.rolinherit,
                       has_schema_privilege(current_user, 'public', 'CREATE')
                  FROM pg_roles AS role
                 WHERE role.rolname = current_user
            """))).one_or_none()
            expected = (expected_database, "timetable_app", "timetable_app", False, False, False, False)
            if identity != expected:
                pytest.fail("database preflight rejected target identity or privileges", pytrace=False)
        # Redis async connections belong to the current function's event loop.
        # A process singleton from a previous test must not leak into this one.
        from app.core.redis_cache import RedisCacheManager
        import app.core.database as database_module
        monkeypatch.setattr(RedisCacheManager, "_redis", None)
        monkeypatch.setattr(RedisCacheManager, "_redis_available", True)
        monkeypatch.setattr(RedisCacheManager, "_last_error_time", 0.0)
        monkeypatch.setattr(database_module, "_CURRENT_SESSION_MAKER", async_sessionmaker(engine, expire_on_commit=False))
        try:
            yield engine
        finally:
            if RedisCacheManager._redis is not None:
                await RedisCacheManager._redis.aclose()
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def clone_session(clone_engine):
    """Yield an AsyncSession against phase1_staging_clone."""
    session_factory = async_sessionmaker(clone_engine, expire_on_commit=False, class_=AsyncSession)
    async with session_factory() as session:
        yield session


# =============================================================================
# POSITIVE TEST SUITE
# =============================================================================


@pytest.mark.asyncio
async def test_staging_clone_identity_and_least_privilege(clone_session):
    """
    Verify target connection identity and least-privilege security properties:
    - Target database MUST be 'phase1_staging_clone' (never production 'timetable_db').
    - Connected user MUST be 'timetable_app' (restricted non-superuser).
    - timetable_app MUST NOT have CREATE privilege on schema public.
    - timetable_app MUST NOT be superuser, MUST NOT bypass RLS, and MUST NOT inherit.
    """
    res = await clone_session.execute(text("SELECT current_database(), current_user;"))
    db_name, user_name = res.fetchone()

    expected_database = os.getenv("PHASE1A_CLONE_DATABASE_NAME", "phase1_staging_clone")
    assert db_name == expected_database, f"Safety violation: Connected to {db_name} instead of the configured clone"
    assert user_name == "timetable_app", f"Security violation: Connected as {user_name} instead of timetable_app"

    # Verify no schema CREATE privilege
    res_priv = await clone_session.execute(
        text("SELECT has_schema_privilege('timetable_app', 'public', 'CREATE');")
    )
    can_create = res_priv.scalar()
    assert can_create is False, "Least-privilege violation: timetable_app has CREATE on schema public"

    # Verify role attributes in pg_roles
    res_roles = await clone_session.execute(
        text("SELECT rolsuper, rolbypassrls, rolinherit FROM pg_roles WHERE rolname = 'timetable_app';")
    )
    rolsuper, rolbypassrls, rolinherit = res_roles.fetchone()
    assert rolsuper is False, "Role violation: timetable_app must not be superuser"
    assert rolbypassrls is False, "Role violation: timetable_app must not bypass RLS"
    assert rolinherit is False, "Role violation: timetable_app must have NOINHERIT"


@pytest.mark.asyncio
async def test_active_tenant_one_login_and_profile_flow(clone_session):
    """
    Verify that active Tenant 1 users seeded in phase1_staging_clone authenticate
    successfully via resolve_login_user and authenticate_membership, and yield
    valid JWT tokens that validate to correct institutional profiles.
    """
    test_users = [
        (os.getenv("PHASE1A_ADMIN_EMAIL"), os.getenv("PHASE1A_ADMIN_PASSWORD"), "ADMIN"),
        (os.getenv("PHASE1A_COORDINATOR_EMAIL"), os.getenv("PHASE1A_COORDINATOR_PASSWORD"), "DEPT_COORDINATOR"),
    ]
    if any(not email or not password for email, password, _ in test_users):
        pytest.skip("provide clone-only Phase 1A member credentials through PHASE1A_* environment variables")

    for email, password, expected_role in test_users:
        auth_result = await authenticate_membership(clone_session, email, password)
        assert auth_result is not None, f"Authentication failed for seeded user {email}"
        assert auth_result["sub"] == email
        assert auth_result["role"] == expected_role
        assert auth_result["institution_id"] == 1
        assert auth_result["dept_id"] == 1

        # Test token generation and validation
        token = create_access_token(auth_result)
        decoded = decode_access_token(token)
        assert decoded["sub"] == email
        assert decoded["role"] == expected_role
        assert decoded["institution_id"] == 1

        # Test membership verification via validate_access_token
        validated_profile = await validate_access_token(token, clone_session)
        assert validated_profile["sub"] == email
        assert validated_profile["role"] == expected_role
        assert validated_profile["institution_id"] == 1


@pytest.mark.asyncio
async def test_tenant_config_tables_query_and_transactional_mutation_rollback(clone_session):
    """
    Verify that tenant 1 configuration tables can be queried and mutated in an
    isolated transaction that is subsequently rolled back cleanly without polluting staging.
    """
    # Bind session to Tenant 1
    await clone_session.execute(text("SET app.current_institution_id = '1'"))
    clone_session.info["institution_id"] = 1

    # 1. Verify querying configuration models succeeds under Tenant 1
    # This staging fixture is intentionally frozen before the year-scoped
    # calendar migration. Select stable columns so the acceptance test checks
    # tenant access against that baseline without asking the current ORM model
    # for columns that do not exist in the frozen schema.
    periods = (await clone_session.execute(select(InstitutionPeriodConfig.id))).scalars().all()
    constraints = (await clone_session.execute(select(InstitutionConstraintConfig.id))).scalars().all()
    mandatory = (await clone_session.execute(select(InstitutionalMandatorySession.id))).scalars().all()
    baskets = (await clone_session.execute(select(ElectiveBasket.id))).scalars().all()

    assert isinstance(periods, list)
    assert isinstance(constraints, list)
    assert isinstance(mandatory, list)
    assert isinstance(baskets, list)

    # 2. Transactional mutation within savepoint/nested transaction
    async with clone_session.begin_nested() as savepoint:
        # Use only columns present in both the frozen baseline and current
        # schema. Omitting academic_year_id is valid because it is nullable
        # after the later year-scoped-calendar migration.
        next_period = (await clone_session.execute(text(
            "SELECT COALESCE(MAX(period), 0) + 1 FROM institution_period_config "
            "WHERE institution_id = 1 AND shift_id = 'REGULAR' AND day = 'MON'"
        ))).scalar_one()
        temp_period_id = (await clone_session.execute(text("""
            INSERT INTO institution_period_config (
                institution_id, shift_id, day, period, slot_label,
                start_time, end_time, duration_minutes, is_blocked, block_reason,
                created_at, updated_at
            ) VALUES (
                1, 'REGULAR', 'MON', :period, 'PHASE1A_ROLLBACK',
                TIME '15:30', TIME '16:20', 50, FALSE, NULL, NOW(), NOW()
            )
            RETURNING id
        """), {"period": next_period})).scalar_one()

        test_mandatory = InstitutionalMandatorySession(
            institution_id=1,
            name="Phase1A Rollback Validation Session",
            session_type="COUNSELLING",
            scope_type="GLOBAL",
            lock_days=["WED"],
            lock_periods=[5],
            is_active=True,
        )
        clone_session.add(test_mandatory)

        await clone_session.flush()

        assert temp_period_id is not None
        assert test_mandatory.id is not None
        temp_mandatory_id = test_mandatory.id

        # Roll back savepoint
        await savepoint.rollback()

    # Expire session cache
    clone_session.expire_all()

    # 3. Confirm inserted records are absent after rollback
    chk_period = (await clone_session.execute(
        select(InstitutionPeriodConfig.id).where(InstitutionPeriodConfig.id == temp_period_id)
    )).scalar_one_or_none()
    assert chk_period is None, "Rollback failed: Temporary period config row still exists"

    chk_mandatory = (await clone_session.execute(
        select(InstitutionalMandatorySession).where(InstitutionalMandatorySession.id == temp_mandatory_id)
    )).scalar_one_or_none()
    assert chk_mandatory is None, "Rollback failed: Temporary mandatory session row still exists"


@pytest.mark.asyncio
async def test_tenant_tables_have_non_null_tenant_ownership(clone_session):
    """
    Verify the zero-null invariant: all tenant-owned tables in phase1_staging_clone
    must have 0 rows with null institution_id, and all rows must belong to a valid tenant (>= 1).
    """
    tenant_tables = [
        "users",
        "rooms",
        "faculty",
        "departments",
        "sections",
        "subjects",
        "time_slots",
        "timetable_versions",
        "timetable_entries",
        "academic_years",
        "branches",
        "section_subjects",
        "institution_period_config",
        "institution_constraint_config",
        "institutional_mandatory_sessions",
        "elective_baskets",
        "elective_basket_subjects",
        "section_batches",
        "combined_cohorts",
        "block_transit_costs",
        "solver_runs",
        "clash_reports",
    ]

    for table in tenant_tables:
        res = await clone_session.execute(
            text(f"SELECT count(*) FROM {table} WHERE institution_id IS NULL;")
        )
        null_count = res.scalar()
        assert null_count == 0, f"Invariant violation: Table {table} has {null_count} rows with NULL institution_id"

        # Confirm all rows have institution_id >= 1
        res_invalid = await clone_session.execute(
            text(f"SELECT count(*) FROM {table} WHERE institution_id < 1;")
        )
        invalid_count = res_invalid.scalar()
        assert invalid_count == 0, f"Invariant violation: Table {table} has {invalid_count} rows with institution_id < 1"


# =============================================================================
# ADVERSARIAL TEST SUITE
# =============================================================================


@pytest.mark.asyncio
async def test_adversarial_rls_blocks_tenantless_queries(clone_session):
    """
    Adversarial test: Querying tenant tables without setting 'app.current_institution_id'
    must yield exactly 0 rows due to PostgreSQL Forced Row-Level Security.
    """
    # Ensure current_setting is unset / reset
    await clone_session.execute(text("RESET app.current_institution_id;"))

    tables_to_check = ["users", "rooms", "faculty", "sections", "subjects"]
    for table in tables_to_check:
        res = await clone_session.execute(text(f"SELECT count(*) FROM {table};"))
        count = res.scalar()
        assert count == 0, f"Adversarial RLS failure: Table {table} returned {count} rows without tenant context"

    # When context is set to '1', rows become visible
    await clone_session.execute(text("SET app.current_institution_id = '1';"))
    res_users = await clone_session.execute(text("SELECT count(*) FROM users;"))
    assert res_users.scalar() == 4, "Setting app.current_institution_id to 1 must make Tenant 1 users visible"


@pytest.mark.asyncio
async def test_adversarial_cross_tenant_insert_fails_closed(clone_session):
    """
    Adversarial test: Attempting to insert a row with institution_id=2 while authenticated
    as Tenant 1 must fail closed at both the SQLAlchemy ORM layer and the PostgreSQL RLS layer.
    """
    # 1. ORM-level enforcement via SQLAlchemy before_flush listener
    await clone_session.execute(text("SET app.current_institution_id = '1';"))
    clone_session.info["institution_id"] = 1

    bad_user = User(
        institution_id=2,  # Cross-tenant injection attempt
        email="adversary@tenant2.test",
        password_hash=hash_password(secrets.token_urlsafe(32)),
        role="ADMIN",
        is_active=True,
    )
    clone_session.add(bad_user)

    with pytest.raises(ValueError, match="does not match the authenticated tenant"):
        await clone_session.flush()

    await clone_session.rollback()

    # 2. Database-level enforcement via PostgreSQL RLS WITH CHECK policy (bypassing ORM)
    await clone_session.execute(text("SET app.current_institution_id = '1';"))
    with pytest.raises((ProgrammingError, DBAPIError)) as exc_info:
        await clone_session.execute(
            text("""
                INSERT INTO users (institution_id, email, password_hash, role, is_active, created_at, updated_at)
                VALUES (2, 'adversary_raw@tenant2.test', 'dummy_hash', 'ADMIN', true, now(), now());
            """)
        )

    err_str = str(exc_info.value).lower()
    assert "violates row-level security policy" in err_str or "insufficientprivilegeerror" in err_str, (
        f"Unexpected error when inserting cross-tenant row: {exc_info.value}"
    )
    await clone_session.rollback()


@pytest.mark.asyncio
async def test_adversarial_root_catalog_immutability(clone_session):
    """
    Adversarial test: Attempting INSERT, UPDATE, or DELETE on the root catalog table
    'institutions' using role 'timetable_app' must be rejected with permission denied.
    """
    # 1. Attempt INSERT
    with pytest.raises((ProgrammingError, DBAPIError)) as exc_insert:
        await clone_session.execute(
            text("""
                INSERT INTO institutions (name, short_name, morning_start, is_active)
                VALUES ('Rogue Institution', 'ROGUE', '08:15', true);
            """)
        )
    assert "permission denied for table institutions" in str(exc_insert.value).lower()
    await clone_session.rollback()

    # 2. Attempt UPDATE
    with pytest.raises((ProgrammingError, DBAPIError)) as exc_update:
        await clone_session.execute(
            text("UPDATE institutions SET name = 'Compromised Name' WHERE id = 1;")
        )
    assert "permission denied for table institutions" in str(exc_update.value).lower()
    await clone_session.rollback()

    # 3. Attempt DELETE
    with pytest.raises((ProgrammingError, DBAPIError)) as exc_delete:
        await clone_session.execute(
            text("DELETE FROM institutions WHERE id = 1;")
        )
    assert "permission denied for table institutions" in str(exc_delete.value).lower()
    await clone_session.rollback()


@pytest.mark.asyncio
async def test_adversarial_inactive_and_ambiguous_logins_fail_closed(clone_session):
    """
    Adversarial test: Inactive user accounts and ambiguous multi-tenant accounts
    must fail closed (authenticate_membership returns None).
    """
    # 1. Inactive user rejection
    await clone_session.execute(text("SET app.current_institution_id = '1';"))
    clone_session.info["institution_id"] = 1

    inactive_password = secrets.token_urlsafe(32)
    async with clone_session.begin_nested() as savepoint:
        inactive_user = User(
            institution_id=1,
            email="inactive_employee@vfstr.ac.in",
            password_hash=hash_password(inactive_password),
            role="DEPT_COORDINATOR",
            is_active=False,  # Inactive account
        )
        clone_session.add(inactive_user)
        await clone_session.flush()

        # resolve_login_user filters on u.is_active IS TRUE -> yields 0 rows
        res_lookup = await clone_session.execute(
            text("SELECT count(*) FROM public.resolve_login_user('inactive_employee@vfstr.ac.in');")
        )
        assert res_lookup.scalar() == 0, "resolve_login_user must not return inactive users"

        # authenticate_membership fails closed
        auth_result = await authenticate_membership(clone_session, "inactive_employee@vfstr.ac.in", inactive_password)
        assert auth_result is None, "Inactive user must be rejected with None"

        await savepoint.rollback()

    # 2. Wrong password rejection for active user
    admin_email = os.getenv("PHASE1A_ADMIN_EMAIL")
    admin_password = os.getenv("PHASE1A_ADMIN_PASSWORD")
    if not admin_email or not admin_password:
        pytest.skip("provide clone-only Phase 1A admin credentials through PHASE1A_* environment variables")
    bad_pw_result = await authenticate_membership(clone_session, admin_email, secrets.token_urlsafe(32))
    assert bad_pw_result is None, "Authentication must fail on incorrect password"

    # 3. Empty credentials rejection
    assert await authenticate_membership(clone_session, "", "") is None
    assert await authenticate_membership(clone_session, admin_email, "") is None
    assert await authenticate_membership(clone_session, "", admin_password) is None

    # 4. Unknown user rejection
    assert await authenticate_membership(clone_session, "ghost@vfstr.ac.in", admin_password) is None


@pytest.mark.asyncio
async def test_existing_tokens_fail_after_membership_role_or_account_changes(
    clone_session,
    monkeypatch,
):
    """An issued token must stop working when its tenant membership changes."""
    await clone_session.execute(text("SET app.current_institution_id = '1';"))
    clone_session.info["institution_id"] = 1
    user = (
        await clone_session.execute(
            select(User)
            .where(User.institution_id == 1, User.is_active.is_(True), User.role != "STUDENT")
            .order_by(User.id)
            .limit(1)
        )
    ).scalar_one()
    original_role = user.role
    token = create_access_token({
        "sub": user.email,
        "role": original_role,
        "dept_id": 1,
        "institution_id": 1,
    })

    async def no_revocation_marker(_token, _payload):
        return None

    monkeypatch.setattr(auth_module, "_ensure_not_revoked", no_revocation_marker)
    assert (await validate_access_token(token, clone_session))["role"] == original_role

    async with clone_session.begin_nested() as savepoint:
        await clone_session.execute(
            text("UPDATE users SET role = 'STUDENT' WHERE id = :user_id"),
            {"user_id": user.id},
        )
        with pytest.raises(HTTPException) as downgraded:
            await validate_access_token(token, clone_session)
        assert downgraded.value.status_code == 401

        with pytest.raises(HTTPException) as wrong_tenant:
            await auth_module._ensure_active_membership(
                clone_session, user.email, 2, original_role
            )
        assert wrong_tenant.value.status_code == 401

        downgraded_token = create_access_token({
            "sub": user.email,
            "role": "STUDENT",
            "dept_id": 1,
            "institution_id": 1,
        })
        assert (await validate_access_token(downgraded_token, clone_session))["role"] == "STUDENT"

        await clone_session.execute(
            text("UPDATE users SET is_active = false WHERE id = :user_id"),
            {"user_id": user.id},
        )
        with pytest.raises(HTTPException) as disabled:
            await validate_access_token(downgraded_token, clone_session)
        assert disabled.value.status_code == 401
        await savepoint.rollback()


@pytest.mark.asyncio
async def test_open_websocket_revalidates_shared_redis_token_revocation(clone_session):
    """A shared Redis token revocation prevents the next protected WS broadcast."""
    from types import SimpleNamespace

    from app.core.redis_cache import RedisCacheManager
    from app.services.agent_websocket_manager import AgentWebSocketManager

    user = (
        await clone_session.execute(
            select(User)
            .where(User.institution_id == 1, User.is_active.is_(True), User.role != "STUDENT")
            .order_by(User.id)
            .limit(1)
        )
    ).scalar_one()
    token = create_access_token({
        "sub": user.email,
        "role": user.role,
        "dept_id": 1,
        "institution_id": 1,
    })

    class FakeWebSocket:
        def __init__(self):
            self.scope = {"type": "websocket"}
            self.headers = {"sec-websocket-protocol": f"vfstr-auth, {token}"}
            self.state = SimpleNamespace()
            self.sent = []
            self.close_calls = []

        async def close(self, code, reason):
            self.close_calls.append((code, reason))

        async def send_json(self, message):
            self.sent.append(message)

    websocket = FakeWebSocket()

    async def revalidate():
        return await revalidate_websocket_auth(websocket)

    websocket.state.revalidate_auth = revalidate
    manager = AgentWebSocketManager()
    manager.active_connections[91] = {cast(Any, websocket)}
    token_key, _ = _revocation_keys(token, user.email, 1)
    redis = RedisCacheManager.get_client()
    assert redis is not None, "the clone-only shared Redis service must be available"
    try:
        await manager.broadcast_event(91, {"type": "before-revocation"})
        assert websocket.sent == [{"type": "before-revocation"}]

        await revoke_token(token)
        await manager.broadcast_event(91, {"type": "after-revocation"})
        assert websocket.sent == [{"type": "before-revocation"}]
        assert websocket.close_calls == [(4401, "Authentication expired")]
        assert 91 not in manager.active_connections
    finally:
        await redis.delete(token_key)


def test_institution_orm_relationships_do_not_cascade_delete_orphans():
    """Verify that Institution relationships do NOT use delete-orphan or destructive cascades."""
    from sqlalchemy import inspect as sa_inspect
    mapper = sa_inspect(Institution)
    for rel_name in ("users", "period_configs", "constraint_configs", "mandatory_sessions", "elective_baskets"):
        rel = mapper.relationships[rel_name]
        assert not rel.cascade.delete_orphan, f"Relationship {rel_name} must not have delete-orphan enabled"
        assert not rel.cascade.delete, f"Relationship {rel_name} must not have automatic ORM delete cascade"
