"""Read-only dashboard summary with explicit tenant and version scope."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.dashboard_service import DashboardService

router = APIRouter()


@router.get("/summary")
async def get_dashboard_summary(
    version_id: int | None = Query(None, gt=0),
    db: AsyncSession = Depends(get_db),
):
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=403, detail="Institution scope is required")
    return await DashboardService.summary(db, institution_id, version_id)
