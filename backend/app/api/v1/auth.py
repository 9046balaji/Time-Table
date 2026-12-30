"""
VFSTR ACSE Automated Timetable Scheduler — Authentication API Endpoints
=============================================================================
Provides production-grade authentication endpoints with Argon2id credential
verification, timing-safe error responses, and signed JWT issuance.
"""

from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    create_access_token,
    get_current_user,
    issue_websocket_ticket,
    oauth2_scheme,
    require_roles,
    revoke_token,
    revoke_user_sessions,
)
from app.core.security import (
    authenticate_membership,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.core.database import get_auth_db
from app.models.audit_log import AuditLog
from app.models.user import User

router = APIRouter()


class LoginRequest(BaseModel):
    username: str = Field(..., description="User email or login identifier")
    password: str = Field(..., description="Plaintext password for verification")


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=12, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    institution_id: int
    dept_id: Optional[int] = None
    must_change_password: bool = False


def _issue_authenticated_token(user_profile: Dict[str, Any]) -> TokenResponse:
    """Issue a signed JWT token for an already-authenticated user profile."""
    username = user_profile["sub"]
    role = user_profile.get("role", "STUDENT")
    institution_id = user_profile.get("institution_id")
    if not isinstance(institution_id, int) or institution_id < 1:
        raise ValueError("Authenticated profile is missing a valid institution membership")
    raw_dept = user_profile.get("dept_id")
    dept_id = raw_dept if type(raw_dept) is int and raw_dept >= 1 else None
    must_change_password = bool(user_profile.get("must_change_password", False))
    token_data: Dict[str, Any] = {
        "sub": username,
        "role": role,
        "dept_id": dept_id,
        "institution_id": institution_id,
    }
    raw_uid = user_profile.get("id")
    if type(raw_uid) is int and raw_uid >= 1:
        token_data["uid"] = raw_uid
    if must_change_password:
        token_data["must_change_password"] = True
    home_institution_id = user_profile.get("home_institution_id")
    if role == "SUPER_ADMIN" and isinstance(home_institution_id, int) and home_institution_id >= 1:
        token_data["home_institution_id"] = home_institution_id
    access_token = create_access_token(token_data, expires_delta=timedelta(hours=24))
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        role=role,
        username=username,
        institution_id=institution_id,
        dept_id=dept_id,
        must_change_password=must_change_password,
    )


def _verify_and_issue_token(
    username: str, institution_id: int, role: Optional[str] = None, dept_id: Optional[int] = None
) -> TokenResponse:
    """
    Internal token issuance helper for automated test harnesses and internal services.
    NOT exposed to unauthenticated public requests without credentials.
    """
    assigned_role = role or "STUDENT"
    return _issue_authenticated_token({
        "sub": username,
        "role": assigned_role,
        "dept_id": dept_id,
        "institution_id": institution_id,
    })


