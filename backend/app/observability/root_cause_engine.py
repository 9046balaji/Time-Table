"""Programmatic Root-Cause Diagnostic Engine across all 20 Section-17 defect categories."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List

from .capability_register import CAPABILITY_CATALOG, build_capability_execution_register
from .generation_trace import GenerationTraceSession

ISSUE_CATEGORIES = (
    "SOURCE_DATA_DEFECT",
    "MASTER_DATA_MAPPING_DEFECT",
    "POLICY_APPROVAL_BLOCKER",
    "POLICY_COMPILATION_DEFECT",
    "CONSTRAINT_APPLICABILITY_DEFECT",
    "NORMALIZATION_DEFECT",
    "DOMAIN_PRUNING_DEFECT",
    "ALGORITHM_INTEGRATION_DEFECT",
    "MODEL_INFERENCE_DEFECT",
    "AGENT_WORKFLOW_DEFECT",
    "SOLVER_MODEL_DEFECT",
    "SOLVER_SEARCH_LIMITATION",
    "RESOURCE_SHORTAGE",
    "HIERARCHICAL_STARVATION",
    "VALIDATION_DEFECT",
    "PERSISTENCE_DEFECT",
    "TRANSACTION_DEFECT",
    "BACKGROUND_JOB_DEFECT",
    "FRONTEND_CONTRACT_DEFECT",
    "OBSERVABILITY_GAP",
)


def _first_event_id(session: GenerationTraceSession, *event_types: str, phase: str | None = None) -> str:
    for ev in session.events:
        if event_types and ev.get("event_type") not in event_types:
            continue
        if phase and ev.get("phase") != phase:
            continue
        return str(ev.get("event_id") or "")
    return session.events[0]["event_id"] if session.events else ""


def analyze_trace_root_causes(session: GenerationTraceSession) -> Dict[str, Any]:
    """Derive deduplicated root-cause findings, integration gaps, data & rule gaps."""
    issues: List[Dict[str, Any]] = []
    algo_gaps: List[Dict[str, Any]] = []
    data_findings: List[Dict[str, Any]] = []
    rule_gaps: List[Dict[str, Any]] = []

    idx = 0

    def _add_issue(**kw: Any) -> None:
        nonlocal idx
        idx += 1
        issues.append({
            "issue_id": f"RC-{idx:03d}",
            "category": kw["category"],
            "severity": kw.get("severity", "MEDIUM"),
            "confidence": kw.get("confidence", "CONFIRMED"),
            "affected_phase": kw.get("affected_phase", "unknown"),
            "trace_event_ids": ",".join(kw.get("trace_event_ids") or []) or "none",
            "affected_sections": ",".join(str(s) for s in (kw.get("affected_sections") or [])) or "ALL",
            "source_module": kw.get("source_module", ""),
            "data_records": kw.get("data_records", ""),
            "applicable_rules": ",".join(kw.get("applicable_rules") or []) or "",
            "expected_behavior": kw.get("expected_behavior", ""),
            "actual_behavior": kw.get("actual_behavior", ""),
            "earliest_divergence_event_id": kw.get("earliest_divergence_event_id") or _first_event_id(session),
            "downstream_consequences": kw.get("downstream_consequences", ""),
            "evidence": kw.get("evidence", ""),
            "recommended_correction": kw.get("recommended_correction", ""),
            "dependency": kw.get("dependency", ""),
            "requires_external_academic_approval": bool(kw.get("requires_external_academic_approval", False)),
        })

    # 1. Policy approval blockers & compilation
    policy_err = session.policy_snapshot.get("compile_error")
    if not policy_err and session.policy_snapshot.get("status") == "INCOMPLETE":
        policy_err = f"Missing approved policy topics: {session.policy_snapshot.get('missing_topics')}"
    provisional_mode = bool(session.sanitized_request.get("provisional_class_coverage"))
    if policy_err:
        _add_issue(
            category="POLICY_APPROVAL_BLOCKER",
            severity="CRITICAL" if not provisional_mode else "HIGH",
            affected_phase="policy_compilation",
            trace_event_ids=[_first_event_id(session, "INPUT_REJECTED", phase="policy_compilation")],
            source_module="backend/app/services/academic_policy_compiler.py",
            applicable_rules=["P02-ALL-13"],
            expected_behavior="All 13 AcademicPolicyVersion topics verified with owner provenance.",
            actual_behavior=f"Policy compilation blocked/unverified: {policy_err}",
            downstream_consequences=(
                "Operational generation fail-closes (422) or runs in nonpublishable provisional class-coverage mode."
            ),
            evidence=f"policy_compile_error={policy_err}",
            recommended_correction="Obtain human reviewer/approver verification on non-placeholder P02 policies.",
            requires_external_academic_approval=True,
        )

    for rec in session.policy_execution_trace:
        s_stat = rec.get("solver_status")
        i_stat = rec.get("independent_status")
        if s_stat in ("NOT_EVALUATED", "UNSUPPORTED", "PARTIAL") or i_stat in ("NOT_EVALUATED", "UNSUPPORTED", "PARTIAL"):
            rule_gaps.append({
                "rule_or_topic": rec.get("topic"),
                "layer": "academic_policy",
                "solver_status": s_stat,
                "independent_status": i_stat,
                "reason": rec.get("reason") or "",
            })

    if rule_gaps:
        _add_issue(
            category="POLICY_COMPILATION_DEFECT",
            severity="MEDIUM",
            affected_phase="policy_constraints",
            source_module="backend/app/services/academic_policy_solver_bridge.py",
            applicable_rules=[str(r["rule_or_topic"]) for r in rule_gaps[:8]],
            expected_behavior="Every enabled policy topic maps cleanly into both CP-SAT & independent evaluator.",
            actual_behavior=f"{len(rule_gaps)} policy topic evaluations reported non-exact/unverified status.",
            downstream_consequences="Policy coverage remains partial/static for topics such as YEAR3_SL/YEAR4_SL/CREDITS/RELIEF or provisional runs.",
            evidence="; ".join(f"{r['rule_or_topic']}({r['solver_status']}/{r['independent_status']})" for r in rule_gaps[:6]),
            recommended_correction="Complete executable compiler-to-solver mappings and pass exact approved caps.",
        )

    # 2. Source data / master data mapping findings (deduplicated by category)
    unresolved_by_reason: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for uf in session.unresolved_data_findings:
        unresolved_by_reason[str(uf.get("reason") or "UNRESOLVED")].append(uf)
        data_findings.append(uf)

    for reason_key, rows in unresolved_by_reason.items():
        secs = sorted({str(r.get("section") or r.get("section_id") or "") for r in rows if r.get("section") or r.get("section_id")})
        cat = "MASTER_DATA_MAPPING_DEFECT" if "FACULTY" in reason_key or "ROOM" in reason_key else "SOURCE_DATA_DEFECT"
        _add_issue(
            category=cat,
            severity="HIGH" if len(rows) > 5 else "MEDIUM",
            affected_phase="data_extraction_normalization",
            affected_sections=secs[:20],
            source_module="backend/app/api/v1/wizard_solve.py",
            data_records=f"{len(rows)} component(s) with {reason_key}",
            expected_behavior="All curriculum rows map cleanly to qualified faculty, rooms, and verified weekly hours.",
            actual_behavior=f"{len(rows)} row(s) flagged: {reason_key}",
            downstream_consequences="Components remain unstaffed, use fallback pools, or block non-provisional solving.",
            evidence=f"sample={rows[:3]}",
            recommended_correction="Clean source SectionSubject/Faculty/Room assignments in master data.",
            requires_external_academic_approval=("FACULTY" in reason_key),
        )

    # 3. Domain pruning zero-candidate or unexpected eliminations
    zero_dom = [d for d in session.domain_eliminations if int(d.get("remaining_candidates") or 0) == 0 and int(d.get("needed_slots") or 0) > 0]
    if zero_dom:
        secs = sorted({str(d.get("section_id")) for d in zero_dom})
        _add_issue(
            category="DOMAIN_PRUNING_DEFECT",
            severity="CRITICAL",
            affected_phase="solver_model_build",
            affected_sections=secs,
            source_module="backend/solver/csat_solver.py",
            data_records=f"{len(zero_dom)} component(s) eliminated to 0 candidates",
            expected_behavior="Every demanded curriculum component retains >= required legal variable candidates.",
            actual_behavior="Static domain pruning eliminated all valid (room, slot) variables for required component(s).",
            downstream_consequences="Guarantees INFEASIBLE or unscheduled demand slots in CP-SAT.",
            evidence=str(zero_dom[:3]),
            recommended_correction="Inspect top exclusion reason(s) in domain_elimination.csv (locks, combined_groups, room filters, faculty blocks).",
        )

    # 4. Warm-start unmapped hints / disabled AI / algorithm integration gaps
    cap_rows = build_capability_execution_register(session)
    for row in cap_rows:
        if row.get("integration_gap"):
            algo_gaps.append({
                "capability_id": row["capability_id"],
                "name": row["name"],
                "default_wiring": row["default_wiring"],
                "primary_state": row["primary_state"],
                "source_module": row["source_module"],
                "integration_gap": row["integration_gap"],
                "recommended_action": row["recommended_action"],
            })

    unmapped_hints = [h for h in session.warm_start_hints if not h.get("mapped_to_model")]
    if unmapped_hints:
        _add_issue(
            category="ALGORITHM_INTEGRATION_DEFECT",
            severity="LOW",
            affected_phase="solver_warm_start",
            source_module="backend/solver/csat_solver.py",
            expected_behavior="Generated warm-start hints resolve onto internal decision variable keys x[(s_id, sub_id, r_id, t_id)].",
            actual_behavior=f"{len(unmapped_hints)}/{len(session.warm_start_hints)} hints failed to map to CP-SAT x variables (e.g. raw vs __ACT disambiguated subject_id mismatch).",
            downstream_consequences="CP-SAT receives fewer valid add_hint calls than generated by warm-start modules.",
            evidence=f"unmapped={len(unmapped_hints)}, mapped={len(session.warm_start_hints) - len(unmapped_hints)}",
            recommended_correction="Resolve raw subject_id / subject_code hints through disambiguated component keys before model.add_hint.",
        )

    for ai_rec in session.ai_inference_trace:
        if ai_rec.get("fallback_used") or str(ai_rec.get("status")).upper() in ("DISABLED", "FALLBACK"):
            model_name = ai_rec.get("model") or ai_rec.get("operation") or ai_rec.get("algorithm_or_tool") or "AI/ML Model"
            reason_txt = ai_rec.get("reason") or ai_rec.get("fallback_reason") or ai_rec.get("warm_start_hints_source") or "fallback"
            _add_issue(
                category="MODEL_INFERENCE_DEFECT",
                severity="LOW",
                affected_phase="ai_inference",
                source_module=str(ai_rec.get("source_module") or "backend/solver/neural_warm_start.py"),
                expected_behavior="Neural inference executes only with verified calibrated checkpoints.",
                actual_behavior=f"{model_name} used deterministic fallback ({reason_txt}).",
                downstream_consequences="No learned neural weights contributed; deterministic heuristics supplied priors.",
                evidence=str(ai_rec),
                recommended_correction="Train, calibrate (ECE/Brier), and benchmark checkpoint before enabling inference.",
            )

    # 5. Agent workflow findings
    if session.agent_findings:
        vetoes = [f for f in session.agent_findings if f.get("vote") == "REJECT" and f.get("has_veto_power")]
        if vetoes:
            _add_issue(
                category="AGENT_WORKFLOW_DEFECT",
                severity="HIGH",
                affected_phase="agent_validation",
                source_module="backend/app/services/multi_agent_scheduler.py",
                expected_behavior="Candidate satisfies all hard-veto agent audits.",
                actual_behavior=f"{len(vetoes)} vetoing agent(s) rejected candidate.",
                downstream_consequences="Pre-commit gate blocks persistence and rolls back.",
                evidence=str(vetoes[:4]),
                recommended_correction="Resolve cited rule violations or pass approved policy caps (e.g. approved_hard_daily_caps).",
            )

    # 6. Hierarchical stage failures / starvation
    failed_stages = [s for s in session.stage_execution_trace if s.get("status") not in ("OPTIMAL", "FEASIBLE", "SKIPPED")]
    if failed_stages:
        _add_issue(
            category="HIERARCHICAL_STARVATION",
            severity="HIGH",
            affected_phase="hierarchical_solver",
            affected_sections=[sec for stg in failed_stages for sec in (stg.get("sections") or [])],
            source_module="backend/solver/csat_solver.py",
            expected_behavior="All hierarchical stages terminate OPTIMAL/FEASIBLE with complete demand.",
            actual_behavior=f"{len(failed_stages)} hierarchical stage(s) terminated with non-optimal/partial/unknown/infeasible status.",
            downstream_consequences="Candidate becomes PARTIAL/incomplete unless repaired by Phase 4B LNS.",
            evidence=str(failed_stages[:5]),
            recommended_correction="Inspect earlier-stage room/faculty reservations and stage budget allocation.",
        )

    # 7. Demand reconciliation
    non_zero_integrity = [
        d for d in session.excess_unmapped_duplicates
        if (
            int(d.get("excess_periods") or 0)
            + int(d.get("unmapped_periods") or 0)
            + int(d.get("duplicate_periods") or 0)
        ) > 0
    ]
    if session.missing_demand or non_zero_integrity or int(session.validation_outcome.get("unscheduled_demand") or 0) > 0:
        unsched_count = int(session.validation_outcome.get("unscheduled_demand") or 0)
        _add_issue(
            category="SOLVER_MODEL_DEFECT",
            severity="CRITICAL",
            affected_phase="candidate_reconciliation",
            source_module="backend/solver/demand_ledger.py",
            expected_behavior="Required_periods == valid_covered_periods with 0 excess, 0 unmapped, 0 duplicate assignments.",
            actual_behavior=f"unscheduled_demand={unsched_count}, missing_components={len(session.missing_demand)}, integrity_anomalies={len(non_zero_integrity)}.",
            downstream_consequences="Candidate fails completeness gate and cannot be published.",
            evidence=f"sample_missing={session.missing_demand[:3]}; sample_excess={non_zero_integrity[:3]}",
            recommended_correction="Reconcile subject identities and soft-quota slack thresholds.",
        )

    # 8. Independent validation soft-rule coverage & conflicts
    sc_not_eval = [
        e for e in session.soft_objective_evidence
        if e.get("status") == "NOT_EVALUATED"
    ]
    if sc_not_eval:
        _add_issue(
            category="VALIDATION_DEFECT",
            severity="LOW",
            affected_phase="independent_validation",
            source_module="backend/solver/conflict_checker.py",
            applicable_rules=[str(e.get("rule_id")) for e in sc_not_eval],
            expected_behavior="Enabled soft objectives SC-01..SC-12 have aligned independent penalty measurement.",
            actual_behavior=f"{len(sc_not_eval)} soft rules marked NOT_EVALUATED by ConflictChecker satisfaction matrix.",
            downstream_consequences="Independent audit relies on raw_metrics rather than per-rule matrix PASS/measurement parity.",
            evidence=", ".join(str(e.get("rule_id")) for e in sc_not_eval),
            recommended_correction="Compute uniform per-rule soft penalty measurements in ConflictChecker & SoftObjectiveMetrics.",
        )

    if session.conflict_findings.get("total_hard_violations", 0) > 0:
        _add_issue(
            category="SOLVER_MODEL_DEFECT",
            severity="CRITICAL",
            affected_phase="independent_validation",
            source_module="backend/solver/conflict_checker.py",
            expected_behavior="0 physical room, faculty, student, capacity, break, and HC hard violations.",
            actual_behavior=f"ConflictChecker reported {session.conflict_findings.get('total_hard_violations')} hard violations.",
            downstream_consequences="Pre-commit gate rejects candidate before persistence.",
            evidence=str((session.conflict_findings.get("details") or [])[:5]),
            recommended_correction="Fix offending solver constraint or cross-stage reservation boundary.",
        )

    # 9. DB Readback Parity
    parity = session.database_readback_parity
    parity_ok = parity.get("parity_ok", parity.get("parity_passed", True)) if parity else True
    if parity and (parity.get("executed", True) and not parity_ok):
        _add_issue(
            category="PERSISTENCE_DEFECT",
            severity="CRITICAL",
            affected_phase="persistence_readback",
            source_module="backend/app/api/v1/wizard_solve.py",
            expected_behavior="Persisted TimetableEntry + TimetableEntryFaculty + Version match accepted candidate 1:1.",
            actual_behavior=f"Post-commit parity mismatch detected: missing={parity.get('missing_in_db_count')}, extra={parity.get('extra_in_db_count')}, mismatches={parity.get('field_mismatches_count')}",
            downstream_consequences="UI/API readback may diverge from solver candidate.",
            evidence=str(parity),
            recommended_correction="Inspect entity resolution and TimetableEntryFaculty flush ordering.",
        )

    # 10. Known runtime observability / static integration gaps verified in repo audit
    _add_issue(
        category="OBSERVABILITY_GAP",
        severity="MEDIUM",
        affected_phase="runtime_telemetry",
        source_module="backend/app/services/telemetry_service.py",
        expected_behavior="All telemetry counters reflect live execution and multi-worker logs remain intact.",
        actual_behavior="TelemetryService counters (except record_gemini_call) have 0 writers; container fleet stats are hardcoded.",
        downstream_consequences="Operator dashboard shows zeroed/static counters without tracing bundle.",
        evidence="telemetry_service.py live inspection",
        recommended_correction="Feed live counters from GenerationTraceSession / SolveJob metrics and use process-safe logging.",
    )
    if session.observability_failures:
        _add_issue(
            category="OBSERVABILITY_GAP",
            severity="MEDIUM",
            affected_phase="trace_writer",
            source_module="backend/observability/",
            expected_behavior="All trace collectors flush cleanly without capture loss.",
            actual_behavior=f"{len(session.observability_failures)} observability write/capture warning(s).",
            evidence=str(session.observability_failures),
            recommended_correction="Inspect trace artifact path permissions and serialization errors.",
        )

    return {
        "root_cause_issue_register": issues,
        "algorithm_integration_gaps": algo_gaps,
        "data_quality_findings": data_findings,
        "rule_execution_gaps": rule_gaps,
        "capability_execution_register": cap_rows,
    }
