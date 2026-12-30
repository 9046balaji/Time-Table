import pytest
import pytest_asyncio
from datetime import time
from types import SimpleNamespace
from fastapi import Depends
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1.auth import router as auth_router
from app.core.database import get_auth_db
from app.core.auth import get_current_user, create_access_token
from app.core.security import hash_password
from app.models.base import BaseModel
from app.models.institution import Institution
from app.models.user import User

pytestmark = pytest.mark.no_db

app = FastAPI()
app.include_router(auth_router, prefix="/api/v1/auth")


@app.get("/protected")
async def protected_membership_endpoint(current_user=Depends(get_current_user)):
    return {"institution_id": current_user["institution_id"], "username": current_user["sub"]}

TEST_PASSWORD = "TestMembershipSecurePass2026!"


@pytest.mark.asyncio
async def test_postgres_auth_uses_resolver_for_parent_active_check_while_sqlite_keeps_query():
    from app.core.security import authenticate_membership

    account = {
        "id": 17,
        "institution_id": 3,
        "email": "active@resolver.test",
        "password_hash": hash_password(TEST_PASSWORD),
        "role": "ADMIN",
        "is_active": True,
    }

    class FakeResult:
        def mappings(self):
            return self

        def scalars(self):
            return self

        def all(self):
            return [SimpleNamespace(**account)]

        def scalar_one_or_none(self):
            return False

    class FakeSession:
        def __init__(self, dialect):
            self.bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect))
            self.statements = []

        async def execute(self, statement, _params=None):
            self.statements.append(str(statement))
            return FakeResult()

    postgres = FakeSession("postgresql")
    authenticated = await authenticate_membership(postgres, account["email"], TEST_PASSWORD)
    assert authenticated == {
        "id": 17,
        "sub": account["email"],
        "role": "ADMIN",
        "dept_id": None,
        "institution_id": account["institution_id"],
        "must_change_password": False,
    }
    assert len(postgres.statements) == 1
    assert "resolve_login_user" in postgres.statements[0]

    sqlite = FakeSession("sqlite")
    rejected = await authenticate_membership(sqlite, account["email"], TEST_PASSWORD)
    assert rejected is None
    assert len(sqlite.statements) == 2
    assert "resolve_login_user" not in sqlite.statements[0]


@pytest.mark.asyncio
async def test_postgres_profile_uses_resolver_for_parent_active_check_while_sqlite_keeps_query():
    from fastapi import HTTPException
    from app.core.auth import _ensure_active_membership

    resolver_row = {
        "id": 17,
        "institution_id": 3,
        "role": "ADMIN",
        "is_active": True,
    }

    class FakeResult:
        def __init__(self, row):
            self.row = row
            self.mode = None

        def mappings(self):
            self.mode = "mappings"
            return self

        def scalars(self):
            self.mode = "scalars"
            return self

        def all(self):
            return [dict(self.row)] if self.mode == "mappings" else [SimpleNamespace(**self.row)]

        def scalar_one_or_none(self):
            return False

    class FakeSession:
        def __init__(self, dialect):
            self.bind = SimpleNamespace(dialect=SimpleNamespace(name=dialect))
            self.statements = []

        async def execute(self, statement, _params=None):
            self.statements.append(str(statement))
            return FakeResult(resolver_row)

    postgres = FakeSession("postgresql")
    await _ensure_active_membership(postgres, "active@resolver.test", 3, "ADMIN")
    assert len(postgres.statements) == 1
    assert "resolve_login_user" in postgres.statements[0]

    sqlite = FakeSession("sqlite")
    with pytest.raises(HTTPException) as exc:
        await _ensure_active_membership(sqlite, "active@resolver.test", 3, "ADMIN")
    assert exc.value.status_code == 401
    assert len(sqlite.statements) == 2
    assert "resolve_login_user" not in sqlite.statements[0]


class SharedRedisBackend:
    def __init__(self):
        self.values = {}


class SharedRedisClient:
    """Independent client handles over one shared test Redis keyspace."""

    def __init__(self, backend):
        self.backend = backend

    async def get(self, key):
        return self.backend.values.get(key)

    async def set(self, key, value, ex=None):
        self.backend.values[key] = value
        return True


@pytest_asyncio.fixture
async def auth_database(monkeypatch):
    import importlib
    importlib.import_module("app.models")  # register the complete metadata

    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    from app.core.redis_cache import RedisCacheManager
    redis_backend = SharedRedisBackend()
    monkeypatch.setattr(
        RedisCacheManager,
        "get_client",
        staticmethod(lambda: SharedRedisClient(redis_backend)),
    )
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
        assert (await client.get("/protected", headers={"Authorization": f"Bearer {token}"})).status_code == 200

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
        protected = await client.get("/protected", headers={"Authorization": f"Bearer {token}"})
        assert protected.status_code == 401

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

        # A separate Redis client sees the shared revocation on protected routes.
        protected = await client.get("/protected", headers={"Authorization": f"Bearer {token}"})
        assert protected.status_code == 401

        # Subsequent /me with revoked token returns 401
        res_revoked = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert res_revoked.status_code == 401
        assert "revoked" in res_revoked.json()["detail"].lower()


