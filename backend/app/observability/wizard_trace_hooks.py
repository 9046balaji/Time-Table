"""Structured lifecycle trace collectors for `wizard_solve` and DB readback parity."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .generation_trace import GenerationTraceSession, canonical_digest, current_trace_session


def record_quota_and_normalization(
    *,
    institution_id: int,
    sections_list: List[Dict[str, Any]],
    sec_db_subjects: Dict[str, List[Dict[str, Any]]],
    database_source_components: List[Dict[str, Any]],
    canonical_source_demand_by_section: Dict[Any, int],
    section_subjects: List[Dict[str, Any]],
    faculty_map: Dict[str, List[str]],
    staffing_findings: Optional[List[Dict[str, Any]]] = None,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        sess.update_header(institution_id=institution_id)
        sess.curriculum_source_rows = [
            {
                "section": row.get("section_name") or row.get("section_id"),
                "subject_code": row.get("subject_code"),
                "activity_type": row.get("subject_type"),
                "weekly_hours": row.get("total_slots_needed") or row.get("slots_needed"),
                "faculty_name": row.get("faculty_name") or row.get("faculty") or "TBD",
                "source": "db_section_subject",
            }
            for row in (database_source_components or [])
        ]
        sess.faculty_source_rows = [
            {
                "faculty_name": fname,
                "subjects": list(subs or []),
            }
            for fname, subs in sorted((faculty_map or {}).items())
        ]
        sess.source_snapshot = {
            "institution_id": institution_id,
            "sections_count": len(sections_list),
            "db_source_sections_count": len(sec_db_subjects or {}),
            "db_source_components_count": len(database_source_components or []),
            "normalized_components_count": len(section_subjects or []),
            "canonical_source_demand_by_section": dict(canonical_source_demand_by_section or {}),
            "faculty_map_size": len(faculty_map or {}),
        }
        sess.header.master_data_snapshot_digest = canonical_digest(sess.curriculum_source_rows)

        # Build raw vs normalized section ledger
        raw_by_sec: Dict[str, int] = defaultdict(int)
        for row in (database_source_components or []):
            identity = row.get("section_record_id") or row.get("section_id")
            section_key = str(identity if identity is not None else row.get("section_name") or "")
            raw_by_sec[section_key] += int(row.get("total_slots_needed") or row.get("slots_needed") or 0)

        norm_by_sec: Dict[str, int] = defaultdict(int)
        for row in (section_subjects or []):
            identity = row.get("section_record_id") or row.get("section_id")
            section_key = str(identity if identity is not None else row.get("section_name") or "")
            norm_by_sec[section_key] += int(row.get("total_slots_needed") or row.get("slots_needed") or 0)

        ledger: List[Dict[str, Any]] = []
        for sec in sections_list:
            sn = str(sec.get("name") or sec.get("id") or "")
            section_record_id = sec.get("section_record_id") or sec.get("id")
            section_key = str(section_record_id if section_record_id is not None else sn)
            canonical_demand = (canonical_source_demand_by_section or {}).get(section_record_id)
            if canonical_demand is None:
                canonical_demand = (canonical_source_demand_by_section or {}).get(section_key)
            if canonical_demand is None:
                # Older name-keyed traces remain readable when the label is unique.
                canonical_demand = (canonical_source_demand_by_section or {}).get(sn)
            ledger.append({
                "section": sn,
                "section_record_id": section_record_id,
                "raw_db_demand": raw_by_sec.get(section_key, raw_by_sec.get(sn, 0)),
                "canonical_source_demand": canonical_demand,
                "normalized_solver_demand": norm_by_sec.get(section_key, norm_by_sec.get(sn, 0)),
                "delta_norm_minus_raw": norm_by_sec.get(section_key, norm_by_sec.get(sn, 0))
                - raw_by_sec.get(section_key, raw_by_sec.get(sn, 0)),
            })
        sess.raw_to_normalized_ledger = ledger
        sess.normalized_curriculum = [
            {
                "id": r.get("id"),
                "section_id": r.get("section_id"),
                "subject_id": r.get("subject_id"),
                "subject_code": r.get("subject_code"),
                "subject_type": r.get("subject_type"),
                "total_slots_needed": r.get("total_slots_needed"),
                "continuous_slots": r.get("continuous_slots"),
                "faculty_name": r.get("faculty_name"),
                "gpu_required": r.get("gpu_required"),
                "is_self_directed": r.get("is_self_directed"),
            }
            for r in (section_subjects or [])
        ]
        sess.unresolved_data_findings = list(staffing_findings or [])
        sess.mark_capability(
            "CAP-SYS-02",
            invoked=True,
            completed=True,
            output_produced=True,
            output_consumed=True,
            runtime_caller="app.api.v1.wizard_solve.execute_wizard_generation",
            output_summary=f"{len(sess.curriculum_source_rows)} source rows -> {len(sess.normalized_curriculum)} normalized rows",
        )
        sess.emit(
            "DATA_TRANSFORMED",
            phase="data_normalization",
            component="wizard_solve.curriculum_normalization",
            function="execute_wizard_generation",
            metadata={
                "sections_count": len(sections_list),
                "normalized_rows": len(sess.normalized_curriculum),
                "staffing_findings": len(sess.unresolved_data_findings),
            },
        )
    except Exception as exc:
        sess.record_observability_failure("record_quota_and_normalization", exc)


def record_calendar_and_rooms(
    *,
    institution_id: int,
    rooms_list: List[Dict[str, Any]],
    time_slots: List[Dict[str, Any]],
    blocked_calendar_intervals: List[Dict[str, Any]],
    calendar_source_status: str,
    provisional_class_coverage_mode: bool,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        sess.room_source_rows = [dict(r) for r in (rooms_list or [])]
        sess.calendar_source = {
            "institution_id": institution_id,
            "calendar_source_status": calendar_source_status,
            "teaching_slots_count": len(time_slots or []),
            "blocked_intervals_count": len(blocked_calendar_intervals or []),
            "provisional_class_coverage_mode": provisional_class_coverage_mode,
            "sample_slots": list((time_slots or [])[:12]),
            "blocked_intervals": list(blocked_calendar_intervals or []),
        }
        sess.header.calendar_snapshot_digest = canonical_digest({
            "teaching_slots": time_slots or [],
            "blocked_intervals": blocked_calendar_intervals or [],
        })
        sess.mark_capability(
            "CAP-SYS-02",
            invoked=True,
            completed=True,
            output_produced=True,
            output_consumed=True,
            runtime_caller="app.api.v1.wizard_solve.execute_wizard_generation",
            output_summary=f"status={calendar_source_status}, teaching_slots={len(time_slots or [])}",
        )
        sess.emit(
            "INPUT_VALIDATED",
            phase="calendar_and_rooms",
            component="wizard_solve.calendar_builder",
            metadata={
                "calendar_source_status": calendar_source_status,
                "teaching_slots": len(time_slots or []),
                "rooms_count": len(rooms_list or []),
            },
        )
    except Exception as exc:
        sess.record_observability_failure("record_calendar_and_rooms", exc)


def record_preflight_and_solver_prep(
    *,
    topic_coverage: Dict[str, Any],
    preflight: Dict[str, Any],
    warm_start_hints: List[Dict[str, Any]],
    warm_start_hints_source: Optional[str],
    wizard_solver_input_snapshot: List[Dict[str, Any]],
    objective_weights: Optional[Dict[str, Any]],
    cfg_dict: Dict[str, Any],
    sections_list: List[Dict[str, Any]],
    rooms_list: List[Dict[str, Any]],
    time_slots: List[Dict[str, Any]],
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        sess.cohort_source_rows = [dict(g) for g in (topic_coverage.get("combined_groups") or [])]
        sess.solver_configuration = dict(cfg_dict or {})
        if objective_weights:
            sess.solver_configuration["objective_weights"] = dict(objective_weights)
        sess.header.runtime_config_digest = canonical_digest(sess.solver_configuration)
        sess.solver_input_snapshot = {
            "sections_count": len(sections_list or []),
            "section_subjects_count": len(wizard_solver_input_snapshot or []),
            "rooms_count": len(rooms_list or []),
            "time_slots_count": len(time_slots or []),
            "preflight_status": (preflight or {}).get("status"),
            "preflight_summary": preflight,
            "warm_start_hints_count": len(warm_start_hints or []),
            "warm_start_hints_source": warm_start_hints_source,
        }
        sess.header.solver_input_digest = canonical_digest({
            "sections": sections_list,
            "section_subjects": wizard_solver_input_snapshot,
            "rooms": rooms_list,
            "time_slots": time_slots,
        })
        raw_hints = list((warm_start_hints or [])[:250]) if not sess.is_deep else list(warm_start_hints or [])
        mapped_coords = getattr(sess, "_mapped_warm_start_coords", None) or set()
        sess.warm_start_hints = []
        for h in raw_hints:
            h_copy = dict(h)
            key = (str(h_copy.get("section_id") or ""), str(h_copy.get("subject_id") or ""), str(h_copy.get("time_slot_id") or ""))
            if key in mapped_coords:
                h_copy["mapped_to_model"] = True
            sess.warm_start_hints.append(h_copy)
        src_l = str(warm_start_hints_source or "").lower()
        gnn_used = "gnn" in src_l and "fallback" not in src_l
        sess.ai_inference_trace.append({
            "operation": "warm_start_and_objective_weights",
            "warm_start_hints_count": len(warm_start_hints or []),
            "warm_start_hints_source": warm_start_hints_source,
            "gnn_neural_active": gnn_used,
            "objective_weights": objective_weights,
        })
        sess.mark_capability(
            "CAP-AIML-02",
            invoked=True,
            completed=True,
            output_produced=bool(warm_start_hints),
            output_consumed=True,
            applied_to_model=bool(warm_start_hints),
            fallback_used=(not gnn_used),
            disabled=(not gnn_used and "untrained" in src_l),
            runtime_caller="app.services.laya_cpsat_integrator.LayaCPSATIntegrator.generate_warm_start_hints",
            reason=warm_start_hints_source,
            output_summary=f"source={warm_start_hints_source}, hints={len(warm_start_hints or [])}",
        )
        sess.mark_capability(
            "CAP-AIML-07",
            invoked=True,
            completed=True,
            output_produced=bool(warm_start_hints),
            fallback_used=(not gnn_used),
            runtime_caller="app.services.laya_cpsat_integrator.LayaCPSATIntegrator",
            reason=warm_start_hints_source,
            output_summary=f"source={warm_start_hints_source}",
        )
        sess.emit(
            "INPUT_VALIDATED",
            phase="preflight_and_solver_prep",
            component="wizard_solve.solver_prep",
            metadata={
                "preflight_status": (preflight or {}).get("status"),
                "warm_start_hints_count": len(warm_start_hints or []),
                "warm_start_hints_source": warm_start_hints_source,
            },
        )
    except Exception as exc:
        sess.record_observability_failure("record_preflight_and_solver_prep", exc)


def record_solver_and_demand_outcome(
    *,
    result: Dict[str, Any],
    canonical_demand: Any,
    elapsed_seconds: float,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        entries = list(result.get("entries") or [])
        sess.raw_candidate = entries if sess.is_deep else entries[:400]
        sess.solver_statistics.update({
            "status": result.get("status"),
            "raw_solver_status": result.get("raw_solver_status") or result.get("status"),
            "elapsed_seconds": elapsed_seconds,
            "entries_count": len(entries),
            "hard_violations": result.get("hard_violations"),
            "soft_violations": result.get("soft_violations"),
            "solver_reported_issue_count": result.get("solver_reported_issue_count"),
            "failed_solver_stages": result.get("failed_solver_stages", result.get("failed_stages")),
        })
        if canonical_demand is not None:
            d_dict = canonical_demand.to_dict() if hasattr(canonical_demand, "to_dict") else dict(canonical_demand)
            section_details = list(d_dict.get("section_details") or [])
            sec_rows: List[Dict[str, Any]] = []
            missing_rows: List[Dict[str, Any]] = []
            if section_details:
                for sec in section_details:
                    items = list(sec.get("items") or [])
                    sec_excess = sum(int(it.get("excess_periods") or 0) for it in items)
                    sec_dup = sum(int(it.get("duplicate_periods") or 0) for it in items)
                    sec_rows.append({
                        "section": sec.get("section_name"),
                        "required_periods": sec.get("normalized_required_periods") or sec.get("raw_required_periods") or 0,
                        "valid_covered_periods": sec.get("valid_covered_periods") or 0,
                        "missing_periods": sec.get("missing_periods") or 0,
                        "excess_periods": sec_excess,
                        "unmapped_periods": 0,
                        "duplicate_periods": sec_dup,
                    })
                    for it in items:
                        if int(it.get("missing_periods") or 0) > 0:
                            missing_rows.append({
                                "section": sec.get("section_name"),
                                "subject_code": it.get("subject_code"),
                                "activity_type": it.get("activity_type"),
                                "required": it.get("normalized_required_periods") or it.get("raw_required_periods") or 0,
                                "covered": it.get("valid_covered_periods") or 0,
                                "missing": it.get("missing_periods") or 0,
                            })
            else:
                sec_rows = list(d_dict.get("section_reports") or d_dict.get("sections") or [])
                if not sec_rows and isinstance(d_dict.get("by_section"), dict):
                    sec_rows = [{"section": k, **v} for k, v in d_dict["by_section"].items()]
                missing_rows = list(d_dict.get("unscheduled_items") or d_dict.get("missing_components") or [])
            sess.section_demand_reconciliation = sec_rows
            sess.missing_demand = missing_rows
            sess.excess_unmapped_duplicates = [
                {
                    "excess_periods": d_dict.get("total_excess_periods"),
                    "unmapped_periods": d_dict.get("total_unmapped_periods"),
                    "duplicate_periods": d_dict.get("total_duplicate_periods"),
                }
            ]
            sess.solver_statistics["valid_demand_covered_periods"] = getattr(canonical_demand, "total_valid_covered_periods", None)
            sess.solver_statistics["unscheduled_demand"] = getattr(canonical_demand, "total_unscheduled_periods", None)
            sess.mark_capability(
                "CAP-OPT-08",
                invoked=True,
                completed=True,
                output_produced=True,
                output_consumed=True,
                applied_to_model=False,
                affected_final_candidate=not getattr(canonical_demand, "is_complete", True),
                runtime_caller="app.api.v1.wizard_solve.execute_wizard_generation",
                output_summary=(
                    f"covered={getattr(canonical_demand, 'total_valid_covered_periods', None)}, "
                    f"unscheduled={getattr(canonical_demand, 'total_unscheduled_periods', None)}"
                ),
            )
        if result.get("demand_stage_trace"):
            sess.canonical_sessions = [dict(result["demand_stage_trace"])]
        sess.emit(
            "CANDIDATE_GENERATED",
            phase="solver_and_demand",
            component="wizard_solve.demand_gate",
            status=str(result.get("status")),
            duration_ms=round(float(elapsed_seconds) * 1000.0, 2),
            metadata={
                "entries_count": len(entries),
                "unscheduled_demand": getattr(canonical_demand, "total_unscheduled_periods", None) if canonical_demand else None,
            },
        )
    except Exception as exc:
        sess.record_observability_failure("record_solver_and_demand_outcome", exc)


def record_validation_agents_and_persistence(
    *,
    result: Dict[str, Any],
    candidate_matrix: Dict[str, Any],
    all_agent_votes: List[Any],
    all_candidate_slots: List[Dict[str, Any]],
    is_validated: bool,
    unanimous: bool,
    persistence_status: str,
    persistence_error: Optional[str],
    db_version_id: Optional[int],
    persisted_entry_count: int,
    is_current_val: bool,
    provisional_class_coverage_mode: bool,
    room_pending_mode: bool,
) -> None:
    sess = current_trace_session()
    if sess is None:
        return
    try:
        if db_version_id is not None:
            sess.update_header(result_timetable_version_id=int(db_version_id))
        sess.independent_constraint_matrix = dict(candidate_matrix or {})
        rules_map = (candidate_matrix or {}).get("rules")
        if isinstance(rules_map, dict) and rules_map:
            sess.hard_rule_evidence = [
                {
                    "rule_id": r.get("code") or k,
                    "status": r.get("status"),
                    "violations_count": r.get("violations_count", 0),
                    "evidence": r.get("evidence") or "",
                }
                for k, r in rules_map.items()
                if isinstance(r, dict) and str(r.get("category") or "").upper() == "HARD"
            ]
            sess.soft_objective_evidence = [
                {
                    "rule_id": r.get("code") or k,
                    "status": r.get("status"),
                    "violations_count": r.get("violations_count", 0),
                    "evidence": r.get("evidence") or "",
                }
                for k, r in rules_map.items()
                if isinstance(r, dict) and str(r.get("category") or "").upper() == "SOFT"
            ]
        else:
            sess.hard_rule_evidence = list((candidate_matrix or {}).get("hard_rules") or [])
            sess.soft_objective_evidence = list((candidate_matrix or {}).get("soft_rules") or [])
        sess.conflict_findings = {
            "conflict_checker_hard_violations": result.get("conflict_checker_hard_violations"),
            "hard_constraint_violations": result.get("hard_constraint_violations"),
            "hard_veto_agent_findings": result.get("hard_veto_agent_findings"),
        }
        sess.validation_outcome = {
            "final_status": result.get("status"),
            "validation_status": "VALIDATED" if is_validated else ("CLASS_COVERAGE_ONLY" if provisional_class_coverage_mode else "REJECTED"),
            "is_validated": is_validated,
            "is_complete": result.get("is_complete"),
            "valid_demand_covered_periods": result.get("valid_demand_covered_periods"),
            "unscheduled_demand": result.get("unscheduled_demand"),
            "provisional_class_coverage_mode": provisional_class_coverage_mode,
            "room_pending_mode": room_pending_mode,
        }

        votes_rows: List[Dict[str, Any]] = []
        for vote in (all_agent_votes or []):
            row = {
                "agent": getattr(vote, "agent_name", None),
                "vote": getattr(vote, "vote", None),
                "has_veto_power": getattr(vote, "has_veto_power", None),
                "violations_detected": getattr(vote, "violations_detected", None),
                "rationale": getattr(vote, "rationale", None),
            }
            votes_rows.append(row)
        if votes_rows:
            try:
                from app.services.telemetry_service import agent_runtime_counters

                agent_runtime_counters.record_consensus_vote(approved=bool(is_validated and unanimous))
            except Exception:
                pass
            sess.mark_capability(
                "CAP-AGT-01",
                invoked=True,
                completed=True,
                output_produced=True,
                output_consumed=True,
                affected_final_candidate=any(v["vote"] == "REJECT" and bool(v["has_veto_power"]) for v in votes_rows),
                runtime_caller="app.api.v1.wizard_solve.execute_wizard_generation",
                output_summary=f"votes={len(votes_rows)}, rejects={sum(1 for v in votes_rows if v['vote'] == 'REJECT')}",
            )
        sess.agent_execution_trace = votes_rows
        sess.agent_findings = [v for v in votes_rows if (v.get("violations_detected") or 0) > 0 or v.get("vote") == "REJECT"]
        sess.approval_and_veto_trace = {
            "unanimous": unanimous,
            "is_validated": is_validated,
            "votes": votes_rows,
            "hard_vetoes": sum(1 for v in votes_rows if v.get("vote") == "REJECT" and v.get("has_veto_power")),
        }

        sess.rollback_or_commit_evidence = {
            "persistence_status": persistence_status,
            "persistence_error": persistence_error,
            "db_version_id": db_version_id,
            "persisted_entry_count": persisted_entry_count,
            "candidate_slots_count": len(all_candidate_slots or []),
            "publication_status": "PUBLISHED" if (persistence_status == "COMMITTED" and is_current_val) else ("DRAFT" if persistence_status == "COMMITTED" else "NOT_APPLICABLE"),
        }
        sess.mark_capability(
            "CAP-SYS-05",
            invoked=True,
            completed=(persistence_status == "COMMITTED"),
            failed=(persistence_status != "COMMITTED" and bool(persistence_error)),
            output_produced=(persistence_status == "COMMITTED"),
            runtime_caller="app.api.v1.wizard_solve.execute_wizard_generation",
            output_summary=f"status={persistence_status}, version_id={db_version_id}, rows={persisted_entry_count}",
        )
        sess.emit(
            "TRANSACTION_COMMITTED" if persistence_status == "COMMITTED" else "TRANSACTION_ROLLED_BACK",
            phase="persistence",
            component="wizard_solve.persistence",
            status=persistence_status,
            decision_reason=persistence_error,
            metadata=sess.rollback_or_commit_evidence,
        )
    except Exception as exc:
        sess.record_observability_failure("record_validation_agents_and_persistence", exc)


async def verify_database_readback_parity(
    *,
    db_session: Any,
    institution_id: int,
    db_version_id: Optional[int],
    all_candidate_slots: List[Dict[str, Any]],
    locked_sections: Iterable[str],
    room_pending_mode: bool,
) -> None:
    sess = current_trace_session()
    if sess is None or not db_version_id:
        return
    try:
        from app.services.persistence_parity import verify_persistence_parity

        report = await verify_persistence_parity(
            db_session=db_session,
            institution_id=institution_id,
            db_version_id=db_version_id,
            all_candidate_slots=all_candidate_slots,
            locked_sections=locked_sections,
            room_pending_mode=room_pending_mode,
            raise_on_mismatch=False,
            max_mapping_rows=100000 if sess.is_deep else 250,
        )
        mapping_rows = report.pop("mapping_rows", [])
        persisted_snapshot = report.pop("persisted_version_snapshot", {})
        parity_passed = bool(report.get("parity_passed"))
        junction_links_count = int(report.get("junction_links_count") or 0)

        sess.candidate_to_database_mapping = mapping_rows
        sess.persisted_version_snapshot = persisted_snapshot
        sess.database_readback_parity = report
        sess.mark_capability(
            "CAP-SYS-05",
            invoked=True,
            completed=True,
            output_produced=True,
            runtime_caller="app.services.persistence_parity.verify_persistence_parity",
            output_summary=f"junction_links={junction_links_count}, parity_passed={parity_passed}",
        )
        sess.emit(
            "DATABASE_PARITY_VERIFIED",
            phase="persistence_readback",
            component="persistence_parity.verify_persistence_parity",
            status="PASSED" if parity_passed else "MISMATCH",
            metadata=sess.database_readback_parity,
        )
    except Exception as exc:
        sess.record_observability_failure("verify_database_readback_parity", exc)
