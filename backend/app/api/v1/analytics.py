"""
FastAPI Analytics Router for VFSTR ACSE Timetable Scheduler.
Serves multi-domain visual analytics, space occupancy heatmaps, AICTE faculty compliance,
and constraint satisfaction metrics.
"""

from datetime import datetime, timezone
import hashlib
import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Dict, Any, Optional
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.timetable import TimetableVersion
from app.models.timetable import TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.analytics_audit_run import AnalyticsAuditRun
from app.models.solver_run import SolverRun
from app.models.room import Room
from app.models.section import Section
from app.models.time_slot import TimeSlot
from app.schemas.analytics import (
    AnalyticsDashboard,
    AnalyticsOverview,
    SpaceAnalytics,
    FacultyAnalytics,
    CurriculumAnalytics,
    WelfareAnalytics,
    SolverAnalytics,
    AnalyticsAuditHistory,
    AnalyticsAuditRunResponse,
    AnalyticsComparisonMetric,
    AnalyticsVersionComparison,
)
from app.services.analytics_service import AnalyticsService
from app.services.validate_service import ValidateService
from app.services.timetable_service import TimetableService
from backend.solver.conflict_checker import ConflictChecker

router = APIRouter()


def _analytics_institution_id(db: AsyncSession) -> int:
    """Resolve a verified tenant or reject before cache lookup and aggregation."""
    from app.core.tenant_context import current_institution_id

    info = getattr(db, "info", None)
    inst_id = info.get("institution_id") if isinstance(info, dict) else None
    if inst_id is None:
        inst_id = current_institution_id()
    if type(inst_id) is not int or inst_id < 1:
        raise HTTPException(status_code=403, detail="Institution scope is required")
    return inst_id


def _analytics_tenant_scope(db: AsyncSession) -> str:
    return str(_analytics_institution_id(db))


async def _validate_version_scope(db: AsyncSession, version_id: int | None) -> None:
    """Reject unknown or foreign versions before cache lookup or aggregation."""
    institution_id = _analytics_institution_id(db)
    if version_id is None:
        return
    visible_id = await db.scalar(
        select(TimetableVersion.id).where(
            TimetableVersion.id == version_id,
            TimetableVersion.institution_id == institution_id,
        )
    )
    if visible_id is None:
        raise HTTPException(status_code=404, detail="Timetable version not found")


def _audit_hard_rule_coverage(matrix: dict[str, Any], *, calendar_supported: bool) -> tuple[dict[str, Any], bool | None]:
    """Summarize actual HC matrix statuses without treating unknown as clean."""
    required = [f"HC-{index:02d}" for index in range(1, 16)]
    matrix_rules = matrix.get("rules", {})
    statuses = {
        code: matrix_rules.get(code, {}).get("status", "NOT_EVALUATED")
        for code in required
    }
    measured = {"PASS", "FAIL", "NOT_APPLICABLE"}
    evaluated = [code for code, status in statuses.items() if status in measured]
    complete = (
        len(evaluated) == len(required)
        and calendar_supported
        and matrix.get("candidate_input_integrity", {}).get("status") == "PASS"
    )
    gate = None
    if complete:
        gate = (
            matrix.get("total_hard_violations") == 0
            and all(status in {"PASS", "NOT_APPLICABLE"} for status in statuses.values())
        )
    return {
        "required": required,
        "evaluated": evaluated,
        "complete": complete,
        "rule_statuses": statuses,
        "calendar_supported": calendar_supported,
    }, gate


