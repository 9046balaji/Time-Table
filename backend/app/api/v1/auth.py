"""
VFSTR ACSE Automated Timetable Scheduler — Authentication API Endpoints
=============================================================================
Provides production-grade authentication endpoints with Argon2id credential
verification, timing-safe error responses, and signed JWT issuance.
"""

from datetime import timedelta
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field

from app.core.auth import (
    create_access_token,
    get_current_user,
    issue_websocket_ticket,
    oauth2_scheme,
    require_roles,
    revoke_token,
    revoke_user_sessions,
)
from app.core.security import authenticate_membership
from app.core.database import get_auth_db
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


class LoginRequest(BaseModel):
    username: str = Field(..., description="User email or login identifier")
    password: str = Field(..., description="Plaintext password for verification")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str


def _issue_authenticated_token(user_profile: Dict[str, Any]) -> TokenResponse:
    """Issue a signed JWT token for an already-authenticated user profile."""
    username = user_profile["sub"]
    role = user_profile.get("role", "STUDENT")
    institution_id = user_profile.get("institution_id")
    if not isinstance(institution_id, int) or institution_id < 1:
        raise ValueError("Authenticated profile is missing a valid institution membership")
    token_data: Dict[str, Any] = {
        "sub": username,
        "role": role,
        "dept_id": user_profile.get("dept_id", 1),
        "institution_id": institution_id,
    }
    home_institution_id = user_profile.get("home_institution_id")
    if role == "SUPER_ADMIN" and isinstance(home_institution_id, int) and home_institution_id >= 1:
        token_data["home_institution_id"] = home_institution_id
    access_token = create_access_token(token_data, expires_delta=timedelta(hours=24))
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        role=role,
        username=username,
    )


def _verify_and_issue_token(
    username: str, institution_id: int, role: Optional[str] = None
) -> TokenResponse:
    """
    Internal token issuance helper for automated test harnesses and internal services.
    NOT exposed to unauthenticated public requests without credentials.
    """
    assigned_role = role or "STUDENT"
    return _issue_authenticated_token({
        "sub": username,
        "role": assigned_role,
        "dept_id": 1,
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

    return _issue_authenticated_token(user)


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

    return _issue_authenticated_token(user)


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
        "username": username,
        "role": current_user.get("role", "STUDENT"),
        "department_id": current_user.get("dept_id", 1),
        "institution_id": institution_id,
        "home_institution_id": current_user.get("home_institution_id"),
        "status": "ACTIVE",
        "authenticated": True,
    }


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
):
    """Revoke all active sessions for a target user within the admin's institution."""
    institution_id = current_user["institution_id"]
    await revoke_user_sessions(payload.username, institution_id)
    return {"status": "success", "detail": f"All sessions revoked for {payload.username}"}
