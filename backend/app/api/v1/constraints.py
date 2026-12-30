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
    "/catalog",
    response_model=Dict[str, Any],
    summary="Reconciled authoritative rule & policy catalog",
    description="Single authoritative catalog reconciling HC-01..HC-15, SC-01..SC-12, and all 13 academic-policy topics with level, disable policy, and historical alias notes.",
)
async def get_rule_catalog():
    return {
        "hard_constraints": [
            {"code": "HC-01", "level": "integrity", "can_disable": False, "meaning": "No accidental room double-booking", "historical_alias_note": None},
            {"code": "HC-02", "level": "integrity", "can_disable": False, "meaning": "No accidental faculty double-booking", "historical_alias_note": None},
            {"code": "HC-03", "level": "integrity", "can_disable": False, "meaning": "No section/student cohort conflict", "historical_alias_note": None},
            {"code": "HC-04", "level": "academic_hard", "can_disable": False, "meaning": "Exact component-level subject demand", "historical_alias_note": None},
            {"code": "HC-05", "level": "academic_hard", "can_disable": True, "meaning": "Venue capacity meets student strength", "historical_alias_note": None},
            {"code": "HC-06", "level": "academic_hard", "can_disable": True, "meaning": "Room/lab equipment compatibility", "historical_alias_note": None},
            {"code": "HC-07", "level": "academic_hard", "can_disable": False, "meaning": "Break and lunch interval protection", "historical_alias_note": None},
            {"code": "HC-08", "level": "academic_hard", "can_disable": False, "meaning": "Approved practical duration & wall-clock continuity", "historical_alias_note": None},
            {"code": "HC-09", "level": "academic_hard", "can_disable": True, "meaning": "Scoped elective/minors synchronization window", "historical_alias_note": "Historical code paths also referenced faculty daily cap under HC-09; authoritative meaning is scoped elective/minors policy."},
            {"code": "HC-10", "level": "academic_hard", "can_disable": True, "meaning": "Scoped mandatory self-learning window", "historical_alias_note": "Historical code paths varied by cohort; generalized to scoped mandatory activity window."},
            {"code": "HC-11", "level": "academic_hard", "can_disable": True, "meaning": "Role-based availability / morning exclusion", "historical_alias_note": None},
            {"code": "HC-12", "level": "academic_hard", "can_disable": True, "meaning": "Section weekly teaching quota", "historical_alias_note": None},
            {"code": "HC-13", "level": "academic_hard", "can_disable": True, "meaning": "Authorized combined/joint teaching session", "historical_alias_note": "Generalizes legacy TAS topic."},
            {"code": "HC-14", "level": "academic_hard", "can_disable": True, "meaning": "Library activity demand and allowed windows", "historical_alias_note": None},
            {"code": "HC-15", "level": "academic_hard", "can_disable": True, "meaning": "Counselling/mentoring mandatory window", "historical_alias_note": None},
        ],
        "soft_constraints": [
            {"code": "SC-01", "level": "soft", "can_disable": True, "meaning": "Faculty weekly workload balance"},
            {"code": "SC-02", "level": "soft", "can_disable": True, "meaning": "Daily faculty fatigue minimization"},
            {"code": "SC-03", "level": "soft", "can_disable": True, "meaning": "Faculty subject preferences"},
            {"code": "SC-04", "level": "soft", "can_disable": True, "meaning": "Theory session distribution across days"},
            {"code": "SC-05", "level": "soft", "can_disable": True, "meaning": "Room capacity fit & anchor-room stability", "historical_alias_note": "Reconciles historical capacity-matching and home-room references."},
            {"code": "SC-06", "level": "soft", "can_disable": True, "meaning": "Specialized GPU/lab suitability preference"},
            {"code": "SC-07", "level": "soft", "can_disable": True, "meaning": "Campus block locality"},
            {"code": "SC-08", "level": "soft", "can_disable": True, "meaning": "Session diversity / anti-homogenization"},
            {"code": "SC-09", "level": "soft", "can_disable": True, "meaning": "Shift alignment & inter-block transit minimization", "historical_alias_note": "Reconciles historical shift-alignment and transit-cost references."},
            {"code": "SC-10", "level": "soft", "can_disable": True, "meaning": "Tutorial placement preference"},
            {"code": "SC-11", "level": "soft", "can_disable": True, "meaning": "Student timetable compactness"},
            {"code": "SC-12", "level": "soft", "can_disable": True, "meaning": "Quiet-hour preference"},
        ],
        "policy_topics": [
            {"topic": "BELL_TIMES", "generalized_mechanism": "Dynamic working days, period durations, and shift calendars"},
            {"topic": "CREDITS", "generalized_mechanism": "Exact component demand reconciliation"},
            {"topic": "GPU_ROOMS", "generalized_mechanism": "Required resource equipment capabilities"},
            {"topic": "LAB_SPAN", "generalized_mechanism": "Programme-scoped default/max practical duration & continuity"},
            {"topic": "LIBRARY", "generalized_mechanism": "Configurable mandatory activity demand and windows"},
            {"topic": "MINORS", "generalized_mechanism": "Scoped elective synchronization windows"},
            {"topic": "COUNSELLING", "generalized_mechanism": "Configurable mandatory participant activity window"},
            {"topic": "RELIEF", "generalized_mechanism": "Role/cadre/individual faculty workload relief"},
            {"topic": "SAT_P8", "generalized_mechanism": "Configurable blocked calendar windows"},
            {"topic": "TAS", "generalized_mechanism": "Explicit authorized combined cohorts"},
            {"topic": "WEEKLY_QUOTAS", "generalized_mechanism": "Regulation/section weekly teaching period bounds"},
            {"topic": "YEAR3_SL", "generalized_mechanism": "Scoped mandatory activity window by cohort"},
            {"topic": "YEAR4_SL", "generalized_mechanism": "Scoped mandatory activity window by cohort"},
        ],
    }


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
        "or prefer_slot (SOFT) with configured day and period coordinates, or to "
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
