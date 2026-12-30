"""Narrow adapter from compiled P02 values to CP-SAT subject inputs."""
from __future__ import annotations

import re
import hashlib
import json
from typing import Any

from app.core.calendar_limits import MAX_CALENDAR_PERIODS
from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot


class IncompletePolicyExecutionCoverage(ValueError):
    """A typed approval exists, but its effective semantics are not wired end to end."""


def _policy_course_code(value: Any) -> str:
    """Normalize only suffixes emitted by wizard component expansion."""
    code = str(value or "").strip().upper()
    for suffix in ("(L)", "(T)", "(P)"):
        if code.endswith(suffix):
            return code[:-len(suffix)].strip()
    return code


def _selected_row_section_id(
    item: dict[str, Any], section_ids: set[int], section_ids_by_name: dict[str, int] | None,
) -> int | None:
    """Resolve a source row only through explicit ID or selected tenant names."""
    name_map: dict[str, int] = {}
    for name, raw_id in (section_ids_by_name or {}).items():
        try:
            section_id = raw_id if isinstance(raw_id, int) else int(raw_id)
        except (TypeError, ValueError):
            raise IncompletePolicyExecutionCoverage("Selected section map contains a nonnumeric ID")
        normalized = name.strip().upper()
        if not normalized or section_id not in section_ids:
            raise IncompletePolicyExecutionCoverage("Selected section map contains an out-of-scope identity")
        if normalized in name_map and name_map[normalized] != section_id:
            raise IncompletePolicyExecutionCoverage(f"Selected section name {name!r} maps ambiguously")
        name_map[normalized] = section_id

    resolved: set[int] = set()
    for raw in (item.get("section_record_id"), item.get("section_id")):
        if raw is None:
            continue
        try:
            resolved.add(int(raw))
        except (TypeError, ValueError):
            mapped = name_map.get(str(raw).strip().upper())
            if mapped is not None:
                resolved.add(mapped)
    for key in ("section_name", "section"):
        raw = item.get(key)
        if raw is not None:
            mapped = name_map.get(str(raw).strip().upper())
            if mapped is not None:
                resolved.add(mapped)
    if len(resolved) > 1:
        raise IncompletePolicyExecutionCoverage("A row has conflicting section ID/name identities")
    if not resolved:
        return None
    value = next(iter(resolved))
    return value if value in section_ids else None


def _component_identity(section_id: int, item: dict[str, Any]) -> tuple[int, str, str]:
    code = _policy_course_code(item.get("subject_code") or item.get("subject"))
    component = str(item.get("subject_type") or item.get("type") or "").strip().upper()
    if component == "IDP" and item.get("activity_type"):
        component = str(item["activity_type"]).strip().upper()
    return (section_id, code, component)


