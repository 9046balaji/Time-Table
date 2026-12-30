from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Dict, Any, Optional
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.auth import require_roles
from app.core.database import get_db
from app.models.faculty import Faculty
from app.services.faculty_service import FacultyService

router = APIRouter()


@router.get("", response_model=Dict[str, Any])
async def list_faculty(
    dept_id: Optional[int] = Query(None, description="Filter by department ID"),
    designation: Optional[str] = Query(None, description="Filter by rank/designation"),
    cadre: Optional[str] = Query(None, description="Filter by cadre"),
    is_external: Optional[bool] = Query(None, description="Filter external faculty"),
    search: Optional[str] = Query(None, description="Search by faculty name"),
    db: AsyncSession = Depends(get_db)
):
    return await FacultyService.get_all_faculty(
        db=db,
        dept_id=dept_id,
        designation=designation,
        cadre=cadre,
        is_external=is_external,
        search=search
    )


@router.get("/me", response_model=Dict[str, Any], summary="Faculty self-service profile")
async def get_my_faculty_profile(
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(
        require_roles(["FACULTY", "HOD", "DEPT_COORDINATOR", "ADMIN", "INSTITUTION_ADMIN"])
    ),
):
    """Return the authenticated user's own Faculty record inside the active institution."""
    institution_id = db.info.get("institution_id")
    email = str(current_user.get("email") or current_user.get("sub") or "").strip().lower()
    if type(institution_id) is not int or institution_id < 1 or not email:
        raise HTTPException(status_code=401, detail="Authenticated institution and email identity required.")

    fac = (
        await db.execute(
            select(Faculty).where(
                Faculty.institution_id == institution_id,
                func.lower(Faculty.email) == email,
            )
        )
    ).scalar_one_or_none()
    if fac is None:
        raise HTTPException(
            status_code=404,
            detail="No faculty profile is linked to this account in the active institution.",
        )
    return {
        "id": int(fac.id),
        "employee_id": fac.employee_id,
        "name": fac.name,
        "email": fac.email,
        "designation": fac.designation,
        "dept_id": fac.dept_id,
        "max_hours_per_week": fac.max_hours_per_week,
        "institution_id": int(fac.institution_id),
    }


@router.get("/me/timetable", response_model=Dict[str, Any], summary="Faculty self-service timetable")
async def get_my_faculty_timetable(
    version_id: Optional[int] = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(
        require_roles(["FACULTY", "HOD", "DEPT_COORDINATOR", "ADMIN", "INSTITUTION_ADMIN"])
    ),
):
    """Return the authenticated faculty member's own timetable for the requested or current version."""
    from app.services.timetable_service import TimetableService

    profile = await get_my_faculty_profile(db=db, current_user=current_user)
    try:
        return await TimetableService.get_faculty_timetable(
            db=db,
            faculty_id=int(profile["id"]),
            version_id=version_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.put("/me/availability", response_model=Dict[str, Any], summary="Update own faculty availability")
async def update_my_faculty_availability(
    payload: Dict[str, Any],
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(
        require_roles(["FACULTY", "HOD", "DEPT_COORDINATOR", "ADMIN", "INSTITUTION_ADMIN"])
    ),
):
    """Allow an authenticated faculty member to update ONLY their own availability allow-list."""
    from app.services.self_service_service import SelfServiceService

    institution_id = db.info.get("institution_id")
    profile = await get_my_faculty_profile(db=db, current_user=current_user)
    await SelfServiceService.ensure_not_locked(db, int(institution_id), "FACULTY", int(profile["id"]))
    raw_availability = payload.get("availability")
    if raw_availability is not None:
        if not isinstance(raw_availability, dict):
            raise HTTPException(status_code=422, detail="availability must be an object mapping weekdays to period lists.")
        valid_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        normalized: Dict[str, list[int]] = {}
        for day, periods in raw_availability.items():
            d = str(day).strip().upper()
            if d not in valid_days:
                raise HTTPException(status_code=422, detail=f"Unsupported weekday key: {day!r}")
            if not isinstance(periods, list) or any(isinstance(p, bool) or not isinstance(p, int) or p < 1 or p > 24 for p in periods):
                raise HTTPException(status_code=422, detail=f"Periods for {d} must be a list of integers between 1 and 24.")
            normalized[d] = sorted(set(periods))
    else:
        normalized = None

    fac = (
        await db.execute(
            select(Faculty).where(
                Faculty.institution_id == institution_id,
                Faculty.id == int(profile["id"]),
            )
        )
    ).scalar_one_or_none()
    if fac is None:
        raise HTTPException(status_code=404, detail="Faculty profile not found.")
    fac.availability = normalized
    await db.commit()
    await db.refresh(fac)
    return {
        "id": int(fac.id),
        "email": fac.email,
        "availability": fac.availability,
        "updated_at": fac.updated_at.isoformat() if fac.updated_at else None,
    }
