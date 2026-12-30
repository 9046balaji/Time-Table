from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.database import get_db
from app.core.tenant_context import current_institution_id
from app.models.timetable import TimetableVersion
from app.services.validate_service import ValidateService

router = APIRouter()


async def _validate_version_tenant_scope(db: AsyncSession, version_id: Optional[int]) -> None:
    if version_id is None:
        return
    institution_id = db.info.get("institution_id") or current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=403, detail="Institution scope is required")
    visible = await db.scalar(select(TimetableVersion.id).where(
        TimetableVersion.id == version_id,
        TimetableVersion.institution_id == institution_id,
    ))
    if visible is None:
        raise HTTPException(status_code=404, detail="Timetable version not found")


@router.get("", response_model=Dict[str, Any])
@router.get("/", response_model=Dict[str, Any], include_in_schema=False)
@router.get("/report", response_model=Dict[str, Any])
async def validate_timetable_default(
    version_id: Optional[int] = Query(None, description="Timetable version ID to validate; defaults to latest active version if omitted"),
    db: AsyncSession = Depends(get_db)
):
    await _validate_version_tenant_scope(db, version_id)
    return await ValidateService.validate_timetable(db=db, version_id=version_id)


@router.get("/report/{version_id}", response_model=Dict[str, Any])
@router.get("/{version_id}", response_model=Dict[str, Any])
async def validate_timetable_by_id(
    version_id: int,
    db: AsyncSession = Depends(get_db)
):
    await _validate_version_tenant_scope(db, version_id)
    return await ValidateService.validate_timetable(db=db, version_id=version_id)
