"""
VFSTR ACSE Automated Timetable Scheduler — Phase 0 & 0.1 Security Verification Suite
===================================================================================
Verifies:
1. Strict fail-closed bootstrap security (empty/missing credentials reject all logins).
2. Malformed or non-Argon2id hashes are rejected.
3. Argon2id password hashing and constant-time verification.
4. Legitimate administrator and coordinator access with environment-provided credentials.
5. Removal of all unauthenticated dev identity bypasses.
6. Elimination of role spoofing via username substrings.
7. Correct authentication failure handling (HTTP 400 on empty, HTTP 401 on bad credentials).
8. Role-based access control (RBAC) authorization enforcement.
9. Token tampering, signature validation, and expiration handling.
10. Login abuse protection via sliding-window rate limiting (RFC 6585 HTTP 429).
"""

import pytest
import jwt
import asyncio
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
    has_active_bootstrap_accounts,
    authenticate_user,
)
from app.core.auth import (
    create_access_token,
    decode_access_token,
    get_current_user,
    require_roles,
)
from app.core.rate_limit import AuthRateLimiterMiddleware, get_client_ip
from app.api.v1.auth import router as auth_router, LoginRequest

TEST_ADMIN_PASSWORD = "Phase01SecureAdminPass2026!"
TEST_COORD_PASSWORD = "Phase01SecureCoordPass2026!"
TEST_HOD_PASSWORD = "Phase01SecureHodPass2026!"

_test_admin_hash = None
_test_coord_hash = None
_test_hod_hash = None


@pytest.fixture(scope="module", autouse=True)
def setup_test_bootstrap_environment():
    """Configure secure dynamic bootstrap credentials for test execution."""
    global _test_admin_hash, _test_coord_hash, _test_hod_hash
    _test_admin_hash = hash_password(TEST_ADMIN_PASSWORD)
    _test_coord_hash = hash_password(TEST_COORD_PASSWORD)
    _test_hod_hash = hash_password(TEST_HOD_PASSWORD)

    orig_admin_email = settings.BOOTSTRAP_ADMIN_EMAIL
    orig_admin_hash = settings.BOOTSTRAP_ADMIN_PASSWORD_HASH
    orig_coord_email = settings.BOOTSTRAP_COORDINATOR_EMAIL
    orig_coord_hash = settings.BOOTSTRAP_COORDINATOR_PASSWORD_HASH
    orig_hod_email = settings.BOOTSTRAP_HOD_EMAIL
    orig_hod_hash = settings.BOOTSTRAP_HOD_PASSWORD_HASH

    settings.BOOTSTRAP_ADMIN_EMAIL = "admin@vfstr.ac.in"
    settings.BOOTSTRAP_ADMIN_PASSWORD_HASH = _test_admin_hash
    settings.BOOTSTRAP_COORDINATOR_EMAIL = "coordinator@vfstr.ac.in"
    settings.BOOTSTRAP_COORDINATOR_PASSWORD_HASH = _test_coord_hash
    settings.BOOTSTRAP_HOD_EMAIL = "hod@vfstr.ac.in"
    settings.BOOTSTRAP_HOD_PASSWORD_HASH = _test_hod_hash

    yield

    settings.BOOTSTRAP_ADMIN_EMAIL = orig_admin_email
    settings.BOOTSTRAP_ADMIN_PASSWORD_HASH = orig_admin_hash
    settings.BOOTSTRAP_COORDINATOR_EMAIL = orig_coord_email
    settings.BOOTSTRAP_COORDINATOR_PASSWORD_HASH = orig_coord_hash
    settings.BOOTSTRAP_HOD_EMAIL = orig_hod_email
    settings.BOOTSTRAP_HOD_PASSWORD_HASH = orig_hod_hash