@pytest.mark.asyncio
async def test_admin_revoke_user_sessions(auth_database):
    """Verify admin can invalidate all active sessions for a target user."""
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
async def test_admin_user_revocation_is_tenant_scoped(auth_database):
    """Revoking one institution's member must not revoke the same email in another tenant."""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        admin_login = await client.post(
            "/api/v1/auth/login",
            json={"username": "admin@vfstr.test", "password": TEST_PASSWORD},
        )
        assert admin_login.status_code == 200
        admin_token = admin_login.json()["access_token"]

        tenant_one_token = create_access_token({
            "sub": "shared@multi.test", "role": "ADMIN", "institution_id": 1,
        })
        tenant_two_token = create_access_token({
            "sub": "shared@multi.test", "role": "ADMIN", "institution_id": 2,
        })
        assert (await client.get("/protected", headers={"Authorization": f"Bearer {tenant_one_token}"})).status_code == 200
        assert (await client.get("/protected", headers={"Authorization": f"Bearer {tenant_two_token}"})).status_code == 200

        revoke = await client.post(
            "/api/v1/auth/revoke-user",
            headers={"Authorization": f"Bearer {admin_token}"},
            json={"username": "shared@multi.test"},
        )
        assert revoke.status_code == 200
        assert (await client.get("/protected", headers={"Authorization": f"Bearer {tenant_one_token}"})).status_code == 401
        assert (await client.get("/protected", headers={"Authorization": f"Bearer {tenant_two_token}"})).status_code == 200


@pytest.mark.asyncio
async def test_missing_membership_and_database_failure_fail_closed(auth_database, monkeypatch):
    """A missing row is unauthorized and an unavailable membership store is 503, never success."""
    missing_token = create_access_token({
        "sub": "missing@vfstr.test", "role": "STUDENT", "institution_id": 1,
    })
    wrong_tenant_token = create_access_token({
        "sub": "shared@multi.test", "role": "ADMIN", "institution_id": 3,
    })
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing = await client.get("/protected", headers={"Authorization": f"Bearer {missing_token}"})
        assert missing.status_code == 401
        wrong_tenant = await client.get(
            "/protected", headers={"Authorization": f"Bearer {wrong_tenant_token}"}
        )
        assert wrong_tenant.status_code == 401

        class FailingAuthDB:
            class Bind:
                class Dialect:
                    name = "sqlite"
                dialect = Dialect()
            bind = Bind()

            async def execute(self, _statement, _params=None):
                raise RuntimeError("isolated auth database failure")

        async def failing_auth_db():
            yield FailingAuthDB()

        original_override = app.dependency_overrides[get_auth_db]
        app.dependency_overrides[get_auth_db] = failing_auth_db
        try:
            unavailable = await client.get("/protected", headers={"Authorization": f"Bearer {missing_token}"})
            assert unavailable.status_code == 503
        finally:
            app.dependency_overrides[get_auth_db] = original_override


@pytest.mark.asyncio
async def test_revocation_store_failure_fails_closed(auth_database, monkeypatch):
    from app.core.redis_cache import RedisCacheManager

    token = create_access_token({
        "sub": "shared@multi.test", "role": "ADMIN", "institution_id": 1,
    })

    class UnavailableRedisRead:
        async def get(self, _key):
            raise ConnectionError("isolated Redis unavailable")

    monkeypatch.setattr(
        RedisCacheManager, "get_client", staticmethod(lambda: UnavailableRedisRead())
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        unavailable_read = await client.get(
            "/protected", headers={"Authorization": f"Bearer {token}"}
        )
        assert unavailable_read.status_code == 503

    class UnavailableRedisWrite:
        async def get(self, _key):
            return None

        async def set(self, _key, _value, ex=None):
            raise ConnectionError("isolated Redis unavailable")

    monkeypatch.setattr(
        RedisCacheManager, "get_client", staticmethod(lambda: UnavailableRedisWrite())
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/protected", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        logout = await client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
        assert logout.status_code == 503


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


@pytest.mark.asyncio
async def test_session_revocation_boundary_before_equal_and_after(auth_database, monkeypatch):
    """Verify issued_at_ms <= revoked_at rejects tokens before and AT the exact revocation millisecond, allowing only strictly after."""
    from datetime import datetime, timedelta, timezone
    from app.core import auth as auth_mod

    revoked_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    _, user_key = auth_mod._revocation_keys("", "coordinator@vfstr.test", 1)

    class _BoundaryRedis:
        async def get(self, key: str):
            return str(revoked_ms) if key == user_key else None

    monkeypatch.setattr(auth_mod, "_redis_client_or_unavailable", lambda: _BoundaryRedis())

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"username": "coordinator@vfstr.test", "password": TEST_PASSWORD},
        )
        assert login.status_code == 200
        claims = auth_mod.decode_access_token(login.json()["access_token"])
        role = claims["role"]
        inst_id = int(claims["institution_id"])

        base_dt = datetime.fromtimestamp(revoked_ms / 1000.0, tz=timezone.utc)
        tok_before = create_access_token(
            {"sub": "coordinator@vfstr.test", "role": role, "institution_id": inst_id},
            issued_at=base_dt - timedelta(milliseconds=1),
        )
        tok_equal = create_access_token(
            {"sub": "coordinator@vfstr.test", "role": role, "institution_id": inst_id},
            issued_at=base_dt,
        )
        tok_after = create_access_token(
            {"sub": "coordinator@vfstr.test", "role": role, "institution_id": inst_id},
            issued_at=base_dt + timedelta(milliseconds=1),
        )

        r_before = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_before}"})
        assert r_before.status_code == 401 and "revoked" in r_before.json()["detail"].lower()
        r_equal = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_equal}"})
        assert r_equal.status_code == 401 and "revoked" in r_equal.json()["detail"].lower()
        r_after = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_after}"})
        assert r_after.status_code == 200
