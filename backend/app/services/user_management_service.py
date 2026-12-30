"""Institution-scoped user management with RBAC, department isolation, and audit logging.

Security guarantees:
- Strict tenant isolation (always scoped to authenticated institution_id + PostgreSQL RLS).
- Least privilege & privilege-escalation prevention (non-SUPER_ADMIN cannot create,
  edit, promote to, deactivate, or reset password of a SUPER_ADMIN).
- Department-scoped read access for HOD / DEPT_COORDINATOR (fail-closed if unassigned).
- Last-active-admin safeguard prevents locking an institution out of administration.
- Immediate Redis session revocation on role change, deactivation, or password reset.
- Atomic AuditLog records on every mutation (never logging passwords or password hashes).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import (
    DEPARTMENT_SCOPED_ROLES,
    INSTITUTION_WIDE_ROLES,
    VALID_INSTITUTIONAL_ROLES,
    assignable_roles_for,
    ensure_department_scope,
    revoke_user_sessions,
)
from app.core.security import (
    generate_temporary_password,
    hash_password,
    validate_password_strength,
)
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.user import User
from app.schemas.user_management import (
    UserCreateRequest,
    UserPasswordResetRequest,
    UserUpdateRequest,
)
from app.services.provisioning_service import _ensure_no_cross_tenant_email_collision

ADMIN_EQUIVALENT_ROLES = {"SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"}

ROLE_METADATA: Dict[str, Dict[str, Any]] = {
    "SUPER_ADMIN": {
        "label": "Super Administrator",
        "scope": "platform",
        "description": "Cross-institution provisioning, lifecycle, and user administration.",
    },
    "INSTITUTION_ADMIN": {
        "label": "Institution Administrator",
        "scope": "institution",
        "description": "Full institutional configuration, user management, and policy approval.",
    },
    "ADMIN": {
        "label": "Administrator",
        "scope": "institution",
        "description": "Equivalent to Institution Administrator inside one institution.",
    },
    "HOD": {
        "label": "Head of Department",
        "scope": "department",
        "description": "Department-scoped oversight, policy review, and timetable approvals.",
    },
    "DEPT_COORDINATOR": {
        "label": "Department Coordinator",
        "scope": "department",
        "description": "Department-scoped scheduling, imports, and policy proposals.",
    },
    "RESOURCE_MANAGER": {
        "label": "Resource Manager",
        "scope": "resource",
        "description": "Manages explicitly assigned rooms and facility availability.",
    },
    "FACULTY": {
        "label": "Faculty",
        "scope": "self",
        "description": "Views assigned timetable and submits own availability requests.",
    },
    "STUDENT": {
        "label": "Student",
        "scope": "self",
        "description": "Read-only access to published timetables.",
    },
}


class UserManagementService:
    def __init__(self, db: AsyncSession, current_user: Dict[str, Any]):
        inst_id = current_user.get("institution_id")
        if type(inst_id) is not int or inst_id < 1:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Authenticated institution context is required.",
            )
        self.db = db
        self.current_user = current_user
        self.institution_id = inst_id
        self.actor_role = str(current_user.get("role") or "").upper()
        self.actor_email = str(current_user.get("sub") or "").strip().lower()
        self.actor_audit_id = str(
            current_user.get("id") or self.actor_email or "unknown"
        )[:50]

    def _is_super_admin(self) -> bool:
        return self.actor_role == "SUPER_ADMIN"

    def _require_admin_writer(self) -> None:
        if self.actor_role not in INSTITUTION_WIDE_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Institutional administrator privileges are required to manage user accounts.",
            )

    def _guard_target_hierarchy(self, target: User) -> None:
        if str(target.role).upper() == "SUPER_ADMIN" and not self._is_super_admin():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only SUPER_ADMIN may manage a SUPER_ADMIN account.",
            )

    async def _validate_department(self, dept_id: Optional[int]) -> Optional[Department]:
        if dept_id is None:
            return None
        dept = (
            await self.db.execute(
                select(Department).where(
                    Department.id == dept_id,
                    Department.institution_id == self.institution_id,
                )
            )
        ).scalar_one_or_none()
        if dept is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Department ID {dept_id} does not exist in this institution.",
            )
        return dept

    async def _dept_map(self, dept_ids: set[int]) -> Dict[int, Department]:
        if not dept_ids:
            return {}
        rows = (
            await self.db.execute(
                select(Department).where(
                    Department.institution_id == self.institution_id,
                    Department.id.in_(dept_ids),
                )
            )
        ).scalars().all()
        return {int(d.id): d for d in rows}

    def _serialize(self, user: User, dept: Optional[Department] = None) -> Dict[str, Any]:
        return {
            "id": int(user.id),
            "institution_id": int(user.institution_id),
            "email": str(user.email),
            "full_name": getattr(user, "full_name", None),
            "role": str(user.role),
            "dept_id": getattr(user, "dept_id", None),
            "dept_code": str(dept.code) if dept is not None else None,
            "dept_name": str(dept.name) if dept is not None else None,
            "is_active": bool(user.is_active),
            "must_change_password": bool(getattr(user, "must_change_password", False)),
            "password_updated_at": getattr(user, "password_updated_at", None),
            "last_login_at": getattr(user, "last_login_at", None),
            "created_at": getattr(user, "created_at", None),
            "updated_at": getattr(user, "updated_at", None),
        }

    async def _get_user_for_update(self, user_id: int) -> User:
        user = (
            await self.db.execute(
                select(User)
                .where(User.id == user_id, User.institution_id == self.institution_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        return user

    async def _active_admin_count(self, exclude_user_id: Optional[int] = None) -> int:
        stmt = select(func.count(User.id)).where(
            User.institution_id == self.institution_id,
            User.is_active.is_(True),
            User.role.in_(ADMIN_EQUIVALENT_ROLES),
        )
        if exclude_user_id is not None:
            stmt = stmt.where(User.id != exclude_user_id)
        return int((await self.db.execute(stmt)).scalar_one() or 0)

    def _audit(
        self,
        *,
        action: str,
        target_user_id: int,
        old_values: Optional[Dict[str, Any]],
        new_values: Optional[Dict[str, Any]],
    ) -> None:
        self.db.add(
            AuditLog(
                institution_id=self.institution_id,
                user_id=self.actor_audit_id,
                action=action,
                entity_type="USER",
                entity_id=str(target_user_id),
                old_values=old_values,
                new_values={**(new_values or {}), "actor_email": self.actor_email},
            )
        )

    def list_assignable_roles(self) -> List[Dict[str, Any]]:
        allowed = assignable_roles_for(self.actor_role)
        ordered = [
            "SUPER_ADMIN",
            "INSTITUTION_ADMIN",
            "ADMIN",
            "HOD",
            "DEPT_COORDINATOR",
            "RESOURCE_MANAGER",
            "FACULTY",
            "STUDENT",
        ]
        return [
            {"role": r, **ROLE_METADATA[r]}
            for r in ordered
            if r in allowed
        ]

    async def list_departments(self) -> List[Dict[str, Any]]:
        stmt = select(Department).where(Department.institution_id == self.institution_id)
        if self.actor_role in DEPARTMENT_SCOPED_ROLES:
            user_dept = self.current_user.get("dept_id")
            if type(user_dept) is not int or user_dept < 1:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="No department assignment is configured for this account.",
                )
            stmt = stmt.where(Department.id == user_dept)
        rows = (await self.db.execute(stmt.order_by(Department.code, Department.id))).scalars().all()
        return [
            {
                "id": int(d.id),
                "code": str(d.code),
                "name": str(d.name),
                "program_type": getattr(d, "program_type", None),
            }
            for d in rows
        ]

    async def list_users(
        self,
        *,
        search: Optional[str] = None,
        role: Optional[str] = None,
        dept_id: Optional[int] = None,
        is_active: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        stmt = select(User).where(User.institution_id == self.institution_id)
        if self.actor_role in DEPARTMENT_SCOPED_ROLES:
            user_dept = self.current_user.get("dept_id")
            if type(user_dept) is not int or user_dept < 1:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="No department assignment is configured for this account.",
                )
            if dept_id is not None and dept_id != user_dept:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Department-scoped roles may only list users in their own department.",
                )
            stmt = stmt.where(User.dept_id == user_dept)
        elif self.actor_role not in INSTITUTION_WIDE_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions to list institution users.",
            )
        elif dept_id is not None:
            stmt = stmt.where(User.dept_id == dept_id)

        if role:
            stmt = stmt.where(func.upper(User.role) == role.strip().upper())
        if is_active is not None:
            stmt = stmt.where(User.is_active.is_(is_active))
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(User.email).like(term),
                    func.lower(func.coalesce(User.full_name, "")).like(term),
                )
            )

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = int((await self.db.execute(count_stmt)).scalar_one() or 0)
        bounded_limit = max(1, min(200, int(limit)))
        bounded_offset = max(0, int(offset))
        rows = (
            await self.db.execute(
                stmt.order_by(User.id.asc()).limit(bounded_limit).offset(bounded_offset)
            )
        ).scalars().all()
        dept_ids = {int(u.dept_id) for u in rows if getattr(u, "dept_id", None) is not None}
        depts = await self._dept_map(dept_ids)
        return {
            "items": [self._serialize(u, depts.get(u.dept_id)) for u in rows],
            "total": total,
            "limit": bounded_limit,
            "offset": bounded_offset,
        }

    async def get_user(self, user_id: int) -> Dict[str, Any]:
        user = (
            await self.db.execute(
                select(User).where(
                    User.id == user_id,
                    User.institution_id == self.institution_id,
                )
            )
        ).scalar_one_or_none()
        if user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        ensure_department_scope(self.current_user, getattr(user, "dept_id", None))
        depts = await self._dept_map(
            {int(user.dept_id)} if getattr(user, "dept_id", None) is not None else set()
        )
        return self._serialize(user, depts.get(user.dept_id))

    async def create_user(self, payload: UserCreateRequest) -> Tuple[Dict[str, Any], Optional[str]]:
        self._require_admin_writer()
        if payload.role not in VALID_INSTITUTIONAL_ROLES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported role '{payload.role}'.",
            )
        allowed_roles = assignable_roles_for(self.actor_role)
        if payload.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{self.actor_role}' is not authorized to assign role '{payload.role}'.",
            )
        if payload.role in DEPARTMENT_SCOPED_ROLES and payload.dept_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Role '{payload.role}' requires a valid department assignment (dept_id).",
            )
        dept = await self._validate_department(payload.dept_id)

        existing = (
            await self.db.execute(
                select(User).where(
                    User.institution_id == self.institution_id,
                    func.lower(User.email) == payload.email,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"User email '{payload.email}' already exists in this institution.",
            )
        try:
            await _ensure_no_cross_tenant_email_collision(
                self.db, payload.email, self.institution_id
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

        temp_password: Optional[str] = None
        if payload.generate_temporary_password:
            if payload.password is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Provide either password or generate_temporary_password=true, not both.",
                )
            temp_password = generate_temporary_password(20)
            raw_password = temp_password
        else:
            if not payload.password:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Password is required unless generate_temporary_password=true.",
                )
            try:
                raw_password = validate_password_strength(payload.password)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc),
                ) from exc

        now = datetime.now(timezone.utc)
        user_row = User(
            institution_id=self.institution_id,
            dept_id=payload.dept_id,
            email=payload.email,
            full_name=payload.full_name.strip() if payload.full_name else None,
            password_hash=hash_password(raw_password),
            role=payload.role,
            is_active=True,
            must_change_password=bool(payload.must_change_password),
            password_updated_at=now,
        )
        self.db.add(user_row)
        await self.db.flush()
        self._audit(
            action="USER_CREATED",
            target_user_id=int(user_row.id),
            old_values=None,
            new_values={
                "email": user_row.email,
                "full_name": user_row.full_name,
                "role": user_row.role,
                "dept_id": user_row.dept_id,
                "must_change_password": bool(user_row.must_change_password),
            },
        )
        await self.db.commit()
        await self.db.refresh(user_row)
        return self._serialize(user_row, dept), temp_password

    async def update_user(self, user_id: int, payload: UserUpdateRequest) -> Dict[str, Any]:
        self._require_admin_writer()
        user = await self._get_user_for_update(user_id)
        self._guard_target_hierarchy(user)

        old_values = {
            "full_name": getattr(user, "full_name", None),
            "role": str(user.role),
            "dept_id": getattr(user, "dept_id", None),
        }
        role_changed = False
        new_role = str(user.role).upper()
        if payload.role is not None:
            if payload.role not in VALID_INSTITUTIONAL_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Unsupported role '{payload.role}'.",
                )
            if payload.role != new_role:
                allowed = assignable_roles_for(self.actor_role)
                if payload.role not in allowed:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail=f"Role '{self.actor_role}' is not authorized to assign role '{payload.role}'.",
                    )
                if new_role in ADMIN_EQUIVALENT_ROLES and payload.role not in ADMIN_EQUIVALENT_ROLES:
                    if await self._active_admin_count(exclude_user_id=int(user.id)) < 1:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Cannot demote the last active administrator in this institution.",
                        )
                new_role = payload.role
                role_changed = True

        new_dept_id = getattr(user, "dept_id", None)
        if payload.clear_dept:
            new_dept_id = None
        elif payload.dept_id is not None:
            new_dept_id = payload.dept_id

        if new_role in DEPARTMENT_SCOPED_ROLES and new_dept_id is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Role '{new_role}' requires a valid department assignment (dept_id).",
            )
        dept = await self._validate_department(new_dept_id)

        if payload.full_name is not None:
            user.full_name = payload.full_name.strip() or None
        user.role = new_role
        user.dept_id = new_dept_id

        new_values = {
            "full_name": getattr(user, "full_name", None),
            "role": str(user.role),
            "dept_id": getattr(user, "dept_id", None),
            "sessions_revoked": role_changed,
        }
        if role_changed:
            await revoke_user_sessions(str(user.email), self.institution_id)
        self._audit(
            action="USER_ROLE_CHANGED" if role_changed else "USER_UPDATED",
            target_user_id=int(user.id),
            old_values=old_values,
            new_values=new_values,
        )
        await self.db.commit()
        await self.db.refresh(user)
        return self._serialize(user, dept)

    async def set_active(self, user_id: int, *, active: bool) -> Dict[str, Any]:
        self._require_admin_writer()
        user = await self._get_user_for_update(user_id)
        self._guard_target_hierarchy(user)

        if not active:
            if str(user.email).strip().lower() == self.actor_email:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Administrators cannot deactivate their own account.",
                )
            if (
                bool(user.is_active)
                and str(user.role).upper() in ADMIN_EQUIVALENT_ROLES
                and await self._active_admin_count(exclude_user_id=int(user.id)) < 1
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot deactivate the last active administrator in this institution.",
                )

        was_active = bool(user.is_active)
        user.is_active = bool(active)
        if not active:
            await revoke_user_sessions(str(user.email), self.institution_id)
        self._audit(
            action="USER_ACTIVATED" if active else "USER_DEACTIVATED",
            target_user_id=int(user.id),
            old_values={"email": str(user.email), "is_active": was_active},
            new_values={
                "email": str(user.email),
                "is_active": bool(active),
                "sessions_revoked": not active,
            },
        )
        await self.db.commit()
        await self.db.refresh(user)
        depts = await self._dept_map(
            {int(user.dept_id)} if getattr(user, "dept_id", None) is not None else set()
        )
        return self._serialize(user, depts.get(user.dept_id))

    async def reset_password(
        self, user_id: int, payload: UserPasswordResetRequest
    ) -> Dict[str, Any]:
        self._require_admin_writer()
        user = await self._get_user_for_update(user_id)
        self._guard_target_hierarchy(user)

        temp_password: Optional[str] = None
        if payload.generate_temporary_password:
            if payload.new_password is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Provide either new_password or generate_temporary_password=true, not both.",
                )
            temp_password = generate_temporary_password(20)
            raw_password = temp_password
        else:
            if not payload.new_password:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="new_password is required unless generate_temporary_password=true.",
                )
            try:
                raw_password = validate_password_strength(payload.new_password)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=str(exc),
                ) from exc

        user.password_hash = hash_password(raw_password)
        user.must_change_password = bool(payload.must_change_password)
        user.password_updated_at = datetime.now(timezone.utc)
        await revoke_user_sessions(str(user.email), self.institution_id)
        self._audit(
            action="USER_PASSWORD_RESET",
            target_user_id=int(user.id),
            old_values={"email": str(user.email)},
            new_values={
                "email": str(user.email),
                "must_change_password": bool(user.must_change_password),
                "generated_temporary": payload.generate_temporary_password,
                "sessions_revoked": True,
            },
        )
        await self.db.commit()
        return {
            "user_id": int(user.id),
            "email": str(user.email),
            "must_change_password": bool(user.must_change_password),
            "sessions_revoked": True,
            "temporary_password": temp_password,
        }

    async def list_audit_logs(
        self, *, target_user_id: Optional[int] = None, limit: int = 50
    ) -> List[Dict[str, Any]]:
        self._require_admin_writer()
        stmt = select(AuditLog).where(
            AuditLog.institution_id == self.institution_id,
            AuditLog.entity_type == "USER",
        )
        if target_user_id is not None:
            stmt = stmt.where(AuditLog.entity_id == str(target_user_id))
        rows = (
            await self.db.execute(
                stmt.order_by(AuditLog.id.desc()).limit(max(1, min(200, int(limit))))
            )
        ).scalars().all()
        return [
            {
                "id": int(r.id),
                "institution_id": int(r.institution_id),
                "user_id": r.user_id,
                "action": str(r.action),
                "entity_type": str(r.entity_type),
                "entity_id": r.entity_id,
                "old_values": r.old_values,
                "new_values": r.new_values,
                "timestamp": r.timestamp,
            }
            for r in rows
        ]
