import pytest
import pytest_asyncio
from datetime import time
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1.auth import router as auth_router
from app.core.database import get_auth_db
from app.core.security import hash_password
from app.models.base import BaseModel
from app.models.institution import Institution
from app.models.user import User

pytestmark = pytest.mark.no_db

app = FastAPI()
app.include_router(auth_router, prefix="/api/v1/auth")

TEST_PASSWORD = "TestMembershipSecurePass2026!"


@pytest_asyncio.fixture
async def auth_database():
    import importlib
    importlib.import_module("app.models")  # register the complete metadata

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)
    async with session_factory() as session:
        session.info["institution_id"] = 1
        session.add_all([
            Institution(id=1, name="VFSTR Test", short_name="VFSTR", domain="vfstr.test", morning_start=time(8, 15)),
            Institution(id=2, name="Second Test", short_name="SECOND", domain="second.test", morning_start=time(8, 15)),
        ])
        session.add(User(
            institution_id=1,
            email="coordinator@vfstr.test",
            password_hash=hash_password(TEST_PASSWORD),
            role="DEPT_COORDINATOR",
            is_active=True,
        ))
        session.add(User(
            institution_id=1,
            email="admin@vfstr.test",
            password_hash=hash_password(TEST_PASSWORD),
            role="ADMIN",
            is_active=True,
        ))
        await session.commit()

        session.info["institution_id"] = 2
        session.add(User(
            institution_id=2,
            email="inactive@second.test",
            password_hash=hash_password(TEST_PASSWORD),
            role="ADMIN",
            is_active=False,
        ))
        await session.commit()

        session.info["institution_id"] = 1
        session.add(User(institution_id=1, email="shared@multi.test", password_hash=hash_password(TEST_PASSWORD), role="ADMIN", is_active=True))
        await session.commit()

        session.info["institution_id"] = 2
        session.add(User(institution_id=2, email="shared@multi.test", password_hash=hash_password(TEST_PASSWORD), role="ADMIN", is_active=True))
        await session.commit()

    async def override_auth_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_auth_db] = override_auth_db
    yield
    app.dependency_overrides.pop(get_auth_db, None)
    await engine.dispose()


@pytest.mark.asyncio
async def test_database_membership_login_and_profile_flow(auth_database):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login_response = await client.post(
            "/api/v1/auth/login",
            json={"username": "COORDINATOR@VFSTR.TEST", "password": TEST_PASSWORD},
        )
        assert login_response.status_code == 200
        token_data = login_response.json()
        assert token_data["token_type"] == "bearer"
        assert token_data["role"] == "DEPT_COORDINATOR"

        profile_response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token_data['access_token']}"},
        )
        assert profile_response.status_code == 200
        assert profile_response.json()["institution_id"] == 1
        assert profile_response.json()["username"] == "coordinator@vfstr.test"

        form_response = await client.post(
            "/api/v1/auth/token",
            data={"username": "coordinator@vfstr.test", "password": TEST_PASSWORD},
        )
        assert form_response.status_code == 200


@pytest.mark.asyncio
async def test_deactivated_account_invalidates_active_token(auth_database):
    """
    CRITICAL SECURITY TEST:
    Verify that deactivating a user account in the database immediately invalidates
    an already-issued active JWT bearer token on protected profile calls.
    """
    from sqlalchemy import select
    from app.core.auth import clear_revocation_registry

    clear_revocation_registry()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Login while active
        login_response = await client.post(
            "/api/v1/auth/login",
            json={"username": "coordinator@vfstr.test", "password": TEST_PASSWORD},
        )
        assert login_response.status_code == 200
        token = login_response.json()["access_token"]

        # 2. Verify token is active
        res_active = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res_active.status_code == 200
        assert res_active.json()["status"] == "ACTIVE"

        # 3. Deactivate user in database
        override = app.dependency_overrides[get_auth_db]
        async for session in override():
            stmt = select(User).where(User.email == "coordinator@vfstr.test")
            user = (await session.execute(stmt)).scalar_one()
            user.is_active = False
            await session.commit()
            break

        # 4. Same unexpired token MUST now be rejected with HTTP 401
        res_deactivated = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res_deactivated.status_code == 401
        assert "deactivated" in res_deactivated.json()["detail"].lower()

        # Teardown: reactivate user
        async for session in override():
            stmt = select(User).where(User.email == "coordinator@vfstr.test")
            user = (await session.execute(stmt)).scalar_one()
            user.is_active = True
            await session.commit()
            break


@pytest.mark.asyncio
async def test_token_revocation_via_logout_endpoint(auth_database):
    """Verify that calling /logout invalidates the specific token with HTTP 401."""
    from app.core.auth import clear_revocation_registry

    clear_revocation_registry()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Login
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"username": "coordinator@vfstr.test", "password": TEST_PASSWORD},
        )
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]

        # /me works
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 200

        # Logout
        logout_res = await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert logout_res.status_code == 200
        assert logout_res.json()["status"] == "success"

        # Subsequent /me with revoked token returns 401
        res_revoked = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res_revoked.status_code == 401
        assert "revoked" in res_revoked.json()["detail"].lower()


@pytest.mark.asyncio
async def test_admin_revoke_user_sessions(auth_database):
    """Verify admin can invalidate all active sessions for a target user."""
    from app.core.auth import clear_revocation_registry

    clear_revocation_registry()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Admin logs in on tenant 1 (ADMIN)
        admin_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin@vfstr.test", "password": TEST_PASSWORD},
        )
        assert admin_login.status_code == 200
        admin_token = admin_login.json()["access_token"]

        # Coordinator logs in
        coord_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "coordinator@vfstr.test", "password": TEST_PASSWORD},
        )
        coord_token = coord_login.json()["access_token"]

        # Admin revokes coordinator's sessions
        revoke_res = await client.post(
            "/api/v1/auth/revoke-user",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"username": "coordinator@vfstr.test"},
        )
        assert revoke_res.status_code == 200

        # Coordinator's token is now revoked
        coord_me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {coord_token}"})
        assert coord_me.status_code == 401
        assert "revoked" in coord_me.json()["detail"].lower()

        # Admin's own token is still valid
        admin_me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {admin_token}"})
        assert admin_me.status_code == 200


@pytest.mark.asyncio
async def test_database_membership_rejects_bad_inactive_and_ambiguous_accounts(auth_database):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/api/v1/auth/login", json={"username": "", "password": ""})).status_code == 400
        for username, password in [
            ("coordinator@vfstr.test", "WrongPassword2026!"),
            ("inactive@second.test", TEST_PASSWORD),
            ("shared@multi.test", TEST_PASSWORD),
            ("missing@vfstr.test", TEST_PASSWORD),
        ]:
            response = await client.post(
                "/api/v1/auth/login",
                json={"username": username, "password": password},
            )
            assert response.status_code == 401


@pytest.mark.asyncio
async def test_membership_auth_never_uses_bootstrap_as_tenant_one(monkeypatch):
    import app.core.security as security

    bootstrap = security.BootstrapAccount(
        email="bootstrap@vfstr.test",
        role="ADMIN",
        dept_id=1,
        password_hash=hash_password(TEST_PASSWORD),
    )
    monkeypatch.setattr(
        security,
        "get_bootstrap_accounts",
        lambda: {bootstrap.email: bootstrap},
    )

    assert await security.authenticate_membership(None, bootstrap.email, TEST_PASSWORD) is None
