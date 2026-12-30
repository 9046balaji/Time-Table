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


def _normalize_section_name(value: Any) -> str:
    return " ".join(str(value or "").strip().upper().split())


def _normalize_section_id(value: Any) -> str:
    return str(value).strip().upper() if value is not None else ""


def _section_id_values(entry: Mapping[str, Any]) -> list[str]:
    return list(dict.fromkeys(
        normalized
        for field in ("section_record_id", "section_id", "sectionId")
        if (normalized := _normalize_section_id(entry.get(field)))
    ))


def _section_key(
    entry: Mapping[str, Any],
    *,
    section_id_aliases: Mapping[str, str] | None = None,
    section_name_aliases: Mapping[str, str | None] | None = None,
) -> str:
    """Return a canonical ID key, using a unique display-name fallback only for legacy rows."""
    ids = _section_id_values(entry)
    name = next((
        _normalize_section_name(entry.get(field))
        for field in ("section_name", "section", "sectionName")
        if _normalize_section_name(entry.get(field))
    ), "")
    if len(ids) > 1:
        raise ClassCoverageAcceptanceError("Candidate period contains conflicting stable section IDs")
    if ids:
        canonical = (section_id_aliases or {}).get(ids[0], f"ID:{ids[0]}")
        if name and section_name_aliases:
            if name in section_name_aliases:
                named_canonical = section_name_aliases[name]
                # A repeated label is harmless when the stable ID disambiguates it.
                if named_canonical is not None and named_canonical != canonical:
                    raise ClassCoverageAcceptanceError("Candidate section ID conflicts with its display section name")
            elif canonical in section_name_aliases.values():
                raise ClassCoverageAcceptanceError("Candidate section ID conflicts with its display section name")
        return canonical
    if not name:
        raise ClassCoverageAcceptanceError("Every candidate period must identify its section")
    if section_name_aliases and name in section_name_aliases:
        canonical = section_name_aliases[name]
        if canonical is None:
            raise ClassCoverageAcceptanceError(
                f"Display section name {name} is ambiguous; candidate periods must include a stable section ID"
            )
        return canonical
    return f"NAME:{name}"


def _slot_key(
    entry: Mapping[str, Any],
    *,
    section_id_aliases: Mapping[str, str] | None = None,
    section_name_aliases: Mapping[str, str | None] | None = None,
) -> tuple[str, str, int]:
    section = _section_key(
        entry, section_id_aliases=section_id_aliases, section_name_aliases=section_name_aliases,
    )
    day = str(entry.get("day") or "").strip().upper()[:3]
    period = entry.get("period")
    if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"}:
        raise ClassCoverageAcceptanceError("Every candidate period must use a canonical weekday")
    if isinstance(period, bool) or not isinstance(period, int) or not 1 <= period <= 8:
        raise ClassCoverageAcceptanceError("Every candidate period must use a numbered teaching period 1..8")
    return section, day, period