@pytest.fixture(scope="module")
def security_test_app():
    """Lightweight test application mounting auth router and protected test endpoints."""
    # This legacy security suite exercises HTTP/JWT/RBAC plumbing. Membership
    # authentication itself is covered against SQLite in test_auth.py; provide
    # explicit tenant-bearing membership results here instead of reviving the
    # retired bootstrap-login path.
    from app.api.v1 import auth as auth_module
    original_authenticate_membership = auth_module.authenticate_membership

    memberships = {
        ("admin@vfstr.ac.in", TEST_ADMIN_PASSWORD): {
            "sub": "admin@vfstr.ac.in", "role": "ADMIN", "dept_id": 1, "institution_id": 1
        },
        ("coordinator@vfstr.ac.in", TEST_COORD_PASSWORD): {
            "sub": "coordinator@vfstr.ac.in", "role": "DEPT_COORDINATOR", "dept_id": 1, "institution_id": 1
        },
        ("hod@vfstr.ac.in", TEST_HOD_PASSWORD): {
            "sub": "hod@vfstr.ac.in", "role": "HOD", "dept_id": 1, "institution_id": 1
        },
    }

    async def authenticate_test_membership(_db, username, password):
        return memberships.get(((username or "").strip().lower(), password))

    class TestUser:
        def __init__(self, email, institution_id, role, is_active=True):
            self.email = email
            self.institution_id = institution_id
            self.role = role
            self.is_active = is_active

    class TestRows:
        def __init__(self, rows):
            self.rows = rows

        def all(self):
            return self.rows

    class TestResult:
        def __init__(self, rows=None, scalar=None):
            self.rows = rows
            self.scalar = scalar

        def scalars(self):
            return TestRows(self.rows)

        def scalar_one_or_none(self):
            return self.scalar

    class TestDB:
        class Bind:
            class Dialect:
                name = "sqlite"
            dialect = Dialect()
        bind = Bind()
        institution_is_active = True

        async def execute(self, statement):
            if "institutions" in str(statement):
                return TestResult(scalar=self.institution_is_active)
            email = statement.compile().params.get("lower_1")
            institution = statement.compile().params.get("institution_id_1")
            rows = [
                TestUser(member_email, profile["institution_id"], profile["role"])
                for (member_email, _password), profile in memberships.items()
                if member_email == email and profile["institution_id"] == institution
            ]
            return TestResult(rows)

    test_db = TestDB()

    async def get_test_auth_db():
        yield test_db

    auth_module.authenticate_membership = authenticate_test_membership
    app = FastAPI(title="Phase 0 Security Test App")
    app.state.auth_test_db = test_db
    from app.core.database import get_auth_db
    from app.core.redis_cache import RedisCacheManager

    original_redis_get_client = RedisCacheManager.__dict__["get_client"]
    redis_state = {}

    class TestRedis:
        async def get(self, key):
            return redis_state.get(key)

        async def set(self, key, value, ex=None):
            redis_state[key] = value
            return True

    RedisCacheManager.get_client = staticmethod(lambda: TestRedis())
    app.dependency_overrides[get_auth_db] = get_test_auth_db
    # Mount rate limiter with max 10 requests per 60 seconds
    app.add_middleware(AuthRateLimiterMiddleware, max_requests=10, window_seconds=60)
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

    try:
        yield app
    finally:
        auth_module.authenticate_membership = original_authenticate_membership
        RedisCacheManager.get_client = original_redis_get_client
        app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def client(security_test_app):
    return TestClient(security_test_app)


# ---------------------------------------------------------------------------
# 1. Fail-Closed & Credential Integrity Tests
# ---------------------------------------------------------------------------

def test_fail_closed_when_bootstrap_unconfigured(monkeypatch):
    """Verify that when no bootstrap hashes are configured in settings, all logins fail closed."""
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_PASSWORD_HASH", None)
    monkeypatch.setattr(settings, "BOOTSTRAP_COORDINATOR_PASSWORD_HASH", None)
    monkeypatch.setattr(settings, "BOOTSTRAP_HOD_PASSWORD_HASH", None)
    if hasattr(settings, "DEMO_LOGIN_PASSWORD_HASH"):
        monkeypatch.setattr(settings, "DEMO_LOGIN_PASSWORD_HASH", None)

    accounts = get_bootstrap_accounts()
    assert len(accounts) == 0, "No accounts should be loaded when hashes are None"
    assert has_active_bootstrap_accounts() is False

    # Login must fail cleanly with None (401 at HTTP layer)
    auth_result = authenticate_user("admin@vfstr.ac.in", "AnyPassword123!")
    assert auth_result is None


def test_malformed_hash_rejected(monkeypatch):
    """Verify that insecure or non-Argon2id hashes (plain text, MD5, SHA-256) are rejected."""
    monkeypatch.setattr(settings, "BOOTSTRAP_ADMIN_PASSWORD_HASH", "plaintext_password_not_argon")
    accounts = get_bootstrap_accounts()
    assert "admin@vfstr.ac.in" not in accounts, "Plaintext or non-Argon2id hashes must never be loaded"


# ---------------------------------------------------------------------------
# 2. Argon2id Cryptographic Primitive Tests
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
# 3. Bootstrap Account & Credential Verification Tests
# ---------------------------------------------------------------------------

