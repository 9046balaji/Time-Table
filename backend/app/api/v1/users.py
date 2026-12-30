"""Institution-scoped User Management & RBAC administration endpoints."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.core.database import get_db
from app.schemas.user_management import (
    UserAuditLogEntry,
    UserCreateRequest,
    UserCreateResponse,
    UserListResponse,
    UserPasswordResetRequest,
    UserPasswordResetResponse,
    UserSummary,
    UserUpdateRequest,
)
from app.services.user_management_service import UserManagementService

router = APIRouter()


@router.get("/assignable-roles", response_model=List[Dict[str, Any]])
async def get_assignable_roles(
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Return roles the authenticated caller is authorized to view/assign."""
    return UserManagementService(db, current_user).list_assignable_roles()


@router.get("/departments", response_model=List[Dict[str, Any]])
async def get_user_departments(
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """List departments visible to the authenticated user inside the active institution."""
    return await UserManagementService(db, current_user).list_departments()


@router.get("/audit-logs/recent", response_model=List[UserAuditLogEntry])
async def get_recent_user_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Return recent user-management audit records for the active institution."""
    return await UserManagementService(db, current_user).list_audit_logs(limit=limit)


@router.get("", response_model=UserListResponse)
async def list_users(
    search: Optional[str] = Query(default=None),
    role: Optional[str] = Query(default=None),
    dept_id: Optional[int] = Query(default=None, gt=0),
    is_active: Optional[bool] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """List accounts inside the active institution (department-scoped for HOD/DEPT_COORDINATOR)."""
    return await UserManagementService(db, current_user).list_users(
        search=search,
        role=role,
        dept_id=dept_id,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=UserCreateResponse)
async def create_user(
    payload: UserCreateRequest,
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Create a user account inside the authenticated institution with Argon2id hashing and audit trail."""
    user, temp_pw = await UserManagementService(db, current_user).create_user(payload)
    return {"user": user, "temporary_password": temp_pw}


@router.get("/{user_id}", response_model=UserSummary)
async def get_user(
    user_id: int,
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Read one user account within the caller's institution and department scope."""
    return await UserManagementService(db, current_user).get_user(user_id)


@router.patch("/{user_id}", response_model=UserSummary)
async def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Update user display name, role, or department. Role changes immediately revoke sessions."""
    return await UserManagementService(db, current_user).update_user(user_id, payload)


@router.post("/{user_id}/activate", response_model=UserSummary)
async def activate_user(
    user_id: int,
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Reactivate a deactivated user inside the active institution."""
    return await UserManagementService(db, current_user).set_active(user_id, active=True)


@router.post("/{user_id}/deactivate", response_model=UserSummary)
async def deactivate_user(
    user_id: int,
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Deactivate a user and immediately revoke all active sessions."""
    return await UserManagementService(db, current_user).set_active(user_id, active=False)


@router.post("/{user_id}/reset-password", response_model=UserPasswordResetResponse)
async def reset_user_password(
    user_id: int,
    payload: UserPasswordResetRequest,
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Securely reset a user's password, enforce password change, and revoke active sessions."""
    return await UserManagementService(db, current_user).reset_password(user_id, payload)


@router.get("/{user_id}/audit-logs", response_model=List[UserAuditLogEntry])
async def get_user_audit_logs(
    user_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])
    ),
    db: AsyncSession = Depends(get_db),
):
    """Return user-management audit history for a specific account in the active institution."""
    return await UserManagementService(db, current_user).list_audit_logs(
        target_user_id=user_id, limit=limit
    )
