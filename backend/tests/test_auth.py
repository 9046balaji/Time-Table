import pytest
from httpx import AsyncClient, ASGITransport
from fastapi import FastAPI
from app.core.config import settings
from app.core.security import hash_password
from app.api.v1.auth import router as auth_router

pytestmark = pytest.mark.no_db

app = FastAPI()
app.include_router(auth_router, prefix="/api/v1/auth")

TEST_COORD_PW = "TestCoordSecurePass2026!"
TEST_HOD_PW = "TestHodSecurePass2026!"


@pytest.fixture(autouse=True)
def configure_auth_test_credentials():
    orig_coord_h = settings.BOOTSTRAP_COORDINATOR_PASSWORD_HASH
    orig_hod_h = settings.BOOTSTRAP_HOD_PASSWORD_HASH

    settings.BOOTSTRAP_COORDINATOR_PASSWORD_HASH = hash_password(TEST_COORD_PW)
    settings.BOOTSTRAP_HOD_PASSWORD_HASH = hash_password(TEST_HOD_PW)

    yield

    settings.BOOTSTRAP_COORDINATOR_PASSWORD_HASH = orig_coord_h
    settings.BOOTSTRAP_HOD_PASSWORD_HASH = orig_hod_h


@pytest.mark.asyncio
async def test_auth_login_and_profile_flow():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Login with valid bootstrap coordinator credentials
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"username": "coordinator@vfstr.ac.in", "password": TEST_COORD_PW}
        )
        assert login_res.status_code == 200
        data = login_res.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["role"] == "DEPT_COORDINATOR"
        token = data["access_token"]

        # 2. Get profile with Bearer token
        profile_res = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert profile_res.status_code == 200
        pdata = profile_res.json()
        assert pdata["username"] == "coordinator@vfstr.ac.in"
        assert pdata["role"] == "DEPT_COORDINATOR"
        assert pdata["authenticated"] is True

        # 3. Test OAuth2 password form login endpoint with valid HOD credentials
        form_res = await client.post(
            "/api/v1/auth/token",
            data={"username": "hod@vfstr.ac.in", "password": TEST_HOD_PW}
        )
        assert form_res.status_code == 200
        fdata = form_res.json()
        assert fdata["role"] == "HOD"

        # 4. Invalid credentials check (empty)
        bad_res = await client.post(
            "/api/v1/auth/login",
            json={"username": "", "password": ""}
        )
        assert bad_res.status_code == 400

        # 5. Invalid password check (wrong password returns 401)
        wrong_pw_res = await client.post(
            "/api/v1/auth/login",
            json={"username": "coordinator@vfstr.ac.in", "password": "WrongPassword123!"}
        )
        assert wrong_pw_res.status_code == 401
        assert "Incorrect username or password" in wrong_pw_res.json()["detail"]


@pytest.mark.asyncio
async def test_local_demo_credentials_use_the_standard_login_flow(monkeypatch):
    monkeypatch.setattr(settings, "DEMO_LOGIN_USERNAME", "demo@local.test")
    monkeypatch.setattr(settings, "DEMO_LOGIN_PASSWORD_HASH", hash_password("Demo123!"))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"username": "demo@local.test", "password": "Demo123!"},
        )

    assert response.status_code == 200
    assert response.json()["username"] == "demo@local.test"
    assert response.json()["role"] == "ADMIN"