def test_bootstrap_accounts_loaded():
    """Verify all 3 institutional bootstrap accounts are loaded from configured environment."""
    accounts = get_bootstrap_accounts()
    assert "admin@vfstr.ac.in" in accounts
    assert "coordinator@vfstr.ac.in" in accounts
    assert "hod@vfstr.ac.in" in accounts

    assert accounts["admin@vfstr.ac.in"].role == "ADMIN"
    assert accounts["coordinator@vfstr.ac.in"].role == "DEPT_COORDINATOR"
    assert accounts["hod@vfstr.ac.in"].role == "HOD"


def test_authenticate_valid_bootstrap_credentials():
    """Verify authenticating with valid environment passwords succeeds."""
    admin_auth = authenticate_user("admin@vfstr.ac.in", TEST_ADMIN_PASSWORD)
    assert admin_auth is not None
    assert admin_auth["sub"] == "admin@vfstr.ac.in"
    assert admin_auth["role"] == "ADMIN"
    assert admin_auth["institution_id"] == 1

    coord_auth = authenticate_user("coordinator@vfstr.ac.in", TEST_COORD_PASSWORD)
    assert coord_auth is not None
    assert coord_auth["role"] == "DEPT_COORDINATOR"

    hod_auth = authenticate_user("hod@vfstr.ac.in", TEST_HOD_PASSWORD)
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
# 4. HTTP Authentication Endpoint Tests (/login, /token, /me)
# ---------------------------------------------------------------------------

def test_http_login_success(client):
    """Verify standard JSON login endpoint returns 200 and a valid signed JWT."""
    res = client.post(
        "/api/v1/auth/login",
        json={"username": "admin@vfstr.ac.in", "password": TEST_ADMIN_PASSWORD}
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
        data={"username": "coordinator@vfstr.ac.in", "password": TEST_COORD_PASSWORD}
    )
    assert res.status_code == 200
    data = res.json()
    assert data["role"] == "DEPT_COORDINATOR"


def test_http_profile_endpoint_with_valid_token(client):
    """Verify GET /api/v1/auth/me returns profile for authenticated token."""
    login_res = client.post(
        "/api/v1/auth/login",
        json={"username": "coordinator@vfstr.ac.in", "password": TEST_COORD_PASSWORD}
    )
    token = login_res.json()["access_token"]

    res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200
    data = res.json()
    assert data["username"] == "coordinator@vfstr.ac.in"
    assert data["role"] == "DEPT_COORDINATOR"
    assert data["authenticated"] is True


