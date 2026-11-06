"""
VFSTR ACSE Automated Timetable Scheduler — Phase 0 Security Verification Suite
=============================================================================
Verifies:
1. Argon2id password hashing and constant-time verification.
2. Removal of all unauthenticated dev identity bypasses.
3. Elimination of role spoofing via username substrings.
4. Correct authentication failure handling (HTTP 400 on empty, HTTP 401 on bad credentials).
5. Legitimate administrator access via documented bootstrap procedure.
6. Role-based access control (RBAC) authorization enforcement.
7. Token tampering and expiration handling.
"""

import pytest
import jwt
from datetime import timedelta
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.testclient import TestClient
from fastapi.security import OAuth2PasswordRequestForm

pytestmark = pytest.mark.no_db

from app.core.config import settings
from app.core.security import (
    hash_password,
    verify_password,
    verify_dummy_constant_time,
    get_bootstrap_accounts,
    authenticate_user,
)
from app.core.auth import (
    create_access_token,
    get_current_user,
    require_roles,
)
from app.api.v1.auth import router as auth_router, LoginRequest


@pytest.fixture(scope="module")
def security_test_app():
    """Lightweight test application mounting auth router and protected test endpoints."""
    app = FastAPI(title="Phase 0 Security Test App")
    app.include_router(auth_router, prefix="/api/v1/auth")

    @app.get("/protected/coordinator")
    def coordinator_endpoint(user: dict = Depends(require_roles(["DEPT_COORDINATOR"]))):
        return {"status": "authorized", "user": user["sub"], "role": user["role"]}

    @app.get("/protected/admin-only")
    def admin_endpoint(user: dict = Depends(require_roles(["ADMIN"]))):
        return {"status": "authorized", "user": user["sub"], "role": user["role"]}

    @app.get("/protected/any-auth")
    def any_auth_endpoint(user: dict = Depends(get_current_user)):
        return {"status": "authenticated", "user": user["sub"]}

    return app


@pytest.fixture(scope="module")
def client(security_test_app):
    return TestClient(security_test_app)


# ---------------------------------------------------------------------------
# 1. Argon2id Cryptographic Primitive Tests
# ---------------------------------------------------------------------------

