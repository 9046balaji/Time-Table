"""Read-only, evidence-bounded faculty candidate diagnostics.

Mapped subject/component experience is evidence for review, not an academic
qualification certificate. Time feasibility is assessed only for an explicit
version with digest-validated source placements. No course-prefix exemptions
or default workload limits are invented.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.faculty_availability import FACULTY_AVAILABILITY_STATES, faculty_slot_state

COMPONENT_FIELDS = {
    "L": ("lecture_slots_needed", "lecture_faculty_id"),
    "T": ("tutorial_slots_needed", "tutorial_faculty_id"),
    "P": ("lab_slots_needed", "lab_lead_faculty_id"),
}
DAYS = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}


def require_institution(institution_id: int) -> int:
    if isinstance(institution_id, bool) or not isinstance(institution_id, int) or institution_id <= 0:
        raise ValueError("A positive explicit institution_id is required")
    return institution_id


def faculty_profile(row: dict[str, Any], assigned: int, *,
                    workload_units_comparable: bool = False) -> dict[str, Any]:
    """Use stored settings exactly and compare cap only with approved units.

    Database caps are expressed in hours while curriculum demand is counted in
    periods. Until an owner-approved period-to-hour conversion is supplied,
    capacity and surplus remain unknown even when the numeric cap is valid.
    """
    cap, relief, daily = row.get("max_hours_per_week"), row.get("relief_hours"), row.get("max_daily_classes")
    valid = (isinstance(cap, int) and not isinstance(cap, bool) and 1 <= cap <= 60
             and isinstance(relief, int) and not isinstance(relief, bool) and relief >= 0
             and isinstance(daily, int) and not isinstance(daily, bool) and daily > 0)
    effective: int | None = (max(0, cap - relief) if (isinstance(cap, int) and isinstance(relief, int)) else None) if valid else None
    comparable = bool(valid and workload_units_comparable)
    return {**row, "assigned": assigned, "effective_cap": effective,
            "surplus": (max(0, effective - assigned) if effective is not None and isinstance(assigned, int) else None) if comparable else None,
            "workload_units_comparable": comparable,
            "workload_unit_status": (
                "APPROVED_COMPARABLE" if comparable else "UNVERIFIED_PERIOD_TO_HOUR_CONVERSION"
            ),
            "configuration_status": "VALID" if valid else "UNVERIFIED"}


def apply_observed_version_load(profile: dict[str, Any], observed_periods: int) -> None:
    """Merge persisted timetable occupancy without mixing hours and periods."""
    profile["assigned"] = max(int(profile.get("assigned", 0)), int(observed_periods))
    if profile.get("effective_cap") is not None and profile.get("workload_units_comparable", False):
        profile["surplus"] = max(0, profile["effective_cap"] - profile["assigned"])
    else:
        profile["surplus"] = None


def evaluate_candidate(profile: dict[str, Any], slots_needed: int,
                       placements: list[dict[str, Any]] | None,
                       faculty_busy: set[tuple[str, int]],
                       section_conflicts: set[tuple[str, int]] | None = None,
                       academic_year_id: int | None = None,
                       shift_code: str | None = None) -> dict[str, Any]:
    """Check fixed target coordinates, not a guessed weekly block or global solve."""
    reasons: list[str] = []
    unchecked: list[str] = []
    if profile.get("configuration_status") != "VALID":
        unchecked.append("workload_configuration_unverified")
    elif not profile.get("workload_units_comparable", False):
        unchecked.append("workload_unit_conversion_unverified")
    elif profile["assigned"] + slots_needed > profile["effective_cap"]:
        reasons.append("weekly_cap_reached")
    if not placements or len(placements) != slots_needed:
        unchecked.append("target_placements_unverified")
    else:
        coords = [(str(p["day"]).upper(), int(p["period"])) for p in placements]
        if len(set(coords)) != len(coords):
            reasons.append("section_conflict")
        if section_conflicts and any(c in section_conflicts for c in coords):
            reasons.append("section_conflict")
        if any(c in faculty_busy for c in coords):
            reasons.append("faculty_conflict")
        daily_new = Counter(day for day, _ in coords)
        daily_existing = Counter(day for day, _ in faculty_busy)
        daily_limit = profile.get("max_daily_classes")
        if profile.get("configuration_status") == "VALID" and daily_limit is not None and any(
                daily_existing[day] + count > daily_limit for day, count in daily_new.items()):
            reasons.append("daily_limit_reached")
        availability = profile.get("availability")
        scoped_policy = isinstance(availability, dict) and availability.get("schema_version") == 2
        valid_availability = (isinstance(availability, dict) and bool(availability)
                              and (scoped_policy or all(isinstance(day, str) and day in DAYS
                                      and (isinstance(periods, list)
                                           and all(isinstance(p, int) and not isinstance(p, bool) and 1 <= p <= 16 for p in periods)
                                           or isinstance(periods, dict)
                                           and all(str(period).isdigit() and 1 <= int(period) <= 16
                                                   and str(state).upper() in FACULTY_AVAILABILITY_STATES
                                                   for period, state in periods.items()))
                                      for day, periods in availability.items())))
        if scoped_policy:
            try:
                from app.schemas.faculty import FacultyUpdate
                availability = FacultyUpdate(availability=availability).availability
                valid_availability = bool(academic_year_id is not None and shift_code)
            except (TypeError, ValueError):
                valid_availability = False
        if not valid_availability:
            unchecked.append("availability_unverified")
        # An omitted weekday is unrestricted in the persisted faculty policy;
        # only an explicitly listed day constrains its allowed periods.
        elif any(faculty_slot_state(
                availability, day, period, academic_year_id=academic_year_id,
                shift_code=shift_code) == "UNAVAILABLE" for day, period in coords):
            reasons.append("unavailable_time")
    reasons = list(dict.fromkeys(reasons))
    return {"status": "REJECTED" if reasons else "NOT_EVALUATED" if unchecked else "FEASIBLE_FOR_FIXED_PLACEMENTS",
            "reasons": reasons, "not_evaluated": unchecked}


async def load_diagnostic_context(db: AsyncSession, institution_id: int,
                                  version_id: int | None = None,
                                  *, workload_units_comparable: bool = False) -> dict[str, Any]:
    require_institution(institution_id)
    faculty = [dict(row._mapping) for row in (await db.execute(text("""
        SELECT id,name,designation,cadre,max_hours_per_week,max_daily_classes,relief_hours,availability
        FROM faculty WHERE institution_id=:inst ORDER BY id
    """), {"inst": institution_id})).fetchall()]
    sources = [dict(row._mapping) for row in (await db.execute(text("""
        SELECT ss.*,s.name AS section_name,s.academic_year_id,
               COALESCE(sp.shift_code,'REGULAR') AS shift_code,sub.code AS subject_code,
               sub.full_name AS subject_name,sub.slot_type AS subject_type
        FROM section_subjects ss
        JOIN sections s ON s.id=ss.section_id AND s.institution_id=ss.institution_id
        LEFT JOIN section_profiles sp ON sp.section_id=s.id AND sp.institution_id=s.institution_id
        JOIN subjects sub ON sub.id=ss.subject_id AND sub.institution_id=ss.institution_id
        WHERE ss.institution_id=:inst AND s.is_active=true ORDER BY ss.id
    """), {"inst": institution_id})).fetchall()]
    loads: Counter[int] = Counter()
    competency: dict[int, set[tuple[str, str]]] = defaultdict(set)
    for source in sources:
        for modality, (needed, owner) in COMPONENT_FIELDS.items():
            if source[needed] > 0 and source[owner] is not None:
                fid = int(source[owner])
                loads[fid] += source[needed]
                competency[fid].add((source["subject_code"], modality))
        # Co-instructor demand also consumes weekly capacity. It is not a
        # movable lead-role assignment, but must not disappear from recipients'
        # load/experience profiles.
        co_ids = source.get("lab_co_faculty_ids") or []
        if isinstance(co_ids, str):
            try:
                co_ids = json.loads(co_ids)
            except (TypeError, ValueError):
                co_ids = []
        if isinstance(co_ids, list) and source["lab_slots_needed"] > 0:
            lead_id = source.get("lab_lead_faculty_id")
            for fid in sorted({int(value) for value in co_ids
                               if isinstance(value, int) and not isinstance(value, bool)
                               and value > 0 and value != lead_id}):
                loads[fid] += source["lab_slots_needed"]
                competency[fid].add((source["subject_code"], "P"))
    profiles = {
        int(f["id"]): faculty_profile(f, loads[int(f["id"])], workload_units_comparable=workload_units_comparable)
        for f in faculty
    }
    context: dict[str, Any] = {"sources": sources, "profiles": profiles, "competency": competency,
        "placements": {}, "faculty_busy": defaultdict(set), "section_conflicts": defaultdict(set),
        "version_id": version_id, "timing_status": "NOT_EVALUATED_NO_VERSION"}
    if version_id is None:
        return context
    if isinstance(version_id, bool) or not isinstance(version_id, int) or version_id <= 0:
        raise ValueError("version_id must be positive")
    version = (await db.execute(text("""
        SELECT constraint_config_snapshot FROM timetable_versions WHERE id=:vid AND institution_id=:inst
    """), {"vid": version_id, "inst": institution_id})).first()
    if version is None:
        raise ValueError("Version unavailable for this institution")
    snapshot = (version.constraint_config_snapshot or {}).get("roomless_class_placement_snapshot_v1")
    if not snapshot:
        context["timing_status"] = "NOT_EVALUATED_NO_SOURCE_COMPONENT_BINDING"
        return context
    from app.services.roomless_class_placement_contract import RoomlessClassPlacementSnapshot
    typed = RoomlessClassPlacementSnapshot.model_validate(snapshot)
    # Snapshot hashing omits optional fields whose values are None. Recreate
    # that exact canonical JSON shape after Pydantic validation.
    items = [p.model_dump(mode="json", exclude_none=True) for p in typed.placements]
    digest = hashlib.sha256(json.dumps(items,sort_keys=True,separators=(",", ":"),ensure_ascii=True).encode()).hexdigest()
    if digest != typed.sha256:
        raise ValueError("Placement digest mismatch")
    rows = [dict(r._mapping) for r in (await db.execute(text("""
        SELECT te.id,te.institution_id,te.section_id,te.subject_id,te.time_slot_id,te.faculty_ids,ts.day,ts.period
        FROM timetable_entries te JOIN time_slots ts ON ts.id=te.time_slot_id AND ts.institution_id=te.institution_id
        WHERE te.institution_id=:inst AND te.timetable_version_id=:vid
    """), {"inst": institution_id, "vid": version_id})).fetchall()]
    by_entry = {r["id"]: r for r in rows}
    by_source = {s["id"]: s for s in sources}
    missing_source_ids = sorted({
        int(p["section_subject_id"]) for p in items
        if p.get("section_subject_id") is not None and int(p["section_subject_id"]) not in by_source
    })
    if missing_source_ids:
        inactive_rows = [dict(row._mapping) for row in (await db.execute(text("""
            SELECT ss.*,s.name AS section_name,s.academic_year_id,
                   COALESCE(sp.shift_code,'REGULAR') AS shift_code,sub.code AS subject_code,
                   sub.full_name AS subject_name,sub.slot_type AS subject_type
            FROM section_subjects ss
            JOIN sections s ON s.id=ss.section_id AND s.institution_id=ss.institution_id
            LEFT JOIN section_profiles sp ON sp.section_id=s.id AND sp.institution_id=s.institution_id
            JOIN subjects sub ON sub.id=ss.subject_id AND sub.institution_id=ss.institution_id
            WHERE ss.institution_id=:inst AND ss.id = ANY(:ids)
        """), {"inst": institution_id, "ids": missing_source_ids})).fetchall()] if False else []
        # Cross-dialect fallback for SQLite/PostgreSQL: load all institution sources only if needed.
        extra_rows = [dict(row._mapping) for row in (await db.execute(text("""
            SELECT ss.*,s.name AS section_name,s.academic_year_id,
                   COALESCE(sp.shift_code,'REGULAR') AS shift_code,sub.code AS subject_code,
                   sub.full_name AS subject_name,sub.slot_type AS subject_type
            FROM section_subjects ss
            JOIN sections s ON s.id=ss.section_id AND s.institution_id=ss.institution_id
            LEFT JOIN section_profiles sp ON sp.section_id=s.id AND sp.institution_id=s.institution_id
            JOIN subjects sub ON sub.id=ss.subject_id AND sub.institution_id=ss.institution_id
            WHERE ss.institution_id=:inst ORDER BY ss.id
        """), {"inst": institution_id})).fetchall()]
        for s in extra_rows:
            by_source.setdefault(s["id"], s)
    if len(rows) != len(items) or len(by_entry) != len(rows):
        raise ValueError("Placement/persisted row count mismatch")
    section_coords: dict[tuple[int, str, int], list[int]] = defaultdict(list)
    for p in items:
        row, source = by_entry.get(p["entry_id"]), by_source.get(p["section_subject_id"])
        if not row or not source or p["institution_id"] != institution_id:
            raise ValueError("Placement source or tenant unavailable")
        if any(row[k] != p[k] for k in ("institution_id","section_id","subject_id","time_slot_id","day","period")):
            raise ValueError("Placement/persisted row identity mismatch")
        if source["section_id"] != p["section_id"] or source["subject_id"] != p["subject_id"]:
            raise ValueError("Placement/source identity mismatch")
        key = (source["id"],p["component_type"])
        context["placements"].setdefault(key,[]).append(p)
        coord = (p["day"],p["period"])
        section_coords[(p["section_id"],*coord)].append(p["entry_id"])
        owner = source[COMPONENT_FIELDS[p["component_type"]][1]]
        if owner is not None:
            context["faculty_busy"][int(owner)].add(coord)
        if p["component_type"] == "P":
            for fid in source.get("lab_co_faculty_ids") or []:
                if isinstance(fid, int) and not isinstance(fid, bool) and fid > 0:
                    context["faculty_busy"][fid].add(coord)
        for fid in row.get("faculty_ids") or []:
            if isinstance(fid, int) and not isinstance(fid, bool) and fid > 0:
                context["faculty_busy"][fid].add(coord)
    # Include actual persisted staffing (including co-instructors) in occupancy.
    links = (await db.execute(text("""
        SELECT ef.faculty_id,ts.day,ts.period FROM timetable_entry_faculty ef
        JOIN timetable_entries te ON te.id=ef.timetable_entry_id AND te.institution_id=ef.institution_id
        JOIN time_slots ts ON ts.id=te.time_slot_id AND ts.institution_id=te.institution_id
        WHERE ef.institution_id=:inst AND te.timetable_version_id=:vid
    """), {"inst": institution_id, "vid": version_id})).fetchall()
    for link in links:
        context["faculty_busy"][int(link.faculty_id)].add((str(link.day or "").strip().upper(), int(link.period)))
    for fid, profile in profiles.items():
        # Actual co-teaching/additional assignments can exceed source mappings.
        # Never advertise more weekly capacity than either evidence source allows.
        apply_observed_version_load(profile, len(context["faculty_busy"].get(fid, set())))
    for (sid,day,period), ids in section_coords.items():
        if len(ids)>1:
            context["section_conflicts"][sid].add((day,period))
    context["timing_status"] = "SOURCE_MAPPED_FIXED_PLACEMENTS"
    return context


def component_diagnostic(source: dict[str, Any], modality: str, context: dict[str, Any]) -> dict[str, Any]:
    needed = int(source[COMPONENT_FIELDS[modality][0]])
    from solver.activity_classification import is_self_directed_activity

    if is_self_directed_activity(source.get("subject_type"), source.get("subject_code"), source.get("subject_name")):
        return {"section_subject_id":source["id"],"section_name":source["section_name"],
            "subject_code":source["subject_code"],"subject_name":source["subject_name"],"modality":modality,
            "slots_needed":needed,"category":"CONFIGURED_EXCEPTION_NO_TEACHER_REQUIRED",
            "primary_rejection_reason":"library_or_self_learning_exception",
            "eligible_candidates_count":0,"rejected_candidates_count":0,
            "not_evaluated_candidates_count":0,"eligible_candidates":[],"rejections":[],
            "not_evaluated_candidates":[],
            "notes":"Source demand is retained and reported separately; library and SL/SL-EL do not require a mapped instructor."}
    candidates: list[dict[str, Any]] = []
    for fid, profile in sorted(context["profiles"].items()):
        if (source["subject_code"],modality) not in context["competency"].get(fid,set()):
            continue
        result = evaluate_candidate(profile,needed,context["placements"].get((source["id"],modality)),
            context["faculty_busy"].get(fid,set()),context["section_conflicts"].get(source["section_id"],set()),
            academic_year_id=source.get("academic_year_id"), shift_code=source.get("shift_code"))
        candidates.append({"faculty_id":fid,"faculty_name":profile["name"],
            "match_quality":"RECORDED_EXACT_COURSE_COMPONENT", "surplus_capacity":profile["surplus"], **result})
    eligible = [c for c in candidates if c["status"]=="FEASIBLE_FOR_FIXED_PLACEMENTS"]
    unchecked = [c for c in candidates if c["status"]=="NOT_EVALUATED"]
    rejected = [c for c in candidates if c["status"]=="REJECTED"]
    if eligible:
        reason = "eligible_instructors_available"
    elif unchecked:
        reason = "candidate_feasibility_not_evaluated"
    elif rejected:
        reasons = {r for c in rejected for r in c["reasons"]}
        reason = next(iter(reasons)) if len(reasons)==1 else "multiple_candidate_constraints"
    else:
        reason = "no_recorded_course_component_candidate"
    return {"section_subject_id":source["id"],"section_name":source["section_name"],
        "subject_code":source["subject_code"],"subject_name":source["subject_name"],"modality":modality,
        "slots_needed":needed,"category":"REQUIRES_FACULTY_OWNERSHIP_REVIEW",
        "staffing_requirement":"TEACHER_REQUIRED_UNLESS_SEPARATELY_APPROVED_POLICY_SAYS_OTHERWISE",
        "primary_rejection_reason":reason,"eligible_candidates_count":len(eligible),
        "rejected_candidates_count":len(rejected),"not_evaluated_candidates_count":len(unchecked),
        "eligible_candidates":eligible,"rejections":rejected,"not_evaluated_candidates":unchecked,
        "notes":"Recorded exact course/component teaching is candidate evidence, not certified qualification. No code-based faculty exemption is inferred."}


def summarize_missing_mapping_diagnostics(diagnostics: list[dict[str, Any]]) -> dict[str, Any]:
    """Keep source-demand exceptions visible without calling them staffing gaps."""
    exceptions = [d for d in diagnostics if d.get("category") == "CONFIGURED_EXCEPTION_NO_TEACHER_REQUIRED"]
    teacher_required = [d for d in diagnostics if d.get("category") != "CONFIGURED_EXCEPTION_NO_TEACHER_REQUIRED"]
    return {
        "total_missing_mapping_components": len(diagnostics),
        "total_missing_mapping_periods": sum(int(d["slots_needed"]) for d in diagnostics),
        "configured_exception_components": len(exceptions),
        "configured_exception_periods": sum(int(d["slots_needed"]) for d in exceptions),
        "teacher_required_missing_components": len(teacher_required),
        "teacher_required_missing_periods": sum(int(d["slots_needed"]) for d in teacher_required),
        "total_unstaffed_components": len(teacher_required),
        "total_unstaffed_demand_periods": sum(int(d["slots_needed"]) for d in teacher_required),
        "category_summary": dict(Counter(d["category"] for d in diagnostics)),
        "rejection_reason_summary": dict(Counter(d["primary_rejection_reason"] for d in teacher_required)),
    }


class FacultyShortageDiagnostics:
    @classmethod
    async def diagnose_all_missing_mappings(cls, db: AsyncSession, institution_id: int,
                                            version_id: int | None = None) -> dict[str, Any]:
        context = await load_diagnostic_context(db,institution_id,version_id)
        diagnostics = [component_diagnostic(source,modality,context)
            for source in context["sources"] for modality,(needed,owner) in COMPONENT_FIELDS.items()
            if source[needed]>0 and source[owner] is None]
        summary = summarize_missing_mapping_diagnostics(diagnostics)
        return {"institution_id":institution_id,"version_id":version_id,
            "assessment_status":"READ_ONLY_REVIEW_NOT_ASSIGNMENT",
            "timing_status":context["timing_status"],"qualification_status":"RECORDED_EXPERIENCE_ONLY",
            **summary,
            "diagnostics":diagnostics}