def test_http_auth_rejects_member_of_inactive_institution(client, security_test_app):
    """An active member cannot keep using a token after their institution is disabled."""
    auth_db = security_test_app.state.auth_test_db
    token = create_access_token({
        "sub": "coordinator@vfstr.ac.in",
        "role": "DEPT_COORDINATOR",
        "institution_id": 1,
    })
    previous_state = auth_db.institution_is_active
    auth_db.institution_is_active = False
    try:
        response = client.get(
            "/protected/any-auth",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 401
    finally:
        auth_db.institution_is_active = previous_state


# ---------------------------------------------------------------------------
# 5. Elimination of Authentication Bypass & Authorization (RBAC) Tests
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
    c_res = client.post("/api/v1/auth/login", json={"username": "coordinator@vfstr.ac.in", "password": TEST_COORD_PASSWORD})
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
    a_res = client.post("/api/v1/auth/login", json={"username": "admin@vfstr.ac.in", "password": TEST_ADMIN_PASSWORD})
    a_token = a_res.json()["access_token"]
    res = client.get("/protected/admin-only", headers={"Authorization": f"Bearer {a_token}"})
    assert res.status_code == 200
    assert res.json()["role"] == "ADMIN"


# ---------------------------------------------------------------------------
# 6. Login Abuse Protection (Rate Limiting) Tests
# ---------------------------------------------------------------------------

def test_auth_rate_limiting_exceeded():
    """Verify that exceeding rate limit on auth endpoint returns HTTP 429."""
    limiter_app = FastAPI()
    limiter = AuthRateLimiterMiddleware(limiter_app, max_requests=5, window_seconds=60)
    limiter.reset()

    # Client IP "192.168.1.100" makes 5 requests (all allowed)
    for _ in range(5):
        limited, retry_after = limiter.is_rate_limited("192.168.1.100")
        assert limited is False
        assert retry_after == 0

    # 6th request must be rate limited
    limited, retry_after = limiter.is_rate_limited("192.168.1.100")
    assert limited is True
    assert retry_after > 0

    # Different IP should not be limited
    diff_limited, _ = limiter.is_rate_limited("192.168.1.101")
    assert diff_limited is False

    # After reset, rate limit clears
    limiter.reset()
    reset_limited, _ = limiter.is_rate_limited("192.168.1.100")
    assert reset_limited is False


def test_expired_token_rejected(client):
    """Verify that an expired JWT token is rejected with HTTP 401 Unauthorized."""
    from datetime import datetime, timezone
    past_time = datetime.now(timezone.utc) - timedelta(hours=2)
    expired_payload = {
        "sub": "admin@vfstr.ac.in",
        "role": "ADMIN",
        "institution_id": 1,
        "exp": past_time,
        "iat": past_time - timedelta(hours=1),
    }
    expired_token = jwt.encode(expired_payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    res = client.get("/protected/any-auth", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401
    assert "WWW-Authenticate" in res.headers


def test_proxy_ip_extraction_and_robustness():
    """Trust the sanitized Nginx header, never a client-supplied XFF chain."""
    from starlette.requests import Request
    from pathlib import Path
    import re

    # A direct request cannot change its bucket by supplying X-Forwarded-For.
    req_direct = Request(scope={
        "type": "http",
        "client": ("192.168.1.50", 12345),
        "headers": [(b"x-forwarded-for", b"198.51.100.42")],
    })
    assert get_client_ip(req_direct) == "192.168.1.50"

    # Nginx overwrites both forwarding headers with the TCP peer address.
    req_real_ip = Request(scope={
        "type": "http",
        "client": ("172.18.0.2", 80),
        "headers": [
            (b"x-real-ip", b"203.0.113.195"),
            (b"x-forwarded-for", b"198.51.100.42, 172.18.0.2"),
        ],
    })
    assert get_client_ip(req_real_ip) == "203.0.113.195"

    # Malformed X-Real-IP is rejected in favor of the transport peer.
    req_malformed = Request(scope={
        "type": "http",
        "client": ("172.18.0.2", 80),
        "headers": [(b"x-real-ip", b"198.51.100.42, 172.18.0.2")],
    })
    assert get_client_ip(req_malformed) == "172.18.0.2"

    repo = Path(__file__).resolve().parents[2]
    nginx_path = repo / "docker" / "nginx" / "nginx.conf"
    if nginx_path.exists():
        nginx = nginx_path.read_text(encoding="utf-8")
        active = "\n".join(line.split("#", 1)[0] for line in nginx.splitlines())
        assert "proxy_set_header X-Real-IP $remote_addr;" in active
        assert "proxy_set_header X-Forwarded-For $remote_addr;" in active
        assert "$proxy_add_x_forwarded_for" not in active
        assert "location = /ready {" in active
        assert "proxy_pass $target_backend/ready;" in active
        assert "location = /ready/jobs {" in active
        assert "proxy_pass $target_backend/ready/jobs;" in active

    # Compose exposes the backend only to its private network, not on a host port.
    for name in ("docker-compose.yml", "docker-compose.prod.yml"):
        compose_file = repo / name
        if compose_file.exists():
            compose = compose_file.read_text(encoding="utf-8")
            match = re.search(r"(?ms)^  backend:\s*\n(?P<body>.*?)(?=^  [\w-]+:\s*$|\Z)", compose)
            assert match is not None
            assert not re.search(r"(?m)^\s+ports:\s*$", match.group("body"))


def test_secret_rotation_invalidates_active_sessions(monkeypatch):
    """
    CRITICAL SECURITY TEST:
    Verify that rotating settings.SECRET_KEY immediately invalidates all
    pre-existing active JWT sessions, returning HTTP 401 Unauthorized.
    """
    token = create_access_token({"sub": "admin@vfstr.ac.in", "role": "ADMIN", "institution_id": 1})
    assert decode_access_token(token)["sub"] == "admin@vfstr.ac.in"

    # Simulate operator secret key rotation
    monkeypatch.setattr(settings, "SECRET_KEY", "NewlyRotatedOperatorSecret2026_Key_32bytes!")
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token)
    assert exc_info.value.status_code == 401

    # Newly issued token with rotated key works
    new_token = create_access_token({"sub": "admin@vfstr.ac.in", "role": "ADMIN", "institution_id": 1})
    assert decode_access_token(new_token)["sub"] == "admin@vfstr.ac.in"


def test_multi_worker_shared_secret_key_consistency():
    """
    Verify multi-worker JWT validation behavior:
    1. Separate processes sharing the configured SECRET_KEY cross-validate tokens.
    2. A worker process with a mismatched/drifted key rejects tokens with HTTP 401.
    """
    from app.core.config import Settings

    shared_secret = "SharedProductionClusterSecret2026_Key_32bytes!"
    worker1_settings = Settings(SECRET_KEY=shared_secret)
    worker2_settings = Settings(SECRET_KEY=shared_secret)
    drifted_worker_settings = Settings(SECRET_KEY="DifferentWorkerMismatchedSecret2026!")

    # Worker 1 issues token
    token = jwt.encode(
        {"sub": "coordinator@vfstr.ac.in", "role": "DEPT_COORDINATOR", "institution_id": 1},
        worker1_settings.SECRET_KEY,
        algorithm=worker1_settings.ALGORITHM,
    )

    # Worker 2 validates token successfully with shared key
    payload = jwt.decode(token, worker2_settings.SECRET_KEY, algorithms=[worker2_settings.ALGORITHM])
    assert payload["sub"] == "coordinator@vfstr.ac.in"
    assert payload["role"] == "DEPT_COORDINATOR"

    # Drifted Worker rejects token with InvalidSignatureError -> HTTP 401
    with pytest.raises(jwt.InvalidSignatureError):
        jwt.decode(token, drifted_worker_settings.SECRET_KEY, algorithms=[drifted_worker_settings.ALGORITHM])


def test_token_and_user_revocation_enforcement(client, monkeypatch):
    """
    Verify explicit token and user session revocation at the middleware/dependency layer:
    1. Revoked token is rejected with HTTP 401.
    2. User-wide session revocation rejects all pre-existing tokens for that user.
    3. Other users and fresh post-revocation tokens remain authorized.
    """
    from datetime import datetime, timezone, timedelta
    from app.core.auth import revoke_token, revoke_user_sessions

    now = datetime.now(timezone.utc)
    past_t0 = now - timedelta(seconds=10)

    token_a = create_access_token({"sub": "coordinator@vfstr.ac.in", "role": "DEPT_COORDINATOR", "institution_id": 1}, issued_at=past_t0)
    token_b = create_access_token({"sub": "coordinator@vfstr.ac.in", "role": "DEPT_COORDINATOR", "institution_id": 1}, issued_at=past_t0)
    admin_token = create_access_token({"sub": "admin@vfstr.ac.in", "role": "ADMIN", "institution_id": 1}, issued_at=past_t0)

    # Both tokens initially authorized
    assert client.get("/protected/coordinator", headers={"Authorization": f"Bearer {token_a}"}).status_code == 200
    assert client.get("/protected/coordinator", headers={"Authorization": f"Bearer {token_b}"}).status_code == 200

    # Revoke token_a individually
    asyncio.run(revoke_token(token_a))
    res_a = client.get("/protected/coordinator", headers={"Authorization": f"Bearer {token_a}"})
    assert res_a.status_code == 401
    assert "revoked" in res_a.json()["detail"].lower()

    # token_b and admin_token remain valid
    assert client.get("/protected/coordinator", headers={"Authorization": f"Bearer {token_b}"}).status_code == 200
    assert client.get("/protected/admin-only", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200

    # Use a known past millisecond. A future iat can cross a whole second
    # boundary and be rejected before the revocation check is reached.
    from types import SimpleNamespace
    from app.core import auth

    cutoff = now.replace(microsecond=0) - timedelta(seconds=2)
    with monkeypatch.context() as patch:
        patch.setattr(auth, "time", SimpleNamespace(time_ns=lambda: int(cutoff.timestamp()) * 10**9))
        asyncio.run(revoke_user_sessions("coordinator@vfstr.ac.in", 1))
    same_ms = create_access_token(
        {"sub": "coordinator@vfstr.ac.in", "role": "DEPT_COORDINATOR", "institution_id": 1},
        issued_at=cutoff,
    )
    denied = client.get("/protected/coordinator", headers={"Authorization": f"Bearer {same_ms}"})
    assert denied.status_code == 401 and "revoked" in denied.json()["detail"].lower()

    # token_b (issued at past_t0, 10s ago) is now also rejected
    res_b = client.get("/protected/coordinator", headers={"Authorization": f"Bearer {token_b}"})
    assert res_b.status_code == 401
    assert "revoked" in res_b.json()["detail"].lower()

    # Admin token is still valid
    assert client.get("/protected/admin-only", headers={"Authorization": f"Bearer {admin_token}"}).status_code == 200

    # Fresh token issued strictly after the revocation millisecond remains authorized.
    fresh_token = create_access_token(
        {"sub": "coordinator@vfstr.ac.in", "role": "DEPT_COORDINATOR", "institution_id": 1},
        issued_at=cutoff + timedelta(milliseconds=1),
    )
    assert client.get("/protected/coordinator", headers={"Authorization": f"Bearer {fresh_token}"}).status_code == 200