def _audit_checker_for_version_calendar(
    version: Optional[TimetableVersion],
    candidate_slots: list[dict[str, Any]],
) -> tuple[ConflictChecker, bool]:
    """Build an audit checker from the immutable version grid when available."""
    snapshot = getattr(version, "period_config_snapshot", None)
    teaching_slots = snapshot.get("teaching_slots") if isinstance(snapshot, dict) else None
    if isinstance(teaching_slots, list) and teaching_slots:
        coordinates = {
            (str(row.get("day") or "").strip().upper()[:3], row.get("period"))
            for row in teaching_slots
            if isinstance(row, dict)
            and row.get("period") is not None
            and not row.get("is_blocked", False)
        }
        operating_days = list(dict.fromkeys(
            str(row.get("day") or "").strip().upper()[:3]
            for row in teaching_slots
            if isinstance(row, dict) and row.get("day")
        ))
        max_period = max(
            (int(period) for _day, period in coordinates if isinstance(period, int) and not isinstance(period, bool)),
            default=0,
        )
        candidate_coordinates_valid = all(
            (str(slot.get("day") or "").strip().upper()[:3], slot.get("period")) in coordinates
            for slot in candidate_slots
        )
        supported = bool(coordinates and operating_days and max_period > 0 and candidate_coordinates_valid)
        return ConflictChecker(
            operating_days=operating_days,
            max_period=max_period or None,
            time_slots=teaching_slots,
            allow_dynamic_calendar=True,
        ), supported

    # Legacy audit snapshots do not carry a version grid. Preserve the old
    # explicit 6x8 gate; never imply that a wider grid was evaluated.
    legacy_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT"}
    supported = all(
        str(slot.get("day", "")).strip().upper()[:3] in legacy_days
        and type(slot.get("period")) is int and 1 <= slot["period"] <= 8
        for slot in candidate_slots
    )
    return ConflictChecker(), supported