def _validate_demand_report(
    report: Mapping[str, Any], *, expected_sections: set[Any] | None = None,
) -> tuple[dict[str, int], dict[str, int], dict[str, Any]]:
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
    section_keys: set[str] = set()
    section_required_periods: dict[str, int] = {}
    section_id_aliases: dict[str, str] = {}
    section_name_aliases: dict[str, str | None] = {}
    section_labels: dict[str, str] = {}
    section_total = 0
    for section in sections:
        if not isinstance(section, Mapping):
            raise ClassCoverageAcceptanceError("Per-section demand detail is malformed")
        name = _normalize_section_name(section.get("section_name"))
        ids = _section_id_values(section)
        if len(ids) > 1:
            raise ClassCoverageAcceptanceError("Per-section demand detail contains conflicting stable section IDs")
        if ids:
            section_key = f"ID:{ids[0]}"
            section_id_aliases[ids[0]] = section_key
        elif name:
            section_key = f"NAME:{name}"
        else:
            raise ClassCoverageAcceptanceError("Per-section demand identity must include a stable ID or display name")
        if section_key in section_keys:
            raise ClassCoverageAcceptanceError("Per-section demand identities must be unique")
        section_keys.add(section_key)
        section_labels[section_key] = name or ids[0]
        if name:
            if name in section_name_aliases and section_name_aliases[name] != section_key:
                section_name_aliases[name] = None
            else:
                section_name_aliases[name] = section_key
        if ids:
            section_id_aliases[ids[0]] = section_key
        name_for_error = name or ids[0]
        if section.get("is_complete") is not True:
            raise ClassCoverageAcceptanceError(f"Section {name_for_error} is not complete")
        section_required = _as_nonnegative_int(section.get("normalized_required_periods"), f"{name_for_error}.normalized_required_periods")
        section_covered = _as_nonnegative_int(section.get("valid_covered_periods"), f"{name_for_error}.valid_covered_periods")
        section_missing = _as_nonnegative_int(section.get("missing_periods"), f"{name_for_error}.missing_periods")
        if section_required != section_covered or section_missing:
            raise ClassCoverageAcceptanceError(f"Section {name_for_error} does not have exact required class-period coverage")
        items = section.get("items")
        if not isinstance(items, list) or not items:
            raise ClassCoverageAcceptanceError(f"Section {name_for_error} lacks per-course component evidence")
        item_required_total = 0
        for item in items:
            if not isinstance(item, Mapping):
                raise ClassCoverageAcceptanceError(f"Section {name_for_error} has malformed course component evidence")
            subject = str(item.get("subject_code") or item.get("subject_id") or "UNKNOWN").strip()
            item_required = _as_nonnegative_int(
                item.get("normalized_required_periods"), f"{name_for_error}.{subject}.normalized_required_periods",
            )
            item_covered = _as_nonnegative_int(
                item.get("valid_covered_periods"), f"{name_for_error}.{subject}.valid_covered_periods",
            )
            item_missing = _as_nonnegative_int(item.get("missing_periods"), f"{name_for_error}.{subject}.missing_periods")
            item_excess = _as_nonnegative_int(item.get("excess_periods"), f"{name_for_error}.{subject}.excess_periods")
            item_duplicates = _as_nonnegative_int(
                item.get("duplicate_periods"), f"{name_for_error}.{subject}.duplicate_periods",
            )
            if item_required != item_covered or item_missing or item_excess or item_duplicates:
                raise ClassCoverageAcceptanceError(
                    f"Section {name_for_error} course component {subject} does not have exact required class-period coverage"
                )
            item_required_total += item_required
        if item_required_total != section_required:
            raise ClassCoverageAcceptanceError(f"Section {name_for_error} component demand does not equal its section total")
        section_required_periods[section_key] = section_required
        section_total += section_required
    if section_total != required:
        raise ClassCoverageAcceptanceError("Per-section demand totals do not equal the report total")
    if expected_sections is not None:
        normalized_expected: set[str] = set()
        expected_display: dict[str, str] = {}
        for expected in expected_sections:
            normalized_id = _normalize_section_id(expected)
            normalized_name = _normalize_section_name(expected)
            if not normalized_id:
                continue
            if normalized_id in section_id_aliases:
                expected_key = section_id_aliases[normalized_id]
            elif normalized_name in section_name_aliases:
                expected_key = section_name_aliases[normalized_name]
                if expected_key is None:
                    raise ClassCoverageAcceptanceError(
                        f"Expected section name {normalized_name} is ambiguous; use a stable section ID"
                    )
            elif isinstance(expected, int) or normalized_id.isdigit():
                expected_key = f"ID:{normalized_id}"
            else:
                expected_key = f"NAME:{normalized_name}"
            normalized_expected.add(expected_key)
            expected_display[expected_key] = normalized_name or normalized_id
        missing_sections = normalized_expected - section_keys
        unexpected_sections = section_keys - normalized_expected
        if missing_sections:
            raise ClassCoverageAcceptanceError(
                "Selected section(s) have no complete source-demand evidence: "
                + ", ".join(sorted(expected_display.get(key, key.split(":", 1)[-1]) for key in missing_sections))
            )
        if unexpected_sections:
            unexpected_display = [
                section_labels.get(key, key.split(":", 1)[-1])
                if section_labels.get(key, "") not in {section_labels.get(item, "") for item in unexpected_sections if item != key}
                else f"{section_labels.get(key, key)} [{key.split(':', 1)[-1]}]"
                for key in sorted(unexpected_sections)
            ]
            raise ClassCoverageAcceptanceError(
                "Demand report contains section(s) outside the selected scope: "
                + ", ".join(unexpected_display)
            )
    return (
        {"required_periods": required, "covered_periods": covered, "sections": len(section_keys)},
        section_required_periods,
        {"section_id_aliases": section_id_aliases, "section_name_aliases": section_name_aliases},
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
    expected_sections: set[Any] | None = None,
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
    totals, section_required_periods, identity_aliases = _validate_demand_report(
        demand_report, expected_sections=expected_sections,
    )
    occupied: set[tuple[str, str, int]] = set()
    candidate_periods_by_section: dict[str, int] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            raise ClassCoverageAcceptanceError("Candidate period rows must be objects")
        key = _slot_key(
            entry,
            section_id_aliases=identity_aliases["section_id_aliases"],
            section_name_aliases=identity_aliases["section_name_aliases"],
        )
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
