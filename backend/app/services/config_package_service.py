"""Portable institutional configuration package service & effective-config preview.

Schema v2.1.0 (backward-compatible reader for 1.0.0, 2.0.0, and 2.1.0).
Covers:
- institution_profile, campuses, buildings, departments, programs, branches,
  academic_years, academic_regulations (default + max lab block), shifts (exported & imported!),
  time_slots (multi-shift `(day, period, shift_code)`), subjects,
  constraint_definitions (declarative only; never unlocks integrity rules),
  combined_cohorts, plus dry-run import preview and per-section effective-config resolution.
Security:
- Explicit field allowlists + defense-in-depth forbidden-key scanning.
- Imported packages NEVER mutate quotas or platform privileges.
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


def _decode_json_params(raw: Any) -> Dict[str, Any]:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return dict(raw)
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            return dict(parsed) if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _encode_json_params(raw: Any) -> Optional[str]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, str):
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("constraint_definitions.parameters must be a JSON object")
        return json.dumps(parsed, sort_keys=True)
    if isinstance(raw, dict):
        return json.dumps(raw, sort_keys=True)
    raise ValueError("constraint_definitions.parameters must be a JSON object")

CONFIG_PACKAGE_SCHEMA_VERSION = "2.2.0"
SUPPORTED_SCHEMA_VERSIONS: Set[str] = {"1.0.0", "2.0.0", "2.1.0", "2.2.0"}
INTEGRITY_CONSTRAINT_CODES: Set[str] = {"HC-01", "HC-02", "HC-03"}

FORBIDDEN_PACKAGE_KEYS: Set[str] = {
    "password", "password_hash", "passwd", "secret", "secret_key", "api_key",
    "access_token", "refresh_token", "hmac_key", "token", "private_key",
    "email", "phone", "mobile", "users", "students", "student_records", "credentials",
}

ALLOWED_TOP_LEVEL_KEYS: Set[str] = {
    "schema_version", "package_type", "exported_at", "contains_pii_or_secrets",
    "institution_profile", "campuses", "buildings", "departments", "programs", "branches",
    "academic_years", "academic_regulations", "shifts", "time_slots", "subjects",
    "constraint_definitions", "combined_cohorts", "activity_definitions", "quotas",
}
ALLOWED_ENTITY_FIELDS: Dict[str, Set[str]] = {
    "institution_profile": {
        "country", "timezone", "academic_year_start_month", "working_days",
        "daily_periods", "period_duration_minutes", "morning_start", "lunch_start", "lunch_end",
    },
    "campuses": {"code", "name", "timezone", "address", "is_default", "is_active"},
    "buildings": {"campus_code", "code", "name", "floors_count", "is_active"},
    "departments": {"code", "name"},
    "programs": {"code", "name", "dept_code", "degree_level", "duration_years"},
    "branches": {"code", "name", "dept_code"},
    "academic_years": {"year", "semester", "label", "is_current"},
    "academic_regulations": {
        "code", "name", "program_code", "min_weekly_periods", "max_weekly_periods",
        "default_lab_block_size", "max_lab_block_size", "is_active",
    },
    "shifts": {
        "code", "name", "start_time", "end_time", "expected_working_days",
        "expected_periods_by_day", "is_default", "is_active",
    },
    "time_slots": {"day", "period", "start_time", "end_time", "is_blocked", "shift_code"},
    "subjects": {
        "code", "full_name", "dept_code", "lecture_hours", "tutorial_hours",
        "lab_hours", "is_lab", "gpu_required", "slot_type", "requires_consecutive",
    },
    "constraint_definitions": {
        "code", "name", "type", "category", "default_weight", "weight",
        "is_active", "is_locked", "is_custom", "description", "parameters",
    },
    "combined_cohorts": {
        "code", "primary_section_name", "secondary_section_names",
        "subject_code", "subject_name", "designated_room_code", "room_capacity_needed", "is_active",
    },
    "activity_definitions": {
        "code", "name", "requires_faculty", "requires_room", "requires_equipment",
        "consecutive_periods", "allow_split_sessions", "counts_towards_workload",
        "counts_towards_student_demand", "allows_combined_cohorts", "requires_approval",
    },
}


async def load_faculty_exempt_activity_codes(
    db: AsyncSession,
    institution_id: Optional[int],
) -> frozenset[str]:
    """Load tenant-configured activity codes marked ``requires_faculty=False``.

    Reads the existing ``custom_activity_definitions`` system setting so no
    institution-specific slot types are hardcoded in source logic.
    """
    if not isinstance(institution_id, int) or institution_id < 1:
        return frozenset()
    from app.models.system_setting import SystemSetting

    rows = (
        await db.execute(
            select(SystemSetting.value).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "custom_activity_definitions",
            )
        )
    ).scalars().all()
    raw = rows[0] if rows else None
    if not isinstance(raw, list):
        return frozenset()
    exempt = {
        str(item.get("code") or "").strip().upper().replace(" ", "_")
        for item in raw
        if isinstance(item, dict)
        and item.get("requires_faculty") is False
        and str(item.get("code") or "").strip()
    }
    return frozenset(exempt)


def validate_activity_definitions(items: Any) -> List[Dict[str, Any]]:
    """Single authoritative validator for declarative custom activity definitions."""
    from pydantic import BaseModel, ConfigDict, Field

    class _ActivityDef(BaseModel):
        model_config = ConfigDict(extra="forbid")
        code: str = Field(..., min_length=1, max_length=32)
        name: str = Field(..., min_length=1, max_length=120)
        requires_faculty: bool = True
        requires_room: bool = True
        requires_equipment: bool = False
        consecutive_periods: int = Field(default=1, ge=1, le=12)
        allow_split_sessions: bool = False
        counts_towards_workload: bool = True
        counts_towards_student_demand: bool = True
        allows_combined_cohorts: bool = False
        requires_approval: bool = False

    if not isinstance(items, list):
        raise ValueError("activity_definitions must be a list of objects.")
    validated: List[Dict[str, Any]] = []
    seen_codes: Set[str] = set()
    for item in items:
        obj = _ActivityDef.model_validate(item)
        ck = obj.code.strip().upper()
        if ck in seen_codes:
            raise ValueError(f"Duplicate activity code '{ck}'.")
        seen_codes.add(ck)
        d = obj.model_dump()
        d["code"] = ck
        validated.append(d)
    return validated


def _find_forbidden_keys(obj: Any, path: str = "$") -> List[str]:
    hits: List[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).strip().lower()
            child = f"{path}.{k}"
            if kl in FORBIDDEN_PACKAGE_KEYS:
                hits.append(child)
            hits.extend(_find_forbidden_keys(v, child))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            hits.extend(_find_forbidden_keys(item, f"{path}[{i}]"))
    return hits


def _fmt_time(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, dt.time):
        return val.strftime("%H:%M:%S")
    return str(val)


def _parse_time(val: Any) -> Optional[dt.time]:
    if val is None or val == "":
        return None
    if isinstance(val, dt.time):
        return val
    parts = [int(p) for p in str(val).strip().split(":")]
    while len(parts) < 3:
        parts.append(0)
    return dt.time(parts[0], parts[1], parts[2])


def _max_continuous_wall_clock_runs(slot_rows: List[Tuple[str, Optional[int], bool, str, Any, Any]]) -> Dict[str, int]:
    grouped: Dict[Tuple[str, str], List[Tuple[int, Any, Any]]] = {}
    for day, period, is_blocked, shift_code, s_time, e_time in slot_rows:
        if is_blocked or period is None:
            continue
        grouped.setdefault((day, shift_code), []).append((period, s_time, e_time))
    by_shift: Dict[str, int] = {}
    overall = 0
    for (_day, s_code), entries in grouped.items():
        uniq: Dict[int, Tuple[int, Any, Any]] = {}
        for p, st, et in entries:
            uniq[p] = (p, st, et)
        cur = 0
        prev_p = None
        prev_end = None
        best = 0
        for p in sorted(uniq):
            _, st, et = uniq[p]
            period_adj = prev_p is not None and p == prev_p + 1
            time_adj = (prev_end == st) if (prev_end is not None and st is not None) else True
            cur = cur + 1 if (period_adj and time_adj) else 1
            best = max(best, cur)
            prev_p = p
            prev_end = et
        key = s_code or "DEFAULT"
        by_shift[key] = max(by_shift.get(key, 0), best)
        overall = max(overall, best)
    by_shift["OVERALL_MAX"] = overall
    return by_shift


async def build_effective_config_report(db: AsyncSession, institution_id: int) -> Dict[str, Any]:
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.campus import AcademicRegulation, Building, CalendarShift, Campus, Program
    from app.models.combined_cohort import CombinedCohort
    from app.models.constraint_definition import ConstraintDefinition
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.institution import Institution
    from app.models.room import Room
    from app.models.section import Section
    from app.models.section_subject import SectionSubject
    from app.models.subject import Subject
    from app.models.system_setting import SystemSetting
    from app.models.time_slot import TimeSlot
    from app.services.solver_calendar_inputs import SOLVER_DAY_ORDER

    inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
    if inst is None:
        raise ValueError(f"Institution {institution_id} not found")

    async def _count(model) -> int:
        val = (await db.execute(select(func.count()).select_from(model).where(model.institution_id == institution_id))).scalar()
        return int(val or 0)

    counts = {
        "campuses": await _count(Campus),
        "buildings": await _count(Building),
        "departments": await _count(Department),
        "programs": await _count(Program),
        "branches": await _count(Branch),
        "academic_years": await _count(AcademicYear),
        "academic_regulations": await _count(AcademicRegulation),
        "calendar_shifts": await _count(CalendarShift),
        "time_slots": await _count(TimeSlot),
        "sections": await _count(Section),
        "rooms": await _count(Room),
        "faculty": await _count(Faculty),
        "subjects": await _count(Subject),
        "section_subjects": await _count(SectionSubject),
        "combined_cohorts": await _count(CombinedCohort),
        "constraint_definitions": await _count(ConstraintDefinition),
    }

    has_shift_col = hasattr(TimeSlot, "shift_code")
    cols = [TimeSlot.day, TimeSlot.period, TimeSlot.is_blocked, TimeSlot.start_time, TimeSlot.end_time]
    if has_shift_col:
        cols.append(TimeSlot.shift_code)
    ts_rows = (await db.execute(select(*cols).where(TimeSlot.institution_id == institution_id))).all()
    normalized_slots = [
        (
            str(r[0] or "").strip().upper(),
            int(r[1]) if r[1] is not None else None,
            bool(r[2]),
            str(r[5] or "").strip().upper() if has_shift_col and len(r) > 5 and r[5] is not None else "",
            r[3],
            r[4],
        )
        for r in ts_rows
    ]
    blocked_count = sum(1 for _, _, blk, _, _, _ in normalized_slots if blk)
    available_count = sum(1 for _, p, blk, _, _, _ in normalized_slots if not blk and p is not None)
    max_runs = _max_continuous_wall_clock_runs(normalized_slots)

    working_days = [str(d).strip().upper() for d in (inst.working_days or [])]
    unsupported_legacy_days = [d for d in working_days if d not in SOLVER_DAY_ORDER]
    daily_periods = int(inst.daily_periods or 0)
    legacy_cpsat_compatible = bool(working_days) and not unsupported_legacy_days and 1 <= daily_periods <= 8

    prog_rows = (await db.execute(select(Program.id, Program.code, Program.name).where(Program.institution_id == institution_id))).all()
    prog_map = {int(r[0]): (str(r[1]), str(r[2])) for r in prog_rows}
    reg_rows = (
        await db.execute(
            select(
                AcademicRegulation.id, AcademicRegulation.code, AcademicRegulation.name,
                AcademicRegulation.program_id, AcademicRegulation.default_lab_block_size,
                AcademicRegulation.max_lab_block_size, AcademicRegulation.is_active,
            ).where(AcademicRegulation.institution_id == institution_id)
        )
    ).all()
    regulations_provenance = [
        {
            "regulation_id": int(r[0]),
            "code": r[1],
            "name": r[2],
            "scope": f"program:{prog_map[int(r[3])][0]}" if r[3] is not None and int(r[3]) in prog_map else "institution_default",
            "default_block_size": int(r[4]) if r[4] is not None else None,
            "max_block_size": int(r[5]) if r[5] is not None else (int(r[4]) if r[4] is not None else None),
            "technical_ceiling": 12,
            "is_active": bool(r[6]),
            "source": f"academic_regulations:{int(r[0])}",
        }
        for r in reg_rows
    ]

    active_regs = [r for r in regulations_provenance if r["is_active"] and r["max_block_size"]]
    scope_policies: Dict[str, Set[Tuple[Optional[int], Optional[int]]]] = {}
    for r in active_regs:
        scope_policies.setdefault(r["scope"], set()).add((r["default_block_size"], r["max_block_size"]))
    conflicting_scopes = sorted(sc for sc, vals in scope_policies.items() if len(vals) > 1)

    quota_row = (
        await db.execute(
            select(SystemSetting.value).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "institution_quotas",
            )
        )
    ).scalar_one_or_none()
    activity_defs_row = (
        await db.execute(
            select(SystemSetting.value).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "custom_activity_definitions",
            )
        )
    ).scalar_one_or_none()
    onboarding_draft_row = (
        await db.execute(
            select(SystemSetting.value).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "institution_onboarding_draft",
            )
        )
    ).scalar_one_or_none()
    activity_defs = list(activity_defs_row) if isinstance(activity_defs_row, list) else []
    counts["activity_definitions"] = len(activity_defs)

    checks = {
        "institution_calendar": {
            "mandatory": True,
            "ok": bool(working_days) and daily_periods >= 1 and bool(inst.timezone),
            "source": "institutions",
        },
        "time_slots": {
            "mandatory": True,
            "ok": available_count > 0,
            "available_count": available_count,
            "blocked_count": blocked_count,
            "source": "time_slots",
        },
        "practical_policy_regulation": {
            "mandatory": True,
            "ok": len(active_regs) > 0 and not conflicting_scopes,
            "active_count": len(active_regs),
            "conflicting_scopes": conflicting_scopes,
            "source": "academic_regulations",
        },
        "academic_hierarchy": {
            "mandatory": True,
            "ok": counts["departments"] > 0 and counts["branches"] > 0 and counts["academic_years"] > 0 and counts["sections"] > 0,
            "source": "departments/branches/academic_years/sections",
        },
        "resources_and_faculty": {
            "mandatory": True,
            "ok": counts["rooms"] > 0 and counts["faculty"] > 0,
            "source": "rooms/faculty",
        },
        "curriculum_and_demand": {
            "mandatory": True,
            "ok": counts["subjects"] > 0 and counts["section_subjects"] > 0,
            "source": "subjects/section_subjects",
        },
    }
    missing = [name for name, info in checks.items() if info["mandatory"] and not info["ok"]]

    return {
        "institution_id": int(inst.id),
        "short_name": inst.short_name,
        "name": inst.name,
        "is_active": bool(inst.is_active),
        "calendar": {
            "working_days": working_days,
            "daily_periods": daily_periods,
            "period_duration_minutes": int(inst.period_duration_minutes or 0) or None,
            "timezone": inst.timezone,
            "morning_start": _fmt_time(inst.morning_start),
            "lunch_start": _fmt_time(inst.lunch_start),
            "lunch_end": _fmt_time(inst.lunch_end),
            "time_slot_count": len(normalized_slots),
            "blocked_slot_count": blocked_count,
            "max_continuous_non_blocked_runs": max_runs,
        },
        "solver_capabilities": {
            "dynamic_calendar_supported": True,
            "legacy_six_day_eight_period_compatible": legacy_cpsat_compatible,
            "unsupported_legacy_weekdays": unsupported_legacy_days,
            "exceeds_legacy_8_period_limit": daily_periods > 8,
            "technical_max_practical_block_size": 12,
        },
        "practical_policies": regulations_provenance,
        "conflicting_regulation_scopes": conflicting_scopes,
        "activity_definitions": activity_defs,
        "quotas": quota_row if isinstance(quota_row, dict) else {},
        "entity_counts": counts,
        "onboarding_completeness": {
            "checks": checks,
            "missing_mandatory": missing,
            "onboarding_draft_present": isinstance(onboarding_draft_row, dict) and bool(onboarding_draft_row),
            "ready_for_generation": len(missing) == 0,
        },
    }


async def build_section_effective_config(
    db: AsyncSession,
    institution_id: int,
    section_id: int,
) -> Dict[str, Any]:
    """Return effective configuration & practical-policy provenance for one section."""
    from app.models.campus import SectionProfile
    from app.models.section import Section
    from app.services.configure_service import ConfigureService

    sec = (
        await db.execute(
            select(Section).where(Section.institution_id == institution_id, Section.id == section_id)
        )
    ).scalar_one_or_none()
    if sec is None:
        raise ValueError(f"Section {section_id} not found in institution {institution_id}")

    prof = (
        await db.execute(
            select(SectionProfile).where(
                SectionProfile.institution_id == institution_id,
                SectionProfile.section_id == section_id,
            )
        )
    ).scalar_one_or_none()

    db.info["institution_id"] = int(institution_id)
    svc = ConfigureService(db)
    practical_policy = await svc._resolve_practical_policy(section_id=section_id)
    return {
        "institution_id": int(institution_id),
        "section_id": int(sec.id),
        "section_name": sec.name,
        "year_level": int(sec.year_level),
        "strength": int(sec.strength or 0),
        "shift_code": prof.shift_code if prof is not None else None,
        "program_id": int(prof.program_id) if (prof is not None and prof.program_id is not None) else None,
        "regulation_id": int(prof.regulation_id) if (prof is not None and prof.regulation_id is not None) else None,
        "campus_id": int(prof.campus_id) if (prof is not None and prof.campus_id is not None) else None,
        "practical_policy": practical_policy,
    }


async def export_config_package(db: AsyncSession, institution_id: int) -> Dict[str, Any]:
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.campus import AcademicRegulation, Building, CalendarShift, Campus, Program
    from app.models.combined_cohort import CombinedCohort
    from app.models.constraint_definition import ConstraintDefinition
    from app.models.department import Department
    from app.models.institution import Institution
    from app.models.subject import Subject
    from app.models.system_setting import SystemSetting
    from app.models.time_slot import TimeSlot

    inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
    if inst is None:
        raise ValueError(f"Institution {institution_id} not found")

    campuses = (await db.execute(select(Campus).where(Campus.institution_id == institution_id).order_by(Campus.code))).scalars().all()
    campus_code_by_id = {int(c.id): str(c.code) for c in campuses}
    buildings = (await db.execute(select(Building).where(Building.institution_id == institution_id).order_by(Building.code))).scalars().all()
    depts = (await db.execute(select(Department).where(Department.institution_id == institution_id).order_by(Department.code))).scalars().all()
    dept_code_by_id = {int(d.id): str(d.code) for d in depts}
    progs = (await db.execute(select(Program).where(Program.institution_id == institution_id).order_by(Program.code))).scalars().all()
    prog_code_by_id = {int(p.id): str(p.code) for p in progs}
    branches = (await db.execute(select(Branch).where(Branch.institution_id == institution_id).order_by(Branch.code))).scalars().all()
    ays = (await db.execute(select(AcademicYear).where(AcademicYear.institution_id == institution_id).order_by(AcademicYear.year, AcademicYear.semester))).scalars().all()
    regs = (await db.execute(select(AcademicRegulation).where(AcademicRegulation.institution_id == institution_id).order_by(AcademicRegulation.code))).scalars().all()
    shifts = (await db.execute(select(CalendarShift).where(CalendarShift.institution_id == institution_id).order_by(CalendarShift.code))).scalars().all()
    slots = (await db.execute(select(TimeSlot).where(TimeSlot.institution_id == institution_id).order_by(TimeSlot.day, TimeSlot.period))).scalars().all()
    subjects = (await db.execute(select(Subject).where(Subject.institution_id == institution_id).order_by(Subject.code))).scalars().all()
    constraints = (await db.execute(select(ConstraintDefinition).where(ConstraintDefinition.institution_id == institution_id).order_by(ConstraintDefinition.code))).scalars().all()
    cohorts = (await db.execute(select(CombinedCohort).where(CombinedCohort.institution_id == institution_id).order_by(CombinedCohort.code))).scalars().all()
    quota_row = (
        await db.execute(
            select(SystemSetting.value).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "institution_quotas",
            )
        )
    ).scalar_one_or_none()
    activity_defs_row = (
        await db.execute(
            select(SystemSetting.value).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "custom_activity_definitions",
            )
        )
    ).scalar_one_or_none()
    activity_defs = list(activity_defs_row) if isinstance(activity_defs_row, list) else []

    return {
        "schema_version": CONFIG_PACKAGE_SCHEMA_VERSION,
        "package_type": "universal_institution_config",
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "contains_pii_or_secrets": False,
        "institution_profile": {
            "country": inst.country, "timezone": inst.timezone,
            "academic_year_start_month": int(inst.academic_year_start_month or 7),
            "working_days": list(inst.working_days or []),
            "daily_periods": int(inst.daily_periods or 0),
            "period_duration_minutes": int(inst.period_duration_minutes or 0) or None,
            "morning_start": _fmt_time(inst.morning_start),
            "lunch_start": _fmt_time(inst.lunch_start),
            "lunch_end": _fmt_time(inst.lunch_end),
        },
        "campuses": [
            {"code": c.code, "name": c.name, "timezone": c.timezone, "address": c.address, "is_default": bool(c.is_default), "is_active": bool(c.is_active)}
            for c in campuses
        ],
        "buildings": [
            {
                "campus_code": campus_code_by_id.get(int(b.campus_id)) if b.campus_id is not None else None,
                "code": b.code, "name": b.name, "floors_count": int(b.floors_count or 1), "is_active": bool(b.is_active),
            }
            for b in buildings
        ],
        "departments": [{"code": d.code, "name": d.name} for d in depts],
        "programs": [
            {
                "code": p.code, "name": p.name,
                "dept_code": dept_code_by_id.get(int(p.dept_id)) if p.dept_id is not None else None,
                "degree_level": getattr(p, "degree_level", "UG"),
                "duration_years": int(getattr(p, "duration_years", 4) or 4),
            }
            for p in progs
        ],
        "branches": [
            {"code": b.code, "name": b.name, "dept_code": dept_code_by_id.get(int(b.dept_id)) if b.dept_id is not None else None}
            for b in branches
        ],
        "academic_years": [
            {"year": int(a.year), "semester": int(a.semester), "label": a.label, "is_current": bool(a.is_current)}
            for a in ays
        ],
        "academic_regulations": [
            {
                "code": r.code, "name": r.name,
                "program_code": prog_code_by_id.get(int(r.program_id)) if r.program_id is not None else None,
                "min_weekly_periods": int(r.min_weekly_periods) if r.min_weekly_periods is not None else None,
                "max_weekly_periods": int(r.max_weekly_periods) if r.max_weekly_periods is not None else None,
                "default_lab_block_size": int(r.default_lab_block_size) if r.default_lab_block_size is not None else None,
                "max_lab_block_size": int(r.max_lab_block_size) if getattr(r, "max_lab_block_size", None) is not None else None,
                "is_active": bool(r.is_active),
            }
            for r in regs
        ],
        "shifts": [
            {
                "code": s.code, "name": s.name,
                "start_time": _fmt_time(s.start_time), "end_time": _fmt_time(s.end_time),
                "expected_working_days": list(s.expected_working_days or []),
                "expected_periods_by_day": dict(s.expected_periods_by_day or {}),
                "is_default": bool(s.is_default), "is_active": bool(s.is_active),
            }
            for s in shifts
        ],
        "time_slots": [
            {
                "day": str(ts.day).upper(), "period": int(ts.period),
                "start_time": _fmt_time(ts.start_time), "end_time": _fmt_time(ts.end_time),
                "is_blocked": bool(ts.is_blocked),
                "shift_code": str(getattr(ts, "shift_code", "") or "").strip().upper() or None,
            }
            for ts in slots
        ],
        "subjects": [
            {
                "code": sub.code, "full_name": sub.full_name,
                "dept_code": dept_code_by_id.get(int(sub.dept_id)) if sub.dept_id is not None else None,
                "lecture_hours": int(sub.lecture_hours or 0),
                "tutorial_hours": int(sub.tutorial_hours or 0),
                "lab_hours": int(sub.lab_hours or 0),
                "is_lab": bool(sub.is_lab), "gpu_required": bool(sub.gpu_required),
                "slot_type": sub.slot_type,
                "requires_consecutive": int(sub.requires_consecutive) if sub.requires_consecutive is not None else None,
            }
            for sub in subjects
        ],
        "constraint_definitions": [
            {
                "code": cd.code, "name": cd.name, "type": cd.type, "category": cd.category,
                "default_weight": float(cd.default_weight or 0), "weight": float(cd.weight or 0),
                "is_active": bool(cd.is_active), "is_locked": bool(cd.is_locked),
                "is_custom": bool(cd.is_custom), "description": cd.description,
                "parameters": _decode_json_params(cd.parameters),
            }
            for cd in constraints
        ],
        "combined_cohorts": [
            {
                "code": cc.code,
                "primary_section_name": cc.primary_section_name,
                "secondary_section_names": list(cc.secondary_section_names or []),
                "subject_code": cc.subject_code,
                "subject_name": cc.subject_name,
                "designated_room_code": cc.designated_room_code,
                "room_capacity_needed": int(cc.room_capacity_needed) if cc.room_capacity_needed is not None else None,
                "is_active": bool(cc.is_active),
            }
            for cc in cohorts
        ],
        "activity_definitions": activity_defs,
        "quotas": quota_row if isinstance(quota_row, dict) else {},
    }


def validate_config_package(package: Dict[str, Any]) -> Dict[str, Any]:
    errors: List[str] = []
    if not isinstance(package, dict):
        return {"valid": False, "errors": ["Configuration package must be a JSON object."]}

    ver = package.get("schema_version")
    if ver not in SUPPORTED_SCHEMA_VERSIONS:
        errors.append(f"Unsupported schema_version {ver!r}; expected one of {sorted(SUPPORTED_SCHEMA_VERSIONS)}.")
    if package.get("package_type") != "universal_institution_config":
        errors.append("package_type must be 'universal_institution_config'.")

    forbidden = _find_forbidden_keys(package)
    if forbidden:
        errors.append(f"Package contains forbidden secret/PII key(s): {', '.join(forbidden[:10])}")

    unknown_top = sorted(set(package.keys()) - ALLOWED_TOP_LEVEL_KEYS)
    if unknown_top:
        errors.append(f"Unexpected top-level field(s) outside allowlist: {', '.join(unknown_top[:10])}")
    for section, allowed_fields in ALLOWED_ENTITY_FIELDS.items():
        val = package.get(section)
        if section == "institution_profile" and isinstance(val, dict):
            extra = sorted(set(val.keys()) - allowed_fields)
            if extra:
                errors.append(f"institution_profile contains disallowed field(s): {', '.join(extra[:10])}")
        elif isinstance(val, list):
            for idx, item in enumerate(val):
                if isinstance(item, dict):
                    extra = sorted(set(item.keys()) - allowed_fields)
                    if extra:
                        errors.append(f"{section}[{idx}] contains disallowed field(s): {', '.join(extra[:10])}")

    campus_codes = {str(c.get("code", "")).strip().upper() for c in (package.get("campuses") or []) if c.get("code")}
    dept_codes = {str(d.get("code", "")).strip().upper() for d in (package.get("departments") or []) if d.get("code")}
    prog_codes = {str(p.get("code", "")).strip().upper() for p in (package.get("programs") or []) if p.get("code")}

    for b in package.get("buildings") or []:
        cc = b.get("campus_code")
        if cc and str(cc).strip().upper() not in campus_codes:
            errors.append(f"Building {b.get('code')!r} references unknown campus_code {cc!r}.")
    for p in package.get("programs") or []:
        dc = p.get("dept_code")
        if dc and str(dc).strip().upper() not in dept_codes:
            errors.append(f"Program {p.get('code')!r} references unknown dept_code {dc!r}.")
    for b in package.get("branches") or []:
        dc = b.get("dept_code")
        if dc and str(dc).strip().upper() not in dept_codes:
            errors.append(f"Branch {b.get('code')!r} references unknown dept_code {dc!r}.")
    for r in package.get("academic_regulations") or []:
        pc = r.get("program_code")
        if pc and str(pc).strip().upper() not in prog_codes:
            errors.append(f"Regulation {r.get('code')!r} references unknown program_code {pc!r}.")
        for field_name in ("default_lab_block_size", "max_lab_block_size"):
            bsz = r.get(field_name)
            if bsz is not None and (not isinstance(bsz, int) or isinstance(bsz, bool) or bsz < 1 or bsz > 12):
                errors.append(f"Regulation {r.get('code')!r} {field_name} must be between 1 and 12.")
        d_bsz, m_bsz = r.get("default_lab_block_size"), r.get("max_lab_block_size")
        if isinstance(d_bsz, int) and isinstance(m_bsz, int) and m_bsz < d_bsz:
            errors.append(f"Regulation {r.get('code')!r} max_lab_block_size ({m_bsz}) < default_lab_block_size ({d_bsz}).")

    seen_slots: Set[Tuple[str, int, str]] = set()
    for ts in package.get("time_slots") or []:
        shift_key = str(ts.get("shift_code") or "").strip().upper()
        key = (str(ts.get("day") or "").strip().upper(), int(ts.get("period") or 0), shift_key)
        if key in seen_slots:
            errors.append(f"Duplicate time_slot coordinate {key[0]} P{key[1]} shift={shift_key or 'DEFAULT'}.")
        seen_slots.add(key)

    if "activity_definitions" in package and package["activity_definitions"] is not None:
        try:
            validate_activity_definitions(package["activity_definitions"])
        except Exception as exc:
            errors.append(f"Invalid activity_definitions: {exc}")

    return {
        "valid": len(errors) == 0,
        "schema_version": ver,
        "migrated_from_v1": ver == "1.0.0",
        "errors": errors,
        "counts": {
            k: len(package.get(k) or [])
            for k in (
                "campuses", "buildings", "departments", "programs", "branches",
                "academic_years", "academic_regulations", "shifts", "time_slots",
                "subjects", "constraint_definitions", "combined_cohorts", "activity_definitions",
            )
        },
    }


async def _apply_or_preview_import(
    db: AsyncSession,
    institution_id: int,
    package: Dict[str, Any],
    *,
    dry_run: bool,
) -> Dict[str, Any]:
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.campus import AcademicRegulation, Building, CalendarShift, Campus, Program
    from app.models.combined_cohort import CombinedCohort
    from app.models.constraint_definition import ConstraintDefinition
    from app.models.department import Department
    from app.models.subject import Subject
    from app.models.time_slot import TimeSlot

    report = validate_config_package(package)
    if not report["valid"]:
        raise ValueError("; ".join(report["errors"]))

    keys = (
        "campuses", "buildings", "departments", "programs", "branches",
        "academic_years", "academic_regulations", "shifts", "time_slots",
        "subjects", "constraint_definitions", "combined_cohorts", "activity_definitions",
    )
    created = {k: 0 for k in keys}
    skipped = {k: 0 for k in keys}

    # Campuses
    ex_campuses = (await db.execute(select(Campus).where(Campus.institution_id == institution_id))).scalars().all()
    campus_by_code = {str(c.code).strip().upper(): int(c.id) for c in ex_campuses}
    for c in package.get("campuses") or []:
        code = str(c["code"]).strip().upper()
        if code in campus_by_code:
            skipped["campuses"] += 1
        else:
            if not dry_run:
                obj = Campus(
                    institution_id=institution_id, code=code, name=str(c["name"]).strip(),
                    timezone=c.get("timezone"), address=c.get("address"),
                    is_default=bool(c.get("is_default", False)), is_active=bool(c.get("is_active", True)),
                )
                db.add(obj)
                await db.flush()
                campus_by_code[code] = int(obj.id)
            else:
                campus_by_code[code] = -1
            created["campuses"] += 1

    # Buildings
    ex_bldg = {str(x).strip().upper() for x in (await db.execute(select(Building.code).where(Building.institution_id == institution_id))).scalars().all()}
    for b in package.get("buildings") or []:
        code = str(b["code"]).strip().upper()
        if code in ex_bldg:
            skipped["buildings"] += 1
        else:
            if not dry_run:
                cc = str(b["campus_code"]).strip().upper() if b.get("campus_code") else None
                cid = campus_by_code.get(cc) if cc else None
                db.add(Building(
                    institution_id=institution_id, campus_id=(cid if cid and cid > 0 else None),
                    code=code, name=str(b["name"]).strip(), floors_count=int(b.get("floors_count") or 1),
                    is_active=bool(b.get("is_active", True)),
                ))
            ex_bldg.add(code)
            created["buildings"] += 1

    # Departments
    ex_depts = (await db.execute(select(Department).where(Department.institution_id == institution_id))).scalars().all()
    dept_by_code = {str(d.code).strip().upper(): int(d.id) for d in ex_depts}
    for d in package.get("departments") or []:
        code = str(d["code"]).strip().upper()
        if code in dept_by_code:
            skipped["departments"] += 1
        else:
            if not dry_run:
                obj = Department(institution_id=institution_id, code=code, name=str(d["name"]).strip())
                db.add(obj)
                await db.flush()
                dept_by_code[code] = int(obj.id)
            else:
                dept_by_code[code] = -1
            created["departments"] += 1

    # Programs
    ex_progs = (await db.execute(select(Program).where(Program.institution_id == institution_id))).scalars().all()
    prog_by_code = {str(p.code).strip().upper(): int(p.id) for p in ex_progs}
    for p in package.get("programs") or []:
        code = str(p["code"]).strip().upper()
        if code in prog_by_code:
            skipped["programs"] += 1
        else:
            if not dry_run:
                dc = str(p["dept_code"]).strip().upper() if p.get("dept_code") else None
                did = dept_by_code.get(dc) if dc else None
                obj = Program(
                    institution_id=institution_id, code=code, name=str(p["name"]).strip(),
                    dept_id=(did if did and did > 0 else None),
                    degree_level=str(p.get("degree_level") or "UG"),
                    duration_years=int(p.get("duration_years") or 4),
                )
                db.add(obj)
                await db.flush()
                prog_by_code[code] = int(obj.id)
            else:
                prog_by_code[code] = -1
            created["programs"] += 1

    # Branches
    ex_br = {str(c).strip().upper() for c in (await db.execute(select(Branch.code).where(Branch.institution_id == institution_id))).scalars().all()}
    for b in package.get("branches") or []:
        code = str(b["code"]).strip().upper()
        if code in ex_br:
            skipped["branches"] += 1
        else:
            if not dry_run:
                dc = str(b["dept_code"]).strip().upper() if b.get("dept_code") else None
                did = dept_by_code.get(dc) if dc else None
                db.add(Branch(institution_id=institution_id, code=code, name=str(b["name"]).strip(), dept_id=(did if did and did > 0 else None)))
            ex_br.add(code)
            created["branches"] += 1

    # Academic years
    ex_ays = {(int(y), int(s)) for y, s in (await db.execute(select(AcademicYear.year, AcademicYear.semester).where(AcademicYear.institution_id == institution_id))).all()}
    for ay in package.get("academic_years") or []:
        key = (int(ay["year"]), int(ay["semester"]))
        if key in ex_ays:
            skipped["academic_years"] += 1
        else:
            if not dry_run:
                db.add(AcademicYear(institution_id=institution_id, year=key[0], semester=key[1], label=str(ay.get("label") or f"{key[0]}-S{key[1]}"), is_current=bool(ay.get("is_current", False))))
            ex_ays.add(key)
            created["academic_years"] += 1

    # Academic regulations
    ex_regs = {str(c).strip().upper() for c in (await db.execute(select(AcademicRegulation.code).where(AcademicRegulation.institution_id == institution_id))).scalars().all()}
    for r in package.get("academic_regulations") or []:
        code = str(r["code"]).strip().upper()
        if code in ex_regs:
            skipped["academic_regulations"] += 1
        else:
            if not dry_run:
                pc = str(r["program_code"]).strip().upper() if r.get("program_code") else None
                pid = prog_by_code.get(pc) if pc else None
                db.add(AcademicRegulation(
                    institution_id=institution_id, code=code, name=str(r["name"]).strip(),
                    program_id=(pid if pid and pid > 0 else None),
                    min_weekly_periods=r.get("min_weekly_periods"),
                    max_weekly_periods=r.get("max_weekly_periods"),
                    default_lab_block_size=r.get("default_lab_block_size"),
                    max_lab_block_size=r.get("max_lab_block_size"),
                    is_active=bool(r.get("is_active", True)),
                ))
            ex_regs.add(code)
            created["academic_regulations"] += 1

    # Shifts
    ex_shifts = {str(c).strip().upper() for c in (await db.execute(select(CalendarShift.code).where(CalendarShift.institution_id == institution_id))).scalars().all()}
    for s in package.get("shifts") or []:
        code = str(s["code"]).strip().upper()
        if code in ex_shifts:
            skipped["shifts"] += 1
        else:
            if not dry_run:
                db.add(CalendarShift(
                    institution_id=institution_id, code=code, name=str(s["name"]).strip(),
                    start_time=_parse_time(s.get("start_time")) or dt.time(8, 0),
                    end_time=_parse_time(s.get("end_time")) or dt.time(16, 0),
                    expected_working_days=list(s.get("expected_working_days") or []),
                    expected_periods_by_day=dict(s.get("expected_periods_by_day") or {}),
                    is_default=bool(s.get("is_default", False)),
                    is_active=bool(s.get("is_active", True)),
                ))
            ex_shifts.add(code)
            created["shifts"] += 1

    # Time slots
    has_shift_col = hasattr(TimeSlot, "shift_code")
    ts_cols = [TimeSlot.day, TimeSlot.period] + ([TimeSlot.shift_code] if has_shift_col else [])
    ex_slots = {
        (str(row[0]).strip().upper(), int(row[1]), str(row[2] or "").strip().upper() if has_shift_col and len(row) > 2 else "")
        for row in (await db.execute(select(*ts_cols).where(TimeSlot.institution_id == institution_id))).all()
    }
    for ts in package.get("time_slots") or []:
        day = str(ts["day"]).strip().upper()
        period = int(ts["period"])
        s_code = str(ts.get("shift_code") or "").strip().upper() if has_shift_col else ""
        if (day, period, s_code) in ex_slots:
            skipped["time_slots"] += 1
        else:
            if not dry_run:
                kwargs: Dict[str, Any] = {
                    "institution_id": institution_id, "day": day, "period": period,
                    "start_time": _parse_time(ts.get("start_time")),
                    "end_time": _parse_time(ts.get("end_time")),
                    "is_blocked": bool(ts.get("is_blocked", False)),
                }
                if has_shift_col and s_code:
                    kwargs["shift_code"] = s_code
                db.add(TimeSlot(**kwargs))
            ex_slots.add((day, period, s_code))
            created["time_slots"] += 1

    # Subjects
    ex_subs = {str(c).strip().upper() for c in (await db.execute(select(Subject.code).where(Subject.institution_id == institution_id))).scalars().all()}
    for sub in package.get("subjects") or []:
        code = str(sub["code"]).strip().upper()
        if code in ex_subs:
            skipped["subjects"] += 1
        else:
            if not dry_run:
                dc = str(sub["dept_code"]).strip().upper() if sub.get("dept_code") else None
                did = dept_by_code.get(dc) if dc else None
                db.add(Subject(
                    institution_id=institution_id, code=code, full_name=str(sub["full_name"]).strip(),
                    dept_id=(did if did and did > 0 else None),
                    lecture_hours=int(sub.get("lecture_hours") or 0),
                    tutorial_hours=int(sub.get("tutorial_hours") or 0),
                    lab_hours=int(sub.get("lab_hours") or 0),
                    is_lab=bool(sub.get("is_lab", False)),
                    gpu_required=bool(sub.get("gpu_required", False)),
                    slot_type=str(sub.get("slot_type") or "L"),
                    requires_consecutive=sub.get("requires_consecutive"),
                ))
            ex_subs.add(code)
            created["subjects"] += 1

    # Constraint definitions (declarative only; never unlocks integrity rules)
    ex_cd = {str(c).strip().upper() for c in (await db.execute(select(ConstraintDefinition.code).where(ConstraintDefinition.institution_id == institution_id))).scalars().all()}
    for cd in package.get("constraint_definitions") or []:
        code = str(cd["code"]).strip().upper()
        if code in ex_cd:
            skipped["constraint_definitions"] += 1
        else:
            if not dry_run:
                is_integrity = code in INTEGRITY_CONSTRAINT_CODES
                db.add(ConstraintDefinition(
                    institution_id=institution_id, code=code, name=str(cd["name"]).strip(),
                    type="HARD" if is_integrity else str(cd.get("type") or "SOFT"),
                    category=str(cd.get("category") or "GENERAL"),
                    default_weight=float(cd.get("default_weight") or 0), weight=float(cd.get("weight") or 0),
                    is_active=True if is_integrity else bool(cd.get("is_active", True)),
                    is_locked=True if is_integrity else bool(cd.get("is_locked", False)),
                    is_custom=bool(cd.get("is_custom", False)), description=cd.get("description"),
                    parameters=_encode_json_params(cd.get("parameters")),
                ))
            ex_cd.add(code)
            created["constraint_definitions"] += 1

    # Combined cohorts
    ex_cc = {str(c).strip().upper() for c in (await db.execute(select(CombinedCohort.code).where(CombinedCohort.institution_id == institution_id))).scalars().all()}
    for cc_item in package.get("combined_cohorts") or []:
        code = str(cc_item["code"]).strip().upper()
        if code in ex_cc:
            skipped["combined_cohorts"] += 1
        else:
            if not dry_run:
                db.add(CombinedCohort(
                    institution_id=institution_id, code=code,
                    primary_section_name=cc_item.get("primary_section_name"),
                    secondary_section_names=list(cc_item.get("secondary_section_names") or []),
                    subject_code=cc_item.get("subject_code"),
                    subject_name=cc_item.get("subject_name"),
                    designated_room_code=cc_item.get("designated_room_code"),
                    room_capacity_needed=cc_item.get("room_capacity_needed"),
                    is_active=bool(cc_item.get("is_active", True)),
                ))
            ex_cc.add(code)
            created["combined_cohorts"] += 1

    # Declarative custom activity definitions (stored in SystemSetting, no executable code)
    from app.models.system_setting import SystemSetting
    incoming_acts = validate_activity_definitions(package.get("activity_definitions") or [])
    if incoming_acts:
        ex_act_row = (
            await db.execute(
                select(SystemSetting).where(
                    SystemSetting.institution_id == institution_id,
                    SystemSetting.key == "custom_activity_definitions",
                )
            )
        ).scalar_one_or_none()
        merged = list(ex_act_row.value) if (ex_act_row is not None and isinstance(ex_act_row.value, list)) else []
        existing_act_codes = {str(a.get("code", "")).strip().upper() for a in merged if isinstance(a, dict)}
        for act in incoming_acts:
            if act["code"] in existing_act_codes:
                skipped["activity_definitions"] += 1
            else:
                merged.append(act)
                existing_act_codes.add(act["code"])
                created["activity_definitions"] += 1
        if not dry_run and created["activity_definitions"] > 0:
            if ex_act_row is None:
                db.add(SystemSetting(institution_id=institution_id, key="custom_activity_definitions", value=merged))
            else:
                ex_act_row.value = merged

    if not dry_run:
        await db.commit()
    return {
        "institution_id": int(institution_id),
        "schema_version": CONFIG_PACKAGE_SCHEMA_VERSION,
        "dry_run": dry_run,
        "quotas_ignored_for_security": True,
        "would_create" if dry_run else "created": created,
        "would_skip" if dry_run else "skipped": skipped,
    }


async def dry_run_config_package(db: AsyncSession, institution_id: int, package: Dict[str, Any]) -> Dict[str, Any]:
    return await _apply_or_preview_import(db, institution_id, package, dry_run=True)


async def import_config_package(db: AsyncSession, institution_id: int, package: Dict[str, Any]) -> Dict[str, Any]:
    return await _apply_or_preview_import(db, institution_id, package, dry_run=False)