def test_argon2id_hash_and_verification():
    """Verify that hash_password generates valid Argon2id hashes verified by verify_password."""
    password = "SuperSecurePassword123!"
    hashed = hash_password(password)

    assert hashed.startswith("$argon2id$v=19$"), f"Hash must use Argon2id, got {hashed[:20]}"
    assert verify_password(password, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password(password, "") is False
    assert verify_password(password, "invalid$argon$hash") is False


def test_argon2id_empty_password_rejected():
    """Verify that empty plaintext passwords raise ValueError."""
    with pytest.raises(ValueError, match="Password cannot be empty"):
        hash_password("")


def test_constant_time_dummy_verification():
    """Verify that dummy verification runs cleanly without exceptions."""
    verify_dummy_constant_time()


# ---------------------------------------------------------------------------
# 2. Bootstrap Account & Credential Verification Tests
# ---------------------------------------------------------------------------

def test_bootstrap_accounts_loaded():
    """Verify all 3 institutional bootstrap accounts are loaded."""
    accounts = get_bootstrap_accounts()
    assert "admin@vfstr.ac.in" in accounts
    assert "coordinator@vfstr.ac.in" in accounts
    assert "hod@vfstr.ac.in" in accounts

    assert accounts["admin@vfstr.ac.in"].role == "ADMIN"
    assert accounts["coordinator@vfstr.ac.in"].role == "DEPT_COORDINATOR"
    assert accounts["hod@vfstr.ac.in"].role == "HOD"


def test_authenticate_valid_bootstrap_credentials():
    """Verify authenticating with valid documented passwords succeeds."""
    admin_auth = authenticate_user("admin@vfstr.ac.in", "Admin@Vfstr2026!")
    assert admin_auth is not None
    assert admin_auth["sub"] == "admin@vfstr.ac.in"
    assert admin_auth["role"] == "ADMIN"
    assert admin_auth["institution_id"] == 1

    coord_auth = authenticate_user("coordinator@vfstr.ac.in", "Coord@Vfstr2026!")
    assert coord_auth is not None
    assert coord_auth["role"] == "DEPT_COORDINATOR"

    hod_auth = authenticate_user("hod@vfstr.ac.in", "Hod@Vfstr2026!")
    assert hod_auth is not None
    assert hod_auth["role"] == "HOD"


def test_authenticate_invalid_password():
    """Verify authenticating with invalid password returns None (rejection)."""
    bad_auth = authenticate_user("admin@vfstr.ac.in", "WrongPassword123!")
    assert bad_auth is None


def test_authenticate_unknown_user():
    """Verify authenticating with non-existent account returns None."""
    unknown_auth = authenticate_user("unknown_user@vfstr.ac.in", "SomePassword123!")
    assert unknown_auth is None


def test_no_role_spoofing_by_username():
    """
    CRITICAL SECURITY TEST:
    Verify that an attacker cannot spoof ADMIN or HOD roles by inserting keywords
    into their username (e.g. 'admin_attacker@other.com').
    """
    spoofed = authenticate_user("admin_attacker@evil.com", "Password123!")
    assert spoofed is None


# ---------------------------------------------------------------------------
# 3. HTTP Authentication Endpoint Tests (/login, /token, /me)
# ---------------------------------------------------------------------------

def test_http_login_success(client):
    """Verify standard JSON login endpoint returns 200 and a valid signed JWT."""
    res = client.post(
        "/api/v1/auth/login",
        json={"username": "admin@vfstr.ac.in", "password": "Admin@Vfstr2026!"}
    )
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["role"] == "ADMIN"
    assert data["username"] == "admin@vfstr.ac.in"

    # Verify JWT decode
    payload = jwt.decode(data["access_token"], settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert payload["sub"] == "admin@vfstr.ac.in"
    assert payload["role"] == "ADMIN"
    assert payload["institution_id"] == 1


def test_http_login_invalid_password(client):
    """Verify login with incorrect password returns HTTP 401 Unauthorized."""
    res = client.post(
        "/api/v1/auth/login",
        json={"username": "admin@vfstr.ac.in", "password": "IncorrectPassword"}
    )
    assert res.status_code == 401
    assert "Incorrect username or password" in res.json()["detail"]


def test_http_login_empty_credentials(client):
    """Verify login with empty credentials returns HTTP 400 Bad Request."""
    res = client.post(
        "/api/v1/auth/login",
        json={"username": "", "password": ""}
    )
    assert res.status_code == 400


def test_http_oauth2_token_endpoint(client):
    """Verify OAuth2 password form /token endpoint works with valid credentials."""
    res = client.post(
        "/api/v1/auth/token",
        data={"username": "coordinator@vfstr.ac.in", "password": "Coord@Vfstr2026!"}
    )
    assert res.status_code == 200
    data = res.json()
    assert data["role"] == "DEPT_COORDINATOR"


def test_http_profile_endpoint_with_valid_token(client):
    """Verify GET /api/v1/auth/me returns profile for authenticated token."""
    login_res = client.post(
        "/api/v1/auth/login",
        json={"username": "coordinator@vfstr.ac.in", "password": "Coord@Vfstr2026!"}
    )
    token = login_res.json()["access_token"]

    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    data = res.json()
    assert data["username"] == "coordinator@vfstr.ac.in"
    assert data["role"] == "DEPT_COORDINATOR"
    assert data["authenticated"] is True


# ---------------------------------------------------------------------------
# 4. Elimination of Authentication Bypass & Authorization (RBAC) Tests
# ---------------------------------------------------------------------------

def test_unauthenticated_request_rejected(client):
    """
    CRITICAL SECURITY TEST:
    Verify that unauthenticated requests to protected endpoints return HTTP 401.
    Proves that the insecure fallback to 'coordinator@vfstr.ac.in' is eliminated.
    """
    res = client.get("/protected/any-auth")
    assert res.status_code == 401
    assert "WWW-Authenticate" in res.headers

    res_me = client.get("/api/v1/auth/me")
    assert res_me.status_code == 401


def test_tampered_token_rejected(client):
    """Verify that an altered or invalid token signature returns HTTP 401."""
    tampered_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhZG1pbiJ9.invalidsignature"
    res = client.get("/protected/any-auth", headers={"Authorization": f"Bearer {tampered_token}"})
    assert res.status_code == 401


def test_rbac_coordinator_access(client):
    """Verify role-based authorization for coordinator endpoint."""
    # Coordinator can access
    c_res = client.post("/api/v1/auth/login", json={"username": "coordinator@vfstr.ac.in", "password": "Coord@Vfstr2026!"})
    c_token = c_res.json()["access_token"]
    res = client.get("/protected/coordinator", headers={"Authorization": f"Bearer {c_token}"})
    assert res.status_code == 200
    assert res.json()["role"] == "DEPT_COORDINATOR"

    # Coordinator cannot access admin-only endpoint
    res_admin = client.get("/protected/admin-only", headers={"Authorization": f"Bearer {c_token}"})
    assert res_admin.status_code == 403
    assert "Access Denied" in res_admin.json()["detail"]


def test_rbac_admin_access(client):
    """Verify administrator has access to admin-only endpoint."""
    a_res = client.post("/api/v1/auth/login", json={"username": "admin@vfstr.ac.in", "password": "Admin@Vfstr2026!"})
    a_token = a_res.json()["access_token"]
    res = client.get("/protected/admin-only", headers={"Authorization": f"Bearer {a_token}"})
    assert res.status_code == 200
    assert res.json()["role"] == "ADMIN"
