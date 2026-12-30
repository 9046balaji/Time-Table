"""Compact, observational trace of demand through timetable generation.

This module does not normalize demand. It records the period totals and stable
digests at boundaries that have intentionally different semantics.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from typing import Any, Iterable, Mapping


def _periods(row: Mapping[str, Any]) -> int:
    for key in (
        "total_slots_needed", "slots_needed", "required_slots", "weekly_hours",
        "normalized_required_periods", "normalized_solver_demand", "raw_required_periods",
    ):
        value = row.get(key)
        if value is not None:
            return int(value)
    return 0


def _identity(row: Mapping[str, Any]) -> str | None:
    source_id = row.get("section_subject_record_id") or row.get("section_subject_id")
    activity = str(row.get("activity_type") or "").strip().upper()
    if source_id is not None and activity in {"L", "T", "P"}:
        return f"source:{int(source_id)}:{activity}"
    # Request-supplied components have no SectionSubject row. Keep their
    # identity explicit, but do not pretend they are DB source components.
    section = row.get("section_record_id") or row.get("section_id") or row.get("section") or ""
    code = str(row.get("subject_code") or "").strip().upper()
    kind = str(row.get("subject_type") or activity or "").strip().upper()
    if code and section:
        return f"request:{section}:{code}:{kind}"
    return None


def _has_exact_source_ltp_identity(row: Mapping[str, Any]) -> bool:
    return (
        (row.get("section_subject_record_id") is not None or row.get("section_subject_id") is not None)
        and str(row.get("activity_type") or "").strip().upper() in {"L", "T", "P"}
    )


def _row_payload(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    payload = []
    for row in rows:
        payload.append({
            "identity": _identity(row),
            "section_subject_record_id": row.get("section_subject_record_id") or row.get("section_subject_id"),
            "section_record_id": row.get("section_record_id"),
            "section": row.get("section_name") or row.get("section") or row.get("section_id"),
            "subject_record_id": row.get("subject_record_id"),
            "subject_code": str(row.get("subject_code") or "").strip().upper(),
            "activity_type": str(row.get("activity_type") or "").strip().upper() or None,
            "subject_type": str(row.get("subject_type") or "").strip().upper() or None,
            "periods": _periods(row),
        })
    return sorted(payload, key=lambda item: json.dumps(item, sort_keys=True, default=str))


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest().upper()


def _component_periods(rows: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    totals: dict[str, int] = defaultdict(int)
    for row in rows:
        identity = _identity(row)
        if identity is not None:
            totals[identity] += _periods(row)
    return dict(totals)


def _report_stage(name: str, report: Any) -> dict[str, Any] | None:
    if not isinstance(report, Mapping):
        return None
    try:
        periods = int(report.get("total_normalized_demand", report.get("normalized_required_periods", 0)) or 0)
    except (TypeError, ValueError):
        return None
    component_rows = []
    for section in report.get("section_details", []) or []:
        if not isinstance(section, Mapping):
            continue
        for item in section.get("items", []) or []:
            if isinstance(item, Mapping):
                component_rows.append({**item, "section_name": section.get("section_name")})
    payload = _row_payload(component_rows)
    return {
        "name": name,
        "component_rows": len(component_rows),
            "identified_components": sum(row["identity"] is not None for row in payload),
        "periods": periods,
        "snapshot_sha256": _digest({"periods": periods, "components": payload}),
        "source": "canonical_demand_report",
    }


def build_demand_stage_trace(
    *,
    source_components: list[Mapping[str, Any]],
    wizard_components: list[Mapping[str, Any]],
    solver_demand_report: Any,
    acceptance_demand_report: Any,
    profile: str,
) -> dict[str, Any]:
    """Summarize source, pre-solver, solver-ledger and API-acceptance demand.

    Deltas are observations only; this function never adjusts rows or gates a
    solve. Source-to-wizard component deltas are emitted only for exact
    SectionSubject ID + L/T/P identity matches.
    """
    source_payload = _row_payload(source_components)
    wizard_payload = _row_payload(wizard_components)
    source_periods = sum(item["periods"] for item in source_payload)
    wizard_periods = sum(item["periods"] for item in wizard_payload)
    source_components_by_key = _component_periods(source_components)
    wizard_components_by_key = _component_periods(wizard_components)
    common_keys = source_components_by_key.keys() & wizard_components_by_key.keys()
    component_deltas = [
        {
            "identity": key,
            "source_periods": source_components_by_key[key],
            "wizard_periods": wizard_components_by_key[key],
            "delta_periods": wizard_components_by_key[key] - source_components_by_key[key],
        }
        for key in sorted(common_keys)
        if source_components_by_key[key] != wizard_components_by_key[key]
    ]
    stages: list[dict[str, Any]] = [
        {
            "name": "database_source_components",
            "component_rows": len(source_payload),
            "identified_components": sum(_has_exact_source_ltp_identity(row) for row in source_components),
            "periods": source_periods,
            "snapshot_sha256": _digest(source_payload),
            "source": "section_subjects_LTP_before_wizard_transforms",
        },
        {
            "name": "wizard_solver_input",
            "component_rows": len(wizard_payload),
            "identified_components": sum(_has_exact_source_ltp_identity(row) for row in wizard_components),
            "periods": wizard_periods,
            "snapshot_sha256": _digest(wizard_payload),
            "source": "section_subjects_after_wizard_transforms_before_CPSAT",
        },
    ]
    solver_stage = _report_stage("solver_demand_ledger", solver_demand_report)
    acceptance_stage = _report_stage("api_acceptance_demand_ledger", acceptance_demand_report)
    if solver_stage is not None:
        stages.append(solver_stage)
    if acceptance_stage is not None:
        stages.append(acceptance_stage)
    deltas = [
        {"from": left["name"], "to": right["name"], "period_delta": right["periods"] - left["periods"]}
        for left, right in zip(stages, stages[1:])
    ]
    return {
        "schema_version": "timetable-demand-stage-trace/1",
        "profile": profile,
        "semantics": "Observational stage totals; stages have different meanings and deltas do not authorize demand changes.",
        "stages": stages,
        "stage_deltas": deltas,
        "source_to_wizard_component_deltas": component_deltas,
        "source_components_without_exact_ltp_identity": sum(not _has_exact_source_ltp_identity(row) for row in source_components),
        "wizard_components_without_exact_ltp_identity": sum(not _has_exact_source_ltp_identity(row) for row in wizard_components),
        "unmatched_source_component_count": len(source_components_by_key.keys() - wizard_components_by_key.keys()),
        "unmatched_wizard_component_count": len(wizard_components_by_key.keys() - source_components_by_key.keys()),
    }
