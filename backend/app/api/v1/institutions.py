"""Authenticated Multi-Tenant Institution Control Plane API endpoints."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.core.database import get_db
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
    return await InstitutionService.update_institution(db, institution_id, payload)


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