@router.post("/token", response_model=TokenResponse)
async def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends(), db: AsyncSession = Depends(get_auth_db)):
    """OAuth2 password form endpoint for Swagger UI & automated agents."""
    if not form_data.username or not form_data.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username and password are required"
        )

    user = await authenticate_membership(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = _issue_authenticated_token(user)
    if isinstance(db, AsyncSession) and db.in_transaction():
        await db.commit()
    return token


@router.post("/login", response_model=TokenResponse)
async def login(credentials: LoginRequest, db: AsyncSession = Depends(get_auth_db)):
    """Standard JSON login endpoint for frontend client applications."""
    if not credentials.username or not credentials.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username and password are required"
        )

    user = await authenticate_membership(db, credentials.username, credentials.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = _issue_authenticated_token(user)
    if isinstance(db, AsyncSession) and db.in_transaction():
        await db.commit()
    return token


class RevokeUserRequest(BaseModel):
    username: str = Field(..., description="Email of user whose sessions to revoke")


@router.get("/me", response_model=Dict[str, Any])
async def read_current_user_profile(
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Return the authenticated profile after shared session and membership validation."""
    username = current_user.get("sub")
    institution_id = current_user.get("institution_id")

    return {
        "id": current_user.get("id"),
        "username": username,
        "role": current_user.get("role", "STUDENT"),
        "department_id": current_user.get("dept_id"),
        "institution_id": institution_id,
        "home_institution_id": current_user.get("home_institution_id"),
        "must_change_password": bool(current_user.get("must_change_password", False)),
        "status": "ACTIVE",
        "authenticated": True,
    }


@router.post("/change-password", response_model=Dict[str, Any])
async def change_own_password(
    payload: ChangePasswordRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_auth_db),
):
    """Allow an authenticated user to change their own password with Argon2id + session revocation."""
    institution_id = int(current_user["institution_id"])
    membership_inst_id = int(current_user.get("home_institution_id") or institution_id)
    email = str(current_user["sub"]).strip().lower()
    if payload.new_password == payload.current_password:
        raise HTTPException(status_code=422, detail="New password must differ from current password.")
    try:
        validate_password_strength(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if db.bind is not None and db.bind.dialect.name == "postgresql":
        await db.execute(
            text("SELECT set_config('app.current_institution_id', :inst_id, true)"),
            {"inst_id": str(membership_inst_id)},
        )
    user_row = (
        await db.execute(
            select(User)
            .where(
                User.institution_id == membership_inst_id,
                func.lower(User.email) == email,
                User.is_active.is_(True),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if user_row is None or not verify_password(payload.current_password, user_row.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")

    user_row.password_hash = hash_password(payload.new_password)
    if hasattr(user_row, "must_change_password"):
        user_row.must_change_password = False
    if hasattr(user_row, "password_updated_at"):
        user_row.password_updated_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        institution_id=membership_inst_id,
        user_id=str(user_row.id)[:50],
        action="USER_PASSWORD_CHANGED",
        entity_type="USER",
        entity_id=str(user_row.id),
        old_values={"email": email},
        new_values={"email": email, "must_change_password": False},
    ))
    await revoke_user_sessions(email, institution_id)
    if membership_inst_id != institution_id:
        await revoke_user_sessions(email, membership_inst_id)
    await db.commit()
    return {"status": "success", "detail": "Password updated and prior sessions revoked. Please sign in again."}


@router.post("/logout")
async def logout(
    token: str = Depends(oauth2_scheme),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Revoke the calling user's current session token."""
    await revoke_token(token)
    return {"status": "success", "detail": "Session token successfully revoked"}


@router.post("/ws-ticket", response_model=Dict[str, Any])
async def create_websocket_ticket(
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Issue a 30-second single-use ticket for WebSocket authentication without putting JWTs in URLs."""
    return await issue_websocket_ticket(current_user)


@router.post("/revoke-user")
async def revoke_user_sessions_endpoint(
    payload: RevokeUserRequest,
    current_user: Dict[str, Any] = Depends(require_roles(["ADMIN", "SUPER_ADMIN", "INSTITUTION_ADMIN"])),
    db: AsyncSession = Depends(get_auth_db),
):
    """Revoke all active sessions for a target user within the admin's institution."""
    institution_id = int(current_user["institution_id"])
    target_email = payload.username.strip().lower()
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        await db.execute(
            text("SELECT set_config('app.current_institution_id', :inst_id, true)"),
            {"inst_id": str(institution_id)},
        )
    target = (
        await db.execute(
            select(User).where(
                User.institution_id == institution_id,
                func.lower(User.email) == target_email,
            )
        )
    ).scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="Target user not found in this institution.")
    if str(target.role).upper() == "SUPER_ADMIN" and str(current_user.get("role")).upper() != "SUPER_ADMIN":
        raise HTTPException(status_code=403, detail="Only SUPER_ADMIN may revoke a SUPER_ADMIN session.")
    await revoke_user_sessions(target_email, institution_id)
    actor_id = str(current_user.get("id") or current_user.get("sub") or "unknown")[:50]
    db.add(AuditLog(
        institution_id=institution_id,
        user_id=actor_id,
        action="USER_SESSIONS_REVOKED",
        entity_type="USER",
        entity_id=str(target.id),
        old_values=None,
        new_values={"email": target_email, "actor_email": str(current_user.get("sub") or "")},
    ))
    await db.commit()
    return {"status": "success", "detail": f"All sessions revoked for {target_email}"}
