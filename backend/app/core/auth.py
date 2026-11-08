"""
VFSTR ACSE Automated Timetable Scheduler — Authentication & Authorization Core
=============================================================================
Enforces strict JWT token validation, user context extraction, and role-based
access control (RBAC). All unauthenticated bypasses have been permanently removed.
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional, Set
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from app.core.config import settings

# Enforce auto_error=True so missing Authorization headers automatically trigger 401
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/token", auto_error=True)

VALID_INSTITUTIONAL_ROLES: Set[str] = {
    "SUPER_ADMIN",
    "ADMIN",
    "INSTITUTION_ADMIN",
    "DEPT_COORDINATOR",
    "HOD",
    "FACULTY",
    "STUDENT",
}


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Generate a cryptographically signed JWT token for authenticated users."""
    to_encode = data.copy()
    now_utc = datetime.now(timezone.utc)
    expire = now_utc + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now_utc})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Validate JWT bearer token for protected endpoints.
    
    Security Guarantees:
    - Rejects unauthenticated requests with HTTP 401 Unauthorized.
    - Validates token signature, expiration (exp), and issuance (iat).
    - Ensures mandatory identity claims ('sub' and 'role') are present.
    - Normalizes user context dictionary with institution_id and dept_id.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Security Error: Could not validate session credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if not token or not isinstance(token, str):
        raise credentials_exception

    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.PyJWTError:
        raise credentials_exception

    username: Optional[str] = payload.get("sub")
    role: Optional[str] = payload.get("role")
    institution_id = payload.get("institution_id")
    if (
        not username
        or role not in VALID_INSTITUTIONAL_ROLES
        or type(institution_id) is not int
        or institution_id < 1
    ):
        raise credentials_exception

    return {
        "sub": username,
        "role": role,
        "dept_id": payload.get("dept_id", 1),
        "institution_id": institution_id,
    }


def get_current_user(token: str = Depends(oauth2_scheme)) -> Dict[str, Any]:
    return decode_access_token(token)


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
