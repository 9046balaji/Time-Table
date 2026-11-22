"""Tenant-scoped, non-mutating master-data snapshot preview."""

from datetime import date
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db
from app.services.p03_master_data_preflight import (
    audit_master_data,
    compare_snapshot_with_database,
    parse_csv_bytes,
)

router = APIRouter()
MAX_UPLOAD_BYTES = 2_000_000


def _required_institution(user: Dict[str, Any]) -> int:
    institution_id = user.get("institution_id")
    if isinstance(institution_id, bool) or not isinstance(institution_id, int) or institution_id <= 0:
        raise HTTPException(status_code=403, detail="An authenticated institution is required.")
    return institution_id


@router.post("/preview")
async def preview_master_data_snapshot(
    curriculum: UploadFile = File(...),
    cohorts: UploadFile = File(...),
    academic_year_id: int = Query(..., gt=0),
    policy_as_of: date | None = Query(None),
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
):
    """Preview CSVs against the caller's own institution; this route never writes."""
    curriculum_bytes = await curriculum.read(MAX_UPLOAD_BYTES + 1)
    cohort_bytes = await cohorts.read(MAX_UPLOAD_BYTES + 1)
    if len(curriculum_bytes) > MAX_UPLOAD_BYTES or len(cohort_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=422, detail="Each preflight CSV must be no larger than 2 MB.")
    try:
        curriculum_rows = parse_csv_bytes(curriculum_bytes, label="Curriculum", max_bytes=MAX_UPLOAD_BYTES)
        cohort_rows = parse_csv_bytes(cohort_bytes, label="Combined cohort", max_bytes=MAX_UPLOAD_BYTES)
        # Run the same schema and duplicate-identity checks as the CLI before DB work.
        audit_master_data(curriculum_rows, cohort_rows)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    report = await compare_snapshot_with_database(
        db,
        institution_id=user["institution_id"],
        academic_year_id=academic_year_id,
        policy_as_of=policy_as_of or date.today(),
        curriculum_rows=curriculum_rows,
        cohort_rows=cohort_rows,
        user=user,
    )
    if report["database_reconciliation"]["issues"]:
        # Do not disclose whether an unresolvable ID exists in another tenant.
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Snapshot contains references unavailable or mismatched in this institution and academic period.",
                "unavailable_reference_count": report["database_reconciliation"]["issue_count"],
            },
        )
    return report


@router.get("/cohort-parity-diagnostics")
async def get_cohort_parity_diagnostics(
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
):
    """Audits combined cohort directives against live section curriculum alignments (OG-02)."""
    from app.services.cohort_parity_reconciler import CohortParityReconciler

    institution_id = _required_institution(user)
    return await CohortParityReconciler.reconcile_cohort_directives(db, institution_id=institution_id)


@router.get("/workload-equity-rebalance")
async def get_workload_equity_rebalance(
    version_id: int | None = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
):
    """Return read-only, review-required transfer proposals for an explicit placement version."""
    from app.services.faculty_workload_rebalancer import FacultyWorkloadRebalancer

    institution_id = _required_institution(user)
    try:
        return await FacultyWorkloadRebalancer.analyze_and_rebalance(db, institution_id=institution_id, version_id=version_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Version placement evidence is unavailable or invalid for this institution.") from exc


@router.get("/faculty-shortage-diagnostics")
async def get_faculty_shortage_diagnostics(
    version_id: int | None = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
):
    """Return exact-course/component candidates and explicit checked/unverified constraints.

    No course is exempted from staffing based on its code. An explicit version
    with verified source placements is required for fixed-coordinate feasibility.
    """
    from app.services.faculty_shortage_diagnostics import FacultyShortageDiagnostics

    institution_id = _required_institution(user)
    try:
        return await FacultyShortageDiagnostics.diagnose_all_missing_mappings(db, institution_id=institution_id, version_id=version_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Version placement evidence is unavailable or invalid for this institution.") from exc
