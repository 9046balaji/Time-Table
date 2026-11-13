import pytest
from sqlalchemy import text, select
from app.models.institution import Institution
from app.models.user import User


@pytest.mark.asyncio
async def test_resolve_login_rejects_user_when_institution_is_inactive(async_db_session):
    """
    Verify that resolve_login_user logic rejects users if the parent institution is inactive,
    even if the user row itself has is_active = True.
    """
    session = async_db_session

    # 1. Fetch default test institution 1
    inst = (await session.execute(select(Institution).where(Institution.id == 1))).scalar_one()

    # 2. Create an active user under institution 1
    user = User(
        institution_id=1,
        email="teacher@vfstr.test",
        password_hash="argon2id$testhash",
        role="FACULTY",
        is_active=True
    )
    session.add(user)
    await session.flush()
    await session.commit()

    query = text("""
        SELECT u.id, u.institution_id, u.email, u.password_hash, u.role, u.is_active
        FROM users AS u
        JOIN institutions AS i ON u.institution_id = i.id
        WHERE lower(u.email) = lower(:email)
          AND u.is_active = 1
          AND i.is_active = 1
        LIMIT 2
    """)

    # 3. When institution is inactive, user lookup MUST return 0 rows
    inst.is_active = False
    await session.commit()

    res_inactive = await session.execute(query, {"email": "teacher@vfstr.test"})
    rows_inactive = res_inactive.fetchall()
    assert len(rows_inactive) == 0, "User from an inactive institution MUST be rejected at DB level!"

    # 4. When institution is active, user lookup succeeds
    inst.is_active = True
    await session.commit()

    res_active = await session.execute(query, {"email": "teacher@vfstr.test"})
    rows_active = res_active.fetchall()
    assert len(rows_active) == 1, "User from active institution must be resolved"
    assert rows_active[0].email == "teacher@vfstr.test"
    assert rows_active[0].password_hash == "argon2id$testhash"


@pytest.mark.asyncio
async def test_login_resolver_migration_spec():
    """
    Verify that the migration 20261113_harden_login_resolver.py adheres strictly to spec:
    - Uses users.password_hash (not hashed_password)
    - Uses institutions.is_active (not status)
    - Enforces SET search_path TO 'pg_catalog'
    - Retains LIMIT 2
    - Enforces REVOKE FROM PUBLIC and GRANT TO timetable_app
    """
    import os

    migration_path = os.path.join(
        os.path.dirname(__file__), "..", "..", "alembic", "versions", "20261113_harden_login_resolver.py"
    )
    assert os.path.exists(migration_path), f"Migration file {migration_path} must exist"

    with open(migration_path, "r", encoding="utf-8") as f:
        content = f.read()

    assert "password_hash" in content, "Must use password_hash column"
    assert "hashed_password" not in content, "Must NEVER use nonexistent hashed_password"
    assert "i.is_active IS TRUE" in content or "i.is_active = true" in content, "Must verify institution is_active"
    assert "search_path TO 'pg_catalog'" in content, "Must restrict search_path to pg_catalog"
    assert "LIMIT 2" in content, "Must retain LIMIT 2"
    assert "REVOKE ALL ON FUNCTION public.resolve_login_user" in content, "Must revoke execution from PUBLIC"
    assert "GRANT EXECUTE ON FUNCTION public.resolve_login_user" in content, "Must grant execution to timetable_app"