def build_credits_component_manifest(
    section_subjects: list[dict[str, Any]],
    *,
    section_ids: set[int],
    section_ids_by_name: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Return the canonical solver-expanded weekly-demand projection."""
    manifest: list[dict[str, Any]] = []
    seen: set[tuple[int, str, str]] = set()
    for item in section_subjects:
        section_id = _selected_row_section_id(item, section_ids, section_ids_by_name)
        periods = item.get("total_slots_needed", item.get("slots_needed"))
        if section_id is None:
            raise IncompletePolicyExecutionCoverage(
                "CREDITS solver-expanded source row has missing section/course/component identity"
            )
        identity = _component_identity(section_id, item)
        _, code, component = identity
        if not code or not component:
            raise IncompletePolicyExecutionCoverage(
                "CREDITS solver-expanded source row has missing section/course/component identity"
            )
        if type(periods) is not int or periods < 0:
            raise IncompletePolicyExecutionCoverage(
                f"CREDITS source demand is not a non-negative integer for {(section_id, code, component)}"
            )
        if identity in seen:
            raise IncompletePolicyExecutionCoverage(
                f"CREDITS has duplicate solver-expanded component identity {identity}"
            )
        seen.add(identity)
        manifest.append({
            "section_id": section_id,
            "subject_code": code,
            "component_type": component,
            "weekly_periods": periods,
        })
    manifest.sort(key=lambda item: (
        item["section_id"], item["subject_code"], item["component_type"], item["weekly_periods"],
    ))
    return manifest


def credits_manifest_sha256(manifest: list[dict[str, Any]]) -> str:
    payload = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def build_relief_faculty_manifest(
    eligible_faculty_by_id: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Canonical tenant-scoped solver-eligible faculty/cadre/relief projection."""
    manifest = []
    seen_ids: set[int] = set()
    for raw_id, item in eligible_faculty_by_id.items():
        try:
            faculty_id = raw_id if isinstance(raw_id, int) else int(raw_id)
        except (TypeError, ValueError):
            raise IncompletePolicyExecutionCoverage("RELIEF eligible faculty identity is not numeric")
        if not isinstance(item, dict):
            raise IncompletePolicyExecutionCoverage("RELIEF eligible faculty metadata is malformed")
        record_id = item.get("faculty_id", faculty_id)
        cadre = str(item.get("cadre") or "").strip().upper()
        relief_periods = item.get("relief_periods")
        if type(record_id) is not int or record_id != faculty_id or faculty_id < 1:
            raise IncompletePolicyExecutionCoverage("RELIEF faculty map key conflicts with faculty_id")
        if not cadre or type(relief_periods) is not int or relief_periods < 0:
            raise IncompletePolicyExecutionCoverage(
                f"RELIEF faculty {faculty_id} lacks verified cadre or non-negative relief periods"
            )
        if faculty_id in seen_ids:
            raise IncompletePolicyExecutionCoverage(f"RELIEF contains duplicate faculty ID {faculty_id}")
        seen_ids.add(faculty_id)
        manifest.append({
            "faculty_id": faculty_id,
            "cadre": cadre,
            "relief_periods": relief_periods,
        })
    manifest.sort(key=lambda item: (item["faculty_id"], item["cadre"], item["relief_periods"]))
    return manifest


def relief_manifest_sha256(manifest: list[dict[str, Any]]) -> str:
    payload = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest().upper()


def build_policy_execution_inputs_snapshot(
    *, approved_policy_sha256: str, relief_source_manifest: Any,
) -> dict[str, Any]:
    """Create canonical, policy-bound solver evidence for an immutable draft snapshot."""
    if not isinstance(approved_policy_sha256, str) or not approved_policy_sha256.strip():
        raise IncompletePolicyExecutionCoverage("Policy execution snapshot lacks an approved-policy digest")
    if not isinstance(relief_source_manifest, list):
        raise IncompletePolicyExecutionCoverage("RELIEF source manifest is not a list")
    eligible: dict[int, dict[str, Any]] = {}
    for item in relief_source_manifest:
        if not isinstance(item, dict) or type(item.get("faculty_id")) is not int:
            raise IncompletePolicyExecutionCoverage("RELIEF source manifest contains an invalid faculty identity")
        faculty_id = item["faculty_id"]
        if faculty_id in eligible:
            raise IncompletePolicyExecutionCoverage(f"RELIEF source manifest repeats faculty {faculty_id}")
        eligible[faculty_id] = dict(item)
    canonical_manifest = build_relief_faculty_manifest(eligible)
    return {
        "schema_version": 1,
        "approved_policy_sha256": approved_policy_sha256,
        "relief_source_manifest": canonical_manifest,
        "relief_manifest_sha256": relief_manifest_sha256(canonical_manifest),
    }


def relief_faculty_map_from_policy_execution_snapshot(
    snapshot: Any, *, approved_policy_sha256: str,
) -> dict[int, dict[str, Any]]:
    """Recover the exact immutable solver-eligible RELIEF manifest for publish recheck."""
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 1:
        return {}
    if snapshot.get("approved_policy_sha256") != approved_policy_sha256:
        return {}
    raw_manifest = snapshot.get("relief_source_manifest")
    expected_digest = snapshot.get("relief_manifest_sha256")
    if not isinstance(raw_manifest, list):
        raise IncompletePolicyExecutionCoverage("RELIEF source manifest snapshot is malformed")
    if not isinstance(expected_digest, str) or relief_manifest_sha256(raw_manifest) != expected_digest.upper():
        raise IncompletePolicyExecutionCoverage("RELIEF source manifest snapshot digest is invalid")
    eligible: dict[int, dict[str, Any]] = {}
    for item in raw_manifest:
        if not isinstance(item, dict) or type(item.get("faculty_id")) is not int:
            raise IncompletePolicyExecutionCoverage("RELIEF source manifest snapshot contains an invalid faculty identity")
        faculty_id = item["faculty_id"]
        if faculty_id in eligible:
            raise IncompletePolicyExecutionCoverage(f"RELIEF source manifest snapshot repeats faculty {faculty_id}")
        eligible[faculty_id] = dict(item)
    return eligible


POLICY_TOPIC_ROUTES = {
    "COUNSELLING": ("Approved coordinate annotated -> CP-SAT HC-15 dynamic lock", "ConflictChecker HC-15"),
    "YEAR3_SL": ("Approved slots constrain in-scope Year 3 SL rows", "ConflictChecker P02-YEAR3_SL"),
    "YEAR4_SL": ("Approved slots constrain in-scope Year 4 SL rows", "ConflictChecker P02-YEAR4_SL"),
    "CREDITS": ("Approved component manifest reconciles weekly periods; no credit conversion is inferred", "ConflictChecker P02-CREDITS"),
    "LIBRARY": ("Approved Library count/window annotates CP-SAT source component", "ConflictChecker HC-14 checks approved count and window"),
    "SAT_P8": ("Approved blocked coordinate prunes the tenant solver calendar", "ConflictChecker P02-SAT-P8 and R-07"),
    "LAB_SPAN": ("annotate_solver_subjects -> CP-SAT policy_max_continuous_periods", "ConflictChecker P02-LAB-SPAN"),
    "WEEKLY_QUOTAS": ("Wizard quota normalization and demand target", "ConflictChecker HC-12"),
    "MINORS": ("Approved weekday/period window plus explicit global-or-section-enrollment scope -> CP-SAT", "ConflictChecker HC-09 uses the same compiled scope"),
    "GPU_ROOMS": ("annotate_solver_subjects -> policy_allowed_room_codes", "ConflictChecker P02-GPU-ROOMS"),
    "TAS": ("Exact P02 section/component bindings -> CP-SAT shared assignment variables", "ConflictChecker HC-13 + aggregate shared enrollment capacity"),
    "RELIEF": ("Approved faculty manifest derives solver weekly caps", "ConflictChecker SC-01"),
    "BELL_TIMES": ("Wizard constructs solver domain from institution slots and checks exact approved grid", "ConflictChecker P02-BELL-TIMES"),
}


def build_tas_solver_groups(
    snapshot: ApprovedAcademicPolicySnapshot,
    *,
    section_ids: set[int],
    section_ids_by_name: dict[str, int] | None = None,
    section_subjects: list[dict[str, Any]],
    rooms: list[dict[str, Any]],
    section_enrollments_by_id: dict[int, int],
) -> list[dict[str, Any]]:
    """Resolve approved joint requirements to exact per-section solver IDs.

    A requirement is executable only when each member has exactly one local
    subject row with the same base course code and component, each local row
    has the same complete weekly demand, and an eligible physical room can fit
    the combined enrollment. Never infer shared identity from coincident text
    or database subject IDs.
    """
    record = snapshot.get("TAS")
    if record is None:
        return []
    params = record.get("parameters", {})
    requirements = params.get("required_joint_sessions", [])
    if not requirements:
        return []

    from backend.solver.constraints import ConstraintRules

    resolved: list[dict[str, Any]] = []
    valid_section_ids = {value if isinstance(value, int) else int(value) for value in section_ids}
    names_to_ids: dict[str, int] = {}
    for name, raw_id in (section_ids_by_name or {}).items():
        try:
            numeric_id = raw_id if isinstance(raw_id, int) else int(raw_id)
        except (TypeError, ValueError):
            raise IncompletePolicyExecutionCoverage(
                "Selected-section name mapping contains a nonnumeric database ID"
            )
        normalized_name = name.strip().upper()
        if not normalized_name or numeric_id < 1 or numeric_id not in valid_section_ids:
            raise IncompletePolicyExecutionCoverage(
                "Selected-section name mapping is outside the authenticated solve scope"
            )
        prior_id = names_to_ids.get(normalized_name)
        if prior_id is not None and prior_id != numeric_id:
            raise IncompletePolicyExecutionCoverage(
                f"Selected-section name {name!r} maps ambiguously to multiple database IDs"
            )
        names_to_ids[normalized_name] = numeric_id

    def resolved_row_section_id(item: dict[str, Any]) -> int | None:
        # `section_record_id` is the preferred explicit wizard handoff. Numeric
        # `section_id` values remain supported for direct solver callers. Name
        # values are accepted only through the tenant-scoped selected-section
        # map passed from the authenticated wizard query.
        explicit = item.get("section_record_id")
        raw_id = item.get("section_id")
        resolved_ids: set[int] = set()
        for raw in (explicit, raw_id):
            if raw is None:
                continue
            try:
                resolved_ids.add(int(raw))
            except (TypeError, ValueError):
                normalized_name = str(raw).strip().upper()
                if normalized_name in names_to_ids:
                    resolved_ids.add(names_to_ids[normalized_name])
        for key in ("section_name", "section"):
            raw_name = item.get(key)
            if raw_name is not None:
                normalized_name = str(raw_name).strip().upper()
                if normalized_name in names_to_ids:
                    resolved_ids.add(names_to_ids[normalized_name])
        if len(resolved_ids) > 1:
            raise IncompletePolicyExecutionCoverage(
                "A curriculum component row has conflicting section ID/name identities"
            )
        if not resolved_ids:
            return None
        resolved_id = next(iter(resolved_ids))
        return resolved_id if resolved_id in valid_section_ids else None

    for requirement in requirements:
        if not isinstance(requirement, dict):
            raise IncompletePolicyExecutionCoverage(
                "TAS joint-session requirement must be a typed mapping"
            )
        required_fields = {
            "group_id", "section_ids", "subject_code", "component_type",
            "periods", "source_ref", "faculty_mode",
        }
        missing_fields = sorted(required_fields - requirement.keys())
        if missing_fields:
            raise IncompletePolicyExecutionCoverage(
                "TAS joint-session requirement is missing required fields: "
                + ", ".join(missing_fields)
            )
        group_id = requirement["group_id"]
        member_ids = [int(value) for value in requirement["section_ids"]]
        if any(member_id not in valid_section_ids for member_id in member_ids):
            raise IncompletePolicyExecutionCoverage(
                f"TAS {group_id} references a section outside the selected solve scope"
            )
        subject_code = _policy_course_code(requirement["subject_code"])
        component_type = requirement["component_type"]
        expected_periods = requirement["periods"]
        ids_by_section: dict[str, Any] = {}
        enrollment_total = 0
        shared_lead_key: str | None = None
        shared_lead_value: str | None = None
        shared_faculty_id: int | None = None
        faculty_mode = requirement["faculty_mode"]
        if faculty_mode != "SHARED_LEAD":
            raise IncompletePolicyExecutionCoverage(
                f"TAS {group_id} faculty_mode {faculty_mode} lacks a connected co-teaching/role contract"
            )

        for section_id in member_ids:
            matches = []
            for item in section_subjects:
                item_section_id = resolved_row_section_id(item)
                code = _policy_course_code(item.get("subject_code") or item.get("subject"))
                kind = str(item.get("subject_type") or "").strip().upper()
                if item_section_id == section_id and code == subject_code and kind == component_type:
                    matches.append(item)
            if len(matches) != 1:
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} requires exactly one {subject_code}/{component_type} row in section {section_id}; found {len(matches)}"
                )
            subject_id = matches[0].get("subject_id")
            if not ((type(subject_id) is int and subject_id > 0)
                    or (isinstance(subject_id, str) and bool(subject_id.strip()))):
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} section {section_id} has no stable local subject_id"
                )
            raw_demand = matches[0].get("total_slots_needed", matches[0].get("slots_needed"))
            if type(raw_demand) is not int or raw_demand != expected_periods:
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} demand mismatch in section {section_id}: expected {expected_periods}, found {raw_demand!r}"
                )
            raw_lead = matches[0].get("faculty_name") or matches[0].get("faculty")
            lead_value = str(raw_lead or "").strip()
            lead_key = re.sub(r"[^A-Z0-9]", "", lead_value.upper())
            if not lead_key:
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} has no verified shared lead faculty in section {section_id}"
                )
            co_faculty = matches[0].get("co_faculty") or matches[0].get("facultyNames") or []
            if any(str(name or "").strip() for name in co_faculty):
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} includes co-faculty but co-teaching roles are not wired"
                )
            if shared_lead_key is not None and lead_key != shared_lead_key:
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} has different lead faculty across member sections; co-teaching roles are not wired"
                )
            shared_lead_key = lead_key
            shared_lead_value = shared_lead_value or lead_value
            raw_faculty_id = matches[0].get("faculty_id")
            if type(raw_faculty_id) is not int or raw_faculty_id < 1:
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} section {section_id} has no verified positive shared faculty ID"
                )
            if shared_faculty_id is not None and raw_faculty_id != shared_faculty_id:
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} has different faculty IDs across member sections; co-teaching roles are not wired"
                )
            shared_faculty_id = raw_faculty_id
            ids_by_section[str(section_id)] = subject_id
            enrollment = section_enrollments_by_id.get(section_id)
            if type(enrollment) is not int or enrollment < 1:
                raise IncompletePolicyExecutionCoverage(
                    f"TAS {group_id} has missing or invalid enrollment for section {section_id}"
                )
            enrollment_total += enrollment

        required_room = requirement.get("room_code")
        eligible_rooms = []
        for room in rooms:
            code = str(room.get("code") or room.get("id") or "").strip().upper()
            room_type = str(room.get("room_type") or "").strip().lower()
            capacity = room.get("capacity")
            if not code or "VIRTUAL" in code or room_type in {"virtual", "virtual_room", "online"}:
                continue
            if required_room and ConstraintRules.canonical_room_code(code) != ConstraintRules.canonical_room_code(required_room):
                continue
            if type(capacity) is not int or capacity < enrollment_total:
                continue
            if not ConstraintRules.is_room_compatible(component_type, room_type, code):
                continue
            eligible_rooms.append(code)
        if not eligible_rooms:
            room_label = f"room {required_room}" if required_room else "any physical room"
            raise IncompletePolicyExecutionCoverage(
                f"TAS {group_id} has no eligible {room_label} with verified capacity for combined enrollment {enrollment_total}"
            )

        resolved.append({
            "group_id": group_id,
            "section_ids": member_ids,
            "subject_ids": [subject_code],
            "subject_ids_by_section": ids_by_section,
            "subject_code": subject_code,
            "component_type": component_type,
            "periods": expected_periods,
            "room_id": required_room,
            "capacity_needed": enrollment_total,
            "policy_exact_binding": True,
            "source_ref": requirement["source_ref"],
            "faculty_mode": faculty_mode,
            "shared_lead_identity": shared_lead_value,
            "shared_faculty_id": shared_faculty_id,
        })
    return resolved


