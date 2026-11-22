"""Fail-closed acceptance contract for provisional class-period coverage.

This contract intentionally answers only whether a candidate covers its
provided canonical section demand. It does not certify policy authority,
faculty assignment, physical rooms, or publication readiness.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any


PROFILE = "PROVISIONAL_CLASS_COVERAGE_ONLY"
ROOM_RULE_CODES = frozenset({"HC-01", "HC-05", "HC-06", "P02-GPU-ROOMS"})


class ClassCoverageAcceptanceError(ValueError):
    """Raised when source-demand or candidate-period evidence is incomplete."""


def _as_nonnegative_int(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ClassCoverageAcceptanceError(f"{field} must be a non-negative integer")
    return value


def _section_key(entry: Mapping[str, Any]) -> str:
    # Prefer the stable human-readable section name when both it and a DB ID
    # are present, so aliases cannot hide a same-section time collision.
    for field in ("section_name", "section", "section_record_id", "section_id"):
        value = entry.get(field)
        if value is not None and str(value).strip():
            return str(value).strip().upper()
    raise ClassCoverageAcceptanceError("Every candidate period must identify its section")


def _slot_key(entry: Mapping[str, Any]) -> tuple[str, str, int]:
    section = _section_key(entry)
    day = str(entry.get("day") or "").strip().upper()[:3]
    period = entry.get("period")
    if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"}:
        raise ClassCoverageAcceptanceError("Every candidate period must use a canonical weekday")
    if isinstance(period, bool) or not isinstance(period, int) or not 1 <= period <= 8:
        raise ClassCoverageAcceptanceError("Every candidate period must use a numbered teaching period 1..8")
    return section, day, period


def _validate_demand_report(
    report: Mapping[str, Any], *, expected_sections: set[str] | None = None,
) -> tuple[dict[str, int], dict[str, int]]:
    if report.get("is_complete") is not True:
        raise ClassCoverageAcceptanceError("Canonical demand report is not complete")

    required = _as_nonnegative_int(report.get("total_normalized_demand"), "total_normalized_demand")
    covered = _as_nonnegative_int(report.get("total_valid_covered_periods"), "total_valid_covered_periods")
    candidate = _as_nonnegative_int(report.get("total_candidate_assignment_periods"), "total_candidate_assignment_periods")
    unscheduled = _as_nonnegative_int(report.get("total_unscheduled_periods"), "total_unscheduled_periods")
    excess = _as_nonnegative_int(report.get("total_excess_periods"), "total_excess_periods")
    unmapped = _as_nonnegative_int(report.get("total_unmapped_periods"), "total_unmapped_periods")
    duplicates = _as_nonnegative_int(report.get("total_duplicate_periods"), "total_duplicate_periods")
    if required == 0:
        raise ClassCoverageAcceptanceError("Cannot accept a zero-demand candidate as a generated timetable")
    if covered != required or unscheduled or excess or unmapped or duplicates:
        raise ClassCoverageAcceptanceError(
            "Demand reconciliation must show exact coverage with no missing, excess, unmapped, or duplicate periods"
        )
    if candidate != required:
        raise ClassCoverageAcceptanceError("Candidate period count must equal reconciled source demand")

    sections = report.get("section_details")
    if not isinstance(sections, list) or not sections:
        raise ClassCoverageAcceptanceError("Demand report must include per-section details")
    section_names: set[str] = set()
    section_required_periods: dict[str, int] = {}
    section_total = 0
    for section in sections:
        if not isinstance(section, Mapping):
            raise ClassCoverageAcceptanceError("Per-section demand detail is malformed")
        name = str(section.get("section_name") or "").strip().upper()
        if not name or name in section_names:
            raise ClassCoverageAcceptanceError("Per-section demand identities must be present and unique")
        section_names.add(name)
        if section.get("is_complete") is not True:
            raise ClassCoverageAcceptanceError(f"Section {name} is not complete")
        section_required = _as_nonnegative_int(section.get("normalized_required_periods"), f"{name}.normalized_required_periods")
        section_covered = _as_nonnegative_int(section.get("valid_covered_periods"), f"{name}.valid_covered_periods")
        section_missing = _as_nonnegative_int(section.get("missing_periods"), f"{name}.missing_periods")
        if section_required != section_covered or section_missing:
            raise ClassCoverageAcceptanceError(f"Section {name} does not have exact required class-period coverage")
        items = section.get("items")
        if not isinstance(items, list) or not items:
            raise ClassCoverageAcceptanceError(f"Section {name} lacks per-course component evidence")
        item_required_total = 0
        for item in items:
            if not isinstance(item, Mapping):
                raise ClassCoverageAcceptanceError(f"Section {name} has malformed course component evidence")
            subject = str(item.get("subject_code") or item.get("subject_id") or "UNKNOWN").strip()
            item_required = _as_nonnegative_int(
                item.get("normalized_required_periods"), f"{name}.{subject}.normalized_required_periods",
            )
            item_covered = _as_nonnegative_int(
                item.get("valid_covered_periods"), f"{name}.{subject}.valid_covered_periods",
            )
            item_missing = _as_nonnegative_int(item.get("missing_periods"), f"{name}.{subject}.missing_periods")
            item_excess = _as_nonnegative_int(item.get("excess_periods"), f"{name}.{subject}.excess_periods")
            item_duplicates = _as_nonnegative_int(
                item.get("duplicate_periods"), f"{name}.{subject}.duplicate_periods",
            )
            if item_required != item_covered or item_missing or item_excess or item_duplicates:
                raise ClassCoverageAcceptanceError(
                    f"Section {name} course component {subject} does not have exact required class-period coverage"
                )
            item_required_total += item_required
        if item_required_total != section_required:
            raise ClassCoverageAcceptanceError(f"Section {name} component demand does not equal its section total")
        section_required_periods[name] = section_required
        section_total += section_required
    if section_total != required:
        raise ClassCoverageAcceptanceError("Per-section demand totals do not equal the report total")
    if expected_sections is not None:
        normalized_expected = {name.strip().upper() for name in expected_sections if name.strip()}
        missing_sections = normalized_expected - section_names
        unexpected_sections = section_names - normalized_expected
        if missing_sections:
            raise ClassCoverageAcceptanceError(
                "Selected section(s) have no complete source-demand evidence: "
                + ", ".join(sorted(missing_sections))
            )
        if unexpected_sections:
            raise ClassCoverageAcceptanceError(
                "Demand report contains section(s) outside the selected scope: "
                + ", ".join(sorted(unexpected_sections))
            )
    return (
        {"required_periods": required, "covered_periods": covered, "sections": len(section_names)},
        section_required_periods,
    )


def _mark_rooms_out_of_scope(matrix: Mapping[str, Any] | None) -> dict[str, Any]:
    result = deepcopy(dict(matrix)) if isinstance(matrix, Mapping) else {}
    rules = result.get("rules")
    if isinstance(rules, dict):
        for code in ROOM_RULE_CODES:
            rule = rules.get(code)
            if isinstance(rule, dict):
                rule.update({
                    "status": "DEFERRED",
                    "violations_count": 0,
                    "evidence": "Physical rooms are outside this acceptance contract and were not evaluated.",
                    "details": [],
                })
        result["hard_deferred_count"] = sum(
            1 for code in ROOM_RULE_CODES
            if isinstance(rules.get(code), Mapping) and rules[code].get("status") == "DEFERRED"
        )
        hard_rules = [rule for rule in rules.values() if isinstance(rule, Mapping) and rule.get("category") == "HARD"]
        summary = result.setdefault("hard_rules_summary", {})
        summary.update({
            "passed": sum(rule.get("status") == "PASS" for rule in hard_rules),
            "failed": sum(rule.get("status") == "FAIL" for rule in hard_rules),
            "not_evaluated": sum(rule.get("status") == "NOT_EVALUATED" for rule in hard_rules),
            "partial": sum(rule.get("status") == "PARTIAL" for rule in hard_rules),
            "deferred": sum(rule.get("status") == "DEFERRED" for rule in hard_rules),
        })
    result["room_assignment_status"] = "OUT_OF_SCOPE"
    result["room_rule_status"] = "DEFERRED"
    result["acceptance_profile"] = PROFILE
    result["operational_validation_status"] = "NOT_EVALUATED"
    # This matrix represents the full operational contract. Preserve its rule
    # evidence but do not leave an old `is_valid=True` signal next to omitted
    # policy, staffing, and physical-room evaluation.
    result["is_valid"] = False
    return result


def accept_provisional_class_coverage(
    *,
    demand_report: Mapping[str, Any],
    entries: list[Mapping[str, Any]],
    constraint_matrix: Mapping[str, Any] | None = None,
    expected_sections: set[str] | None = None,
) -> dict[str, Any]:
    """Accept exact per-section class coverage without certifying readiness.

    ``demand_report`` must be produced by the canonical demand reconciler.
    Candidate entries are independently checked for section/time collisions.
    The returned profile is permanently nonpublishable and reports rooms,
    policy authority, and staffing as separate, unverified dimensions.
    """
    if not isinstance(demand_report, Mapping):
        raise ClassCoverageAcceptanceError("A canonical demand report is required")
    if not isinstance(entries, list) or not entries:
        raise ClassCoverageAcceptanceError("At least one candidate class period is required")
    totals, section_required_periods = _validate_demand_report(
        demand_report, expected_sections=expected_sections,
    )
    occupied: set[tuple[str, str, int]] = set()
    candidate_periods_by_section: dict[str, int] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise ClassCoverageAcceptanceError("Candidate period rows must be objects")
        key = _slot_key(entry)
        if key in occupied:
            raise ClassCoverageAcceptanceError(
                f"Section-time overlap detected for section {key[0]} at {key[1]} period {key[2]}"
            )
        occupied.add(key)
        candidate_periods_by_section[key[0]] = candidate_periods_by_section.get(key[0], 0) + 1
    if len(entries) != totals["required_periods"]:
        raise ClassCoverageAcceptanceError("Candidate row count must equal required class-period demand")
    if candidate_periods_by_section != section_required_periods:
        raise ClassCoverageAcceptanceError(
            "Candidate period counts by section do not equal the reconciled source demand"
        )

    matrix = _mark_rooms_out_of_scope(constraint_matrix)
    return {
        "acceptance_profile": PROFILE,
        "accepted": True,
        "class_coverage_status": "COMPLETE_AGAINST_RECONCILED_SOURCE_DEMAND",
        "class_coverage_basis": "CANONICAL_DEMAND_REPORT",
        "required_periods": totals["required_periods"],
        "covered_periods": totals["covered_periods"],
        "sections": totals["sections"],
        "room_assignment_status": "OUT_OF_SCOPE",
        "room_rule_status": "DEFERRED",
        "academic_policy_status": "UNVERIFIED",
        "staffing_status": "UNVERIFIED",
        "publishable": False,
        "constraint_matrix": matrix,
    }
