"""Authenticated Multi-Tenant Institution Control Plane API endpoints."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.core.database import get_db, metadata_writer_session
from app.schemas.institution import (
    BootstrapConfirmationRequest,
    BootstrapPreviewResponse,
    InstitutionAdminUserCreate,
    InstitutionBootstrapRequest,
    InstitutionCreateRequest,
    InstitutionReadinessReport,
    InstitutionSummary,
    InstitutionUpdateRequest,
    ScheduleCertificateResponse,
)
from app.schemas.institutional_configure import AcademicYearResponse
from app.services.institution_service import InstitutionService, ensure_institution_access

router = APIRouter()


@router.get("/presets", response_model=List[Dict[str, Any]])
async def list_institution_presets(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Return canonical calendar preset catalog so frontend and backend stay synchronized."""
    return InstitutionService.list_presets()


@router.get("", response_model=List[InstitutionSummary])
async def list_institutions(
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[InstitutionSummary]:
    """List accessible institutions (all for SUPER_ADMIN, own tenant only for institution users)."""
    return await InstitutionService.list_institutions(db, current_user)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=Dict[str, Any])
async def create_institution(
    payload: InstitutionCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Provision a new college/institution with automated dynamic TimeGrid and constraint seeding."""
    return await InstitutionService.create_institution(db, payload)


@router.get("/{institution_id}", response_model=InstitutionSummary)
async def get_institution(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InstitutionSummary:
    """Inspect a specific institution strictly within membership boundaries."""
    return await InstitutionService.get_institution(db, institution_id, current_user)


@router.put("/{institution_id}", response_model=InstitutionSummary)
async def update_institution(
    institution_id: int,
    payload: InstitutionUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> InstitutionSummary:
    """Update institution metadata (name, domain, country, timezone, academic year start month)."""
    ensure_institution_access(current_user, institution_id)
    actor_user_id = str(
        current_user.get("email")
        or current_user.get("username")
        or current_user.get("sub")
        or current_user.get("id")
        or ""
    ).strip()
    if not actor_user_id:
        raise HTTPException(status_code=403, detail="Missing authenticated actor.")
    async with metadata_writer_session(db) as writer:
        return await InstitutionService.update_institution(
            writer, institution_id, payload, actor_user_id=actor_user_id
        )


@router.post("/{institution_id}/switch-session", response_model=Dict[str, Any])
async def switch_institution_session(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Issue a signed JWT scoped to the target institution for a verified SUPER_ADMIN."""
    return await InstitutionService.switch_session(db, current_user, institution_id)


@router.post("/{institution_id}/admin-user", status_code=status.HTTP_201_CREATED, response_model=Dict[str, Any])
async def create_institution_admin_user(
    institution_id: int,
    payload: InstitutionAdminUserCreate,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Provision an initial login account (Argon2id hashed) for an onboarded college."""
    return await InstitutionService.create_admin_user(db, institution_id, payload)


@router.get("/{institution_id}/timegrid", response_model=List[Dict[str, Any]])
async def get_institution_timegrid(
    institution_id: int,
    shift_code: Optional[str] = Query(default=None),
    academic_year_id: Optional[int] = Query(default=None, gt=0),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """List compiled teaching slots and break intervals for the institution TimeGrid."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.list_timegrid(db, institution_id, shift_code=shift_code, academic_year_id=academic_year_id)


@router.get("/{institution_id}/academic-years", response_model=List[AcademicYearResponse])
async def list_institution_academic_periods(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[AcademicYearResponse]:
    """List academic periods for the selected institution so its calendar can be scoped correctly."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.list_academic_periods(db, institution_id)


@router.post("/{institution_id}/bootstrap/preview", response_model=BootstrapPreviewResponse)
async def preview_institution_bootstrap(
    institution_id: int,
    payload: InstitutionBootstrapRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Return a non-mutating, tenant-bound reconciliation preview for bootstrap."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.preview_bootstrap_institution(db, institution_id, payload)


@router.post("/{institution_id}/bootstrap", response_model=Dict[str, Any])
async def bootstrap_institution(
    institution_id: int,
    confirmation: BootstrapConfirmationRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Confirm a fresh preview and provision the exact tenant-scoped bootstrap payload."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.confirm_bootstrap_institution(
        db, institution_id, confirmation.payload, confirmation.preview_token,
    )


@router.get("/{institution_id}/readiness", response_model=InstitutionReadinessReport)
async def get_institution_readiness(
    institution_id: int,
    academic_year_id: Optional[int] = Query(default=None, gt=0),
    shift_code: Optional[str] = Query(default=None, max_length=20),
    aggregate_active_shifts: bool = Query(default=False),
    institution_wide_calendar: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InstitutionReadinessReport:
    """Evaluate 5-dimension onboarding readiness and pre-flight mathematical feasibility."""
    ensure_institution_access(current_user, institution_id)
    if institution_wide_calendar and academic_year_id is not None:
        raise HTTPException(
            status_code=422,
            detail="institution_wide_calendar cannot be combined with academic_year_id.",
        )
    if aggregate_active_shifts:
        if shift_code is not None:
            raise HTTPException(status_code=422, detail="Specify either one shift or aggregate_active_shifts, not both.")
        return await InstitutionService.evaluate_active_section_shifts(
            db,
            institution_id,
            academic_year_id=academic_year_id,
            institution_wide_calendar=institution_wide_calendar,
        )
    return await InstitutionService.evaluate_readiness(
        db,
        institution_id,
        academic_year_id=academic_year_id,
        shift_code=shift_code,
        institution_wide_calendar=institution_wide_calendar,
    )


@router.get("/{institution_id}/constraints", response_model=List[Dict[str, Any]])
async def get_institution_constraints(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """List tenant-scoped solver constraint policies for onboarding governance."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.list_constraints(db, institution_id)


@router.put("/{institution_id}/constraints/{constraint_code}", response_model=Dict[str, Any])
async def update_institution_constraint(
    institution_id: int,
    constraint_code: str,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Toggle or weight an institutional constraint policy cleanly inside onboarding."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.update_constraint(db, institution_id, constraint_code, payload)


@router.get("/{institution_id}/versions", response_model=List[Dict[str, Any]])
async def list_institution_versions(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """List timetable versions belonging to the institution for dynamic provenance selection."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.list_versions(db, institution_id)


@router.get("/{institution_id}/versions/{version_id}/certificate", response_model=ScheduleCertificateResponse)
async def get_schedule_certificate(
    institution_id: int,
    version_id: int,
    academic_year_id: Optional[int] = Query(default=None, gt=0),
    shift_code: Optional[str] = Query(default=None, max_length=20),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ScheduleCertificateResponse:
    """Verify schedule integrity via ConflictChecker and issue a SHA-256 provenance certificate."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.generate_schedule_certificate(
        db, institution_id, version_id,
        academic_year_id=academic_year_id,
        shift_code=shift_code,
    )


@router.post("/{institution_id}/config/rollback/{version_id}", response_model=Dict[str, Any])
async def rollback_institution_config(
    institution_id: int,
    version_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Restore institutional constraint activation state from a version's saved snapshot."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.rollback_config_from_version(db, institution_id, version_id)


@router.get("/{institution_id}/calendar-audit", response_model=Dict[str, Any])
async def audit_institution_calendars(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    """Read-only audit of year/shift calendar completeness, section shift profiles, and snapshots."""
    ensure_institution_access(current_user, institution_id)
    from app.services.calendar_completeness_service import CalendarCompletenessService
    return await CalendarCompletenessService.audit_institution_calendars(db, institution_id)


@router.post("/{institution_id}/suspend", response_model=Dict[str, Any])
async def suspend_institution(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    _current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Suspend an institution without deleting its historical data or affecting other tenants."""
    from fastapi import HTTPException
    from sqlalchemy import select, text
    from app.core.database import tenant_session
    from app.models.audit_log import AuditLog
    from app.models.institution import Institution

    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    actor_id = str(_current_user.get("id") or _current_user.get("sub") or "unknown")[:50]
    if dialect == "postgresql":
        from sqlalchemy.exc import DBAPIError
        from app.core.database import platform_admin_session
        try:
            # Atomic status flip + AuditLog insert executed on dedicated
            # PLATFORM_ADMIN_DATABASE_URL session when configured (NEW-46/63).
            async with platform_admin_session(fallback_db=db) as admin_db:
                res = (await admin_db.execute(
                    text("SELECT public.set_institution_active(:id, false, :actor)"),
                    {"id": institution_id, "actor": actor_id},
                )).scalar_one_or_none()
                if res is None:
                    await admin_db.rollback()
                    raise HTTPException(status_code=404, detail="Institution not found.")
                await admin_db.commit()
        except DBAPIError as exc:
            if "42501" in str(exc) or "not authorized" in str(exc).lower():
                raise HTTPException(
                    status_code=503,
                    detail="Database connection role lacks timetable_platform_admin privilege for institution lifecycle changes.",
                ) from exc
            raise
        return {"institution_id": int(institution_id), "is_active": False, "status": "SUSPENDED"}

    inst = (await db.execute(select(Institution).where(Institution.id == institution_id).with_for_update())).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Institution not found.")
    inst.is_active = False
    db.add(AuditLog(
        institution_id=institution_id,
        user_id=actor_id,
        action="INSTITUTION_SUSPENDED",
        entity_type="INSTITUTION",
        entity_id=str(institution_id),
        old_values={"is_active": True},
        new_values={"is_active": False},
    ))
    await db.commit()
    return {"institution_id": int(inst.id), "is_active": False, "status": "SUSPENDED"}


@router.post("/{institution_id}/reactivate", response_model=Dict[str, Any])
async def reactivate_institution(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    _current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Reactivate a previously suspended institution."""
    from fastapi import HTTPException
    from sqlalchemy import select, text
    from app.models.audit_log import AuditLog
    from app.models.institution import Institution

    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    actor_id = str(_current_user.get("id") or _current_user.get("sub") or "unknown")[:50]
    if dialect == "postgresql":
        from sqlalchemy.exc import DBAPIError
        from app.core.database import platform_admin_session
        try:
            async with platform_admin_session(fallback_db=db) as admin_db:
                res = (await admin_db.execute(
                    text("SELECT public.set_institution_active(:id, true, :actor)"),
                    {"id": institution_id, "actor": actor_id},
                )).scalar_one_or_none()
                if res is None:
                    await admin_db.rollback()
                    raise HTTPException(status_code=404, detail="Institution not found.")
                await admin_db.commit()
        except DBAPIError as exc:
            if "42501" in str(exc) or "not authorized" in str(exc).lower():
                raise HTTPException(
                    status_code=503,
                    detail="Database connection role lacks timetable_platform_admin privilege for institution lifecycle changes.",
                ) from exc
            raise
        return {"institution_id": int(institution_id), "is_active": True, "status": "ACTIVE"}

    inst = (await db.execute(select(Institution).where(Institution.id == institution_id).with_for_update())).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Institution not found.")
    inst.is_active = True
    db.add(AuditLog(
        institution_id=institution_id,
        user_id=actor_id,
        action="INSTITUTION_REACTIVATED",
        entity_type="INSTITUTION",
        entity_id=str(institution_id),
        old_values={"is_active": False},
        new_values={"is_active": True},
    ))
    await db.commit()
    return {"institution_id": int(inst.id), "is_active": True, "status": "ACTIVE"}


@router.get("/{institution_id}/effective-config", response_model=Dict[str, Any])
async def get_institution_effective_config(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Return effective configuration preview, policy provenance, and onboarding completeness."""
    from fastapi import HTTPException
    from app.core.database import tenant_session
    from app.services.config_package_service import build_effective_config_report

    ensure_institution_access(current_user, institution_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    try:
        if dialect == "postgresql":
            async with tenant_session(institution_id) as tdb:
                return await build_effective_config_report(tdb, institution_id)
        return await build_effective_config_report(db, institution_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{institution_id}/config-package", response_model=Dict[str, Any])
async def get_institution_config_package(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Export a portable, secret-free, PII-free configuration package using natural keys."""
    from fastapi import HTTPException
    from app.core.database import tenant_session
    from app.services.config_package_service import export_config_package

    ensure_institution_access(current_user, institution_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    try:
        if dialect == "postgresql":
            async with tenant_session(institution_id) as tdb:
                return await export_config_package(tdb, institution_id)
        return await export_config_package(db, institution_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{institution_id}/config-package/validate", response_model=Dict[str, Any])
async def validate_institution_config_package(
    institution_id: int,
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Validate a portable configuration package (rejects secrets, PII, bad versions, broken refs)."""
    from app.services.config_package_service import validate_config_package

    ensure_institution_access(current_user, institution_id)
    return validate_config_package(payload)


@router.post("/{institution_id}/config-package/import", response_model=Dict[str, Any])
async def import_institution_config_package(
    institution_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Transactionally import a validated portable configuration package into this institution."""
    from fastapi import HTTPException
    from app.core.database import tenant_session
    from app.services.config_package_service import import_config_package

    ensure_institution_access(current_user, institution_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    try:
        if dialect == "postgresql":
            async with tenant_session(institution_id) as tdb:
                return await import_config_package(tdb, institution_id, payload)
        return await import_config_package(db, institution_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/{institution_id}/config-package/dry-run", response_model=Dict[str, Any])
async def dry_run_institution_config_package(
    institution_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Preview portable config package import counts without mutating database state."""
    from fastapi import HTTPException
    from app.core.database import tenant_session
    from app.services.config_package_service import dry_run_config_package

    ensure_institution_access(current_user, institution_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    try:
        if dialect == "postgresql":
            async with tenant_session(institution_id) as tdb:
                return await dry_run_config_package(tdb, institution_id, payload)
        return await dry_run_config_package(db, institution_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/{institution_id}/effective-config/section/{section_id}", response_model=Dict[str, Any])
async def get_section_effective_config(
    institution_id: int,
    section_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR", "TIMETABLE_EDITOR"])),
) -> Dict[str, Any]:
    """Return resolved practical-session policy and provenance for a specific section."""
    from fastapi import HTTPException
    from app.core.database import tenant_session
    from app.services.config_package_service import build_section_effective_config

    ensure_institution_access(current_user, institution_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    try:
        if dialect == "postgresql":
            async with tenant_session(institution_id) as tdb:
                return await build_section_effective_config(tdb, institution_id, section_id)
        return await build_section_effective_config(db, institution_id, section_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{institution_id}/onboarding-draft", response_model=Dict[str, Any])
async def get_onboarding_draft(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Retrieve saved incomplete onboarding progress for resume."""
    from sqlalchemy import select
    from app.core.database import tenant_session
    from app.models.system_setting import SystemSetting

    ensure_institution_access(current_user, institution_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    async def _read(session: AsyncSession):
        val = (await session.execute(select(SystemSetting.value).where(SystemSetting.institution_id == institution_id, SystemSetting.key == "institution_onboarding_draft"))).scalar_one_or_none()
        return {"institution_id": int(institution_id), "draft": val if isinstance(val, dict) else {}}

    if dialect == "postgresql":
        async with tenant_session(institution_id) as tdb:
            return await _read(tdb)
    return await _read(db)


@router.put("/{institution_id}/onboarding-draft", response_model=Dict[str, Any])
async def save_onboarding_draft(
    institution_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Persist incomplete onboarding progress for later resume (never activates generation)."""
    from sqlalchemy import select
    from app.core.database import tenant_session
    from app.models.system_setting import SystemSetting

    ensure_institution_access(current_user, institution_id)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Onboarding draft must be a JSON object.")

    def _contains_secret_key(obj: Any) -> bool:
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = str(k).lower()
                if any(tok in key for tok in ("password", "secret", "private_key", "api_key", "access_token")):
                    if v not in (None, "", False):
                        return True
                if _contains_secret_key(v):
                    return True
        elif isinstance(obj, list):
            return any(_contains_secret_key(item) for item in obj)
        return False

    if _contains_secret_key(payload):
        raise HTTPException(status_code=422, detail="Onboarding drafts cannot store passwords or secret credentials.")

    expected_saved_at = payload.get("expected_saved_at")
    clean_payload = {k: v for k, v in payload.items() if k != "expected_saved_at"}
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    async def _write(session: AsyncSession):
        row = (await session.execute(select(SystemSetting).where(SystemSetting.institution_id == institution_id, SystemSetting.key == "institution_onboarding_draft").with_for_update())).scalar_one_or_none()
        if expected_saved_at is not None and row is not None and isinstance(row.value, dict):
            current_saved_at = row.value.get("saved_at")
            if expected_saved_at != current_saved_at:
                raise HTTPException(
                    status_code=409,
                    detail="This draft was updated by another administrator. Reload the latest saved draft before saving.",
                )
        if row is None:
            if expected_saved_at not in (None, ""):
                raise HTTPException(
                    status_code=409,
                    detail="This draft was removed or changed by another session. Reload before saving.",
                )
            session.add(SystemSetting(institution_id=institution_id, key="institution_onboarding_draft", value=clean_payload))
        else:
            row.value = clean_payload
        await session.commit()
        return {"institution_id": int(institution_id), "saved": True, "draft": clean_payload}

    if dialect == "postgresql":
        async with tenant_session(institution_id) as tdb:
            return await _write(tdb)
    return await _write(db)


@router.get("/{institution_id}/activity-definitions", response_model=Dict[str, Any])
async def get_custom_activity_definitions(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR", "FACULTY"])),
) -> Dict[str, Any]:
    """Return institution-scoped declarative custom activity type definitions."""
    from sqlalchemy import select
    from app.core.database import tenant_session
    from app.models.system_setting import SystemSetting

    ensure_institution_access(current_user, institution_id)
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    async def _read(session: AsyncSession):
        val = (await session.execute(select(SystemSetting.value).where(SystemSetting.institution_id == institution_id, SystemSetting.key == "custom_activity_definitions"))).scalar_one_or_none()
        return {"institution_id": int(institution_id), "activities": val if isinstance(val, list) else []}

    if dialect == "postgresql":
        async with tenant_session(institution_id) as tdb:
            return await _read(tdb)
    return await _read(db)


@router.put("/{institution_id}/activity-definitions", response_model=Dict[str, Any])
async def save_custom_activity_definitions(
    institution_id: int,
    payload: List[Dict[str, Any]] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Save validated declarative custom activity definitions (no arbitrary executable code)."""
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.core.database import tenant_session
    from app.models.system_setting import SystemSetting
    from app.services.config_package_service import validate_activity_definitions

    ensure_institution_access(current_user, institution_id)
    try:
        validated = validate_activity_definitions(payload)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    async def _write(session: AsyncSession):
        row = (await session.execute(select(SystemSetting).where(SystemSetting.institution_id == institution_id, SystemSetting.key == "custom_activity_definitions").with_for_update())).scalar_one_or_none()
        if row is None:
            session.add(SystemSetting(institution_id=institution_id, key="custom_activity_definitions", value=validated))
        else:
            row.value = validated
        await session.commit()
        return {"institution_id": int(institution_id), "count": len(validated), "activities": validated}

    if dialect == "postgresql":
        async with tenant_session(institution_id) as tdb:
            return await _write(tdb)
    return await _write(db)


@router.get("/{institution_id}/export-bundle", response_model=Dict[str, Any])
async def export_institution_recovery_bundle(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Return a tenant-scoped institutional summary (metadata and SQL entity counts)."""
    from fastapi import HTTPException
    from sqlalchemy import func, select
    from app.models.institution import Institution
    from app.models.department import Department
    from app.models.branch import Branch
    from app.models.academic_year import AcademicYear
    from app.models.section import Section
    from app.models.room import Room
    from app.models.faculty import Faculty
    from app.models.subject import Subject

    ensure_institution_access(current_user, institution_id)
    inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Institution not found.")

    async def _count(model) -> int:
        val = (await db.execute(select(func.count()).select_from(model).where(model.institution_id == institution_id))).scalar()
        return int(val or 0)

    return {
        "bundle_kind": "summary_counts_only",
        "institution": {
            "id": int(inst.id),
            "name": inst.name,
            "short_name": inst.short_name,
            "timezone": inst.timezone,
            "is_active": bool(inst.is_active),
        },
        "counts": {
            "departments": await _count(Department),
            "branches": await _count(Branch),
            "academic_years": await _count(AcademicYear),
            "sections": await _count(Section),
            "rooms": await _count(Room),
            "faculty": await _count(Faculty),
            "subjects": await _count(Subject),
        },
    }


async def _acquire_institution_xact_lock(db: AsyncSession, institution_id: int, scope: str = "admin") -> None:
    """Serialize institution-scoped mutations without requiring UPDATE privilege on public.institutions.

    Production PostgreSQL runs as least-privilege `timetable_app` with `UPDATE` revoked on
    `public.institutions` (so `SELECT ... FOR UPDATE` on `institutions` fails with 42501).
    Transaction-scoped advisory locks preserve strict serialization across workers and DB sessions.
    """
    from sqlalchemy import text
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect == "postgresql":
        scope_tag = 1 if scope == "transfer" else (2 if scope == "quotas" else 3)
        lock_key = (int(institution_id) << 8) | scope_tag
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})


@router.post("/{institution_id}/transfer-admin", response_model=Dict[str, Any])
async def transfer_institution_admin(
    institution_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Transfer primary INSTITUTION_ADMIN ownership to another active user in the same tenant."""
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.models.audit_log import AuditLog
    from app.models.institution import Institution
    from app.models.user import User

    ensure_institution_access(current_user, institution_id)
    new_admin_id = payload.get("new_admin_user_id")
    demote_previous = bool(payload.get("demote_previous_admin", False))
    if not isinstance(new_admin_id, int) or new_admin_id <= 0:
        raise HTTPException(status_code=422, detail="new_admin_user_id must be a positive integer.")

    await _acquire_institution_xact_lock(db, institution_id, scope="transfer")
    inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Institution not found.")

    target = (
        await db.execute(
            select(User)
            .where(
                User.id == new_admin_id,
                User.institution_id == institution_id,
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if target is None or not bool(getattr(target, "is_active", True)):
        raise HTTPException(
            status_code=404,
            detail="Target user not found or inactive in this institution.",
        )

    previous_admin_id = payload.get("previous_admin_user_id")
    demoted_id = None
    demoted_role = None
    demoted_revocation_status = None
    if demote_previous:
        if not isinstance(previous_admin_id, int) or previous_admin_id <= 0:
            raise HTTPException(
                status_code=422,
                detail="previous_admin_user_id must be a positive integer when demote_previous_admin is true.",
            )
        if previous_admin_id == new_admin_id:
            raise HTTPException(
                status_code=422,
                detail="previous_admin_user_id and new_admin_user_id must differ when demoting previous administrator.",
            )
        prev = (
            await db.execute(
                select(User)
                .where(
                    User.id == previous_admin_id,
                    User.institution_id == institution_id,
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if prev is None:
            raise HTTPException(
                status_code=404,
                detail="Previous administrator not found in this institution.",
            )
        if str(getattr(prev, "role", "")).upper() != "INSTITUTION_ADMIN":
            raise HTTPException(
                status_code=409,
                detail="Stale transfer precondition: specified previous administrator no longer holds INSTITUTION_ADMIN role.",
            )
        import time as _t
        from app.core.auth import VALID_INSTITUTIONAL_ROLES, _revocation_keys
        allowed_demote_roles = VALID_INSTITUTIONAL_ROLES - {"SUPER_ADMIN", "INSTITUTION_ADMIN", "ADMIN"}
        requested_demote_role = str(payload.get("demoted_role") or "FACULTY").strip().upper()
        if requested_demote_role not in allowed_demote_roles:
            raise HTTPException(
                status_code=422,
                detail=f"demoted_role must be one of: {', '.join(sorted(allowed_demote_roles))}.",
            )
        revoked_ms = int(_t.time() * 1000)
        try:
            from app.core.redis_cache import RedisCacheManager
            redis = RedisCacheManager.get_client()
            if redis is None:
                await db.rollback()
                raise HTTPException(
                    status_code=503,
                    detail="Shared session store is unavailable; cannot safely revoke demoted administrator sessions.",
                )
            _, user_key = _revocation_keys("", str(prev.email), int(institution_id))
            await redis.set(user_key, str(revoked_ms), ex=86400 * 30)
            demoted_revocation_status = "redis_revoked"
        except HTTPException:
            raise
        except Exception as exc:
            await db.rollback()
            raise HTTPException(
                status_code=503,
                detail="Failed to revoke demoted administrator sessions in shared session store.",
            ) from exc
        prev.role = requested_demote_role
        demoted_role = requested_demote_role
        demoted_id = int(prev.id)

    old_role = str(getattr(target, "role", ""))
    target.role = "INSTITUTION_ADMIN"
    actor_id = str(current_user.get("id") or current_user.get("sub") or "unknown")
    db.add(AuditLog(
        institution_id=institution_id,
        user_id=actor_id,
        action="INSTITUTION_ADMIN_TRANSFER",
        entity_type="USER",
        entity_id=str(target.id),
        old_values={"previous_target_role": old_role, "previous_admin_user_id": previous_admin_id},
        new_values={
            "new_admin_user_id": int(target.id),
            "new_admin_role": target.role,
            "demoted_user_id": demoted_id,
            "demoted_role": demoted_role,
            "demoted_revocation_status": demoted_revocation_status,
        },
    ))
    await db.commit()
    return {
        "institution_id": int(inst.id),
        "new_admin_user_id": int(target.id),
        "new_admin_role": target.role,
        "demoted_user_id": demoted_id,
        "demoted_role": demoted_role,
        "demoted_revocation_status": demoted_revocation_status,
    }


@router.get("/{institution_id}/quotas", response_model=Dict[str, Any])
async def get_institution_quotas(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Report actual tenant resource usage alongside any configured institution quotas (None = unlimited)."""
    from fastapi import HTTPException
    from sqlalchemy import func, select
    from app.models.faculty import Faculty
    from app.models.institution import Institution
    from app.models.room import Room
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.system_setting import SystemSetting

    ensure_institution_access(current_user, institution_id)
    inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Institution not found.")

    async def _count(model) -> int:
        val = (
            await db.execute(select(func.count(model.id)).where(model.institution_id == institution_id))
        ).scalar()
        return int(val or 0)

    usage = {
        "sections": await _count(Section),
        "rooms": await _count(Room),
        "faculty": await _count(Faculty),
        "subjects": await _count(Subject),
    }
    setting = (
        await db.execute(
            select(SystemSetting).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "institution_quotas",
            )
        )
    ).scalar_one_or_none()
    configured = setting.value if (setting is not None and isinstance(setting.value, dict)) else {}
    return {
        "institution_id": int(inst.id),
        "source": "system_settings:institution_quotas" if setting is not None else "unconfigured",
        "usage": usage,
        "limits": {k: configured.get(k) for k in ("sections", "rooms", "faculty", "subjects")},
    }


@router.put("/{institution_id}/quotas", response_model=Dict[str, Any])
async def update_institution_quotas(
    institution_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    _current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Persist explicit tenant resource quotas in system_settings (null = unlimited)."""
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.models.institution import Institution
    from app.models.system_setting import SystemSetting

    from app.core.database import tenant_session
    bind = db.get_bind()
    dialect = getattr(getattr(bind, "dialect", None), "name", "")

    async def _run_update(session: AsyncSession) -> Dict[str, Any]:
        # Serialize per-institution initial quota writes (existing is None) via PostgreSQL advisory lock
        # instead of FOR UPDATE on public.institutions (where timetable_app has UPDATE revoked).
        await _acquire_institution_xact_lock(session, institution_id, scope="quotas")
        inst = (await session.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        existing = (
            await session.execute(
                select(SystemSetting)
                .where(
                    SystemSetting.institution_id == institution_id,
                    SystemSetting.key == "institution_quotas",
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        prior_values = dict(existing.value) if (existing is not None and isinstance(existing.value, dict)) else {}

        allowed_keys = ("sections", "rooms", "faculty", "subjects")
        normalized: Dict[str, Optional[int]] = {}
        for key in allowed_keys:
            if key not in payload:
                normalized[key] = prior_values.get(key)
                continue
            raw = payload[key]
            if raw is None:
                normalized[key] = None
                continue
            if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
                raise HTTPException(
                    status_code=422,
                    detail=f"Quota '{key}' must be a positive integer or null (unlimited).",
                )
            normalized[key] = raw

        from app.models.audit_log import AuditLog
        if existing is None:
            session.add(SystemSetting(institution_id=institution_id, key="institution_quotas", value=normalized))
        else:
            existing.value = normalized
        session.add(AuditLog(
            institution_id=institution_id,
            user_id=str(_current_user.get("id") or _current_user.get("sub") or "unknown"),
            action="INSTITUTION_QUOTAS_UPDATED",
            entity_type="SYSTEM_SETTING",
            entity_id="institution_quotas",
            old_values=prior_values,
            new_values=normalized,
        ))
        await session.commit()
        return {
            "institution_id": int(inst.id),
            "source": "system_settings:institution_quotas",
            "limits": normalized,
        }

    if dialect == "postgresql":
        async with tenant_session(institution_id) as tdb:
            return await _run_update(tdb)
    return await _run_update(db)