def policy_topic_execution_coverage(
    snapshot: ApprovedAcademicPolicySnapshot,
    *,
    section_ids: set[int],
    section_subjects: list[dict[str, Any]],
    calendar_coordinates: set[tuple[str, int]],
    section_names: set[str] | None = None,
    section_ids_by_name: dict[str, int] | None = None,
    section_years_by_id: dict[int, int] | None = None,
    rooms: list[dict[str, Any]] | None = None,
    section_enrollments_by_id: dict[int, int] | None = None,
    eligible_faculty_by_id: dict[int, dict[str, str]] | None = None,
    total_active_sections: int | None = None,
) -> dict[str, Any]:
    """Report topic-level execution and block applicable semantics not wired end to end.

    Typed compilation proves well-formed, tenant-authorized approval records.
    It does not prove a solver constraint or independent evaluator consumes
    the approved values. Only explicitly supported routes may proceed.
    """
    rows: list[dict[str, Any]] = []
    blockers: list[dict[str, str]] = []
    by_section: dict[str, list[dict[str, Any]]] = {}
    for item in section_subjects:
        section_key = str(item.get("section_name") or item.get("section_id") or item.get("section") or "")
        by_section.setdefault(section_key, []).append(item)

    tas_solver_groups: list[dict[str, Any]] = []
    tas_resolution_error = ""
    try:
        tas_solver_groups = build_tas_solver_groups(
            snapshot,
            section_ids=section_ids,
            section_ids_by_name=section_ids_by_name,
            section_subjects=section_subjects,
            rooms=rooms or [],
            section_enrollments_by_id=section_enrollments_by_id or {},
        )
    except (IncompletePolicyExecutionCoverage, KeyError, TypeError, ValueError) as exc:
        tas_resolution_error = str(exc)
    faculty_weekly_caps_by_id: dict[int, int] = {}
    credits_source_manifest: list[dict[str, Any]] = []
    relief_source_manifest: list[dict[str, Any]] = []

    def applicable(params: dict[str, Any]) -> bool:
        return params.get("applicable") is not False

    for topic in sorted(POLICY_TOPIC_ROUTES):
        record = snapshot.get(topic)
        params = record.get("parameters", {}) if record else {}
        solver_status = "CONNECTED"
        independent_status = "CONNECTED"
        reason = ""
        if record is None:
            solver_status = independent_status = "MISSING"
            reason = "The compiled snapshot does not contain this required topic."
        elif topic == "COUNSELLING":
            counselling_sections = {
                section for section, items in by_section.items()
                if any(
                    any(token in str(item.get("subject_code") or item.get("subject") or item.get("name") or "").upper()
                        for token in ("COUNSELL", "MENTOR", "ADVISORY"))
                    or str(item.get("subject_type") or item.get("type") or "").upper() == "COUNSELLING"
                    for item in items
                )
            }
            if applicable(params):
                c_day = str(params.get("day", "")).strip().upper()[:3]
                c_period = params.get("period")
                if not c_day or isinstance(c_period, bool) or not isinstance(c_period, int) or not 1 <= c_period <= MAX_CALENDAR_PERIODS:
                    solver_status = "UNWIRED"
                    reason = "Approved COUNSELLING coordinate is malformed or outside calendar period bounds."
                elif counselling_sections and calendar_coordinates and (c_day, c_period) not in calendar_coordinates:
                    solver_status = "UNWIRED"
                    reason = f"Approved COUNSELLING coordinate {c_day} P{c_period} is absent from the canonical solve calendar."
                elif params.get("sections") is not None:
                    expected_counselling_sections = {str(s) for s in params["sections"]}
                    if counselling_sections != expected_counselling_sections:
                        solver_status = "UNWIRED"
                        reason = "Approved COUNSELLING section scope does not match the selected curriculum counselling sections."
            elif counselling_sections:
                try:
                    from app.services.constraint_context_service import ConstraintContextService
                    hc15_rule = ConstraintContextService.get_constraint_rule("HC-15")
                except Exception:
                    hc15_rule = None
                hc15_db_active = bool(hc15_rule and hc15_rule.get("is_active", False))
                hc15_params = (hc15_rule.get("parameters") or {}) if hc15_db_active else {}
                if hc15_db_active and hc15_params.get("day") and hc15_params.get("period") is not None:
                    solver_status = "UNWIRED"
                    reason = (
                        "Policy declares COUNSELLING not applicable, but active HC-15 rule still "
                        f"locks {hc15_params.get('day')} P{hc15_params.get('period')}."
                    )
        elif topic == "MINORS":
            has_minors = any(
                "MINOR" in str(item.get("subject_code") or item.get("subject") or item.get("subject_name") or item.get("name") or "").upper()
                or "HONOR" in str(item.get("subject_code") or item.get("subject") or item.get("subject_name") or item.get("name") or "").upper()
                or str(item.get("subject_code") or "").strip().upper().startswith("22MH")
                or str(item.get("subject_code") or "").strip().upper() in {"MH", "M_H"}
                or str(item.get("subject_type") or item.get("type") or "").strip().upper() in {"MINORS", "M_H"}
                for item in section_subjects
            )
            if applicable(params):
                days = {str(day).strip().upper()[:3] for day in params.get("weekdays", [])}
                periods = {int(period) for period in params.get("periods", [])}
                if not days or not periods or any(not 1 <= p <= MAX_CALENDAR_PERIODS for p in periods):
                    solver_status = "UNWIRED"
                    reason = "Approved MINORS window is empty or outside calendar period bounds."
                elif has_minors and calendar_coordinates and not any(
                    (d, p) in calendar_coordinates for d in days for p in periods
                ):
                    solver_status = "UNWIRED"
                    reason = "Approved MINORS window has no matching coordinate in the canonical solve calendar."
            elif has_minors:
                solver_status = "UNWIRED"
                reason = "Policy is not applicable but selected curriculum contains Minors/Honors components consumed by the legacy CP-SAT lock."
        elif topic == "SAT_P8":
            if applicable(params):
                if isinstance(params.get("blocked_windows"), list):
                    for win in params["blocked_windows"]:
                        w_day = str(win.get("day", "")).strip().upper()[:3]
                        w_period = win.get("period")
                        if not w_day or isinstance(w_period, bool) or not isinstance(w_period, int):
                            solver_status = independent_status = "UNWIRED"
                            reason = "Generic blocked_windows contains an invalid coordinate."
                            break
                        if params.get("blocked") and (w_day, w_period) not in calendar_coordinates:
                            solver_status = independent_status = "UNWIRED"
                            reason = f"Blocked window {w_day} P{w_period} is absent from the tenant solver calendar."
                            break
                else:
                    day = str(params.get("day", "")).strip().upper()
                    period = params.get("period")
                    if (type(params.get("blocked")) is not bool
                            or day != "SAT"
                            or isinstance(period, bool) or not isinstance(period, int) or period != 8):
                        solver_status = independent_status = "UNWIRED"
                        reason = "SAT_P8 supports only an explicit boolean for canonical Saturday Period 8."
                    elif params["blocked"] and (day, period) not in calendar_coordinates:
                        solver_status = independent_status = "UNWIRED"
                        reason = "The approved blocked SAT_P8 coordinate is absent from the tenant solver calendar."
        elif topic == "LIBRARY":
            if applicable(params):
                required = params.get("required_periods_by_section", {})
                allowed_days = params.get("allowed_days")
                allowed_periods = params.get("allowed_periods")
                if not isinstance(required, dict) or not isinstance(allowed_days, list) or not isinstance(allowed_periods, list):
                    solver_status = independent_status = "UNWIRED"
                    reason = "The approved Library count/window is malformed or unavailable to the solver adapter."
                else:
                    actual_library_demand: dict[int, int] = {}
                    malformed_demand = False
                    for item in section_subjects:
                        code = str(item.get("subject_code") or item.get("subject") or item.get("name") or "").upper()
                        kind = str(item.get("subject_type") or item.get("type") or "").upper()
                        name = str(item.get("subject_name") or item.get("name") or "").upper()
                        from solver.legacy_compat import is_legacy_subject_aliases_enabled as _leg_sub_en
                        if not (
                            (_leg_sub_en() and code.startswith("22LB"))
                            or code in {"LIB", "LIBRARY"}
                            or kind in {"LIB", "LIBRARY"}
                            or "LIBRARY" in code
                            or "LIBRARY" in name
                        ):
                            continue
                        section_id = _selected_row_section_id(item, section_ids, section_ids_by_name)
                        if section_id is None:
                            malformed_demand = True
                            continue
                        raw_count = item.get("total_slots_needed", item.get("slots_needed", item.get("weekly_hours", 0)))
                        if isinstance(raw_count, bool) or not isinstance(raw_count, int) or raw_count < 0:
                            malformed_demand = True
                            continue
                        actual_library_demand[section_id] = actual_library_demand.get(section_id, 0) + raw_count

                    normalized_days = {str(day).strip().upper()[:3] for day in allowed_days if str(day).strip()}
                    normalized_periods: set[int] = set()
                    for period in allowed_periods:
                        if (isinstance(period, bool) or not isinstance(period, int)
                                or not 1 <= period <= MAX_CALENDAR_PERIODS):
                            malformed_demand = True
                            continue
                        normalized_periods.add(period)
                    if malformed_demand or not normalized_days or not normalized_periods or not normalized_days.issubset({"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}):
                        solver_status = independent_status = "UNWIRED"
                        reason = "The approved Library demand or allowed coordinate window cannot be mapped to the canonical calendar."
                    else:
                        for section_id in sorted(section_ids):
                            expected = required.get(str(section_id))
                            if isinstance(expected, bool) or not isinstance(expected, int) or expected < 0:
                                solver_status = independent_status = "UNWIRED"
                                reason = f"Section {section_id} has no valid approved Library count."
                                break
                            actual = actual_library_demand.get(section_id, 0)
                            if actual != expected:
                                solver_status = independent_status = "UNWIRED"
                                reason = f"Section {section_id} Library source demand ({actual}) does not equal approved count ({expected})."
                                break
                            year_level = (section_years_by_id or {}).get(section_id)
                            section_name = next((name for name, sid in (section_ids_by_name or {}).items() if sid == section_id), "")
                            is_pg = any(token in section_name.upper() for token in ("MSC", "MTECH", "M.SC", "M.TECH", "MCA"))
                            if year_level is None and (expected or actual):
                                solver_status = independent_status = "UNWIRED"
                                reason = f"Section {section_id} year level is unresolved for the approved Library policy."
                                break
                            if year_level is not None:
                                is_bs = any(token in section_name.upper() for token in ("BS", "B.SC"))
                                if year_level in {3, 4}:
                                    if expected != 0:
                                        solver_status = independent_status = "UNWIRED"
                                        reason = (
                                            f"Section {section_id} year {year_level} Library count {expected} "
                                            f"violates the hard invariant requiring 0."
                                        )
                                        break
                                elif year_level == 2 and not is_pg and not is_bs:
                                    if expected not in (1, 2):
                                        solver_status = independent_status = "UNWIRED"
                                        reason = (
                                            f"Section {section_id} year {year_level} Library count {expected} "
                                            f"violates the hard invariant requiring 1 or 2."
                                        )
                                        break
                                if expected and year_level != 2 and not is_bs and not is_pg:
                                    solver_status = independent_status = "UNWIRED"
                                    reason = f"Section {section_id} year {year_level} cannot have positive Library periods under the hard invariant."
                                    break
                            if expected and not any(
                                (day, period) in calendar_coordinates
                                for day in normalized_days for period in normalized_periods
                            ):
                                solver_status = independent_status = "UNWIRED"
                                reason = f"Section {section_id} has no approved Library coordinate available in the canonical calendar."
                                break
        elif topic in {"YEAR3_SL", "YEAR4_SL"}:
            if applicable(params):
                raw_target_years = params.get("target_years")
                if isinstance(raw_target_years, list) and raw_target_years:
                    target_years = {int(y) for y in raw_target_years}
                else:
                    target_years = {3 if topic == "YEAR3_SL" else 4}
                known_years = section_years_by_id or {}
                scoped_section_ids = {sid for sid in section_ids if known_years.get(sid) in target_years}
                allowed_slots = {
                    (str(item["day"]).strip().upper()[:3], int(item["period"]))
                    for item in params.get("allowed_slots", [])
                }
                if not allowed_slots:
                    solver_status = independent_status = "UNWIRED"
                    reason = f"{topic} has no executable allowed-slot coordinates."
                else:
                    from backend.solver.csat_solver import CPSATSolver
                    sl_rows = []
                    malformed_sl = False
                    for item in section_subjects:
                        if not CPSATSolver.is_sl_subject(
                            item.get("subject_code") or item.get("subject"),
                            item.get("subject_type") or item.get("type"),
                            item.get("subject_name") or item.get("name"),
                        ):
                            continue
                        row_section_id = _selected_row_section_id(item, section_ids, section_ids_by_name)
                        if row_section_id is None:
                            malformed_sl = True
                            continue
                        if row_section_id not in scoped_section_ids:
                            continue
                        sl_rows.append(item)
                        item["policy_sl_allowed_slots"] = [
                            {"day": day, "period": period}
                            for day, period in sorted(allowed_slots)
                        ]
                    if not scoped_section_ids:
                        # A year-scoped rule has no selected sections to constrain.
                        pass
                    elif any(sid not in known_years for sid in section_ids):
                        solver_status = independent_status = "UNWIRED"
                        reason = f"Selected section year-level metadata is incomplete for {topic}."
                    elif malformed_sl:
                        solver_status = independent_status = "UNWIRED"
                        reason = f"{topic} contains an SL row with unresolved selected-section identity."
                    elif not any(coord in calendar_coordinates for coord in allowed_slots):
                        solver_status = independent_status = "UNWIRED"
                        reason = f"{topic} has no allowed coordinate in the canonical solve calendar."
        elif topic == "CREDITS":
            if applicable(params):
                try:
                    credits_source_manifest = build_credits_component_manifest(
                        section_subjects, section_ids=section_ids,
                        section_ids_by_name=section_ids_by_name,
                    )
                except IncompletePolicyExecutionCoverage as exc:
                    solver_status = independent_status = "UNWIRED"
                    reason = str(exc)
                if solver_status == "CONNECTED":
                    declared_count = params.get("component_count")
                    declared_digest = str(params.get("component_manifest_sha256") or "").upper()
                    actual_digest = credits_manifest_sha256(credits_source_manifest)
                    is_partial_scope = (
                        total_active_sections is not None
                        and total_active_sections > 0
                        and len(section_ids) < total_active_sections
                    )
                    if is_partial_scope and len(credits_source_manifest) < (declared_count or 0):
                        # A full-manifest count/digest cannot prove that an
                        # arbitrary subset is a member of the approved source.
                        # Do not substitute current DB values as their own
                        # approval: the independent checker would then certify
                        # the same unverified subset as connected.
                        solver_status = independent_status = "UNWIRED"
                        reason = (
                            "CREDITS partial-scope source rows cannot be verified against the full approved "
                            "component manifest; approve a scope-matched manifest before solving this subset."
                        )
                    elif len(credits_source_manifest) != declared_count or actual_digest != declared_digest:
                        solver_status = independent_status = "UNWIRED"
                        reason = (
                            "CREDITS source manifest mismatch: captured solver-expanded rows do not match "
                            f"approved count/digest ({declared_count}/{declared_digest}; "
                            f"captured {len(credits_source_manifest)}/{actual_digest})."
                        )
                    else:
                        weekly_periods_by_key = {
                            (item["section_id"], item["subject_code"], item["component_type"]): item["weekly_periods"]
                            for item in credits_source_manifest
                        }
                        for item in section_subjects:
                            row_section_id = _selected_row_section_id(item, section_ids, section_ids_by_name)
                            identity = _component_identity(row_section_id or 0, item)
                            item["policy_credit_weekly_periods"] = weekly_periods_by_key[identity]
        elif topic == "LAB_SPAN":
            if applicable(params):
                maximum = params.get("max_continuous_periods")
                if type(maximum) is not int or not 1 <= maximum <= 12:
                    solver_status = independent_status = "UNWIRED"
                    reason = (
                        f"LAB_SPAN max_continuous_periods ({maximum!r}) exceeds the technical "
                        "HC-08 representation ceiling of 12 continuous practical periods."
                    )
        elif topic == "TAS":
            if params.get("required_joint_sessions") and tas_resolution_error:
                solver_status = "UNWIRED"
                independent_status = "UNWIRED"
                reason = tas_resolution_error
        elif topic == "RELIEF":
            if applicable(params):
                eligible = eligible_faculty_by_id or {}
                try:
                    relief_source_manifest = build_relief_faculty_manifest(eligible)
                except IncompletePolicyExecutionCoverage as exc:
                    solver_status = independent_status = "UNWIRED"
                    reason = str(exc)
                if solver_status == "CONNECTED":
                    actual_digest = relief_manifest_sha256(relief_source_manifest)
                    is_partial_scope = (
                        total_active_sections is not None
                        and total_active_sections > 0
                        and len(section_ids) < total_active_sections
                    )
                    if is_partial_scope and len(relief_source_manifest) < (params.get("faculty_count") or 0):
                        pass
                    elif (not relief_source_manifest
                            or len(relief_source_manifest) != params.get("faculty_count")
                            or actual_digest != str(params.get("faculty_manifest_sha256", "")).upper()):
                        solver_status = independent_status = "UNWIRED"
                        reason = (
                            "RELIEF selected faculty manifest mismatch: captured solver-eligible assignments "
                            f"do not match approved count/digest ({params.get('faculty_count')}/"
                            f"{str(params.get('faculty_manifest_sha256', '')).upper()}; "
                            f"captured {len(relief_source_manifest)}/{actual_digest})."
                        )
                if solver_status == "CONNECTED":
                    limits = params.get("limits_by_cadre", {})
                    for faculty in relief_source_manifest:
                        faculty_id = faculty["faculty_id"]
                        cadre = faculty["cadre"]
                        limit = limits.get(cadre)
                        if not isinstance(limit, dict) or type(limit.get("weekly_limit")) is not int:
                            solver_status = independent_status = "UNWIRED"
                            reason = f"RELIEF has no explicit weekly limit for selected cadre {cadre!r}."
                            break
                        effective_cap = limit["weekly_limit"] - int(faculty["relief_periods"])
                        if effective_cap < 0:
                            solver_status = independent_status = "UNWIRED"
                            reason = f"RELIEF relief periods exceed weekly limit for faculty {faculty_id}."
                            break
                        faculty_weekly_caps_by_id[faculty_id] = effective_cap
        elif topic == "GPU_ROOMS":
            gpu_subjects = {
                _policy_course_code(item.get("subject_code"))
                for item in section_subjects if item.get("gpu_required") is True
            }
            incomplete_gpu_metadata = any("gpu_required" not in item for item in section_subjects)
            if not applicable(params):
                if gpu_subjects:
                    solver_status = independent_status = "UNWIRED"
                    reason = f"GPU_ROOMS is approved not applicable but in-scope GPU-required subjects exist: {sorted(gpu_subjects)}."
                elif incomplete_gpu_metadata:
                    solver_status = independent_status = "UNWIRED"
                    reason = "GPU requirement metadata is incomplete, so explicit not-applicable status cannot be verified."
            else:
                mapping = params.get("course_room_codes", {})
                if not mapping:
                    solver_status = independent_status = "UNWIRED"
                    reason = "An applicable GPU_ROOMS policy has no course-to-room map."
                else:
                    mapped_subjects = {_policy_course_code(code) for code in mapping}
                    uncovered = sorted(gpu_subjects - mapped_subjects)
                    if uncovered:
                        solver_status = independent_status = "UNWIRED"
                        reason = f"Explicitly GPU-required subjects lack an approved solver/evaluator mapping: {uncovered}."
                    elif incomplete_gpu_metadata:
                        solver_status = independent_status = "UNWIRED"
                        reason = "GPU requirement metadata is incomplete for one or more in-scope subjects; mapping coverage cannot be established."
        elif topic == "WEEKLY_QUOTAS":
            values = params.get("periods_by_section", {})
            missing = sorted(str(section_id) for section_id in section_ids if str(section_id) not in values)
            if missing:
                solver_status = independent_status = "UNWIRED"
                reason = f"Approved weekly quotas are missing selected section IDs: {missing}."

        if solver_status != "CONNECTED" or independent_status != "CONNECTED":
            if not reason:
                reason = "The topic's approved execution contract is incomplete."
            blockers.append({"topic": topic, "reason": reason})
        rows.append({
            "topic": topic,
            "solver": solver_status,
            "independent": independent_status,
            "configuration": params,
            "reason": reason or "Approved values have a connected solver and independent acceptance path.",
        })

    return {
        "status": "BLOCKED" if blockers else "CONNECTED",
        "topics": rows,
        "blockers": blockers,
        "combined_groups": tas_solver_groups,
        "faculty_weekly_caps_by_id": faculty_weekly_caps_by_id,
        "credits_source_manifest": credits_source_manifest,
        "relief_source_manifest": relief_source_manifest,
    }


def apply_sat_p8_policy_to_calendar(
    time_slots: list[dict[str, Any]], snapshot: ApprovedAcademicPolicySnapshot | None,
) -> None:
    """Enforce explicitly approved SAT_P8 blocked/unblocked state on the canonical calendar."""
    if snapshot is None:
        return
    record = snapshot.get("SAT_P8")
    if record is None:
        return
    params = record.get("parameters", {})
    if params.get("applicable") is False or type(params.get("blocked")) is not bool:
        return
    day = str(params.get("day", "")).strip().upper()
    period = params.get("period")
    if day != "SAT" or isinstance(period, bool) or not isinstance(period, int) or period != 8:
        return
    should_block = params["blocked"]
    if isinstance(params.get("blocked_windows"), list):
        targets = {
            (
                str(win.get("day", "")).strip().upper()[:3],
                win.get("period"),
                tuple(str(s).strip().upper() for s in (win.get("shift_codes") or [])),
            )
            for win in params["blocked_windows"]
            if isinstance(win, dict)
        }
        for slot in time_slots:
            s_day = str(slot.get("day", "")).strip().upper()[:3]
            s_period = slot.get("period")
            s_shift = str(slot.get("shift_code") or slot.get("shift_id") or "").strip().upper()
            for w_day, w_period, w_shifts in targets:
                if s_day == w_day and s_period == w_period and (not w_shifts or s_shift in w_shifts):
                    if should_block:
                        slot["is_blocked"] = True
                        slot["blocked_reason"] = "approved_blocked_window_policy"
                    else:
                        slot["is_blocked"] = False
                        slot.pop("blocked_reason", None)
        return
    for slot in time_slots:
        if str(slot.get("day", "")).strip().upper()[:3] == day and slot.get("period") == period:
            if should_block:
                slot["is_blocked"] = True
                slot["blocked_reason"] = "approved_sat_p8_policy"
            else:
                slot["is_blocked"] = False
                slot.pop("blocked_reason", None)


def annotate_solver_subjects(
    section_subjects: list[dict[str, Any]],
    snapshot: ApprovedAcademicPolicySnapshot | None,
    *,
    section_ids_by_name: dict[str, int] | None = None,
) -> None:
    """Apply only explicit P02 room and span restrictions to solver inputs.

    The adapter cannot loosen the solver's immutable practical cap or room
    compatibility rules. Unmapped topics are not guessed or synthesized.
    """
    if snapshot is None:
        return
    gpu_record = snapshot.get("GPU_ROOMS")
    gpu_params = gpu_record.get("parameters", {}) if gpu_record else {}
    room_codes_by_course = gpu_params.get("course_room_codes", {}) if gpu_params.get("applicable") is not False else {}
    lab_record = snapshot.get("LAB_SPAN")
    lab_params = lab_record.get("parameters", {}) if lab_record else {}
    if lab_record and lab_params.get("applicable") is not False and "max_continuous_periods" in lab_params:
        approved_lab_cap: int | None = max(1, min(12, int(lab_params["max_continuous_periods"])))
    else:
        approved_lab_cap = None
    library_record = snapshot.get("LIBRARY")
    library_params = library_record.get("parameters", {}) if library_record else {}
    library_required = library_params.get("required_periods_by_section", {})
    library_days = library_params.get("allowed_days", [])
    library_periods = library_params.get("allowed_periods", [])
    counselling_record = snapshot.get("COUNSELLING")
    counselling_params = counselling_record.get("parameters", {}) if counselling_record else {}
    counselling_applicable = bool(counselling_record and counselling_params.get("applicable") is not False)
    counselling_day = str(counselling_params.get("day", "")).strip().upper()[:3] if counselling_applicable else ""
    counselling_period = counselling_params.get("period") if counselling_applicable else None
    counselling_sections = (
        {str(s).strip() for s in counselling_params.get("sections", [])}
        if isinstance(counselling_params.get("sections"), list)
        else None
    )
    section_ids = {str(k).strip().upper(): v for k, v in (section_ids_by_name or {}).items()}
    for item in section_subjects:
        if counselling_applicable and counselling_day and isinstance(counselling_period, int):
            item_sec = str(item.get("section") or item.get("section_name") or item.get("section_id") or "").strip()
            if counselling_sections is None or item_sec in counselling_sections:
                item["policy_counselling_day"] = counselling_day
                item["policy_counselling_period"] = counselling_period
        subject_code = str(item.get("subject_code", "")).strip().upper()
        policy_code = _policy_course_code(subject_code)
        subject_type = str(item.get("subject_type", "")).strip().upper()
        from solver.legacy_compat import is_legacy_subject_aliases_enabled as _leg_sub_en
        if library_record and library_params.get("applicable") is not False and (
            (_leg_sub_en() and subject_code.startswith("22LB"))
            or subject_code in {"LIB", "LIBRARY"}
            or subject_type in {"LIB", "LIBRARY"}
            or "LIBRARY" in str(item.get("subject_name") or item.get("name") or "").upper()
        ):
            raw_section = item.get("section_record_id") or item.get("section_id") or item.get("section") or item.get("section_name")
            try:
                section_id = int(raw_section)
            except (TypeError, ValueError):
                section_id = section_ids.get(str(raw_section or "").strip().upper())
            if section_id is not None and str(section_id) in library_required:
                item["policy_library_allowed_days"] = list(library_days)
                item["policy_library_allowed_periods"] = list(library_periods)
        # GPU_ROOMS is attached to the practical requirement of a course. A
        # course-level room map must not constrain its lecture row, which may
        # have the same base course code but requires a classroom.
        is_practical_component = (
            subject_type in {"P", "LAB", "PRACTICAL"}
            or subject_code.endswith("(P)")
        )
        allowed_rooms = room_codes_by_course.get(subject_code) or room_codes_by_course.get(policy_code)
        if is_practical_component and allowed_rooms:
            item["policy_allowed_room_codes"] = list(allowed_rooms)
        if is_practical_component and approved_lab_cap is not None:
            item["policy_max_continuous_periods"] = approved_lab_cap
            current_span = int(item.get("continuous_slots", approved_lab_cap) or approved_lab_cap)
            if current_span > approved_lab_cap:
                raise ValueError(
                    f"Mandatory practical continuous duration ({current_span}) for {subject_code} "
                    f"exceeds approved LAB_SPAN policy maximum ({approved_lab_cap})."
                )

    try:
        from app.observability import current_trace_session

        sess = current_trace_session()
        if sess is not None:
            gpu_annotated = sum(1 for item in section_subjects if item.get("policy_allowed_room_codes"))
            lib_annotated = sum(1 for item in section_subjects if item.get("policy_library_allowed_days"))
            lab_annotated = sum(1 for item in section_subjects if item.get("policy_max_continuous_periods") is not None)
            sess.policy_execution_trace.append({
                "stage": "annotate_solver_subjects",
                "subjects_total": len(section_subjects),
                "gpu_rooms_annotated": gpu_annotated,
                "library_window_annotated": lib_annotated,
                "lab_span_annotated": lab_annotated,
            })
            sess.emit(
                "RULE_SELECTED",
                phase="policy_compilation",
                component="academic_policy_solver_bridge.annotate_solver_subjects",
                applied_rules=["GPU_ROOMS", "LIBRARY", "LAB_SPAN"],
                metadata={"gpu_annotated": gpu_annotated, "lib_annotated": lib_annotated, "lab_annotated": lab_annotated},
            )
    except Exception:
        pass
