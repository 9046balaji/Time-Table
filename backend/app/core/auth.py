"""
VFSTR ACSE Automated Timetable Scheduler — Authentication & Authorization Core
=============================================================================
Enforces strict JWT token validation, user context extraction, and role-based
access control (RBAC). All unauthenticated bypasses have been permanently removed.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import logging
import math
import secrets
import time
from typing import Dict, Any, Optional, Set
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.core.config import settings
from app.core.auth_database import get_auth_db

logger = logging.getLogger(__name__)

# Enforce auto_error=True so missing Authorization headers automatically trigger 401
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/token", auto_error=True)

VALID_INSTITUTIONAL_ROLES: Set[str] = {
    "SUPER_ADMIN",
    "ADMIN",
    "INSTITUTION_ADMIN",
    "RESOURCE_MANAGER",
    "DEPT_COORDINATOR",
    "HOD",
    "FACULTY",
    "STUDENT",
}

INSTITUTION_WIDE_ROLES: Set[str] = {"SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"}
DEPARTMENT_SCOPED_ROLES: Set[str] = {"HOD", "DEPT_COORDINATOR"}


def assignable_roles_for(actor_role: str) -> Set[str]:
    """Return the exact role set an authenticated actor is permitted to assign."""
    normalized = str(actor_role or "").strip().upper()
    if normalized == "SUPER_ADMIN":
        return set(VALID_INSTITUTIONAL_ROLES)
    if normalized in {"ADMIN", "INSTITUTION_ADMIN"}:
        return set(VALID_INSTITUTIONAL_ROLES) - {"SUPER_ADMIN"}
    return set()


def ensure_department_scope(current_user: Dict[str, Any], target_dept_id: Optional[int]) -> None:
    """Enforce department-level isolation for department-scoped roles (fail-closed)."""
    role = str(current_user.get("role") or "").upper()
    if role in INSTITUTION_WIDE_ROLES:
        return
    if role in DEPARTMENT_SCOPED_ROLES:
        user_dept = current_user.get("dept_id")
        if type(user_dept) is not int or user_dept < 1:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access Denied: No department assignment is configured for this account.",
            )
        if type(target_dept_id) is not int or target_dept_id != user_dept:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access Denied: Resource belongs to a different department.",
            )
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Access Denied: Role '{role}' cannot access department-scoped resources.",
    )


def _revocation_keys(token: str, username: str, institution_id: int) -> tuple[str, str]:
    token_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    user_digest = hashlib.sha256(
        f"{institution_id}:{username.strip().lower()}".encode("utf-8")
    ).hexdigest()
    prefix = "auth:session-revocation:v1"
    return f"{prefix}:token:{token_digest}", f"{prefix}:user:{user_digest}"


def _redis_client_or_unavailable():
    from app.core.redis_cache import RedisCacheManager

    redis = RedisCacheManager.get_client()
    if redis is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication session store is unavailable",
        )
    return redis


def _session_store_unavailable(exc: Exception) -> HTTPException:
    logger.warning("Shared authentication session store failed: %s", type(exc).__name__)
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Authentication session store is unavailable",
    )


async def _ensure_not_revoked(token: str, payload: Dict[str, Any]) -> None:
    try:
        redis = _redis_client_or_unavailable()
    except HTTPException:
        raise
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc
    token_key, user_key = _revocation_keys(
        token,
        str(payload["sub"]),
        int(payload["institution_id"]),
    )
    try:
        token_revoked = await redis.get(token_key)
        user_revoked_at = await redis.get(user_key)
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc

    issued_at_ms = payload.get("iat_ms")
    try:
        if not isinstance(issued_at_ms, int):
            issued_at = payload.get("iat")
            if issued_at is None:
                raise ValueError("Token is missing issuance time")
            issued_at_ms = (
                int(issued_at.timestamp() * 1000)
                if isinstance(issued_at, datetime)
                else int(float(issued_at) * 1000)
            )
        user_revoked = user_revoked_at is not None and issued_at_ms <= int(user_revoked_at)
    except (TypeError, ValueError) as exc:
        logger.warning("Shared authentication session state is malformed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication session store is unavailable",
        ) from exc

    if token_revoked or user_revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Security Error: Session token has been revoked.",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def _ensure_active_membership(
    db,
    username: str,
    institution_id: int,
    token_role: str,
    home_institution_id: Optional[int] = None,
) -> None:
    """Require the current active membership to match the signed identity and role."""
    if db is None or getattr(db, "bind", None) is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication membership store is unavailable",
        )

    membership_institution_id = (
        home_institution_id
        if token_role == "SUPER_ADMIN" and type(home_institution_id) is int and home_institution_id >= 1
        else institution_id
    )

    try:
        if db.bind.dialect.name == "sqlite":
            from sqlalchemy import func, select
            from app.models.user import User

            result = await db.execute(
                select(User).where(
                    func.lower(User.email) == username.strip().lower(),
                    User.institution_id == membership_institution_id,
                    User.is_active.is_(True),
                )
            )
            memberships = result.scalars().all()
        else:
            from sqlalchemy import text

            result = await db.execute(
                text(
                    "SELECT id, institution_id, role, is_active "
                    "FROM public.resolve_login_user(:email)"
                ),
                {"email": username.strip().lower()},
            )
            rows = result.mappings().all()
            memberships = [
                row for row in rows
                if int(row["institution_id"]) == membership_institution_id and bool(row["is_active"])
            ]
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Authentication membership lookup failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication membership store is unavailable",
        ) from exc

    current_role = None
    if len(memberships) == 1:
        current_role = (
            memberships[0].role
            if db.bind.dialect.name == "sqlite"
            else memberships[0]["role"]
        )
    if len(memberships) != 1 or str(current_role) != token_role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account, role, or institution membership has changed",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if db.bind.dialect.name == "sqlite" or membership_institution_id != institution_id:
        # SQLite has no resolve_login_user SECURITY DEFINER parent join, and
        # SUPER_ADMIN assumed-tenant sessions must verify the target college is active.
        try:
            from sqlalchemy import select
            from app.models.institution import Institution

            result = await db.execute(
                select(Institution.is_active).where(Institution.id == institution_id)
            )
            institution_is_active = result.scalar_one_or_none()
        except Exception as exc:
            logger.warning("Authentication institution lookup failed: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication membership store is unavailable",
            ) from exc

        if institution_is_active is not True:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account, role, or institution membership has changed",
                headers={"WWW-Authenticate": "Bearer"},
            )
    # PostgreSQL resolve_login_user returns rows only for active users whose
    # parent institution is active. The app role intentionally has no direct
    # SELECT on institutions, so that resolver result is the authoritative
    # parent-activity check here as well as at login.


def _token_payload(token: str) -> Dict[str, Any]:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Security Error: Could not validate session credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token or not isinstance(token, str):
        raise credentials_exception
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.PyJWTError:
        raise credentials_exception


def _user_from_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    username: Optional[str] = payload.get("sub")
    role: Optional[str] = payload.get("role")
    institution_id = payload.get("institution_id")
    home_institution_id = payload.get("home_institution_id")
    if (
        not username
        or role not in VALID_INSTITUTIONAL_ROLES
        or type(institution_id) is not int
        or institution_id < 1
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Security Error: Could not validate session credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    raw_dept_id = payload.get("dept_id")
    dept_id = raw_dept_id if type(raw_dept_id) is int and raw_dept_id >= 1 else None
    raw_user_id = payload.get("uid")
    user_ctx: Dict[str, Any] = {
        "sub": username,
        "role": role,
        "dept_id": dept_id,
        "institution_id": institution_id,
    }
    if type(raw_user_id) is int and raw_user_id >= 1:
        user_ctx["id"] = raw_user_id
    if payload.get("must_change_password") is True:
        user_ctx["must_change_password"] = True
    if role == "SUPER_ADMIN" and type(home_institution_id) is int and home_institution_id >= 1:
        user_ctx["home_institution_id"] = home_institution_id
    return user_ctx


async def validate_access_token(token: str, db) -> Dict[str, Any]:
    """Validate signature, shared revocation state, and current tenant membership."""
    payload = _token_payload(token)
    user = _user_from_payload(payload)
    await _ensure_not_revoked(token, payload)
    await _ensure_active_membership(
        db,
        user["sub"],
        user["institution_id"],
        user["role"],
        user.get("home_institution_id"),
    )
    return user


async def revoke_token(token: str) -> None:
    """Revoke one bearer token in the shared session store until its expiry."""
    payload = _token_payload(token)
    user = _user_from_payload(payload)
    try:
        redis = _redis_client_or_unavailable()
    except HTTPException:
        raise
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc
    token_key, _ = _revocation_keys(token, user["sub"], user["institution_id"])
    expires_at = payload.get("exp")
    if isinstance(expires_at, datetime):
        expires_at = expires_at.timestamp()
    ttl = max(1, math.ceil(float(expires_at) - time.time())) if expires_at is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    try:
        await redis.set(token_key, "1", ex=ttl)
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc


async def revoke_user_sessions(username: str, institution_id: int) -> None:
    """Revoke a tenant member's sessions issued up to this millisecond."""
    normalized = (username or "").strip().lower()
    if not normalized or type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=400, detail="A valid tenant member is required")
    try:
        redis = _redis_client_or_unavailable()
    except HTTPException:
        raise
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc
    _, user_key = _revocation_keys("", normalized, institution_id)
    ttl = max(settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60, 24 * 60 * 60) + 60
    try:
        await redis.set(user_key, str(time.time_ns() // 1_000_000), ex=ttl)
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc


def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
    issued_at: Optional[datetime] = None,
) -> str:
    """Generate a cryptographically signed JWT token for authenticated users."""
    to_encode = data.copy()
    now_utc = issued_at or datetime.now(timezone.utc)
    expire = now_utc + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({
        "exp": expire,
        "iat": now_utc,
        "iat_ms": int(now_utc.timestamp() * 1000),
        "jti": secrets.token_hex(16),
    })
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Validate only JWT cryptography and claims; use validate_access_token for authorization.
    """
    return _user_from_payload(_token_payload(token))


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db=Depends(get_auth_db),
) -> Dict[str, Any]:
    return await validate_access_token(token, db)


def _ws_ticket_key(ticket: str) -> str:
    digest = hashlib.sha256(ticket.encode("utf-8")).hexdigest()
    return f"auth:ws-ticket:v1:{digest}"


async def issue_websocket_ticket(
    current_user: Dict[str, Any],
    *,
    ttl_seconds: int = 30,
) -> Dict[str, Any]:
    """Issue a short-lived single-use opaque WebSocket ticket backed by Redis."""
    import json

    username = str(current_user.get("sub") or "").strip()
    institution_id = current_user.get("institution_id")
    role = str(current_user.get("role") or "")
    if not username or type(institution_id) is not int or institution_id < 1 or not role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid authenticated membership is required",
        )
    redis = _redis_client_or_unavailable()
    ticket = secrets.token_urlsafe(32)
    payload = {
        "sub": username,
        "institution_id": institution_id,
        "role": role,
        "dept_id": current_user.get("dept_id", 1),
        "issued_at_ms": int(time.time() * 1000),
    }
    try:
        await redis.set(_ws_ticket_key(ticket), json.dumps(payload), ex=max(5, min(120, ttl_seconds)))
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc
    return {"ws_ticket": ticket, "expires_in_seconds": max(5, min(120, ttl_seconds))}


async def consume_websocket_ticket(ticket: str, db) -> Dict[str, Any]:
    """Atomically consume a single-use WebSocket ticket and re-verify active membership."""
    import json

    if not ticket or not ticket.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid WebSocket ticket is required",
        )
    redis = _redis_client_or_unavailable()
    key = _ws_ticket_key(ticket.strip())
    try:
        getdel = getattr(redis, "getdel", None)
        if callable(getdel):
            raw_payload = await getdel(key)
        else:
            raw_payload = await redis.get(key)
            if raw_payload is not None:
                await redis.delete(key)
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc

    if raw_payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="WebSocket ticket is invalid or expired",
        )
    try:
        if isinstance(raw_payload, bytes):
            raw_payload = raw_payload.decode("utf-8")
        data = json.loads(raw_payload)
        username = str(data["sub"])
        institution_id = int(data["institution_id"])
        role = str(data["role"])
        issued_at_ms = int(data["issued_at_ms"])
    except (TypeError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="WebSocket ticket payload is invalid",
        ) from exc

    _, user_key = _revocation_keys("", username, institution_id)
    try:
        user_revoked_at = await redis.get(user_key)
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc
    if user_revoked_at is not None and issued_at_ms <= int(user_revoked_at):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Security Error: User session has been revoked.",
        )

    await _ensure_active_membership(db, username, institution_id, role)
    return {
        "sub": username,
        "institution_id": institution_id,
        "role": role,
        "dept_id": data.get("dept_id"),
        "iat_ms": issued_at_ms,
    }


async def revalidate_identity_membership(user: Dict[str, Any], db) -> Dict[str, Any]:
    """Re-verify user revocation state and active DB membership for an open session."""
    username = str(user.get("sub") or "")
    institution_id = int(user["institution_id"])
    role = str(user["role"])
    issued_at_ms = int(user.get("iat_ms") or 0)
    redis = _redis_client_or_unavailable()
    _, user_key = _revocation_keys("", username, institution_id)
    try:
        user_revoked_at = await redis.get(user_key)
    except Exception as exc:
        raise _session_store_unavailable(exc) from exc
    if user_revoked_at is not None and issued_at_ms <= int(user_revoked_at):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Security Error: Session token has been revoked.",
        )
    await _ensure_active_membership(db, username, institution_id, role)
    return user


def require_roles(allowed_roles: list[str]):
    """
    Enforce Granular Role-Based Access Control (RBAC) on API endpoints.
    
    Rules:
    - SUPER_ADMIN has cross-cutting superuser privileges across all institutional roles.
    - ADMIN and INSTITUTION_ADMIN are harmonized as equivalent institutional administrative tiers.
    - Unauthorized roles receive HTTP 403 Forbidden.
    """
    allowed_set = set(allowed_roles)
    if "ADMIN" in allowed_set:
        allowed_set.add("INSTITUTION_ADMIN")
    if "INSTITUTION_ADMIN" in allowed_set:
        allowed_set.add("ADMIN")

    def role_verifier(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        user_role = current_user.get("role", "STUDENT")

        # SUPER_ADMIN retains universal override privileges
        if user_role == "SUPER_ADMIN":
            return current_user

        if user_role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access Denied: Role '{user_role}' is not authorized to access this resource."
            )
        return current_user

    return role_verifier
