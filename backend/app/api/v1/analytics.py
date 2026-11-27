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


def _analytics_tenant_scope(db: AsyncSession) -> str:
    from app.core.tenant_context import current_institution_id
    inst_id = db.info.get("institution_id") or current_institution_id()
    return str(inst_id) if (type(inst_id) is int and inst_id >= 1) else "default"


@router.get("/overview", response_model=Dict[str, Any])
async def get_analytics_overview(
    version_id: Optional[int] = Query(None, description="Timetable Version ID (defaults to current active)"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns executive overview KPIs: enrollment, faculty count, venue count, occupancy rate, clash gate."""
    from app.core.redis_cache import RedisCacheManager
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:overview:{version_id or 'active'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_overview(db=db, version_id=version_id)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/space", response_model=Dict[str, Any])
async def get_space_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    block: Optional[str] = Query(None, description="Filter by campus block (e.g. U-Block, H-Block)"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns space utilization: capacity-vs-strength scatter fit, 6x8 period occupancy heatmap, room types, GPU load."""
    from app.core.redis_cache import RedisCacheManager
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:space:{version_id or 'active'}:{block or 'all'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_space_analytics(db=db, version_id=version_id, block=block)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/faculty", response_model=Dict[str, Any])
async def get_faculty_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    cadre: Optional[str] = Query(None, description="Filter by academic cadre"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns faculty workload: AICTE cadre caps, daily fatigue histogram, diurnal teaching curve (HC-11), top leaderboard."""
    from app.core.redis_cache import RedisCacheManager
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:faculty:{version_id or 'active'}:{cadre or 'all'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_faculty_analytics(db=db, version_id=version_id, cadre=cadre)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/curriculum", response_model=Dict[str, Any])
async def get_curriculum_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    year: Optional[int] = Query(None, description="Filter by student academic year (2, 3, 4)"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns curriculum structure: L-T-P treemap, HC-12 section quota compliance, institutional protected locks matrix."""
    from app.core.redis_cache import RedisCacheManager
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:curriculum:{version_id or 'active'}:{year or 'all'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_curriculum_analytics(db=db, version_id=version_id, year=year)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/welfare", response_model=Dict[str, Any])
async def get_welfare_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns student welfare: cognitive diurnal demand curve, Swiss-cheese idle gaps index, campus transit burden."""
    from app.core.redis_cache import RedisCacheManager
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:welfare:{version_id or 'active'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_welfare_analytics(db=db, version_id=version_id)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/solver", response_model=Dict[str, Any])
async def get_solver_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns solver performance: revision clash step-down trajectory, 15 HC + 12 SC radar scores, CP-SAT convergence."""
    from app.core.redis_cache import RedisCacheManager
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:solver:{version_id or 'active'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_solver_analytics(db=db, version_id=version_id)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/full", response_model=Dict[str, Any])
async def get_full_analytics(
    version_id: Optional[int] = Query(None, description="Timetable Version ID"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Aggregates all 5 analytical domains in a single high-efficiency response payload with Redis L1 caching."""
    from app.core.redis_cache import RedisCacheManager

    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:full:{version_id or 'active'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    overview = await AnalyticsService.get_overview(db=db, version_id=version_id)
    space = await AnalyticsService.get_space_analytics(db=db, version_id=version_id)
    faculty = await AnalyticsService.get_faculty_analytics(db=db, version_id=version_id)
    curriculum = await AnalyticsService.get_curriculum_analytics(db=db, version_id=version_id)
    welfare = await AnalyticsService.get_welfare_analytics(db=db, version_id=version_id)
    solver = await AnalyticsService.get_solver_analytics(db=db, version_id=version_id)

    result = {
        "overview": overview,
        "space": space,
        "faculty": faculty,
        "curriculum": curriculum,
        "welfare": welfare,
        "solver": solver,
    }
    await RedisCacheManager.set_json(cache_key, result, ttl_seconds=60)
    return result
