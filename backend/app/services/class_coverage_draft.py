"""Room-independent solver inputs and reporting for class-coverage drafts.

Synthetic venues are only CP-SAT modelling devices. Callers must strip them
before response or persistence and must keep physical room rules deferred.
"""
from __future__ import annotations

from copy import deepcopy
import re
from typing import Any


ROOM_PENDING_PROFILE = "CLASS_COMPLETE_ROOM_PENDING"
PROVISIONAL_CLASS_COVERAGE_PROFILE = "PROVISIONAL_CLASS_COVERAGE_ONLY"
ROOM_RULE_CODES = ("HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS")


def _key(value: Any) -> str:
    return str(value or "").strip().upper()


def _safe_token(value: Any) -> str:
    token = re.sub(r"[^A-Z0-9]+", "-", _key(value)).strip("-")
    return token[:48] or "UNKNOWN"


def build_room_pending_solver_inputs(
    *,
    sections: list[dict[str, Any]],
    section_subjects: list[dict[str, Any]],
    combined_groups: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]],
    list[dict[str, Any]], set[str],
]:
    """Create a unique nonphysical room domain for each class and shared group.

    The solver still needs a room dimension. A unique room per ordinary
    section-subject prevents room non-overlap and symmetry breaking from
    coupling unrelated courses. Authorized combined cohorts share a single
    synthetic venue, preserving their same-time equality. No returned venue is
    a real room and callers must not persist its code.
    """
    selected_sections = deepcopy(sections)
    selected_subjects = deepcopy(section_subjects)
    selected_groups = deepcopy(combined_groups)
    record_to_solver_id: dict[str, Any] = {}
    section_names: dict[str, Any] = {}
    max_capacity = 100000
    for section in selected_sections:
        solver_id = section.get("id") or section.get("name")
        record_id = section.get("section_record_id")
        if record_id is not None:
            record_to_solver_id[str(record_id)] = solver_id
        for alias in (solver_id, section.get("name"), section.get("code")):
            if alias is not None:
                section_names[_key(alias)] = solver_id
        max_capacity = max(max_capacity, int(section.get("strength") or section.get("student_count") or 0) + 1)

    room_by_row: dict[tuple[str, str], str] = {}
    group_rooms: dict[str, str] = {}
    for index, group in enumerate(selected_groups, 1):
        group_code = f"ROOM-PENDING-GROUP-{index:04d}-{_safe_token(group.get('group_id'))}"
        group["room_id"] = group_code
        group_rooms[group_code] = group_code
        bindings = group.get("subject_ids_by_section")
        if isinstance(bindings, dict):
            for section_ref, subject_ref in bindings.items():
                solver_section = record_to_solver_id.get(str(section_ref)) or section_names.get(_key(section_ref))
                if solver_section is not None:
                    room_by_row[(_key(solver_section), _key(subject_ref))] = group_code

    synthetic_rooms_by_code: dict[str, dict[str, Any]] = {}
    synthetic_codes: set[str] = set()
    room_modalities: dict[str, set[str]] = {}
    for index, row in enumerate(selected_subjects, 1):
        section_id = row.get("section_id") or row.get("sectionId") or row.get("section")
        subject_id = row.get("subject_id") or row.get("id")
        subject_code = _key(row.get("subject_code") or row.get("subjectCode"))
        subject_type = _key(row.get("subject_type") or row.get("subjectType") or "L")
        subject_name = row.get("subject_name") or row.get("name") or ""

        from backend.solver.csat_solver import CPSATSolver
        is_virtual = CPSATSolver.is_self_directed_subject(subject_type, subject_code)
        # Only library and SL/EL use the solver's virtual domain. Counselling is
        # a scheduled class with a synthetic room in this roomless profile.
        row.pop("policy_allowed_room_codes", None)
        if is_virtual:
            continue

        room_code = room_by_row.get((_key(section_id), _key(subject_id)))
        if room_code is None:
            # Non-exact legacy combined directives resolve by local subject code.
            for group in selected_groups:
                group_sections = group.get("section_ids") or []
                solver_group_sections = {
                    _key(record_to_solver_id.get(str(value)) or section_names.get(_key(value)) or value)
                    for value in group_sections
                }
                group_codes = {_key(value) for value in (group.get("subject_ids") or [])}
                group_component = _key(group.get("component_type"))
                row_component = _key(row.get("activity_type") or row.get("subject_type") or row.get("subjectType"))
                if group_component and row_component != group_component:
                    continue
                base_code = subject_code.removesuffix("(P)").removesuffix("(T)").strip()
                if _key(section_id) in solver_group_sections and (subject_code in group_codes or base_code in group_codes):
                    room_code = str(group.get("room_id"))
                    break
        if room_code is None:
            room_code = f"ROOM-PENDING-CLASS-{index:05d}-{_safe_token(section_id)}-{_safe_token(subject_id)}"

        normalized = room_code.upper()
        synthetic_codes.add(normalized)
        # Preserve the solver's normal candidate-type filters while making
        # these venues explicitly nonphysical. Shared groups aggregate every
        # bound member's modality below.
        from backend.solver.constraints import ConstraintRules
        import re as _re
        is_practical_modality = (
            subject_type in {"P", "LAB", "PRACTICAL"}
            or "(P)" in subject_code
            or bool(_re.search(r"\bLAB\b", subject_code))
            or ConstraintRules.is_lab_subject(subject_code, subject_type)
        )
        modality = "computer_lab" if is_practical_modality else "classroom"
        room_modalities.setdefault(normalized, set()).add(modality)
        row["policy_allowed_room_codes"] = [room_code]
        synthetic_rooms_by_code.setdefault(normalized, {
            "id": room_code,
            "code": room_code,
            "room_type": modality,
            "capacity": max_capacity,
            "gpu_capable": True,
            "building": f"ROOM_PENDING_{_safe_token(room_code)}",
            "is_available": True,
        })

    # One venue record per distinct shared group, even if multiple member rows
    # reference it. Practical groups need a lab-type candidate domain.
    for room_code in group_rooms:
        normalized = room_code.upper()
        modalities = room_modalities.get(normalized, set())
        modality = "computer_lab" if "computer_lab" in modalities else "classroom"
        if normalized in synthetic_rooms_by_code:
            synthetic_rooms_by_code[normalized]["room_type"] = modality
        else:
            synthetic_rooms_by_code[normalized] = {
                "id": room_code, "code": room_code, "room_type": modality,
                "capacity": max_capacity, "gpu_capable": True,
                "building": f"ROOM_PENDING_{_safe_token(room_code)}", "is_available": True,
            }
            synthetic_codes.add(room_code.upper())

    for section in selected_sections:
        section.pop("anchor_room_id", None)
        section.pop("anchor_room_code", None)
    return selected_sections, selected_subjects, list(synthetic_rooms_by_code.values()), selected_groups, synthetic_codes


