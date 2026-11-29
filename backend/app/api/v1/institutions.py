"""Authenticated Multi-Tenant Institution Control Plane API endpoints."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user, require_roles
from app.core.database import get_db
from app.schemas.institution import (
    InstitutionBootstrapRequest,
    InstitutionCreateRequest,
    InstitutionReadinessReport,
    InstitutionSummary,
    ScheduleCertificateResponse,
)
from app.services.institution_service import InstitutionService, ensure_institution_access

router = APIRouter()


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


@router.post("/{institution_id}/bootstrap", response_model=Dict[str, Any])
async def bootstrap_institution(
    institution_id: int,
    payload: InstitutionBootstrapRequest,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Provision rooms, faculty, subjects, sections, CBCS baskets, and curriculum demands cleanly."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.bootstrap_institution(db, institution_id, payload)


@router.get("/{institution_id}/readiness", response_model=InstitutionReadinessReport)
async def get_institution_readiness(
    institution_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> InstitutionReadinessReport:
    """Evaluate 5-dimension onboarding readiness and pre-flight mathematical feasibility."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.evaluate_readiness(db, institution_id)


@router.get("/{institution_id}/versions/{version_id}/certificate", response_model=ScheduleCertificateResponse)
async def get_schedule_certificate(
    institution_id: int,
    version_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> ScheduleCertificateResponse:
    """Verify schedule integrity via ConflictChecker and issue a SHA-256 provenance certificate."""
    ensure_institution_access(current_user, institution_id)
    return await InstitutionService.generate_schedule_certificate(db, institution_id, version_id)
