from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.constraint_service import ConstraintService
from app.schemas.constraint import (
    ConstraintCreate, ConstraintUpdate, ConstraintLockToggle, ConstraintResponse, ConstraintSummaryStats
)

constraints_read_router = APIRouter()
constraints_admin_router = APIRouter()


def get_constraint_service(db: AsyncSession = Depends(get_db)) -> ConstraintService:
    return ConstraintService(db)


@constraints_read_router.get(
    "",
    response_model=List[ConstraintResponse],
    summary="List all constraints & rules",
    description="Retrieve list of all hard/soft constraints, time rules, and custom rules with optional filtering."
)
async def list_constraints(
    type_filter: Optional[str] = Query(None, alias="type", description="Filter by HARD or SOFT type"),
    category: Optional[str] = Query(None, description="Filter by category"),
    is_active: Optional[bool] = Query(None, description="Filter by active status"),
    is_locked: Optional[bool] = Query(None, description="Filter by locked status"),
    search: Optional[str] = Query(None, description="Search term for code, name, or description"),
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.list_constraints(
        type_filter=type_filter,
        category=category,
        is_active=is_active,
        is_locked=is_locked,
        search=search
    )


@constraints_read_router.get(
    "/stats",
    response_model=ConstraintSummaryStats,
    summary="Get constraint summary statistics",
    description="Returns aggregate counts for hard, soft, active, locked, and custom constraints."
)
async def get_summary_stats(
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.get_summary_stats()


@constraints_read_router.get(
    "/{code}",
    response_model=ConstraintResponse,
    summary="Get constraint details",
    description="Retrieve single constraint rule by its unique code (e.g. HC-01, SC-01)."
)
async def get_constraint(
    code: str,
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.get_constraint(code)


@constraints_read_router.get(
    "/{code}/impact",
    response_model=Dict[str, Any],
    summary="Get constraint enforcement mode and affected entity counts",
    description="Returns honest enforcement classification and tenant-scoped section/faculty/room counts."
)
async def get_constraint_impact(
    code: str,
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.get_constraint_impact(code)


@constraints_admin_router.put(
    "/{code}",
    response_model=ConstraintResponse,
    summary="Update constraint specifications",
    description="Modify weights, parameters, active status, or description. Enforces lock mechanism unless override_lock=true."
)
async def update_constraint(
    code: str,
    payload: ConstraintUpdate,
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.update_constraint(code, payload)


@constraints_admin_router.post(
    "/{code}/lock",
    response_model=ConstraintResponse,
    summary="Toggle constraint lock status",
    description="Lock or unlock a constraint to protect institutional invariants from unintended edits."
)
async def toggle_lock(
    code: str,
    payload: ConstraintLockToggle,
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.toggle_lock(code, payload)


@constraints_admin_router.post(
    "",
    response_model=ConstraintResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new custom constraint rule",
    description=(
        "Create a department-wide generation rule. Set parameters.kind to ban_slot (HARD) "
        "or prefer_slot (SOFT) with day (MON–SAT) and period (1–8), or to "
        "minimum_room_capacity (HARD) with a positive minimum_capacity."
    ),
)
async def create_custom_constraint(
    payload: ConstraintCreate,
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.create_custom_constraint(payload)


@constraints_admin_router.delete(
    "/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a custom constraint rule",
    description="Delete a user-defined custom constraint. Baseline institutional rules cannot be deleted."
)
async def delete_custom_constraint(
    code: str,
    service: ConstraintService = Depends(get_constraint_service)
):
    await service.delete_custom_constraint(code)
    return None


@constraints_admin_router.post(
    "/reset/baseline",
    response_model=List[ConstraintResponse],
    summary="Reset constraints to institutional baseline",
    description="Restores all 64 baseline constraints to default weights, parameters, and lock states."
)
async def reset_to_baseline(
    service: ConstraintService = Depends(get_constraint_service)
):
    return await service.reset_to_baseline()


router = APIRouter()
router.routes.extend(constraints_read_router.routes)
router.routes.extend(constraints_admin_router.routes)