@router.get("/overview", response_model=AnalyticsOverview)
async def get_analytics_overview(
    version_id: Optional[int] = Query(None, gt=0, description="Timetable Version ID (defaults to current active)"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns executive overview KPIs: enrollment, faculty count, venue count, occupancy rate, clash gate."""
    from app.core.redis_cache import RedisCacheManager
    await _validate_version_scope(db, version_id)
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:overview:{version_id or 'active'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_overview(db=db, version_id=version_id)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/space", response_model=SpaceAnalytics)
async def get_space_analytics(
    version_id: Optional[int] = Query(None, gt=0, description="Timetable Version ID"),
    block: Optional[str] = Query(None, min_length=1, max_length=100, description="Filter by campus block"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns space utilization: capacity-vs-strength scatter fit, 6x8 period occupancy heatmap, room types, GPU load."""
    from app.core.redis_cache import RedisCacheManager
    await _validate_version_scope(db, version_id)
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:space:{version_id or 'active'}:{block or 'all'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_space_analytics(db=db, version_id=version_id, block=block)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/faculty", response_model=FacultyAnalytics)
async def get_faculty_analytics(
    version_id: Optional[int] = Query(None, gt=0, description="Timetable Version ID"),
    cadre: Optional[str] = Query(None, min_length=1, max_length=100, description="Filter by academic cadre"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns faculty workload: AICTE cadre caps, daily fatigue histogram, diurnal teaching curve (HC-11), top leaderboard."""
    from app.core.redis_cache import RedisCacheManager
    await _validate_version_scope(db, version_id)
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:faculty:{version_id or 'active'}:{cadre or 'all'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_faculty_analytics(db=db, version_id=version_id, cadre=cadre)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/curriculum", response_model=CurriculumAnalytics)
async def get_curriculum_analytics(
    version_id: Optional[int] = Query(None, gt=0, description="Timetable Version ID"),
    year: Optional[int] = Query(None, ge=1, description="Filter by positive institution-configured year level"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns curriculum structure: L-T-P treemap, HC-12 section quota compliance, institutional protected locks matrix."""
    from app.core.redis_cache import RedisCacheManager
    await _validate_version_scope(db, version_id)
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:curriculum:{version_id or 'active'}:{year or 'all'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_curriculum_analytics(db=db, version_id=version_id, year=year)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/welfare", response_model=WelfareAnalytics)
async def get_welfare_analytics(
    version_id: Optional[int] = Query(None, gt=0, description="Timetable Version ID"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns student welfare: cognitive diurnal demand curve, Swiss-cheese idle gaps index, campus transit burden."""
    from app.core.redis_cache import RedisCacheManager
    await _validate_version_scope(db, version_id)
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:welfare:{version_id or 'active'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_welfare_analytics(db=db, version_id=version_id)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/solver", response_model=SolverAnalytics)
async def get_solver_analytics(
    version_id: Optional[int] = Query(None, gt=0, description="Timetable Version ID"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Returns solver performance: revision clash step-down trajectory, 15 HC + 12 SC radar scores, CP-SAT convergence."""
    from app.core.redis_cache import RedisCacheManager
    await _validate_version_scope(db, version_id)
    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:solver:{version_id or 'active'}"
    if not nocache:
        cached = await RedisCacheManager.get_json(cache_key)
        if cached is not None:
            return cached

    data = await AnalyticsService.get_solver_analytics(db=db, version_id=version_id)
    await RedisCacheManager.set_json(cache_key, data, ttl_seconds=60)
    return data


@router.get("/full", response_model=AnalyticsDashboard)
async def get_full_analytics(
    version_id: Optional[int] = Query(None, gt=0, description="Timetable Version ID"),
    nocache: bool = Query(False, description="Bypass Redis cache"),
    db: AsyncSession = Depends(get_db),
):
    """Aggregates all 5 analytical domains in a single high-efficiency response payload with Redis L1 caching."""
    from app.core.redis_cache import RedisCacheManager

    await _validate_version_scope(db, version_id)

    tenant_scope = _analytics_tenant_scope(db)
    cache_key = f"cache:analytics:{tenant_scope}:full:v2:{version_id or 'active'}"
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
        "version_id": overview.get("version_id"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_as_of": None,
        "metric_definition_version": "analytics-metrics-2026-11-29-v1",
        "domain_status": {
            "overview": "PARTIAL" if overview.get("clash_audit_status") not in {"COMPLETE", "AUDIT_COMPLETE"} else "MEASURED",
            "space": (
                "NOT_MEASURED"
                if space.get("available_venues", 0) <= 0
                else "PARTIAL"
                if space.get("room_assignment_coverage", {}).get("status") != "MEASURED"
                else "MEASURED"
            ),
            "faculty": "PARTIAL" if faculty.get("faculty_assignment_coverage", {}).get("unassigned_teaching_entries", 0) else "MEASURED",
            "curriculum": "PARTIAL" if any(row.get("target_quota") is None for row in curriculum.get("section_quota_tracker", [])) else "MEASURED",
            "welfare": "PARTIAL",
            "solver": "PARTIAL",
        },
        "overview": overview,
        "space": space,
        "faculty": faculty,
        "curriculum": curriculum,
        "welfare": welfare,
        "solver": solver,
    }
    effective_version_id = overview.get("version_id")
    if effective_version_id is not None:
        source_as_of = await db.scalar(
            select(func.max(TimetableEntry.updated_at)).where(
                TimetableEntry.timetable_version_id == effective_version_id,
                TimetableEntry.institution_id == (AnalyticsService._tenant_id(db) or 0),
            )
        )
        result["source_as_of"] = source_as_of.isoformat() if source_as_of else None
    await RedisCacheManager.set_json(cache_key, result, ttl_seconds=60)
    return result


def _audit_response(row: AnalyticsAuditRun) -> dict[str, Any]:
    return {
        "audit_run_key": row.audit_run_key,
        "timetable_version_id": row.timetable_version_id,
        "status": row.status,
        "checker_name": row.checker_name,
        "checker_version": row.checker_version,
        "policy_sha256": row.policy_sha256,
        "source_sha256": row.source_sha256,
        "evidence_sha256": row.evidence_sha256,
        "rule_coverage": row.rule_coverage,
        "summary": row.summary,
        "started_at": row.started_at.isoformat(),
        "completed_at": row.completed_at.isoformat(),
    }


@router.post("/audit-runs/{version_id}", response_model=AnalyticsAuditRunResponse, status_code=201)
async def create_analytics_audit_run(version_id: int, db: AsyncSession = Depends(get_db)):
    """Persist a reproducible validation snapshot; partial rule coverage never passes the zero-clash gate."""
    await _validate_version_scope(db, version_id)
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        from app.core.tenant_context import current_institution_id
        institution_id = current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=403, detail="Institution scope is required")

    started_at = datetime.now(timezone.utc)
    entries_result = await db.execute(
        select(TimetableEntry).where(
            TimetableEntry.institution_id == institution_id,
            TimetableEntry.timetable_version_id == version_id,
        ).order_by(TimetableEntry.id.asc())
    )
    entries = entries_result.scalars().all()
    assignment_result = await db.execute(
        select(TimetableEntryFaculty.timetable_entry_id, TimetableEntryFaculty.faculty_id, TimetableEntryFaculty.role_type)
        .where(
            TimetableEntryFaculty.institution_id == institution_id,
            TimetableEntryFaculty.timetable_entry_id.in_([entry.id for entry in entries] or [-1]),
        )
        .order_by(TimetableEntryFaculty.timetable_entry_id, TimetableEntryFaculty.faculty_id)
    )
    assignments = [list(row) for row in assignment_result.all()]
    selected_version_row = await db.scalar(
        select(TimetableVersion).where(
            TimetableVersion.id == version_id,
            TimetableVersion.institution_id == institution_id,
        )
    )
    section_ids = sorted({int(entry.section_id) for entry in entries})
    room_ids = sorted({int(entry.room_id) for entry in entries if entry.room_id is not None})
    slot_ids = sorted({int(entry.time_slot_id) for entry in entries})
    sections = (await db.execute(
        select(Section.id, Section.strength, Section.year_level)
        .where(Section.institution_id == institution_id, Section.id.in_(section_ids or [-1]))
        .order_by(Section.id)
    )).all()
    rooms = (await db.execute(
        select(Room.id, Room.capacity, Room.room_type, Room.is_available, Room.gpu_capable, Room.block)
        .where(Room.institution_id == institution_id, Room.id.in_(room_ids or [-1]))
        .order_by(Room.id)
    )).all()
    slots = (await db.execute(
        select(TimeSlot.id, TimeSlot.day, TimeSlot.period, TimeSlot.is_blocked, TimeSlot.start_time, TimeSlot.end_time)
        .where(TimeSlot.institution_id == institution_id, TimeSlot.id.in_(slot_ids or [-1]))
        .order_by(TimeSlot.id)
    )).all()
    source_snapshot = {
        "entries": [{
            "id": row.id, "section_id": row.section_id, "subject_id": row.subject_id,
            "room_id": row.room_id, "time_slot_id": row.time_slot_id,
            "faculty_ids": row.faculty_ids, "entry_type": row.entry_type,
            "span_periods": row.span_periods, "is_global_sync": row.is_global_sync,
        } for row in entries],
        "normalized_faculty_assignments": assignments,
        "sections": [list(row) for row in sections],
        "rooms": [list(row) for row in rooms],
        "time_slots": [list(row) for row in slots],
        "version_policy_snapshot": {
            "period_config": selected_version_row.period_config_snapshot if selected_version_row else None,
            "constraint_config": selected_version_row.constraint_config_snapshot if selected_version_row else None,
        },
    }
    canonical_source = json.dumps(source_snapshot, sort_keys=True, separators=(",", ":"), default=str)
    source_sha256 = hashlib.sha256(canonical_source.encode("utf-8")).hexdigest()
    required_rules = [f"HC-{index:02d}" for index in range(1, 16)]
    rule_statuses: dict[str, str] = {}
    audit_rule_coverage: dict[str, Any] = {
        "required": required_rules,
        "evaluated": [],
        "complete": False,
        "rule_statuses": {},
        "calendar_supported": False,
    }
    calendar_supported = False
    policy_sha256 = hashlib.sha256(b"analytics-audit-evaluation-not-started").hexdigest()
    try:
        timetable = await TimetableService.get_version_timetable(
            db, version_id=version_id, section_name="ALL", bypass_cache=True,
        )
        candidate_slots = timetable.get("entries", [])
        checker_context = {}
        if timetable.get("rooms_deferred") is not None:
            checker_context["rooms_deferred"] = bool(timetable["rooms_deferred"])
        if timetable.get("combined_groups"):
            checker_context["verified_solver_combined_groups"] = timetable["combined_groups"]
        checker, calendar_supported = _audit_checker_for_version_calendar(
            selected_version_row,
            candidate_slots,
        )
        matrix = checker.generate_constraint_satisfaction_matrix(
            [
                {**slot, "subject_type": slot.get("subject_type") or slot.get("type") or slot.get("entry_type") or "L"}
                for slot in candidate_slots
            ],
            context=checker_context or None,
        )
        audit_rule_coverage, zero_clash_gate = _audit_hard_rule_coverage(
            matrix, calendar_supported=calendar_supported,
        )
        rule_statuses = audit_rule_coverage["rule_statuses"]
        coverage_complete = audit_rule_coverage["complete"]
        evaluated_rules = audit_rule_coverage["evaluated"]
        matrix_rules = matrix.get("rules", {})
        policy_snapshot = {
            "checker": "ConflictChecker.generate_constraint_satisfaction_matrix",
            "checker_version_source": "backend/solver/conflict_checker.py",
            "required_hard_rules": required_rules,
            "rule_statuses": rule_statuses,
            "calendar_supported": calendar_supported,
            "candidate_input_integrity": matrix.get("candidate_input_integrity", {}),
            "rule_evidence": {
                code: {
                    "evaluated_items_count": matrix_rules.get(code, {}).get("evaluated_items_count", 0),
                    "violations_count": matrix_rules.get(code, {}).get("violations_count", 0),
                    "evidence": matrix_rules.get(code, {}).get("evidence", ""),
                }
                for code in required_rules
            },
        }
        policy_sha256 = hashlib.sha256(
            json.dumps(policy_snapshot, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        ).hexdigest()
        report = await ValidateService.validate_timetable(db=db, version_id=version_id)
        hard_violations = matrix.get("total_hard_violations")
        summary = {
            "entry_count": len(entries),
            "hard_violations": hard_violations,
            "room_clashes": report.get("room_clashes"),
            "faculty_clashes": report.get("faculty_clashes"),
            "validator_status": report.get("status"),
            "hard_rules_summary": matrix.get("hard_rules_summary", {}),
            "candidate_input_integrity": matrix.get("candidate_input_integrity", {}),
            "calendar_supported": calendar_supported,
            "zero_clash_gate": zero_clash_gate,
        }
        status = "complete" if coverage_complete else "partial"
    except Exception as exc:
        status = "failed"
        summary = {"entry_count": len(entries), "zero_clash_gate": None}
        failure_reason = type(exc).__name__
    else:
        failure_reason = None

    completed_at = datetime.now(timezone.utc)
    try:
        from backend.solver import conflict_checker as conflict_checker_module
        checker_source = Path(conflict_checker_module.__file__).read_bytes()
        checker_version = f"source-sha256:{hashlib.sha256(checker_source).hexdigest()[:24]}"
    except (ImportError, OSError, AttributeError):
        checker_version = "runtime-version-unavailable"
    evidence_payload = {
        "audit_run_key": str(uuid.uuid4()),
        "version_id": version_id,
        "status": status,
        "checker_version": checker_version,
        "policy_sha256": policy_sha256,
        "source_sha256": source_sha256,
        "summary": summary,
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
    }
    run_key = evidence_payload["audit_run_key"]
    evidence_sha256 = hashlib.sha256(
        json.dumps(evidence_payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()
    row = AnalyticsAuditRun(
        institution_id=institution_id,
        timetable_version_id=version_id,
        audit_run_key=run_key,
        status=status,
        checker_name="ConflictChecker",
        checker_version=checker_version,
        policy_sha256=policy_sha256,
        source_sha256=source_sha256,
        evidence_sha256=evidence_sha256,
        rule_coverage={
            **audit_rule_coverage,
            "complete": status == "complete" and audit_rule_coverage["complete"],
        },
        summary=summary,
        started_at=started_at,
        completed_at=completed_at,
        failure_reason=failure_reason,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _audit_response(row)


@router.get("/audit-runs/{version_id}", response_model=AnalyticsAuditHistory)
async def get_analytics_audit_history(version_id: int, db: AsyncSession = Depends(get_db)):
    await _validate_version_scope(db, version_id)
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        from app.core.tenant_context import current_institution_id
        institution_id = current_institution_id()
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=403, detail="Institution scope is required")
    result = await db.execute(
        select(AnalyticsAuditRun).where(
            AnalyticsAuditRun.institution_id == institution_id,
            AnalyticsAuditRun.timetable_version_id == version_id,
        ).order_by(AnalyticsAuditRun.created_at.desc(), AnalyticsAuditRun.id.desc()).limit(20)
    )
    rows = result.scalars().all()
    runs = [_audit_response(row) for row in rows]
    return {"latest": runs[0] if runs else None, "runs": runs}


@router.get("/compare", response_model=AnalyticsVersionComparison)
async def compare_analytics_versions(
    baseline_version_id: int = Query(..., gt=0),
    candidate_version_id: int = Query(..., gt=0),
    db: AsyncSession = Depends(get_db),
):
    if baseline_version_id == candidate_version_id:
        raise HTTPException(status_code=422, detail="Choose two different timetable versions")
    await _validate_version_scope(db, baseline_version_id)
    await _validate_version_scope(db, candidate_version_id)
    versions_result = await db.execute(
        select(TimetableVersion).where(TimetableVersion.id.in_([baseline_version_id, candidate_version_id]))
    )
    versions = {int(row.id): row for row in versions_result.scalars().all()}
    baseline = await AnalyticsService.get_overview(db=db, version_id=baseline_version_id)
    candidate = await AnalyticsService.get_overview(db=db, version_id=candidate_version_id)
    baseline_space = await AnalyticsService.get_space_analytics(db=db, version_id=baseline_version_id)
    candidate_space = await AnalyticsService.get_space_analytics(db=db, version_id=candidate_version_id)
    baseline_faculty = await AnalyticsService.get_faculty_analytics(db=db, version_id=baseline_version_id)
    candidate_faculty = await AnalyticsService.get_faculty_analytics(db=db, version_id=candidate_version_id)
    baseline_solver = await AnalyticsService.get_solver_analytics(db=db, version_id=baseline_version_id)
    candidate_solver = await AnalyticsService.get_solver_analytics(db=db, version_id=candidate_version_id)

    baseline_version = versions[baseline_version_id]
    candidate_version = versions[candidate_version_id]
    academic_year_status = (
        "same" if baseline_version.academic_year_id == candidate_version.academic_year_id else "different"
    )
    solver_run_ids = [baseline_version.solver_run_id, candidate_version.solver_run_id]
    solver_runs = {}
    if all(run_id is not None for run_id in solver_run_ids):
        run_result = await db.execute(
            select(SolverRun).where(
                SolverRun.institution_id == baseline_version.institution_id,
                SolverRun.id.in_(solver_run_ids),
            )
        )
        solver_runs = {run.id: run for run in run_result.scalars().all()}
    baseline_run = solver_runs.get(baseline_version.solver_run_id)
    candidate_run = solver_runs.get(candidate_version.solver_run_id)
    if baseline_run is None or candidate_run is None:
        solver_algorithm_status = "unknown"
    else:
        solver_algorithm_status = "same" if baseline_run.algorithm == candidate_run.algorithm else "different"

    def solver_config(run: SolverRun | None) -> str | None:
        if run is None or run.config is None:
            return None
        return json.dumps(run.config, sort_keys=True, separators=(",", ":"), default=str)

    baseline_solver_config = solver_config(baseline_run)
    candidate_solver_config = solver_config(candidate_run)
    solver_parameters_status = (
        "unknown" if baseline_solver_config is None or candidate_solver_config is None
        else "same" if baseline_solver_config == candidate_solver_config
        else "different"
    )

    policy_fields = ("period_config_snapshot", "constraint_config_snapshot", "session_contract_snapshot")

    def policy_snapshot(version: TimetableVersion) -> str | None:
        values = [getattr(version, field, None) for field in policy_fields]
        if any(value is None for value in values):
            return None
        return json.dumps(values, sort_keys=True, separators=(",", ":"), default=str)

    baseline_policy = policy_snapshot(baseline_version)
    candidate_policy = policy_snapshot(candidate_version)
    policy_status = (
        "unknown" if baseline_policy is None or candidate_policy is None
        else "same" if baseline_policy == candidate_policy
        else "different"
    )

    def metric(before: Any, after: Any, *, reason: str | None = None) -> dict[str, Any]:
        if before is None or after is None:
            return {
                "baseline": before, "candidate": after, "delta": None,
                "status": "not_measured", "reason": reason or "A value was not recorded for both versions.",
            }
        return {"baseline": before, "candidate": after, "delta": after - before, "status": "comparable", "reason": reason}

    def solver_sample(solver: dict[str, Any], metric_name: str) -> float | None:
        samples = solver.get("solver_convergence") or []
        if not samples:
            return None
        key = "integer_objective" if metric_name == "objective" else "best_lp_bound"
        value = samples[-1].get(key)
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    def compare_solver_metric(metric_name: str) -> dict[str, Any]:
        before = solver_sample(baseline_solver, metric_name)
        after = solver_sample(candidate_solver, metric_name)
        if before is None or after is None:
            return metric(before, after, reason="Persisted CP-SAT objective and bound samples are required for both versions.")
        if academic_year_status != "same":
            return {"baseline": before, "candidate": after, "delta": None, "status": "not_comparable", "reason": "The versions belong to different academic years."}
        if policy_status != "same":
            explanation = "Version policy snapshots are incomplete." if policy_status == "unknown" else "Version policy snapshots differ."
            return {"baseline": before, "candidate": after, "delta": None, "status": "not_comparable", "reason": explanation}
        if solver_algorithm_status != "same":
            return {"baseline": before, "candidate": after, "delta": None, "status": "not_comparable", "reason": "Solver algorithms are not confirmed to match."}
        if solver_parameters_status != "same":
            reason = "Solver parameters are not recorded for both runs." if solver_parameters_status == "unknown" else "Solver parameters differ."
            return {"baseline": before, "candidate": after, "delta": None, "status": "not_comparable", "reason": reason}
        return metric(before, after)

    metrics = {
        "scheduled_slots": metric(baseline.get("scheduled_slots"), candidate.get("scheduled_slots")),
        "occupancy_rate": metric(baseline.get("occupancy_rate"), candidate.get("occupancy_rate")),
        "recorded_clashes": metric(baseline.get("total_clashes"), candidate.get("total_clashes")),
        "room_capacity_shortfalls": metric(
            sum(1 for point in baseline_space.get("scatter_fit", []) if point.get("fit_status") == "capacity_shortfall"),
            sum(1 for point in candidate_space.get("scatter_fit", []) if point.get("fit_status") == "capacity_shortfall"),
        ),
        "faculty_assignment_coverage": metric(
            baseline_faculty.get("faculty_assignment_coverage", {}).get("normalized_assignment_entries"),
            candidate_faculty.get("faculty_assignment_coverage", {}).get("normalized_assignment_entries"),
        ),
        "aicte_compliance_rate": metric(baseline.get("aicte_compliance_rate"), candidate.get("aicte_compliance_rate")),
        "solver_objective": compare_solver_metric("objective"),
        "solver_best_bound": compare_solver_metric("bound"),
    }
    # Clash totals are not comparable as independent audit outcomes unless both versions
    # have complete audit coverage. Preserve the raw counts but make the caveat explicit.
    if baseline.get("clash_audit_status") not in {"COMPLETE", "AUDIT_COMPLETE"} or candidate.get("clash_audit_status") not in {"COMPLETE", "AUDIT_COMPLETE"}:
        metrics["recorded_clashes"]["status"] = "not_comparable"
        metrics["recorded_clashes"]["reason"] = "Complete audit coverage is required for both versions."
    return {
        "baseline_version_id": baseline_version_id,
        "baseline_version_label": versions[baseline_version_id].version_label,
        "candidate_version_id": candidate_version_id,
        "candidate_version_label": versions[candidate_version_id].version_label,
        "metrics": metrics,
        "context": {
            "academic_year": academic_year_status,
            "policy": policy_status,
            "solver_algorithm": solver_algorithm_status,
            "solver_parameters": solver_parameters_status,
            "master_data_basis": "current_shared_tenant_snapshot",
        },
        "comparison_status": "partial" if any(item["status"] != "comparable" for item in metrics.values()) else "comparable",
    }
