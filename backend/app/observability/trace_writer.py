"""Immutable directory writer for `verification_artifacts/generation_traces/<trace_id>/`."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .generation_trace import (
    GenerationTraceSession,
    canonical_digest,
    sanitize_trace_data,
)
from .root_cause_engine import analyze_trace_root_causes


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(sanitize_trace_data(payload), indent=2, default=str) + "\n",
        encoding="utf-8",
    )


def _write_jsonl(path: Path, rows: Iterable[Dict[str, Any]], *, fallback_marker: Optional[Dict[str, Any]] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    items = list(rows)
    if not items and fallback_marker is not None:
        items = [fallback_marker]
    with path.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(sanitize_trace_data(item), default=str) + "\n")


def _write_csv(path: Path, rows: List[Dict[str, Any]], *, default_columns: Optional[List[str]] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        cols: List[str] = []
        seen = set()
        for r in rows:
            for k in r.keys():
                if k not in seen:
                    seen.add(k)
                    cols.append(str(k))
    else:
        cols = list(default_columns or ["status", "reason"])
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            cleaned = {
                k: (json.dumps(sanitize_trace_data(v), default=str) if isinstance(v, (dict, list)) else sanitize_trace_data(v))
                for k, v in r.items()
            }
            writer.writerow(cleaned)


def _not_executed(reason: str) -> Dict[str, Any]:
    return {"status": "NOT_EXECUTED", "reason": reason}


def _collect_runtime_environment(session: GenerationTraceSession) -> Dict[str, Any]:
    env_info = dict(session.runtime_environment or {})
    versions: Dict[str, Optional[str]] = {}
    for pkg in ("ortools", "sqlalchemy", "fastapi", "celery", "pydantic", "torch", "redis"):
        try:
            mod = __import__(pkg)
            versions[pkg] = getattr(mod, "__version__", "installed")
        except Exception:
            versions[pkg] = None
    env_info.update({
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "pid": os.getpid(),
        "package_versions": versions,
        "trace_mode": session.header.mode.value,
    })
    return env_info


def _build_root_cause_markdown(
    session: GenerationTraceSession,
    analysis: Dict[str, Any],
    summary: Dict[str, Any],
) -> str:
    issues = analysis["root_cause_issue_register"]
    lines = [
        f"# Timetable Generation Root-Cause Diagnostic Report (`{session.trace_id}`)",
        "",
        f"- **Trace Mode:** `{session.header.mode.value}`",
        f"- **Institution / Academic Year:** `{session.header.institution_id}` / `{session.header.academic_year_id}`",
        f"- **Durable Job ID / Worker Attempt:** `{session.header.durable_job_id}` / `{session.header.worker_attempt_id}`",
        f"- **Final Outcome Status:** `{summary.get('final_status')}` (Persistence: `{summary.get('persistence_status')}`, Version ID: `{summary.get('result_timetable_version_id')}`)",
        f"- **Candidate Periods:** `{summary.get('candidate_entries_count')}` | **Valid Demand Covered:** `{summary.get('valid_demand_covered_periods')}` | **Missing:** `{summary.get('unscheduled_demand')}`",
        "",
        "## Root-Cause Issue Register",
        "",
        "| ID | Category | Severity | Confidence | Phase | Module | Summary | External Approval? |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for issue in issues:
        lines.append(
            f"| {issue['issue_id']} | `{issue['category']}` | {issue['severity']} | {issue['confidence']} | "
            f"{issue['affected_phase']} | `{issue['source_module']}` | {issue['actual_behavior']} | "
            f"{'YES' if issue['requires_external_academic_approval'] else 'NO'} |"
        )
    if analysis["algorithm_integration_gaps"]:
        lines.extend([
            "",
            "## Top Algorithm / Service Integration Gaps",
            "",
        ])
        for gap in analysis["algorithm_integration_gaps"][:15]:
            lines.append(f"- **{gap['capability_id']} (`{gap['name']}`)** [{gap['primary_state']}]: {gap['integration_gap']}")
    return "\n".join(lines) + "\n"


def finalize_trace_bundle(session: GenerationTraceSession) -> Optional[Path]:
    """Write all structured trace artifacts into `verification_artifacts/generation_traces/<trace_id>/`."""
    try:
        out_dir = Path(session.header.output_dir or f"verification_artifacts/generation_traces/{session.trace_id}")
        out_dir.mkdir(parents=True, exist_ok=True)
        session.bundle_dir = str(out_dir)

        analysis = analyze_trace_root_causes(session)
        cap_rows = analysis["capability_execution_register"]

        # 00_manifest
        _write_json(out_dir / "00_manifest" / "source_revision.json", {
            "source_revision": session.header.source_revision,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        })
        _write_json(out_dir / "00_manifest" / "runtime_environment.json", _collect_runtime_environment(session))
        _write_csv(out_dir / "00_manifest" / "capability_execution_register.csv", cap_rows)

        # 01_source_data
        _write_json(out_dir / "01_source_data" / "source_manifest.json", {
            "workbooks": session.source_workbooks,
            "db_queries": session.db_queries,
            "master_data_snapshot_digest": session.header.master_data_snapshot_digest,
        })
        _write_json(
            out_dir / "01_source_data" / "extracted_database_snapshot.json",
            session.source_snapshot or _not_executed("No database snapshot captured before run termination"),
        )
        _write_csv(out_dir / "01_source_data" / "curriculum_source.csv", session.curriculum_source_rows,
                   default_columns=["section", "subject_code", "activity_type", "weekly_hours", "faculty_name"])
        _write_csv(out_dir / "01_source_data" / "faculty_source.csv", session.faculty_source_rows,
                   default_columns=["faculty_id", "name", "cadre", "weekly_cap", "daily_cap", "relief_periods"])
        _write_csv(out_dir / "01_source_data" / "room_source.csv", session.room_source_rows,
                   default_columns=["id", "code", "room_type", "capacity", "gpu_capable", "building"])
        _write_csv(out_dir / "01_source_data" / "cohort_source.csv", session.cohort_source_rows,
                   default_columns=["group_id", "section_ids", "subject_ids", "room_id", "source"])
        _write_json(
            out_dir / "01_source_data" / "calendar_source.json",
            session.calendar_source or _not_executed("Calendar source not loaded"),
        )

        # 02_normalization
        _write_csv(out_dir / "02_normalization" / "raw_to_normalized_ledger.csv", session.raw_to_normalized_ledger,
                   default_columns=["section", "subject_code", "activity_type", "raw_units", "normalized_periods", "reason"])
        _write_jsonl(
            out_dir / "02_normalization" / "data_transformation_trace.jsonl",
            session.data_transformation_events,
            fallback_marker=_not_executed("No transformation events recorded"),
        )
        _write_json(
            out_dir / "02_normalization" / "normalized_curriculum.json",
            session.normalized_curriculum if session.normalized_curriculum else _not_executed("Normalization stage did not complete"),
        )
        _write_csv(out_dir / "02_normalization" / "unresolved_data_findings.csv", session.unresolved_data_findings,
                   default_columns=["section", "subject_code", "reason", "severity"])
        _write_json(
            out_dir / "02_normalization" / "solver_input.json",
            session.solver_input_snapshot or _not_executed("Solver input construction did not execute"),
        )

        # 03_policy_constraints
        _write_json(
            out_dir / "03_policy_constraints" / "policy_snapshot.json",
            session.policy_snapshot or _not_executed("Policy snapshot compilation did not execute"),
        )
        _write_csv(out_dir / "03_policy_constraints" / "policy_execution_trace.csv", session.policy_execution_trace,
                   default_columns=["topic", "solver_status", "independent_status", "reason"])
        _write_csv(out_dir / "03_policy_constraints" / "section_rule_applicability.csv", session.section_rule_applicability,
                   default_columns=["section", "rule_id", "applicable", "reason"])
        _write_csv(out_dir / "03_policy_constraints" / "hard_constraint_compilation.csv", session.hard_constraint_compilation,
                   default_columns=["rule_id", "formulation", "affected_variables", "status"])
        _write_csv(out_dir / "03_policy_constraints" / "soft_objective_compilation.csv", session.soft_objective_compilation,
                   default_columns=["rule_id", "weight", "affected_variables", "penalty_formula"])
        _write_csv(out_dir / "03_policy_constraints" / "unsupported_rules.csv", session.unsupported_rules,
                   default_columns=["rule_id", "source", "reason"])

        # 04_algorithms
        _write_jsonl(out_dir / "04_algorithms" / "algorithm_execution_trace.jsonl", session.algorithm_execution_trace,
                     fallback_marker=_not_executed("Solver algorithms not invoked"))
        _write_jsonl(out_dir / "04_algorithms" / "graph_execution_trace.jsonl", session.graph_execution_trace,
                     fallback_marker=_not_executed("Graph preflight / coloring algorithms not invoked"))
        _write_json(
            out_dir / "04_algorithms" / "graph_artifacts" / "graph_summary.json",
            session.graph_artifacts or _not_executed("No graph artifacts generated"),
        )
        _write_csv(out_dir / "04_algorithms" / "warm_start_hints.csv", session.warm_start_hints,
                   default_columns=["source", "section_id", "subject_id", "room_id", "time_slot_id", "mapped_to_model"])
        _write_jsonl(out_dir / "04_algorithms" / "ai_inference_trace.jsonl", session.ai_inference_trace,
                     fallback_marker=_not_executed("No AI model inference invoked"))
        _write_jsonl(out_dir / "04_algorithms" / "rl_operator_trace.jsonl", session.rl_operator_trace,
                     fallback_marker=_not_executed("RL / MAB operator selection not invoked in normal generation"))
        _write_jsonl(out_dir / "04_algorithms" / "alternative_solver_trace.jsonl", session.alternative_solver_trace,
                     fallback_marker=_not_executed("Alternative solvers not invoked"))

        # 05_agents
        _write_jsonl(out_dir / "05_agents" / "agent_execution_trace.jsonl", session.agent_execution_trace,
                     fallback_marker=_not_executed("Domain agents did not execute"))
        _write_jsonl(out_dir / "05_agents" / "tool_invocations.jsonl", session.tool_invocations,
                     fallback_marker=_not_executed("No standalone agent tool invocations during generation"))
        _write_csv(out_dir / "05_agents" / "agent_findings.csv", session.agent_findings,
                   default_columns=["agent_name", "vote", "has_veto_power", "violations_detected", "rationale"])
        _write_json(out_dir / "05_agents" / "arbitration_results.json",
                    session.arbitration_results or _not_executed("MasterArbiterAgent not executed during generation"))
        _write_json(out_dir / "05_agents" / "approval_and_veto_trace.json",
                    session.approval_and_veto_trace or _not_executed("Agent veto gate did not execute"))

        # 06_solver
        _write_json(out_dir / "06_solver" / "solver_configuration.json",
                    session.solver_configuration or _not_executed("Solver did not start"))
        _write_json(out_dir / "06_solver" / "solver_model_summary.json",
                    session.solver_model_summary or _not_executed("CP-SAT model was not built"))
        (out_dir / "06_solver" / "solver_native.log").write_text(
            "\n".join(session.solver_native_logs) if session.solver_native_logs else "# Solver native logs disabled or solver did not run\n",
            encoding="utf-8",
        )
        _write_jsonl(out_dir / "06_solver" / "stage_execution_trace.jsonl", session.stage_execution_trace,
                     fallback_marker=_not_executed("No hierarchical stages executed"))
        _write_csv(out_dir / "06_solver" / "domain_elimination.csv", session.domain_eliminations,
                   default_columns=["section_id", "component_key", "exclusion_reason", "count", "remaining_candidates"])
        _write_csv(out_dir / "06_solver" / "resource_reservations.csv", session.resource_reservations,
                   default_columns=["stage", "resource_type", "resource_key", "slot_key"])
        _write_json(out_dir / "06_solver" / "solver_statistics.json",
                    session.solver_statistics or _not_executed("No solver execution statistics captured"))

        # 07_candidate
        _write_json(out_dir / "07_candidate" / "raw_candidate.json",
                    session.raw_candidate if session.raw_candidate else _not_executed("No solver candidate emitted"))
        rev_dir = out_dir / "07_candidate" / "candidate_revisions"
        rev_dir.mkdir(parents=True, exist_ok=True)
        for idx_rev, rev in enumerate(session.candidate_revisions, 1):
            _write_json(rev_dir / f"rev_{idx_rev:02d}_{rev.get('label', 'revision')}.json", rev)
        if not session.candidate_revisions:
            _write_json(rev_dir / "status.json", _not_executed("No post-solve candidate revisions occurred"))
        _write_json(out_dir / "07_candidate" / "canonical_sessions.json",
                    session.canonical_sessions if session.canonical_sessions else _not_executed("Canonical sessions not produced"))
        _write_csv(out_dir / "07_candidate" / "section_demand_reconciliation.csv", session.section_demand_reconciliation,
                   default_columns=["section", "required_periods", "valid_covered_periods", "missing_periods", "excess_periods", "unmapped_periods", "duplicate_periods"])
        _write_csv(out_dir / "07_candidate" / "missing_demand.csv", session.missing_demand,
                   default_columns=["section", "subject_code", "activity_type", "required", "covered", "missing"])
        _write_csv(out_dir / "07_candidate" / "excess_unmapped_duplicates.csv", session.excess_unmapped_duplicates,
                   default_columns=["section", "subject_code", "anomaly_type", "count"])

        # 08_validation
        _write_json(out_dir / "08_validation" / "independent_constraint_matrix.json",
                    session.independent_constraint_matrix or _not_executed("Independent matrix not evaluated"))
        _write_csv(out_dir / "08_validation" / "hard_rule_evidence.csv", session.hard_rule_evidence,
                   default_columns=["rule_id", "status", "violations_count", "evidence"])
        _write_csv(out_dir / "08_validation" / "soft_objective_evidence.csv", session.soft_objective_evidence,
                   default_columns=["rule_id", "status", "modeled_weight", "measured_value", "evidence"])
        _write_json(out_dir / "08_validation" / "conflict_findings.json",
                    session.conflict_findings or _not_executed("ConflictChecker did not execute"))
        _write_json(out_dir / "08_validation" / "validation_outcome.json",
                    session.validation_outcome or _not_executed("Pre-commit validation gate did not complete"))

        # 09_persistence
        _write_jsonl(out_dir / "09_persistence" / "transaction_trace.jsonl", session.transaction_trace,
                     fallback_marker=_not_executed("Database transaction did not execute"))
        _write_csv(out_dir / "09_persistence" / "candidate_to_database_mapping.csv", session.candidate_to_database_mapping,
                   default_columns=["candidate_index", "db_entry_id", "section_id", "subject_id", "time_slot_id", "room_id", "faculty_ids", "entry_type", "span_periods"])
        _write_json(out_dir / "09_persistence" / "persisted_version_snapshot.json",
                    session.persisted_version_snapshot or _not_executed("No timetable version persisted"))
        _write_json(out_dir / "09_persistence" / "database_readback_parity.json",
                    session.database_readback_parity or _not_executed("Database readback parity check did not execute"))
        _write_json(out_dir / "09_persistence" / "rollback_or_commit_evidence.json",
                    session.rollback_or_commit_evidence or _not_executed("No commit/rollback recorded"))

        # 10_api_frontend
        _write_json(out_dir / "10_api_frontend" / "sanitized_request.json",
                    session.sanitized_request or _not_executed("No API request payload captured"))
        _write_json(out_dir / "10_api_frontend" / "sanitized_response.json",
                    session.sanitized_response or _not_executed("No API response captured"))
        _write_jsonl(out_dir / "10_api_frontend" / "durable_job_events.jsonl", session.durable_job_events,
                     fallback_marker=_not_executed("No durable job events captured"))
        _write_json(out_dir / "10_api_frontend" / "frontend_outcome.json",
                    session.frontend_outcome or _not_executed("Frontend outcome interpretation not captured"))

        # Master correlated stream + summary + diagnostics
        _write_jsonl(out_dir / "master_execution_trace.jsonl", session.events,
                     fallback_marker=_not_executed("No trace events emitted"))

        summary = {
            **session.header.to_dict(),
            "started_at_utc": session.started_at_utc,
            "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "total_events": len(session.events),
            "final_status": session.sanitized_response.get("status") or session.validation_outcome.get("final_status"),
            "validation_status": session.validation_outcome.get("validation_status"),
            "persistence_status": session.rollback_or_commit_evidence.get("persistence_status"),
            "candidate_entries_count": len(session.raw_candidate),
            "valid_demand_covered_periods": session.validation_outcome.get("valid_demand_covered_periods"),
            "unscheduled_demand": session.validation_outcome.get("unscheduled_demand"),
            "issues_count": len(analysis["root_cause_issue_register"]),
            "observability_failures": session.observability_failures,
        }
        _write_json(out_dir / "00_manifest" / "run_manifest.json", {
            "trace": session.header.to_dict(),
            "mode": session.header.mode.value,
            "capabilities_total": len(cap_rows),
            "root_cause_issues_total": len(analysis["root_cause_issue_register"]),
            "observability_failures": session.observability_failures,
        })

        # 11_diagnostics
        _write_csv(out_dir / "11_diagnostics" / "root_cause_issue_register.csv", analysis["root_cause_issue_register"],
                   default_columns=["issue_id", "category", "severity", "confidence", "actual_behavior"])
        _write_csv(out_dir / "11_diagnostics" / "algorithm_integration_gaps.csv", analysis["algorithm_integration_gaps"],
                   default_columns=["capability_id", "name", "default_wiring", "primary_state", "integration_gap"])
        _write_csv(out_dir / "11_diagnostics" / "data_quality_findings.csv", analysis["data_quality_findings"],
                   default_columns=["section", "subject_code", "reason", "severity"])
        _write_csv(out_dir / "11_diagnostics" / "rule_execution_gaps.csv", analysis["rule_execution_gaps"],
                   default_columns=["rule_or_topic", "layer", "solver_status", "independent_status", "reason"])
        (out_dir / "11_diagnostics" / "TIMETABLE_GENERATION_ROOT_CAUSE_REPORT.md").write_text(
            _build_root_cause_markdown(session, analysis, summary),
            encoding="utf-8",
        )

        _write_json(out_dir / "final_run_summary.json", summary)

        # Artifact hashes manifest
        hashes: Dict[str, str] = {}
        for p in sorted(out_dir.rglob("*")):
            if p.is_file() and p.name != "artifact_hashes.json":
                rel = p.relative_to(out_dir).as_posix()
                hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        _write_json(out_dir / "artifact_hashes.json", hashes)
        session.finalized = True
        return out_dir
    except Exception as exc:  # noqa: BLE001 - observability must never crash generation
        session.record_observability_failure("finalize_trace_bundle", exc)
        return None
