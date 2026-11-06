import pytest
from httpx import AsyncClient, ASGITransport
from fastapi import FastAPI
from app.api.v1.auth import router as auth_router

pytestmark = pytest.mark.no_db

app = FastAPI()
app.include_router(auth_router, prefix="/api/v1/auth")


@pytest.mark.asyncio
async def test_auth_login_and_profile_flow():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Login with valid bootstrap coordinator credentials
        login_res = await client.post(
            "/api/v1/auth/login",
            json={"username": "coordinator@vfstr.ac.in", "password": "Coord@Vfstr2026!"}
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
            data={"username": "hod@vfstr.ac.in", "password": "Hod@Vfstr2026!"}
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
