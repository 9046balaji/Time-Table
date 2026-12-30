"""Bounded, provenance-friendly solver diagnostics for wizard evidence files."""
from __future__ import annotations

import hashlib
import json
from typing import Any

from backend.solver.diagnostics import bounded_status_demotion_reasons


_CANDIDATE_PREVIEW_FIELDS = (
    "section", "day", "period", "subject", "subject_code", "subject_type", "span_periods",
)
_STAGE_FIELDS = (
    "stage", "status", "entries", "runtime_seconds", "selected_attempt", "preflight_proof_code",
)
_ATTEMPT_FIELDS = (
    "attempt", "kind", "budget_seconds", "status", "runtime_seconds", "entries",
)


def _digest_json(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest().upper()


def bounded_candidate_entries(entries: Any, *, preview_limit: int = 12) -> dict[str, Any]:
    """Return row count, a stable digest, and a small non-faculty preview."""
    rows = entries if isinstance(entries, (list, tuple)) else []
    digest = hashlib.sha256()
    preview: list[dict[str, Any]] = []
    count = 0
    for row in rows:
        if not isinstance(row, dict):
            row = {"value": str(row)}
        payload = json.dumps(
            row, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False,
        ).encode("utf-8")
        digest.update(len(payload).to_bytes(8, "big"))
        digest.update(payload)
        if count < max(0, preview_limit):
            preview.append({key: row[key] for key in _CANDIDATE_PREVIEW_FIELDS if key in row})
        count += 1
    return {
        "row_count": count,
        "rows_sha256": digest.hexdigest().upper(),
        "preview": preview,
        "preview_omitted_count": max(0, count - len(preview)),
    }


def _summarize_stage(stage: Any) -> dict[str, Any]:
    if not isinstance(stage, dict):
        return {"status": "UNRECOGNIZED_STAGE_RECORD"}
    summary = {key: stage[key] for key in _STAGE_FIELDS if key in stage}
    demotion = bounded_status_demotion_reasons(stage.get("status_demotion_reasons"))
    if demotion is not None:
        summary["status_demotion_reasons"] = demotion
    sections = stage.get("sections")
    if isinstance(sections, (list, tuple)):
        summary["sections"] = [str(value)[:120] for value in sections[:12]]
        summary["sections_omitted_count"] = max(0, len(sections) - 12)
    attempts = stage.get("attempts")
    if isinstance(attempts, (list, tuple)):
        attempt_summaries = []
        for attempt in attempts[:8]:
            if not isinstance(attempt, dict):
                continue
            row = {key: attempt[key] for key in _ATTEMPT_FIELDS if key in attempt}
            attempt_demotion = bounded_status_demotion_reasons(attempt.get("status_demotion_reasons"))
            if attempt_demotion is not None:
                row["status_demotion_reasons"] = attempt_demotion
            attempt_summaries.append(row)
        summary["attempts"] = attempt_summaries
        summary["attempt_count"] = len(attempts)
        summary["attempts_omitted_count"] = max(0, len(attempts) - len(attempt_summaries))
    return summary


def bounded_stage_manifest(manifest: Any, *, preview_limit: int = 40) -> dict[str, Any]:
    """Summarize stages while excluding recursively nested CP-SAT diagnostics."""
    stages = manifest if isinstance(manifest, (list, tuple)) else []
    summaries = [_summarize_stage(stage) for stage in stages]
    return {
        "stage_count": len(summaries),
        "stage_summary_sha256": _digest_json(summaries),
        "stages": summaries[:max(0, preview_limit)],
        "stages_omitted_count": max(0, len(summaries) - max(0, preview_limit)),
        "nested_solver_diagnostics_included": False,
    }


def bounded_constraint_matrix(matrix: Any) -> dict[str, Any]:
    """Keep rule-level results and short details, omitting object-rich reports."""
    if not isinstance(matrix, dict):
        return {"available": False}
    raw_rules = matrix.get("rules")
    rules = raw_rules if isinstance(raw_rules, dict) else {}
    bounded_rules: dict[str, dict[str, Any]] = {}
    for code, rule in rules.items():
        if not isinstance(rule, dict):
            continue
        item = {
            key: rule[key] for key in (
                "code", "name", "category", "status", "violations_count", "evaluated_items_count", "evidence",
            ) if key in rule
        }
        details = rule.get("details")
        if isinstance(details, (list, tuple)):
            item["details"] = [str(value)[:300] for value in details[:8]]
            item["details_omitted_count"] = max(0, len(details) - 8)
        bounded_rules[str(code)] = item
    return {
        "available": True,
        "is_valid": matrix.get("is_valid"),
        "total_slots": matrix.get("total_slots"),
        "evaluated_candidate_slots": matrix.get("evaluated_candidate_slots"),
        "total_hard_violations": matrix.get("total_hard_violations"),
        "candidate_input_integrity": matrix.get("candidate_input_integrity"),
        "hard_rules_summary": matrix.get("hard_rules_summary"),
        "soft_rules_summary": matrix.get("soft_rules_summary"),
        "rules": bounded_rules,
    }


def bounded_agent_findings(votes: Any, *, agent_limit: int = 20, issue_limit: int = 3) -> dict[str, Any]:
    """Retain compact agent-level reason codes and examples for veto diagnosis."""
    items = votes if isinstance(votes, (list, tuple)) else []
    result_items: list[dict[str, Any]] = []
    for vote in items[:max(0, agent_limit)]:
        metrics = getattr(vote, "metrics", {})
        metrics = metrics if isinstance(metrics, dict) else {}
        raw_counts = metrics.get("finding_counts_by_rule_id", {})
        counts = raw_counts if isinstance(raw_counts, dict) else {}
        sample_issues = metrics.get("sample_issues", [])
        sample_issues = sample_issues if isinstance(sample_issues, (list, tuple)) else []
        result_items.append({
            "agent": str(getattr(vote, "agent_name", ""))[:100],
            "vote": str(getattr(vote, "vote", ""))[:40],
            "finding_count": int(getattr(vote, "violations_detected", 0) or 0),
            "rationale": str(getattr(vote, "rationale", ""))[:300],
            "finding_counts_by_rule_id": {
                str(key)[:100]: max(0, int(value or 0))
                for key, value in list(counts.items())[:40]
            },
            "sample_issues": [str(issue)[:300] for issue in sample_issues[:max(0, issue_limit)]],
        })
    return {
        "count": len(items),
        "items": result_items,
        "omitted_count": max(0, len(items) - len(result_items)),
    }


def bounded_solver_diagnostic_fields(
    candidate_entries: Any,
    stage_manifest: Any,
    solver_reproducibility: Any = None,
) -> dict[str, Any]:
    result = {
        "candidate_entries_summary": bounded_candidate_entries(candidate_entries),
        "stage_results_summary": bounded_stage_manifest(stage_manifest),
    }
    reproducibility = solver_reproducibility if isinstance(solver_reproducibility, dict) else {}
    snapshot = reproducibility.get("hierarchical_input_snapshot")
    if isinstance(snapshot, dict):
        allowed = (
            "status", "path", "snapshot_sha256", "file_sha256", "bytes",
            "data_classification", "scenario_id",
        )
        result["solver_reproducibility"] = {
            "hierarchical_input_snapshot": {
                key: snapshot[key] for key in allowed if key in snapshot
            },
        }
    return result