def mark_room_rules_deferred(matrix: dict[str, Any]) -> dict[str, Any]:
    """Mark physical-room rules deferred, then recalculate the draft-only gate."""
    result = deepcopy(matrix)
    rules = result.get("rules")
    if not isinstance(rules, dict):
        return result
    original_matrix_valid = result.get("is_valid") is True
    for code in ROOM_RULE_CODES:
        rule = rules.get(code)
        if isinstance(rule, dict):
            rule.update({
                "status": "DEFERRED",
                "violations_count": 0,
                "evidence": "Physical room assignment is pending; this rule was not evaluated and is not a pass.",
                "details": [],
            })
    hard_rules = [rule for rule in rules.values() if rule.get("category") == "HARD"]
    result["total_hard_violations"] = sum(
        int(rule.get("violations_count", 0) or 0)
        for code, rule in rules.items()
        if rule.get("category") == "HARD" and code not in ROOM_RULE_CODES
    )
    summary = result.setdefault("hard_rules_summary", {})
    summary.update({
        "passed": sum(1 for rule in hard_rules if rule.get("status") == "PASS"),
        "failed": sum(1 for rule in hard_rules if rule.get("status") == "FAIL"),
        "not_evaluated": sum(1 for rule in hard_rules if rule.get("status") == "NOT_EVALUATED"),
        "partial": sum(1 for rule in hard_rules if rule.get("status") == "PARTIAL"),
        "deferred": sum(1 for rule in hard_rules if rule.get("status") == "DEFERRED"),
    })
    # The original checker ran on blank rooms only to evaluate time/faculty/
    # section rules. Do not expose its raw room findings as if they were a
    # physical-room audit.
    result["report"] = {"room_rules_status": "DEFERRED"}
    non_room_rules_valid = all(
        rule.get("status") in ("PASS", "NOT_APPLICABLE")
        for code, rule in rules.items()
        if rule.get("category") == "HARD" and code not in ROOM_RULE_CODES
    )
    candidate_integrity_valid = (result.get("candidate_input_integrity") or {}).get("status") == "PASS"
    topic_execution = result.get("policy_topic_execution")
    topic_execution_valid = (
        not isinstance(topic_execution, dict)
        or (topic_execution.get("status") != "BLOCKED" and not topic_execution.get("blockers"))
    )
    policy_compilation_valid = not result.get("policy_compilation_error")
    # Recompute the roomless acceptance gate from its evidence rather than
    # relying on the original aggregate `is_valid`: synthetic/no-room
    # candidates can make room checks look passed, and rule-level status may
    # still have been rejected by a room-only aggregate. Any non-room hard
    # count, non-room rule failure, source-integrity error, or policy blocker
    # still rejects the draft.
    room_only_prior_failure = (
        not original_matrix_valid
        and non_room_rules_valid
        and candidate_integrity_valid
        and topic_execution_valid
        and policy_compilation_valid
        and result.get("total_hard_violations") == 0
    )
    result["is_valid"] = (
        all(rule.get("status") in ("PASS", "NOT_APPLICABLE", "DEFERRED") for rule in hard_rules)
        and non_room_rules_valid
        and candidate_integrity_valid
        and topic_execution_valid
        and policy_compilation_valid
        and (original_matrix_valid or room_only_prior_failure)
    )
    result["acceptance_profile"] = ROOM_PENDING_PROFILE
    result["deferred_hard_rules"] = list(ROOM_RULE_CODES)
    result["hard_deferred_count"] = sum(
        1 for rule in hard_rules if rule.get("status") == "DEFERRED"
    )
    return result


def without_synthetic_rooms(
    entries: list[dict[str, Any]], *, room_assignment_status: str = "PENDING",
) -> list[dict[str, Any]]:
    """Return public/persistent rows without exposing temporary solver venues."""
    cleaned = deepcopy(entries)
    for entry in cleaned:
        entry["room"] = None
        entry["room_id"] = None
        entry["room_code"] = None
        entry["room_name"] = None
        entry["raw_room_text"] = None
        entry["room_assignment_status"] = room_assignment_status
    return cleaned


def is_room_pending_version(version: Any) -> bool:
    snapshot = getattr(version, "constraint_config_snapshot", None)
    return isinstance(snapshot, dict) and snapshot.get("acceptance_profile") == ROOM_PENDING_PROFILE


def is_provisional_class_coverage_version(version: Any) -> bool:
    """Identify drafts that remain nonpublishable even after rooms are assigned."""
    snapshot = getattr(version, "constraint_config_snapshot", None)
    return isinstance(snapshot, dict) and (
        snapshot.get("provisional_class_coverage") is True
        or snapshot.get("class_coverage_acceptance_profile") == PROVISIONAL_CLASS_COVERAGE_PROFILE
    )
