"""Compile verified academic approvals into a tenant-scoped solver context.

Only persisted P02 versions whose append-only event chains verify are trusted.
An HTTP payload, a policy row without its decision history, or an unsupported
parameter shape never becomes solver authority.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select

from app.core.calendar_limits import MAX_CALENDAR_PERIODS
from app.models.academic_policy import AcademicPolicyEvent, AcademicPolicyVersion
from app.schemas.academic_policy import PolicyTopic
from app.services.academic_policy_service import (
    APPROVERS, EDITORS, policy_approval_provenance_status,
)


class IncompleteAcademicPolicy(ValueError):
    """No complete, verified, executable policy set exists for this scope."""


POLICY_PARAMETER_REQUIRED_KEYS: dict[str, tuple[str, ...]] = {
    "COUNSELLING": ("day", "period"),
    "MINORS": ("applicable", "weekdays", "periods"),
    "WEEKLY_QUOTAS": ("periods_by_section",),
    "LIBRARY": ("required_periods_by_section", "allowed_days", "allowed_periods"),
    "TAS": ("required_joint_sessions", "not_applicable_reason"),
    "SAT_P8": ("blocked", "day", "period"),
    "LAB_SPAN": ("max_continuous_periods",),
    "CREDITS": ("unit", "coverage_scope", "component_count", "component_manifest_sha256", "source_ref"),
    "YEAR3_SL": ("applicable", "allowed_slots"),
    "YEAR4_SL": ("applicable", "allowed_slots"),
    "GPU_ROOMS": ("applicable", "course_room_codes"),
    "RELIEF": ("unit", "coverage_scope", "faculty_count", "faculty_manifest_sha256", "limits_by_cadre", "source_ref"),
    "BELL_TIMES": ("working_days", "daily_periods", "periods"),
}


@dataclass(frozen=True)
class ApprovedAcademicPolicySnapshot:
    institution_id: int
    academic_year_id: int
    as_of: date
    policies: dict[str, dict[str, Any]]
    policy_sha256: str
    provenance: str = "database_verified_p02_events"

    def get(self, topic: str) -> dict[str, Any] | None:
        return self.policies.get(topic.upper())


def _digest(value: Any) -> str:
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _verify_policy_chain(version: AcademicPolicyVersion, events: list[AcademicPolicyEvent]) -> str:
    from app.services.academic_policy_service import AcademicPolicyService

    verifier = AcademicPolicyService(None, {"institution_id": version.institution_id, "sub": "compiler"})
    verifier._verify_history(version, events)
    if not events:
        return "MISSING_HISTORY"
    action_val = getattr(events[-1], "action", None)
    latest_state = str(action_val) if action_val is not None else "MISSING_HISTORY"
    # Historical SUPERSEDED/REVOKED/REJECTED records still undergo full hash-chain
    # and transition verification above, but only an active APPROVED version can
    # become solver authority — so superseding a legacy automated-seed record with
    # a genuine 3-party approval must not remain permanently blocked by history.
    if latest_state != "APPROVED":
        return latest_state
    if policy_approval_provenance_status(version, events) == "AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION":
        raise IncompleteAcademicPolicy(
            "Policy approval uses generic evidence from the automated seed script; owner verification is required"
        )
    # The event chain proves what the P02 service recorded; enforce the same
    # authority separation at compile time as a defense against malformed or
    # manually seeded approval histories. Roles are captured in each immutable
    # event because current membership can legitimately change later.
    reviewer_ids: set[int] = set()
    for event in events:
        if event.action == "REVIEWED" and event.actor_role not in EDITORS:
            raise IncompleteAcademicPolicy("Policy review event has no authorized editor role")
        if event.action in {"APPROVED", "REVOKED", "SUPERSEDED"} and event.actor_role not in APPROVERS:
            raise IncompleteAcademicPolicy("Policy approval lifecycle event has no authorized approver role")
        if event.action in {"REVIEWED", "APPROVED"} and event.actor_user_id == version.proposer_user_id:
            raise IncompleteAcademicPolicy("Policy proposer cannot review or approve its own proposal")
        if event.action == "REVIEWED":
            reviewer_ids.add(int(event.actor_user_id))
        if event.action == "APPROVED" and int(event.actor_user_id) in reviewer_ids:
            raise IncompleteAcademicPolicy("Policy reviewer cannot also approve the same proposal")
    return latest_state


def _scope_covers(
    scope: dict[str, Any], *, section_ids: set[int], year_levels: set[int],
    program_codes: set[str] | None = None, components: set[str] | None = None,
) -> bool:
    if not isinstance(scope, dict):
        return False
    for key in ("section_ids", "cohort_years", "program_codes", "components"):
        if not isinstance(scope.get(key, []), list):
            return False
    scoped_sections = {int(v) for v in scope.get("section_ids", [])}
    scoped_years = {int(v) for v in scope.get("cohort_years", [])}
    if scoped_sections and not section_ids.issubset(scoped_sections):
        return False
    if scoped_years and not year_levels.issubset(scoped_years):
        return False
    scoped_programs = {str(v).strip().upper() for v in scope.get("program_codes", [])}
    scoped_components = {str(v).strip().upper() for v in scope.get("components", [])}
    # Never apply a policy whose program/component restriction the caller has
    # not resolved from authoritative selected-section/curriculum data.
    if scoped_programs and (program_codes is None or not {v.strip().upper() for v in program_codes}.issubset(scoped_programs)):
        return False
    if scoped_components and (components is None or not {v.strip().upper() for v in components}.issubset(scoped_components)):
        return False
    return True


async def resolve_policy_scope_dimensions(db, section_rows, candidate_rows=None) -> tuple[set[str], set[str]]:
    """Resolve requested program/component dimensions from tenant source rows.

    Components in the policy contract are L, T, P or ACTIVITY. Non-teaching
    categories are conservatively grouped as ACTIVITY.
    """
    from app.models.branch import Branch
    from app.models.section_subject import SectionSubject
    from app.models.subject import Subject

    inst_ids = {
        int(row.institution_id) for row in section_rows
        if getattr(row, "institution_id", None) is not None
    }
    if not inst_ids:
        cand = getattr(db, "info", {}).get("institution_id")
        if type(cand) is int and cand > 0:
            inst_ids.add(cand)

    branch_ids = {int(row.branch_id) for row in section_rows if getattr(row, "branch_id", None) is not None}
    program_codes: set[str] = set()
    if branch_ids:
        branch_stmt = select(Branch.code).where(Branch.id.in_(branch_ids))
        if inst_ids:
            branch_stmt = branch_stmt.where(Branch.institution_id.in_(inst_ids))
        values = (await db.execute(branch_stmt)).scalars().all()
        program_codes = {str(value).strip().upper() for value in values if value and str(value).strip()}

    section_ids = {int(row.id) for row in section_rows if getattr(row, "id", None) is not None}
    components: set[str] = set()
    if section_ids:
        ss_stmt = (
            select(
                Subject.slot_type,
                SectionSubject.lecture_slots_needed,
                SectionSubject.tutorial_slots_needed,
                SectionSubject.lab_slots_needed,
            )
            .join(SectionSubject, SectionSubject.subject_id == Subject.id)
            .where(SectionSubject.section_id.in_(section_ids))
        )
        if inst_ids:
            ss_stmt = ss_stmt.where(
                SectionSubject.institution_id.in_(inst_ids),
                Subject.institution_id.in_(inst_ids),
            )
        rows = (await db.execute(ss_stmt)).all()
        for slot_type, lec, tut, lab in rows:
            st = str(slot_type or "").strip().upper()
            if lec and int(lec) > 0:
                components.add(st if st in {"L", "T", "P"} else "ACTIVITY")
            if tut and int(tut) > 0:
                components.add("T")
            if lab and int(lab) > 0:
                components.add("P")
            if st and not ((lec or 0) or (tut or 0) or (lab or 0)):
                components.add(st if st in {"L", "T", "P"} else "ACTIVITY")
    for row in candidate_rows or []:
        raw = (row.get("entry_type") or row.get("subject_type") or row.get("type")) if isinstance(row, dict) else None
        token = str(raw or "").strip().upper()
        if token:
            components.add(token if token in {"L", "T", "P"} else "ACTIVITY")
    return program_codes, components


def _validate_bell_calendar(value: Any, *, label: str) -> dict[str, Any]:
    """Validate one exact approved weekly bell grid without dropping coordinates."""
    if not isinstance(value, dict) or set(value) != {"working_days", "daily_periods", "periods"}:
        raise IncompleteAcademicPolicy(f"{label} must contain working_days, daily_periods, and periods")
    days = value.get("working_days")
    periods_per_day = value.get("daily_periods")
    periods = value.get("periods")
    supported_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
    if (not isinstance(days, list) or not days or any(not isinstance(day, str) for day in days)
            or len({day.strip().upper()[:3] for day in days}) != len(days)
            or any(day.strip().upper()[:3] not in supported_days for day in days)):
        raise IncompleteAcademicPolicy(f"{label} working_days must be a unique supported weekday list")
    if type(periods_per_day) is not int or not 1 <= periods_per_day <= MAX_CALENDAR_PERIODS:
        raise IncompleteAcademicPolicy(
            f"{label} daily_periods must be an integer from 1 through {MAX_CALENDAR_PERIODS}"
        )
    if not isinstance(periods, list):
        raise IncompleteAcademicPolicy(f"{label} periods must be an explicit day/period list")
    normalized_days = [day.strip().upper()[:3] for day in days]
    coordinates = set()
    normalized_periods = []
    covered_by_day: dict[str, set[int]] = {day: set() for day in normalized_days}
    for item in periods:
        if (not isinstance(item, dict)
                or set(item) not in ({"day", "period"}, {"day", "period", "coordinate_span"})
                or not isinstance(item["day"], str) or type(item["period"]) is not int):
            raise IncompleteAcademicPolicy(f"{label} entries need a weekday string and integer period")
        span = item.get("coordinate_span", 1)
        if type(span) is not int or span < 1:
            raise IncompleteAcademicPolicy(f"{label} coordinate_span must be a positive integer")
        day = item["day"].strip().upper()[:3]
        period = item["period"]
        if day not in normalized_days or not 1 <= period <= periods_per_day or period + span - 1 > periods_per_day:
            raise IncompleteAcademicPolicy(f"{label} periods contain an out-of-grid coordinate")
        if (day, period) in coordinates:
            raise IncompleteAcademicPolicy(f"{label} periods must not contain duplicate coordinates")
        for covered_period in range(period, period + span):
            if covered_period in covered_by_day[day]:
                raise IncompleteAcademicPolicy(
                    f"{label} periods contain overlapping coordinate spans on {day} at P{covered_period}"
                )
            covered_by_day[day].add(covered_period)
        coordinates.add((day, period))
        normalized_item = {"day": day, "period": period}
        if "coordinate_span" in item:
            normalized_item["coordinate_span"] = span
        normalized_periods.append(normalized_item)
    if any(not covered or covered != set(range(1, max(covered) + 1)) for covered in covered_by_day.values()):
        raise IncompleteAcademicPolicy(
            f"{label} periods must enumerate a contiguous P1-based grid for every working day"
        )
    if max((len(covered) for covered in covered_by_day.values()), default=0) != periods_per_day:
        raise IncompleteAcademicPolicy(
            f"{label} daily_periods must equal the largest configured weekday period count"
        )
    return {
        "working_days": normalized_days,
        "daily_periods": periods_per_day,
        "periods": normalized_periods,
    }


def _validate_policy_parameters(topic: str, parameters: Any) -> dict[str, Any]:
    if not isinstance(parameters, dict):
        raise IncompleteAcademicPolicy(f"Approved policy {topic} parameters must be an object")
    params = dict(parameters)
    if params.get("applicable") is False:
        reason = params.get("not_applicable_reason")
        if not isinstance(reason, str) or not reason.strip():
            raise IncompleteAcademicPolicy(f"{topic} NOT_APPLICABLE requires an approved reason")
        if set(params) != {"applicable", "not_applicable_reason"}:
            raise IncompleteAcademicPolicy(f"{topic} NOT_APPLICABLE has unexpected executable parameters")
        return params
    if "applicable" in params and type(params["applicable"]) is not bool:
        raise IncompleteAcademicPolicy(f"{topic} applicable must be a boolean")

    required = {topic: set(keys) for topic, keys in POLICY_PARAMETER_REQUIRED_KEYS.items()}
    expected = required.get(topic)
    accepted_schemas = [expected] if expected is not None else []
    if topic == "BELL_TIMES":
        accepted_schemas.append({"shift_calendars"})
    # Keep legacy Minors/Honors records global by default. The optional typed
    # scope selector is supported only when it is explicitly included in the
    # digest-bound policy parameters.
    if topic == "MINORS" and expected is not None:
        accepted_schemas.append(expected | {"scope_mode"})
    if topic == "SAT_P8" and expected is not None:
        accepted_schemas.append(expected | {"blocked_windows"})
        accepted_schemas.append({"blocked", "blocked_windows"})
    if topic in {"YEAR3_SL", "YEAR4_SL"} and expected is not None:
        accepted_schemas.append(expected | {"scope_mode"})
        accepted_schemas.append(expected | {"scope_mode", "target_years"})
    if expected is None or not any(set(params) == schema for schema in accepted_schemas):
        raise IncompleteAcademicPolicy(
            f"Approved policy {topic} has no supported exact parameter schema; "
            f"expected keys {sorted(expected or set())}, received {sorted(params)}"
        )
    if topic == "MINORS" and "scope_mode" in params and params["scope_mode"] not in {
        "global", "section_enrollment",
    }:
        raise IncompleteAcademicPolicy(
            "MINORS scope_mode must be exactly 'global' or 'section_enrollment'"
        )
    if topic == "COUNSELLING":
        day_raw = params.get("day")
        period = params.get("period")
        supported_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        if not isinstance(day_raw, str) or not day_raw.strip():
            raise IncompleteAcademicPolicy("COUNSELLING day must be a valid weekday string")
        day_norm = day_raw.strip().upper()[:3]
        if day_norm not in supported_days:
            raise IncompleteAcademicPolicy(f"COUNSELLING day {day_raw!r} is not a supported weekday")
        if type(period) is not int or not 1 <= period <= MAX_CALENDAR_PERIODS:
            raise IncompleteAcademicPolicy(
                f"COUNSELLING period must be an integer from 1 through {MAX_CALENDAR_PERIODS}"
            )
        params["day"] = day_norm
    elif topic == "WEEKLY_QUOTAS":
        pbs = params.get("periods_by_section")
        if not isinstance(pbs, dict) or not pbs:
            raise IncompleteAcademicPolicy("WEEKLY_QUOTAS periods_by_section must be a non-empty mapping")
        for sec_key, sec_val in pbs.items():
            if not isinstance(sec_key, str) or not sec_key.strip() or type(sec_val) is not int or sec_val < 0:
                raise IncompleteAcademicPolicy("WEEKLY_QUOTAS periods_by_section must map section keys to non-negative integers")
    elif topic == "LIBRARY":
        req = params.get("required_periods_by_section")
        days = params.get("allowed_days")
        periods = params.get("allowed_periods")
        supported_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        if not isinstance(req, dict):
            raise IncompleteAcademicPolicy("LIBRARY required_periods_by_section must be a mapping")
        for sec_key, sec_val in req.items():
            if not isinstance(sec_key, str) or not sec_key.strip() or type(sec_val) is not int or sec_val < 0:
                raise IncompleteAcademicPolicy("LIBRARY required_periods_by_section values must be non-negative integers")
        if (not isinstance(days, list) or not days
                or any(not isinstance(d, str) or d.strip().upper()[:3] not in supported_days for d in days)):
            raise IncompleteAcademicPolicy("LIBRARY allowed_days must be a non-empty list of supported weekdays")
        if (not isinstance(periods, list) or not periods
                or any(type(p) is not int or not 1 <= p <= MAX_CALENDAR_PERIODS for p in periods)):
            raise IncompleteAcademicPolicy(
                f"LIBRARY allowed_periods must be a non-empty list of periods 1..{MAX_CALENDAR_PERIODS}"
            )
    elif topic == "MINORS":
        weekdays = params.get("weekdays")
        periods = params.get("periods")
        supported_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        if (not isinstance(weekdays, list) or not weekdays
                or any(not isinstance(day, str) or not day.strip() for day in weekdays)):
            raise IncompleteAcademicPolicy("MINORS weekdays must be a non-empty list of weekday strings")
        normalized_days = [day.strip().upper()[:3] for day in weekdays]
        if (any(day not in supported_days for day in normalized_days)
                or len(normalized_days) != len(set(normalized_days))):
            raise IncompleteAcademicPolicy("MINORS weekdays must be unique supported weekdays")
        if (not isinstance(periods, list) or not periods
                or any(type(period) is not int or not 1 <= period <= MAX_CALENDAR_PERIODS for period in periods)):
            raise IncompleteAcademicPolicy(
                f"MINORS periods must be a non-empty list of integers from 1 through {MAX_CALENDAR_PERIODS}"
            )
        if len(periods) != len(set(periods)):
            raise IncompleteAcademicPolicy("MINORS periods must be unique")
        # Canonicalize the digest-bound representation so downstream route
        # checks, solver settings, and independent evaluation see the same
        # weekday tokens and deterministic period order.
        params["weekdays"] = sorted(normalized_days)
        params["periods"] = sorted(periods)
    elif topic == "SAT_P8":
        if type(params.get("blocked")) is not bool:
            raise IncompleteAcademicPolicy("SAT_P8 blocked must be a boolean")
        if isinstance(params.get("blocked_windows"), list):
            supported_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
            normalized_windows = []
            for win in params["blocked_windows"]:
                if not isinstance(win, dict) or not isinstance(win.get("day"), str) or type(win.get("period")) is not int:
                    raise IncompleteAcademicPolicy("SAT_P8 blocked_windows entries require weekday and integer period")
                w_day = win["day"].strip().upper()[:3]
                w_period = win["period"]
                if w_day not in supported_days or not 1 <= w_period <= MAX_CALENDAR_PERIODS:
                    raise IncompleteAcademicPolicy("SAT_P8 blocked_windows has unsupported weekday or period")
                entry = {"day": w_day, "period": w_period}
                if isinstance(win.get("shift_codes"), list):
                    entry["shift_codes"] = [str(s).strip().upper() for s in win["shift_codes"] if str(s).strip()]
                normalized_windows.append(entry)
            params["blocked_windows"] = normalized_windows
            params["day"] = str(params.get("day", "SAT")).strip().upper()[:3]
        else:
            day = str(params.get("day", "")).strip().upper()
            if day != "SAT":
                raise IncompleteAcademicPolicy("SAT_P8 only supports the canonical Saturday coordinate")
            period = params.get("period")
            if type(period) is not int or period != 8:
                raise IncompleteAcademicPolicy("SAT_P8 only supports Saturday Period 8")
            params["day"] = day
    elif topic == "LAB_SPAN":
        maximum = params.get("max_continuous_periods")
        if type(maximum) is not int or not 1 <= maximum <= 8:
            raise IncompleteAcademicPolicy("LAB_SPAN maximum must be an integer from 1 through 8")
    elif topic == "GPU_ROOMS":
        if type(params.get("applicable")) is not bool:
            raise IncompleteAcademicPolicy("GPU_ROOMS applicable must be a boolean")
        room_map = params.get("course_room_codes")
        if not isinstance(room_map, dict):
            raise IncompleteAcademicPolicy("GPU_ROOMS course_room_codes must map subject codes to room-code lists")
        normalized: dict[str, list[str]] = {}
        for raw_course, raw_codes in room_map.items():
            if not isinstance(raw_course, str) or not isinstance(raw_codes, list) or not raw_codes:
                raise IncompleteAcademicPolicy("GPU_ROOMS requires non-empty exact course keys and room-code lists")
            course = raw_course.strip().upper()
            if not course or course in normalized or any(not isinstance(code, str) for code in raw_codes):
                raise IncompleteAcademicPolicy("GPU_ROOMS course and room codes must be strings")
            codes = [code.strip().upper() for code in raw_codes]
            if any(not code for code in codes) or len(codes) != len(set(codes)):
                raise IncompleteAcademicPolicy("GPU_ROOMS room codes must be non-empty and unique")
            normalized[course] = sorted(codes)
        params["course_room_codes"] = normalized
    elif topic == "BELL_TIMES":
        if "shift_calendars" in params:
            raw_calendars = params["shift_calendars"]
            if not isinstance(raw_calendars, dict) or not raw_calendars:
                raise IncompleteAcademicPolicy("BELL_TIMES shift_calendars must be a non-empty shift map")
            normalized_calendars = {}
            for raw_shift, calendar in raw_calendars.items():
                if not isinstance(raw_shift, str) or not raw_shift.strip():
                    raise IncompleteAcademicPolicy("BELL_TIMES shift calendar keys must be non-empty strings")
                shift = raw_shift.strip().upper()
                if len(shift) > 20 or shift in normalized_calendars:
                    raise IncompleteAcademicPolicy("BELL_TIMES shift calendar keys must be unique and at most 20 characters")
                normalized_calendars[shift] = _validate_bell_calendar(
                    calendar, label=f"BELL_TIMES shift {shift}"
                )
            params["shift_calendars"] = normalized_calendars
        else:
            params.update(_validate_bell_calendar(params, label="BELL_TIMES"))
    elif topic in {"YEAR3_SL", "YEAR4_SL"}:
        if type(params.get("applicable")) is not bool:
            raise IncompleteAcademicPolicy(f"{topic} applicable must be a boolean")
        slots = params.get("allowed_slots")
        supported_days = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        if not isinstance(slots, list) or not slots:
            raise IncompleteAcademicPolicy(f"{topic} allowed_slots must be a non-empty exact coordinate list")
        coordinates: set[tuple[str, int]] = set()
        for item in slots:
            if (not isinstance(item, dict) or set(item) != {"day", "period"}
                    or not isinstance(item["day"], str) or type(item["period"]) is not int):
                raise IncompleteAcademicPolicy(f"{topic} allowed_slots entries need exactly weekday and integer period")
            day = item["day"].strip().upper()[:3]
            period = item["period"]
            if day not in supported_days or not 1 <= period <= MAX_CALENDAR_PERIODS:
                raise IncompleteAcademicPolicy(f"{topic} allowed_slots has unsupported weekday or period")
            coordinates.add((day, period))
        if len(coordinates) != len(slots):
            raise IncompleteAcademicPolicy(f"{topic} allowed_slots contains duplicate coordinates")
        # Accept any valid configured weekday and 1..MAX_CALENDAR_PERIODS
        # coordinates for YEAR3_SL / YEAR4_SL without VFSTR-specific P1-P2 or P5-P8 hardcoding.
        params["allowed_slots"] = [
            {"day": day, "period": period} for day, period in sorted(coordinates)
        ]
    elif topic == "CREDITS":
        if params.get("unit") != "weekly_periods":
            raise IncompleteAcademicPolicy("CREDITS unit must be weekly_periods; no credit conversion is implied")
        if params.get("coverage_scope") != "all_selected_components":
            raise IncompleteAcademicPolicy("CREDITS coverage_scope must be all_selected_components")
        count = params.get("component_count")
        digest = params.get("component_manifest_sha256")
        source_ref = params.get("source_ref")
        if type(count) is not int or count < 1:
            raise IncompleteAcademicPolicy("CREDITS component_count must be a positive integer")
        if (not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdefABCDEF" for char in digest)):
            raise IncompleteAcademicPolicy("CREDITS component_manifest_sha256 must be a 64-character SHA-256 hex digest")
        if not isinstance(source_ref, str) or not source_ref.strip():
            raise IncompleteAcademicPolicy("CREDITS source_ref must identify the immutable component-demand manifest")
        params["component_manifest_sha256"] = digest.upper()
        params["source_ref"] = source_ref.strip()
    elif topic == "RELIEF":
        if params.get("unit") != "weekly_contact_periods":
            raise IncompleteAcademicPolicy("RELIEF unit must be weekly_contact_periods")
        if params.get("coverage_scope") != "all_solver_eligible_faculty":
            raise IncompleteAcademicPolicy("RELIEF coverage_scope must be all_solver_eligible_faculty")
        count = params.get("faculty_count")
        digest = params.get("faculty_manifest_sha256")
        source_ref = params.get("source_ref")
        if type(count) is not int or count < 1:
            raise IncompleteAcademicPolicy("RELIEF faculty_count must be a positive integer")
        if (not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdefABCDEF" for char in digest)):
            raise IncompleteAcademicPolicy("RELIEF faculty_manifest_sha256 must be a 64-character SHA-256 hex digest")
        if not isinstance(source_ref, str) or not source_ref.strip():
            raise IncompleteAcademicPolicy("RELIEF source_ref must identify the immutable faculty-relief manifest")
        raw_limits = params.get("limits_by_cadre")
        if not isinstance(raw_limits, dict) or not raw_limits:
            raise IncompleteAcademicPolicy("RELIEF limits_by_cadre must define explicit weekly caps for every selected cadre")
        normalized_limits: dict[str, dict[str, int]] = {}
        for raw_cadre, value in raw_limits.items():
            if (not isinstance(raw_cadre, str) or not raw_cadre.strip()
                    or not isinstance(value, dict) or set(value) != {"weekly_limit"}
                    or type(value["weekly_limit"]) is not int or value["weekly_limit"] < 0):
                raise IncompleteAcademicPolicy("RELIEF cadre limits require a named cadre and non-negative weekly_limit")
            cadre = raw_cadre.strip().upper()
            if cadre in normalized_limits:
                raise IncompleteAcademicPolicy("RELIEF cadre keys must be unique after normalization")
            normalized_limits[cadre] = {"weekly_limit": value["weekly_limit"]}
        params["faculty_manifest_sha256"] = digest.upper()
        params["source_ref"] = source_ref.strip()
        params["limits_by_cadre"] = normalized_limits
    elif topic == "TAS":
        requirements = params.get("required_joint_sessions")
        not_applicable_reason = params.get("not_applicable_reason")
        if not isinstance(requirements, list):
            raise IncompleteAcademicPolicy("TAS required_joint_sessions must be a list")
        if requirements:
            if not_applicable_reason not in (None, ""):
                raise IncompleteAcademicPolicy("TAS not_applicable_reason must be empty when joint sessions are required")
            seen_group_ids: set[str] = set()
            seen_bindings: set[tuple[frozenset[int], str, str]] = set()
            normalized_requirements = []
            required_keys = {
                "group_id", "section_ids", "subject_code", "component_type",
                "periods", "source_ref", "faculty_mode",
            }
            allowed_keys = required_keys | {"room_code"}
            for requirement in requirements:
                if not isinstance(requirement, dict) or set(requirement) not in (required_keys, allowed_keys):
                    raise IncompleteAcademicPolicy(
                        "Each TAS requirement needs exactly group_id, section_ids, subject_code, component_type, periods, and optional room_code"
                    )
                group_id = requirement.get("group_id")
                section_ids = requirement.get("section_ids")
                subject_code = requirement.get("subject_code")
                component_type = requirement.get("component_type")
                periods = requirement.get("periods")
                source_ref = requirement.get("source_ref")
                faculty_mode = requirement.get("faculty_mode")
                room_code = requirement.get("room_code")
                if not isinstance(group_id, str) or not group_id.strip() or group_id.strip() in seen_group_ids:
                    raise IncompleteAcademicPolicy("TAS group_id values must be non-empty and unique")
                if (not isinstance(section_ids, list) or len(section_ids) < 2
                        or any(type(section_id) is not int or section_id < 1 for section_id in section_ids)
                        or len(section_ids) != len(set(section_ids))):
                    raise IncompleteAcademicPolicy("TAS section_ids must contain at least two unique positive integer IDs")
                if not isinstance(subject_code, str) or not subject_code.strip():
                    raise IncompleteAcademicPolicy("TAS subject_code must be an exact non-empty code")
                if not isinstance(component_type, str) or component_type not in {"L", "T", "P"}:
                    raise IncompleteAcademicPolicy("TAS component_type must be L, T, or P")
                if type(periods) is not int or periods < 1:
                    raise IncompleteAcademicPolicy("TAS periods must be a positive integer")
                if not isinstance(source_ref, str) or not source_ref.strip():
                    raise IncompleteAcademicPolicy("TAS source_ref must identify the evidence for this group")
                if faculty_mode != "SHARED_LEAD":
                    raise IncompleteAcademicPolicy("TAS faculty_mode must be SHARED_LEAD; co-teaching roles are not wired")
                binding_key = (frozenset(section_ids), subject_code.strip().upper(), component_type)
                if binding_key in seen_bindings:
                    raise IncompleteAcademicPolicy("TAS cannot declare duplicate section/course/component bindings")
                if "room_code" in requirement and (not isinstance(room_code, str) or not room_code.strip()):
                    raise IncompleteAcademicPolicy("TAS room_code must be a non-empty exact code when supplied")
                seen_group_ids.add(group_id.strip())
                seen_bindings.add(binding_key)
                req_item: dict[str, Any] = {
                    "group_id": group_id.strip(),
                    "section_ids": list(section_ids),
                    "subject_code": subject_code.strip().upper(),
                    "component_type": component_type,
                    "periods": periods,
                    "source_ref": source_ref.strip(),
                    "faculty_mode": faculty_mode,
                }
                clean_room_code = str(room_code).strip().upper() if room_code is not None else None
                if clean_room_code:
                    req_item["room_code"] = clean_room_code
                normalized_requirements.append(req_item)
            params["required_joint_sessions"] = normalized_requirements
            params["not_applicable_reason"] = ""
        elif not isinstance(not_applicable_reason, str) or not not_applicable_reason.strip():
            raise IncompleteAcademicPolicy("TAS with no joint sessions requires an explicit not_applicable_reason")
    return params


def _validate_sat_p8_calendar_binding(policies: dict[str, dict[str, Any]]) -> None:
    """Fail closed unless the fixed SAT_P8 topic matches every scoped bell calendar.

    SAT_P8 currently stores one institution-wide coordinate and has no shift
    selector. Requiring that exact coordinate in every compiled BELL_TIMES
    calendar prevents an approved legacy policy from silently applying to a
    calendar where Saturday Period 8 does not exist.
    """
    sat_policy = policies.get("SAT_P8")
    if not isinstance(sat_policy, dict):
        return
    sat_parameters = sat_policy.get("parameters")
    if not isinstance(sat_parameters, dict) or sat_parameters.get("applicable") is False:
        return
    if isinstance(sat_parameters.get("blocked_windows"), list):
        # Generic blocked_windows specifies its own coordinates and optional shift_codes.
        return

    bell_policy = policies.get("BELL_TIMES")
    bell_parameters = bell_policy.get("parameters") if isinstance(bell_policy, dict) else None
    if not isinstance(bell_parameters, dict):
        raise IncompleteAcademicPolicy(
            "SAT_P8 requires approved BELL_TIMES coordinates; the fixed Saturday P8 target cannot be verified"
        )

    raw_calendars = bell_parameters.get("shift_calendars")
    calendars = raw_calendars if isinstance(raw_calendars, dict) else {"legacy calendar": bell_parameters}
    for shift, calendar in calendars.items():
        periods = calendar.get("periods") if isinstance(calendar, dict) else None
        has_sat_p8 = isinstance(periods, list) and any(
            isinstance(slot, dict)
            and str(slot.get("day", "")).strip().upper() == "SAT"
            and type(slot.get("period")) is int
            and slot["period"] == 8
            for slot in periods
        )
        if not has_sat_p8:
            label = str(shift).strip() or "unnamed shift"
            raise IncompleteAcademicPolicy(
                f"SAT_P8 Saturday Period 8 is absent from the approved BELL_TIMES calendar for {label}; "
                "the current SAT_P8 contract cannot target a different coordinate or individual shifts"
            )


async def compile_approved_policy_snapshot(
    db,
    *,
    institution_id: int,
    academic_year_id: int,
    as_of: date,
    section_ids: set[int],
    year_levels: set[int],
    program_codes: set[str] | None = None,
    components: set[str] | None = None,
) -> ApprovedAcademicPolicySnapshot:
    """Return a complete policy snapshot only after verifying DB authority chains."""
    if type(institution_id) is not int or institution_id < 1 or type(academic_year_id) is not int or academic_year_id < 1:
        raise IncompleteAcademicPolicy("Policy compilation needs explicit institution and academic-year scope")
    versions = (await db.execute(select(AcademicPolicyVersion).where(
        AcademicPolicyVersion.institution_id == institution_id,
        AcademicPolicyVersion.academic_year_id == academic_year_id,
        AcademicPolicyVersion.effective_from <= as_of,
        AcademicPolicyVersion.effective_to >= as_of,
    ).order_by(AcademicPolicyVersion.topic, AcademicPolicyVersion.revision.desc()))).scalars().all()
    selected: dict[str, tuple[AcademicPolicyVersion, list[AcademicPolicyEvent], str]] = {}
    for version in versions:
        topic = str(version.topic).upper()
        if topic not in {item.value for item in PolicyTopic}:
            raise IncompleteAcademicPolicy(f"Unknown academic policy topic {topic}")
        if not _scope_covers(
            version.scope or {}, section_ids=section_ids, year_levels=year_levels,
            program_codes=program_codes, components=components,
        ):
            continue
        events = (await db.execute(select(AcademicPolicyEvent).where(
            AcademicPolicyEvent.institution_id == institution_id,
            AcademicPolicyEvent.policy_version_id == version.id,
        ).order_by(AcademicPolicyEvent.sequence))).scalars().all()
        state = _verify_policy_chain(version, events)
        if state != "APPROVED":
            continue
        existing = selected.get(topic)
        if existing is not None and existing[0].scope_key == version.scope_key:
            raise IncompleteAcademicPolicy(f"Multiple approved {topic} revisions cover this scope and date")
        if existing is not None:
            raise IncompleteAcademicPolicy(f"Ambiguous approved {topic} policies overlap this timetable scope")
        selected[topic] = (version, events, state)

    missing = sorted({item.value for item in PolicyTopic} - set(selected))
    if missing:
        try:
            from app.observability import current_trace_session

            sess = current_trace_session()
            if sess is not None:
                sess.update_header(institution_id=institution_id, academic_year_id=academic_year_id)
                sess.policy_snapshot = {
                    "status": "INCOMPLETE",
                    "compile_error": f"Missing approved policy topics: {missing}",
                    "approved_topics": sorted(selected.keys()),
                    "missing_topics": missing,
                }
                sess.policy_execution_trace.append({
                    "stage": "compile_approved_policy_snapshot",
                    "status": "REJECTED",
                    "approved_topics": sorted(selected.keys()),
                    "missing_topics": missing,
                })
                sess.mark_capability(
                    "CAP-SYS-01",
                    invoked=True,
                    failed=True,
                    runtime_caller="app.services.academic_policy_compiler.compile_approved_policy_snapshot",
                    reason=f"Missing approved policy topics: {missing}",
                )
                sess.emit(
                    "INPUT_REJECTED",
                    phase="policy_compilation",
                    component="academic_policy_compiler.compile_approved_policy_snapshot",
                    status="REJECTED",
                    decision_reason=f"Missing approved policy topics: {missing}",
                )
        except Exception:
            pass
        raise IncompleteAcademicPolicy(f"Missing approved policy topics: {missing}")

    compiled: dict[str, dict[str, Any]] = {}
    for topic, (version, events, _state) in selected.items():
        compiled[topic] = {
            "version_id": int(version.id),
            "revision": int(version.revision),
            "content_hash": str(version.content_hash),
            "scope": dict(version.scope or {}),
            "parameters": _validate_policy_parameters(topic, version.parameters),
            "source_authority": str(version.source_authority),
            "decision_event_hash": str(events[-1].event_hash),
            # Approved exception records are digest-bound for auditability.
            # Their rule-specific bypass semantics are deliberately not
            # executable until a typed, independently checked contract exists.
            "exceptions": list(version.exceptions or []),
        }
    _validate_sat_p8_calendar_binding(compiled)
    digest_payload = {
        "institution_id": institution_id,
        "academic_year_id": academic_year_id,
        "as_of": as_of.isoformat(),
        "policies": compiled,
    }
    snapshot = ApprovedAcademicPolicySnapshot(
        institution_id=institution_id,
        academic_year_id=academic_year_id,
        as_of=as_of,
        policies=compiled,
        policy_sha256=_digest(digest_payload),
    )
    try:
        from app.observability import current_trace_session

        sess = current_trace_session()
        if sess is not None:
            sess.update_header(
                institution_id=institution_id,
                academic_year_id=academic_year_id,
                policy_snapshot_digest=snapshot.policy_sha256,
            )
            sess.policy_snapshot = {
                "status": "APPROVED",
                "institution_id": institution_id,
                "academic_year_id": academic_year_id,
                "as_of": as_of.isoformat(),
                "policy_sha256": snapshot.policy_sha256,
                "topics": {
                    t: {
                        "version_id": rec["version_id"],
                        "revision": rec["revision"],
                        "source_authority": rec["source_authority"],
                        "applicable": (rec.get("parameters") or {}).get("applicable", True),
                    }
                    for t, rec in compiled.items()
                },
            }
            for t, rec in compiled.items():
                sess.policy_execution_trace.append({
                    "topic": t,
                    "status": "COMPILED",
                    "version_id": rec["version_id"],
                    "source_authority": rec["source_authority"],
                    "applicable": (rec.get("parameters") or {}).get("applicable", True),
                })
            sess.mark_capability(
                "CAP-SYS-01",
                invoked=True,
                completed=True,
                output_produced=True,
                output_consumed=True,
                runtime_caller="app.services.academic_policy_compiler.compile_approved_policy_snapshot",
                output_summary=f"{len(compiled)}/13 topics compiled, sha256={snapshot.policy_sha256[:12]}",
            )
            sess.emit(
                "RULE_SELECTED",
                phase="policy_compilation",
                component="academic_policy_compiler.compile_approved_policy_snapshot",
                applied_rules=sorted(compiled.keys()),
                metadata={"policy_sha256": snapshot.policy_sha256},
            )
    except Exception:
        pass
    return snapshot
