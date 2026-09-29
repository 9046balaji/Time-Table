"""
FastAPI Analytics Router for VFSTR ACSE Timetable Scheduler.
Serves multi-domain visual analytics, space occupancy heatmaps, AICTE faculty compliance,
and constraint satisfaction metrics.
"""

from fastapi import APIRouter, Depends, Query
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.analytics_service import AnalyticsService

router = APIRouter()


@router.get("/overview", response_model=Dict[str, Any])
async def get_analytics_overview(
    version_id: Optional[int] = Query(None, description="Timetable Version ID (defaults to current active)"),
    db: AsyncSession = Depends(get_db),
):
    """Returns executive overview KPIs: enrollment, faculty count, venue count, occupancy rate, clash gate."""
    return await AnalyticsService.get_overview(db=db, version_id=version_id)


@router.get("/space", response_model=Dict[str, Any])
async def get_space_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    block: Optional[str] = Query(None, description="Filter by campus block (e.g. U-Block, H-Block)"),
    db: AsyncSession = Depends(get_db),
):
    """Returns space utilization: capacity-vs-strength scatter fit, 6x8 period occupancy heatmap, room types, GPU load."""
    return await AnalyticsService.get_space_analytics(db=db, version_id=version_id, block=block)


@router.get("/faculty", response_model=Dict[str, Any])
async def get_faculty_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    cadre: Optional[str] = Query(None, description="Filter by academic cadre"),
    db: AsyncSession = Depends(get_db),
):
    """Returns faculty workload: AICTE cadre caps, daily fatigue histogram, diurnal teaching curve (HC-11), top leaderboard."""
    return await AnalyticsService.get_faculty_analytics(db=db, version_id=version_id, cadre=cadre)


@router.get("/curriculum", response_model=Dict[str, Any])
async def get_curriculum_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    year: Optional[int] = Query(None, description="Filter by student academic year (2, 3, 4)"),
    db: AsyncSession = Depends(get_db),
):
    """Returns curriculum structure: L-T-P treemap, HC-12 section quota compliance, institutional protected locks matrix."""
    return await AnalyticsService.get_curriculum_analytics(db=db, version_id=version_id, year=year)


@router.get("/welfare", response_model=Dict[str, Any])
async def get_welfare_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    db: AsyncSession = Depends(get_db),
):
    """Returns student welfare: cognitive diurnal demand curve, Swiss-cheese idle gaps index, campus transit burden."""
    return await AnalyticsService.get_welfare_analytics(db=db, version_id=version_id)


@router.get("/solver", response_model=Dict[str, Any])
async def get_solver_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    db: AsyncSession = Depends(get_db),
):
    """Returns solver performance: revision clash step-down trajectory, 15 HC + 12 SC radar scores, CP-SAT convergence."""
    return await AnalyticsService.get_solver_analytics(db=db, version_id=version_id)


@router.get("/full", response_model=Dict[str, Any])
async def get_full_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    db: AsyncSession = Depends(get_db),
):
    """Aggregates all 5 analytical domains in a single high-efficiency response payload."""
    overview = await AnalyticsService.get_overview(db=db, version_id=version_id)
    space = await AnalyticsService.get_space_analytics(db=db, version_id=version_id)
    faculty = await AnalyticsService.get_faculty_analytics(db=db, version_id=version_id)
    curriculum = await AnalyticsService.get_curriculum_analytics(db=db, version_id=version_id)
    welfare = await AnalyticsService.get_welfare_analytics(db=db, version_id=version_id)
    solver = await AnalyticsService.get_solver_analytics(db=db, version_id=version_id)

    return {
        "overview": overview,
        "space": space,
        "faculty": faculty,
        "curriculum": curriculum,
        "welfare": welfare,
        "solver": solver,
    }
