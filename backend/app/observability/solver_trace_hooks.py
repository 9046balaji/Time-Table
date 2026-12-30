"""Structured trace hooks for solvers, graph feasibility, AI inference, and conflict validation."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from .generation_trace import current_trace_session


def record_graph_feasibility_audit(
    *,
    sections_count: int,
    subjects_count: int,
    rooms_count: int,
    audit_result: Dict[str, Any],
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        omega = audit_result.get("max_clique_size") or audit_result.get("clique_number_omega")
        max_slots = audit_result.get("max_allowed_slots") or audit_result.get("max_available_slots")
        chromatic = audit_result.get("chromatic_upper_bound")
        feasible = bool(audit_result.get("is_feasible", True))
        payload = {
            "component": "TimetableConflictGraph.audit_feasibility",
            "sections_count": sections_count,
            "subjects_count": subjects_count,
            "rooms_count": rooms_count,
            "max_clique_size": omega,
            "max_allowed_slots": max_slots,
            "chromatic_upper_bound": chromatic,
            "is_feasible": feasible,
            "clique_members": list((audit_result.get("max_clique") or [])[:25]),
        }
        sess.graph_execution_trace.append(payload)
        sess.graph_artifacts["conflict_graph_audit"] = payload
        sess.mark_capability(
            "CAP-GRF-01",
            invoked=True,
            completed=True,
            output_produced=True,
            output_consumed=True,
            applied_to_model=False,
            affected_final_candidate=(not feasible),
            runtime_caller="backend.solver.graph_feasibility.TimetableConflictGraph.audit_feasibility",
            output_summary=f"omega={omega}, max_slots={max_slots}, chromatic_ub={chromatic}, feasible={feasible}",
        )
        sess.emit(
            "ALGORITHM_COMPLETED",
            phase="preflight_and_solver_prep",
            component="graph_feasibility.audit_feasibility",
            algorithm_or_tool="BronKerbosch+DSatur",
            status="OK" if feasible else "INFEASIBLE_BOUND",
            metadata=payload,
        )
    except Exception as exc:
        sess.record_observability_failure("record_graph_feasibility_audit", exc)


def record_graph_warm_start_hints(
    *,
    hints_count: int,
    source: str,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        sess.mark_capability(
            "CAP-OPT-12",
            invoked=hints_count > 0,
            completed=hints_count > 0,
            output_produced=hints_count > 0,
            output_consumed=True,
            applied_to_model=hints_count > 0,
            runtime_caller="backend.solver.csat_solver.CPSATSolver.solve",
            output_summary=f"source={source}, hints={hints_count}",
        )
    except Exception as exc:
        sess.record_observability_failure("record_graph_warm_start_hints", exc)


def record_warm_start_mapping(*, mapped_coords: List[tuple]) -> None:
    sess = current_trace_session()
    if sess is None or not mapped_coords:
        return
    try:
        coord_set = {(str(s), str(sub), str(t)) for s, sub, t in mapped_coords}
        existing = getattr(sess, "_mapped_warm_start_coords", None)
        if isinstance(existing, set):
            existing.update(coord_set)
        else:
            setattr(sess, "_mapped_warm_start_coords", coord_set)
        for hint in sess.warm_start_hints:
            h_s = str(hint.get("section_id") or "")
            h_sub = str(hint.get("subject_id") or "")
            h_t = str(hint.get("time_slot_id") or "")
            if (h_s, h_sub, h_t) in coord_set:
                hint["mapped_to_model"] = True
    except Exception as exc:
        sess.record_observability_failure("record_warm_start_mapping", exc)


def record_laya_inference(
    *,
    operation: str,
    used_neural: bool,
    fallback_reason: Optional[str],
    result_summary: Dict[str, Any],
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        try:
            from app.services.telemetry_service import agent_runtime_counters

            agent_runtime_counters.record_laya_inference(
                latency_ms=float(result_summary.get("latency_ms") or 0.0),
                confidence=float(result_summary.get("confidence") or (0.85 if used_neural else 0.5)),
                used_fast_path=bool(used_neural),
            )
        except Exception:
            pass
        entry = {
            "operation": operation,
            "used_neural_model": used_neural,
            "fallback_used": not used_neural,
            "fallback_reason": fallback_reason,
            **result_summary,
        }
        sess.ai_inference_trace.append(entry)
        sess.mark_capability(
            "CAP-AIML-01",
            invoked=True,
            completed=True,
            output_produced=True,
            fallback_used=not used_neural,
            runtime_caller="app.services.laya_service.LayaDecisionEngine",
            reason=fallback_reason,
            output_summary=f"op={operation}, neural={used_neural}",
        )
        sess.emit(
            "FALLBACK_ACTIVATED" if not used_neural else "ALGORITHM_COMPLETED",
            phase="ai_inference",
            component="laya_service.LayaDecisionEngine",
            algorithm_or_tool="LayaModernBERT" if used_neural else "HeuristicFallback",
            decision_reason=fallback_reason,
            metadata=entry,
        )
    except Exception as exc:
        sess.record_observability_failure("record_laya_inference", exc)


def record_cpsat_solve_stage(
    *,
    sections_count: int,
    subjects_count: int,
    rooms_count: int,
    status_str: str,
    entries_count: int,
    runtime_seconds: float,
    model_variable_count: int,
    model_constraint_count: int,
    p08_domain_report: Dict[str, Any],
    solver_telemetry: Dict[str, Any],
    warm_start_hints_count: int,
    custom_rules_count: int,
    is_hierarchical_stage: bool = False,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        sess.algorithm_execution_trace.append({
            "algorithm": "CP-SAT",
            "sections_count": sections_count,
            "subjects_count": subjects_count,
            "rooms_count": rooms_count,
            "status": status_str,
            "entries_count": entries_count,
            "runtime_seconds": round(float(runtime_seconds), 4),
            "model_variable_count": model_variable_count,
            "model_constraint_count": model_constraint_count,
            "warm_start_hints_count": warm_start_hints_count,
            "custom_rules_count": custom_rules_count,
        })
        if not is_hierarchical_stage or len(sess.domain_eliminations) < 100:
            eliminations = p08_domain_report.get("exclusions_by_reason") or p08_domain_report.get("reason_counts") or {}
            if eliminations or p08_domain_report:
                sess.domain_eliminations.append({
                    "sections_count": sections_count,
                    "status": status_str,
                    "summary": eliminations,
                    "zero_domain_components": list((p08_domain_report.get("zero_domain_components") or [])[:20]),
                })
        sess.solver_model_summary = {
            "last_stage_variables": model_variable_count,
            "last_stage_constraints": model_constraint_count,
            "custom_rules_count": custom_rules_count,
            "cp_sat_telemetry": solver_telemetry,
        }
        sess.mark_capability(
            "CAP-OPT-01",
            invoked=True,
            completed=True,
            output_produced=entries_count > 0,
            output_consumed=True,
            applied_to_model=True,
            affected_final_candidate=entries_count > 0,
            runtime_caller="backend.solver.csat_solver.CPSATSolver.solve",
            output_summary=f"status={status_str}, vars={model_variable_count}, entries={entries_count}",
        )
        if is_hierarchical_stage:
            sess.mark_capability(
                "CAP-OPT-02",
                invoked=True,
                completed=True,
                output_produced=entries_count > 0,
                output_consumed=True,
                applied_to_model=True,
                affected_final_candidate=entries_count > 0,
                runtime_caller="backend.solver.csat_solver.CPSATSolver",
            )
        sess.mark_capability(
            "CAP-OPT-05",
            invoked=True,
            completed=True,
            output_produced=True,
            applied_to_model=True,
            runtime_caller="backend.solver.csat_solver.CPSATSolver.solve",
        )
        if warm_start_hints_count > 0:
            sess.mark_capability(
                "CAP-OPT-12",
                invoked=True,
                completed=True,
                output_produced=True,
                output_consumed=True,
                applied_to_model=True,
                runtime_caller="backend.solver.csat_solver.CPSATSolver.solve",
                output_summary=f"warm_start_hints_received={warm_start_hints_count}",
            )
    except Exception as exc:
        sess.record_observability_failure("record_cpsat_solve_stage", exc)


def record_hierarchical_summary(
    *,
    stages_manifest: List[Dict[str, Any]],
    final_status: str,
    entries_count: int,
    failed_stages_count: int,
    repaired_clashes_before: int,
    repaired_clashes_after: int,
    total_runtime: float,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        sess.stage_execution_trace = list(stages_manifest or [])
        sess.mark_capability(
            "CAP-OPT-02",
            invoked=True,
            completed=True,
            output_produced=entries_count > 0,
            output_consumed=True,
            applied_to_model=True,
            affected_final_candidate=entries_count > 0,
            runtime_caller="backend.solver.csat_solver.CPSATSolver.solve_hierarchically",
            output_summary=f"status={final_status}, stages={len(stages_manifest)}, failed={failed_stages_count}, runtime={total_runtime:.2f}s",
        )
        lns_used = any(bool(s.get("lns_recovery")) for s in (stages_manifest or []))
        if lns_used:
            sess.mark_capability(
                "CAP-OPT-11",
                invoked=True,
                completed=True,
                output_produced=True,
                output_consumed=True,
                affected_final_candidate=True,
                runtime_caller="backend.solver.csat_solver.CPSATSolver.solve_hierarchically",
            )
        else:
            sess.mark_capability(
                "CAP-OPT-11",
                skipped=True,
                reason="No starved stage triggered LNS recovery during hierarchical run.",
            )
        if repaired_clashes_before > 0:
            sess.mark_capability(
                "CAP-OPT-02",
                runtime_caller="backend.solver.csat_solver.CPSATSolver._repair_hierarchical_clashes",
                output_summary=f"clash_gate_repair: before={repaired_clashes_before}, after={repaired_clashes_after}",
            )
            sess.candidate_revisions.append({
                "stage": "hierarchical_clash_gate_repair",
                "clashes_before": repaired_clashes_before,
                "clashes_after": repaired_clashes_after,
            })
        sess.emit(
            "STAGE_COMPLETED",
            phase="hierarchical_solver",
            component="csat_solver.solve_hierarchically",
            algorithm_or_tool="HierarchicalCPSAT",
            status=final_status,
            duration_ms=round(float(total_runtime) * 1000.0, 2),
            metadata={"stages": len(stages_manifest), "failed_stages": failed_stages_count, "entries": entries_count},
        )
    except Exception as exc:
        sess.record_observability_failure("record_hierarchical_summary", exc)


def record_conflict_checker_outcome(
    *,
    operation: str,
    slots_count: int,
    report: Any,
    matrix: Optional[Dict[str, Any]] = None,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        total_hard = int(getattr(report, "total_hard_violations", 0) or 0)
        sess.mark_capability(
            "CAP-SYS-03",
            invoked=True,
            completed=True,
            output_produced=True,
            output_consumed=True,
            applied_to_model=False,
            affected_final_candidate=(total_hard > 0),
            runtime_caller=f"backend.solver.conflict_checker.ConflictChecker.{operation}",
            output_summary=f"slots={slots_count}, total_hard_violations={total_hard}",
        )
        sess.emit(
            "VALIDATION_COMPLETED",
            phase="validation",
            component=f"conflict_checker.{operation}",
            status="PASSED" if total_hard == 0 else "VIOLATIONS_FOUND",
            metadata={
                "slots_count": slots_count,
                "total_hard_violations": total_hard,
                "matrix_is_valid": matrix.get("is_valid") if isinstance(matrix, dict) else None,
            },
        )
    except Exception as exc:
        sess.record_observability_failure("record_conflict_checker_outcome", exc)


def record_dsu_cohort_merge(*, pairs_count: int) -> None:
    sess = current_trace_session()
    if sess is None or pairs_count <= 0:
        return
    try:
        sess.mark_capability(
            "CAP-GRF-03",
            invoked=True,
            completed=True,
            output_produced=True,
            output_consumed=True,
            applied_to_model=True,
            runtime_caller="backend.solver.csat_solver.CPSATSolver.solve._sync_find",
            output_summary=f"combined_sync_pairs={pairs_count}",
        )
    except Exception as exc:
        sess.record_observability_failure("record_dsu_cohort_merge", exc)


def record_hybrid_solver_outcome(*, result: Dict[str, Any], sections_count: int) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        entries_count = len(result.get("entries") or [])
        status = str(result.get("status") or "UNKNOWN")
        sess.mark_capability(
            "CAP-OPT-03",
            invoked=True,
            completed=True,
            output_produced=entries_count > 0,
            output_consumed=True,
            applied_to_model=True,
            affected_final_candidate=entries_count > 0,
            runtime_caller="backend.solver.hybrid_cpsat_solver.HybridCPSATSolver.solve",
            output_summary=f"sections={sections_count}, status={status}, entries={entries_count}",
        )
        sess.algorithm_execution_trace.append({
            "algorithm": "HybridCPSATSolver",
            "sections_count": sections_count,
            "status": status,
            "entries_count": entries_count,
            "runtime_seconds": result.get("runtime_seconds"),
        })
    except Exception as exc:
        sess.record_observability_failure("record_hybrid_solver_outcome", exc)


def record_beam_search_outcome(*, beam_width: int, result: Dict[str, Any]) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        entries_count = len(result.get("entries") or [])
        status = str(result.get("status") or "UNKNOWN")
        sess.alternative_solver_trace.append({
            "algorithm": "HierarchicalBeamSearch",
            "beam_width": beam_width,
            "status": status,
            "entries_count": entries_count,
            "failed_stages": result.get("failed_stages"),
            "hard_violations": result.get("hard_violations"),
            "runtime_seconds": result.get("runtime_seconds"),
        })
        sess.mark_capability(
            "CAP-GRF-06",
            invoked=True,
            completed=True,
            output_produced=entries_count > 0,
            output_consumed=True,
            applied_to_model=True,
            affected_final_candidate=entries_count > 0,
            runtime_caller="backend.solver.beam_search.HierarchicalBeamSearch.solve",
            output_summary=f"beam_width={beam_width}, status={status}, entries={entries_count}",
        )
    except Exception as exc:
        sess.record_observability_failure("record_beam_search_outcome", exc)
