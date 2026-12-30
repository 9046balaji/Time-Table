"""Idempotent, multi-institution account provisioning persisted to PostgreSQL.

Used by operator CLI scripts (SUPER_ADMIN bootstrap and BOOTSTRAP_* env sync)
and isolated test harnesses. Enforces Argon2id hashing, password strength,
tenant-scoped department validation, no silent privilege escalation, and
atomic audit logging. Zero hardcoded credentials or institution values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import VALID_INSTITUTIONAL_ROLES
from app.core.security import (
    _is_valid_argon2_hash,
    hash_password,
    validate_password_strength,
)
from app.models.audit_log import AuditLog
from app.models.department import Department
from app.models.institution import Institution
from app.models.user import User


@dataclass(frozen=True)
class ProvisionSpec:
    email: str
    role: str
    password: Optional[str] = None
    password_hash: Optional[str] = None
    full_name: Optional[str] = None
    dept_id: Optional[int] = None
    dept_code: Optional[str] = None
    must_change_password: bool = False


@dataclass(frozen=True)
class ProvisionResult:
    status: str  # "CREATED" | "EXISTS" | "UPDATED_PASSWORD"
    user_id: int
    institution_id: int
    email: str
    role: str
    dept_id: Optional[int]


async def _set_tenant_guc(db: AsyncSession, institution_id: int) -> None:
    if hasattr(db, "info"):
        db.info["institution_id"] = int(institution_id)
    bind = getattr(db, "bind", None)
    if bind is None and hasattr(db, "get_bind"):
        bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        await db.execute(
            text("SELECT set_config('app.current_institution_id', :inst_id, true)"),
            {"inst_id": str(int(institution_id))},
        )


async def _resolve_institution(
    db: AsyncSession,
    *,
    institution_id: Optional[int] = None,
    institution_short_name: Optional[str] = None,
) -> Institution:
    if (institution_id is None) == (not institution_short_name):
        raise ValueError("Provide exactly one of institution_id or institution_short_name.")
    if institution_id is not None:
        if type(institution_id) is not int or institution_id < 1:
            raise ValueError("institution_id must be a positive integer.")
        inst = (
            await db.execute(select(Institution).where(Institution.id == institution_id))
        ).scalar_one_or_none()
    else:
        short = str(institution_short_name).strip()
        inst = (
            await db.execute(
                select(Institution).where(func.lower(Institution.short_name) == short.lower())
            )
        ).scalar_one_or_none()
    if inst is None:
        raise ValueError("Target institution not found.")
    if not bool(inst.is_active):
        raise ValueError(f"Target institution '{inst.short_name}' is inactive.")
    return inst


async def _resolve_department_id(
    db: AsyncSession,
    institution_id: int,
    *,
    dept_id: Optional[int] = None,
    dept_code: Optional[str] = None,
) -> Optional[int]:
    if dept_id is not None:
        if type(dept_id) is not int or dept_id < 1:
            raise ValueError("dept_id must be a positive integer.")
        row = (
            await db.execute(
                select(Department.id).where(
                    Department.id == dept_id,
                    Department.institution_id == institution_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise ValueError(
                f"Department ID {dept_id} does not belong to institution {institution_id}."
            )
        return int(row)
    if dept_code and str(dept_code).strip():
        code_norm = str(dept_code).strip().upper()
        row = (
            await db.execute(
                select(Department.id).where(
                    Department.institution_id == institution_id,
                    func.upper(Department.code) == code_norm,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise ValueError(
                f"Department code '{code_norm}' does not exist in institution {institution_id}."
            )
        return int(row)
    return None


def _validated_password_hash(spec: ProvisionSpec) -> str:
    if bool(spec.password) == bool(spec.password_hash):
        raise ValueError(
            f"Account '{spec.email}' must specify exactly one of password or password_hash."
        )
    if spec.password_hash is not None:
        candidate = spec.password_hash.strip()
        if not _is_valid_argon2_hash(candidate):
            raise ValueError(
                f"Account '{spec.email}' password_hash must be a valid RFC 9106 Argon2id hash."
            )
        return candidate
    assert spec.password is not None
    validate_password_strength(spec.password)
    return hash_password(spec.password)


def _normalize_email(email: str) -> str:
    normalized = str(email or "").strip().lower()
    if (
        not normalized
        or len(normalized) > 150
        or "@" not in normalized
        or "." not in normalized.split("@")[-1]
        or any(ch.isspace() for ch in normalized)
    ):
        raise ValueError(f"Invalid email address: '{email}'.")
    return normalized


async def _ensure_no_cross_tenant_email_collision(
    db: AsyncSession, email_norm: str, institution_id: int
) -> None:
    bind = getattr(db, "bind", None)
    if bind is None and hasattr(db, "get_bind"):
        bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        rows = (
            await db.execute(
                text(
                    "SELECT id, institution_id FROM public.resolve_login_user(:email)"
                ),
                {"email": email_norm},
            )
        ).mappings().all()
        other = [int(r["institution_id"]) for r in rows if int(r["institution_id"]) != institution_id]
        if other:
            raise ValueError(
                f"Email '{email_norm}' is already active in another institution ({other[0]}); "
                "use a unique login email to avoid ambiguous authentication."
            )
    else:
        rows = (
            await db.execute(
                select(User.institution_id).where(
                    func.lower(User.email) == email_norm,
                    User.is_active.is_(True),
                    User.institution_id != institution_id,
                )
            )
        ).scalars().all()
        if rows:
            raise ValueError(
                f"Email '{email_norm}' is already active in another institution ({rows[0]}); "
                "use a unique login email to avoid ambiguous authentication."
            )


async def provision_account(
    db: AsyncSession,
    *,
    institution_id: int,
    spec: ProvisionSpec,
    force_reset_password: bool = False,
    actor: str = "bootstrap-cli",
    audit_action_created: str = "USER_PROVISIONED",
    audit_action_rotated: str = "USER_PASSWORD_ROTATED",
) -> ProvisionResult:
    """Idempotently persist one authorized user account into PostgreSQL `users`."""
    email_norm = _normalize_email(spec.email)
    role_norm = str(spec.role or "").strip().upper()
    if role_norm not in VALID_INSTITUTIONAL_ROLES:
        raise ValueError(
            f"Unsupported role '{spec.role}'. Expected one of: {sorted(VALID_INSTITUTIONAL_ROLES)}."
        )
    pw_hash = _validated_password_hash(spec)

    await _set_tenant_guc(db, institution_id)
    resolved_dept_id = await _resolve_department_id(
        db, institution_id, dept_id=spec.dept_id, dept_code=spec.dept_code
    )
    existing = (
        await db.execute(
            select(User)
            .where(
                User.institution_id == institution_id,
                func.lower(User.email) == email_norm,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()

    if existing is not None:
        if str(existing.role).upper() != role_norm:
            raise ValueError(
                f"Refusing to silently change role for '{email_norm}' "
                f"(existing='{existing.role}', requested='{role_norm}'). "
                "Use the audited role-management API instead."
            )
        if not force_reset_password:
            return ProvisionResult(
                status="EXISTS",
                user_id=int(existing.id),
                institution_id=institution_id,
                email=email_norm,
                role=role_norm,
                dept_id=getattr(existing, "dept_id", None),
            )
        existing.password_hash = pw_hash
        existing.is_active = True
        if hasattr(existing, "password_updated_at"):
            existing.password_updated_at = datetime.now(timezone.utc)
        if hasattr(existing, "must_change_password"):
            existing.must_change_password = bool(spec.must_change_password)
        if spec.full_name is not None and hasattr(existing, "full_name"):
            existing.full_name = spec.full_name.strip() or None
        if resolved_dept_id is not None and hasattr(existing, "dept_id"):
            existing.dept_id = resolved_dept_id
        db.add(AuditLog(
            institution_id=institution_id,
            user_id=str(actor)[:50],
            action=audit_action_rotated,
            entity_type="USER",
            entity_id=str(existing.id),
            old_values={"email": email_norm, "role": role_norm},
            new_values={
                "email": email_norm,
                "role": role_norm,
                "dept_id": getattr(existing, "dept_id", None),
                "must_change_password": bool(spec.must_change_password),
                "actor": actor,
            },
        ))
        await db.flush()
        return ProvisionResult(
            status="UPDATED_PASSWORD",
            user_id=int(existing.id),
            institution_id=institution_id,
            email=email_norm,
            role=role_norm,
            dept_id=getattr(existing, "dept_id", None),
        )

    await _ensure_no_cross_tenant_email_collision(db, email_norm, institution_id)
    now = datetime.now(timezone.utc)
    user_kwargs: Dict[str, Any] = {
        "institution_id": institution_id,
        "email": email_norm,
        "password_hash": pw_hash,
        "role": role_norm,
        "is_active": True,
    }
    if hasattr(User, "dept_id"):
        user_kwargs["dept_id"] = resolved_dept_id
    if hasattr(User, "full_name"):
        user_kwargs["full_name"] = spec.full_name.strip() if spec.full_name else None
    if hasattr(User, "must_change_password"):
        user_kwargs["must_change_password"] = bool(spec.must_change_password)
    if hasattr(User, "password_updated_at"):
        user_kwargs["password_updated_at"] = now

    user_row = User(**user_kwargs)
    db.add(user_row)
    await db.flush()
    db.add(AuditLog(
        institution_id=institution_id,
        user_id=str(actor)[:50],
        action=audit_action_created,
        entity_type="USER",
        entity_id=str(user_row.id),
        old_values=None,
        new_values={
            "email": email_norm,
            "role": role_norm,
            "dept_id": resolved_dept_id,
            "must_change_password": bool(spec.must_change_password),
            "actor": actor,
        },
    ))
    await db.flush()
    return ProvisionResult(
        status="CREATED",
        user_id=int(user_row.id),
        institution_id=institution_id,
        email=email_norm,
        role=role_norm,
        dept_id=resolved_dept_id,
    )


async def provision_super_admin(
    db: AsyncSession,
    *,
    email: str,
    password: Optional[str] = None,
    password_hash: Optional[str] = None,
    institution_id: Optional[int] = None,
    institution_short_name: Optional[str] = None,
    full_name: Optional[str] = None,
    force_reset_password: bool = False,
    actor: str = "super-admin-bootstrap-cli",
) -> ProvisionResult:
    """Idempotently provision an initial SUPER_ADMIN bound to an explicit active institution."""
    inst = await _resolve_institution(
        db,
        institution_id=institution_id,
        institution_short_name=institution_short_name,
    )
    return await provision_account(
        db,
        institution_id=int(inst.id),
        spec=ProvisionSpec(
            email=email,
            role="SUPER_ADMIN",
            password=password,
            password_hash=password_hash,
            full_name=full_name,
            must_change_password=False,
        ),
        force_reset_password=force_reset_password,
        actor=actor,
        audit_action_created="SUPER_ADMIN_PROVISIONED",
        audit_action_rotated="SUPER_ADMIN_PASSWORD_ROTATED",
    )


async def provision_bootstrap_accounts(
    db: AsyncSession,
    *,
    accounts: List[ProvisionSpec],
    institution_id: Optional[int] = None,
    institution_short_name: Optional[str] = None,
    force_reset_password: bool = False,
    actor: str = "bootstrap-cli",
) -> List[ProvisionResult]:
    """Idempotently persist one or more authorized bootstrap accounts into PostgreSQL."""
    inst = await _resolve_institution(
        db,
        institution_id=institution_id,
        institution_short_name=institution_short_name,
    )
    results: List[ProvisionResult] = []
    for spec in accounts:
        results.append(
            await provision_account(
                db,
                institution_id=int(inst.id),
                spec=spec,
                force_reset_password=force_reset_password,
                actor=actor,
            )
        )
    return results
