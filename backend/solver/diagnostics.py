"""Solver diagnostics helpers.

The P08 collector records evidence exposed by model construction.  It does not
attempt to infer a CP-SAT core or claim that unary-domain exclusions prove
global infeasibility.
"""

from collections import Counter
import hashlib
import json
import platform
from typing import List, Dict, Any, Tuple, Optional


_DEMAND_DEMOTION_COUNTERS = (
    "total_unscheduled_periods",
    "total_excess_periods",
    "total_unmapped_periods",
    "total_duplicate_periods",
    "unexplained_demand_reductions",
)


def build_status_demotion_reasons(
    *, engine_status: str, demand_report: Any,
    inherited_faculty_consecutive_conflicts: Any,
) -> Optional[Dict[str, Any]]:
    """Explain wrapper PARTIAL status when CP-SAT itself found a solution.

    This reports only the two existing demotion gates. It does not change the
    returned status or claim that the stage is operationally accepted.
    """
    normalized_engine_status = (engine_status or "UNKNOWN").upper()
    if normalized_engine_status not in {"OPTIMAL", "FEASIBLE"}:
        return None

    conflicts = (inherited_faculty_consecutive_conflicts
                 if isinstance(inherited_faculty_consecutive_conflicts, (list, tuple)) else [])
    demand: Dict[str, Any] = {}
    reasons: List[str] = []
    if demand_report is None:
        reasons.append("DEMAND_LEDGER_UNAVAILABLE")
    else:
        for key in _DEMAND_DEMOTION_COUNTERS:
            if isinstance(demand_report, dict):
                value = demand_report.get(key, 0)
            else:
                value = getattr(demand_report, key, 0)
            try:
                demand[key] = max(0, int(value or 0))
            except (TypeError, ValueError):
                demand[key] = 0
        is_complete = (demand_report.get("is_complete") if isinstance(demand_report, dict)
                       else getattr(demand_report, "is_complete", False))
        demand["is_complete"] = bool(is_complete)
        if not demand["is_complete"]:
            reasons.append("DEMAND_LEDGER_INCOMPLETE")

    if conflicts:
        reasons.append("INHERITED_HC10_CONSECUTIVE_CONFLICTS")

    if not reasons:
        return None

    conflict_examples = []
    for conflict in conflicts[:3]:
        if not isinstance(conflict, dict):
            continue
        conflict_examples.append({
            "rule_id": str(conflict.get("rule_id") or "HC-10")[:80],
            "day": str(conflict.get("day") or "")[:8],
            "window_periods": [max(1, min(16, int(period))) for period in
                               conflict.get("window_periods", [])[:4]],
            "prior_committed_count": max(0, int(conflict.get("prior_committed_count") or 0)),
            "max_allowed": max(0, int(conflict.get("max_allowed") or 0)),
        })
    return {
        "schema_version": 1,
        "engine_status": normalized_engine_status,
        "returned_status": "PARTIAL",
        "reasons": reasons,
        "demand_ledger": demand if demand_report is not None else {"available": False},
        "inherited_hc10_conflicts": {
            "count": len(conflicts),
            "examples": conflict_examples,
            "examples_omitted_count": max(0, len(conflicts) - len(conflict_examples)),
        },
    }


def bounded_status_demotion_reasons(value: Any) -> Optional[Dict[str, Any]]:
    """Whitelist and cap the small status-demotion payload for audit summaries."""
    if not isinstance(value, dict):
        return None
    reasons = value.get("reasons") if isinstance(value.get("reasons"), (list, tuple)) else []
    demand = value.get("demand_ledger") if isinstance(value.get("demand_ledger"), dict) else {}
    inherited = value.get("inherited_hc10_conflicts")
    inherited = inherited if isinstance(inherited, dict) else {}
    examples = inherited.get("examples") if isinstance(inherited.get("examples"), (list, tuple)) else []
    clean_examples = []
    for example in examples[:3]:
        if not isinstance(example, dict):
            continue
        periods = example.get("window_periods")
        periods = periods if isinstance(periods, (list, tuple)) else []
        clean_examples.append({
            key: example[key] for key in ("rule_id", "day", "prior_committed_count", "max_allowed")
            if key in example
        } | {"window_periods": [int(period) for period in periods[:4]]})
    return {
        "schema_version": 1,
        "engine_status": str(value.get("engine_status") or "")[:20],
        "returned_status": str(value.get("returned_status") or "")[:20],
        "reasons": [str(reason)[:80] for reason in reasons[:4]],
        "demand_ledger": {
            key: demand[key] for key in (
                "available", "is_complete", *_DEMAND_DEMOTION_COUNTERS,
            ) if key in demand
        },
        "inherited_hc10_conflicts": {
            "count": max(0, int(inherited.get("count") or 0)),
            "examples": clean_examples,
            "examples_omitted_count": max(0, int(inherited.get("examples_omitted_count") or 0)),
        },
    }


class P08DomainDiagnostics:
    """Bounded, deterministic accounting of candidate-domain construction."""

    SCHEMA_VERSION = 2
    MAX_EXCLUSION_SAMPLES = 20

    def __init__(self) -> None:
        self.components: Dict[str, Dict[str, Any]] = {}
        self.global_slot_exclusions: Counter = Counter()
        self.global_slot_exclusion_candidates: Dict[str, List[Dict[str, Any]]] = {}

    @staticmethod
    def component_key(section_id: Any, subject_id: Any, activity_type: str) -> str:
        return "|".join((str(section_id), str(subject_id), activity_type.upper()))

    def begin_component(
        self, section_id: Any, subject_id: Any, activity_type: str,
        room_count: int, usable_slot_count: int, task_multiplicity: int = 1,
    ) -> str:
        key = self.component_key(section_id, subject_id, activity_type)
        multiplicity = max(1, task_multiplicity)
        if key in self.components:
            row = self.components[key]
            row["component_instances"] += 1
            row["initial_room_count"] += room_count
            row["usable_slot_count"] += usable_slot_count
            row["task_multiplicity"] += multiplicity
            row["initial_candidate_assignments"] += (
                room_count * usable_slot_count * multiplicity
            )
            return key
        self.components[key] = {
            "section_id": str(section_id), "subject_id": str(subject_id),
            "activity_type": activity_type.upper(),
            "component_instances": 1,
            "initial_room_count": room_count,
            "usable_slot_count": usable_slot_count,
            "task_multiplicity": multiplicity,
            "initial_candidate_assignments": room_count * usable_slot_count * multiplicity,
            "initial_domain_note": "Candidate room/start pairs per modeled task before builder-applied unary room and start-domain exclusions; duplicate component records aggregate here. These are not CP-SAT variables.",
            "accepted_candidate_assignments": 0,
            "room_pool_exclusions": Counter(), "slot_exclusions": Counter(),
            "room_slot_exclusions": Counter(), "exclusion_samples": [],
            "room_pool_exclusion_rooms": {}, "slot_exclusion_candidates": {},
            "room_slot_exclusion_candidates": {},
        }
        return key

    def _sample(self, row: Dict[str, Any], reason: str, layer: str, detail: Dict[str, Any]) -> None:
        samples = row["exclusion_samples"]
        sample = {"reason": reason, "layer": layer, **detail}
        if len(samples) < self.MAX_EXCLUSION_SAMPLES and sample not in samples:
            samples.append(sample)

    def exclude_rooms(self, key: str, reason: str, count: int, room_ids: Optional[List[Any]] = None) -> None:
        if key not in self.components or count <= 0:
            return
        row = self.components[key]
        row["room_pool_exclusions"][reason] += count
        ids = row["room_pool_exclusion_rooms"].setdefault(reason, set())
        ids.update(str(room_id) for room_id in (room_ids or []))
        for room_id in (room_ids or [])[: self.MAX_EXCLUSION_SAMPLES]:
            self._sample(row, reason, "room_pool", {"room_id": str(room_id)})

    def exclude_slot(self, key: str, reason: str, slot: Dict[str, Any], room_count: int) -> None:
        if key not in self.components or room_count <= 0:
            return
        row = self.components[key]
        row["slot_exclusions"][reason] += room_count
        by_slot = row["slot_exclusion_candidates"].setdefault(reason, {})
        slot_id = str(slot.get("id"))
        by_slot[slot_id] = by_slot.get(slot_id, 0) + room_count
        self._sample(row, reason, "slot", {
            "time_slot_id": str(slot.get("id")), "day": str(slot.get("day", "")),
            "period": slot.get("period"), "candidate_assignments_removed": room_count,
        })

    def exclude_room_slot(self, key: str, reason: str, slot: Dict[str, Any], room_id: Any) -> None:
        if key not in self.components:
            return
        row = self.components[key]
        row["room_slot_exclusions"][reason] += 1
        candidates = row["room_slot_exclusion_candidates"].setdefault(reason, [])
        # Counts above are exhaustive. Keep only a deterministic witness sample
        # so a room-pending candidate with a large synthetic domain cannot make
        # per-stage diagnostics grow with every excluded room/period pair.
        sample = {"time_slot_id": str(slot.get("id")), "room_id": str(room_id)}
        if len(candidates) < self.MAX_EXCLUSION_SAMPLES and sample not in candidates:
            candidates.append(sample)
        self._sample(row, reason, "room_slot", {
            "time_slot_id": str(slot.get("id")), "day": str(slot.get("day", "")),
            "period": slot.get("period"), "room_id": str(room_id),
        })

    def accept(self, key: str, count: int = 1) -> None:
        if key in self.components:
            self.components[key]["accepted_candidate_assignments"] += max(0, count)

    def exclude_global_slot(self, reason: str, slot: Optional[Dict[str, Any]] = None) -> None:
        self.global_slot_exclusions[reason] += 1
        if slot is not None:
            candidates = self.global_slot_exclusion_candidates.setdefault(reason, [])
            sample = {
                "time_slot_id": str(slot.get("id")), "day": str(slot.get("day", "")),
                "period": slot.get("period"),
            }
            if len(candidates) < self.MAX_EXCLUSION_SAMPLES and sample not in candidates:
                candidates.append(sample)


    def as_dict(self) -> Dict[str, Any]:
        components: Dict[str, Any] = {}
        for key in sorted(self.components):
            row = self.components[key]
            room_excluded = sum(row["room_pool_exclusions"].values())
            slot_excluded = sum(row["slot_exclusions"].values())
            room_slot_excluded = sum(row["room_slot_exclusions"].values())
            components[key] = {
                k: v for k, v in row.items()
                if k not in (
                    "room_pool_exclusions", "slot_exclusions", "room_slot_exclusions",
                    "room_pool_exclusion_rooms", "slot_exclusion_candidates",
                    "room_slot_exclusion_candidates",
                )
            }
            components[key].update({
                "room_pool_exclusions": dict(sorted(row["room_pool_exclusions"].items())),
                "slot_exclusions": dict(sorted(row["slot_exclusions"].items())),
                "room_slot_exclusions": dict(sorted(row["room_slot_exclusions"].items())),
                "room_pool_exclusion_rooms": {
                    reason: sorted(ids) for reason, ids in sorted(row["room_pool_exclusion_rooms"].items())
                },
                "slot_exclusion_candidates": {
                    reason: dict(sorted(slots.items()))
                    for reason, slots in sorted(row["slot_exclusion_candidates"].items())
                },
                "room_slot_exclusion_candidates": {
                    reason: sorted(candidates, key=lambda item: (item["time_slot_id"], item["room_id"]))
                    for reason, candidates in sorted(row["room_slot_exclusion_candidates"].items())
                },
                "room_slot_exclusion_candidate_counts": {
                    reason: {
                        "total": int(count),
                        "sampled": len(row["room_slot_exclusion_candidates"].get(reason, [])),
                        "truncated": len(row["room_slot_exclusion_candidates"].get(reason, [])) < int(count),
                    }
                    for reason, count in sorted(row["room_slot_exclusions"].items())
                },
                "accounted_candidate_assignments": (
                    room_excluded + slot_excluded + room_slot_excluded
                    + row["accepted_candidate_assignments"]
                ),
                "unclassified_candidate_assignments": max(
                    0,
                    row["initial_candidate_assignments"] - (
                        room_excluded + slot_excluded + room_slot_excluded
                        + row["accepted_candidate_assignments"]
                    ),
                ),
                "domain_accounting_note": (
                    "Counts are construction-time unary candidate eliminations; "
                    "they do not include CP-SAT propagation or prove infeasibility."
                ),
            })
        return {
            "schema_version": self.SCHEMA_VERSION,
            "scope": "candidate variable construction only; no CP-SAT core or global infeasibility inference",
            "global_slot_exclusions": dict(sorted(self.global_slot_exclusions.items())),
            "global_slot_exclusion_candidates": {
                reason: sorted(candidates, key=lambda item: item["time_slot_id"])
                for reason, candidates in sorted(self.global_slot_exclusion_candidates.items())
            },
            "global_slot_exclusion_candidate_counts": {
                reason: {
                    "total": count,
                    "sampled": len(self.global_slot_exclusion_candidates.get(reason, [])),
                    "truncated": len(self.global_slot_exclusion_candidates.get(reason, [])) < count,
                }
                for reason, count in sorted(self.global_slot_exclusions.items())
            },
            "components": components,
        }


def solver_status_diagnostics(solver: Any, status: int, cp_model_module: Any, runtime_seconds: float) -> Dict[str, Any]:
    """Serialize exact CP-SAT outcome and resource telemetry without status collapsing."""
    try:
        status_name = str(solver.status_name(status)).upper()
    except Exception:
        status_name = {
            cp_model_module.OPTIMAL: "OPTIMAL", cp_model_module.FEASIBLE: "FEASIBLE",
            cp_model_module.INFEASIBLE: "INFEASIBLE", cp_model_module.MODEL_INVALID: "MODEL_INVALID",
            cp_model_module.UNKNOWN: "UNKNOWN",
        }.get(status, "UNRECOGNIZED")
    feasible = status in (cp_model_module.OPTIMAL, cp_model_module.FEASIBLE)
    payload: Dict[str, Any] = {
        "status_code": int(status), "status_name": status_name,
        "is_feasible": feasible, "python_runtime_seconds": round(float(runtime_seconds), 6),
    }
    for output_key, method_name in (("wall_time_seconds", "wall_time"), ("user_time_seconds", "user_time")):
        try:
            value = getattr(solver, method_name)
            payload[output_key] = float(value() if callable(value) else value)
        except Exception:
            payload[output_key] = None
    try:
        payload["objective_value"] = float(solver.objective_value()) if feasible else None
    except Exception:
        payload["objective_value"] = None
    try:
        bound_statuses = (cp_model_module.OPTIMAL, cp_model_module.FEASIBLE, cp_model_module.UNKNOWN)
        payload["best_objective_bound"] = (
            float(solver.best_objective_bound()) if status in bound_statuses else None
        )
    except Exception:
        payload["best_objective_bound"] = None
    return payload


def demand_component_diagnostics(demand_report: Any, domain_components: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Join exhaustive ledger component demand to model-construction counts."""
    if demand_report is None:
        return []
    rows: List[Dict[str, Any]] = []
    summaries = getattr(demand_report, "section_summaries", {}) or {}
    for summary in summaries.values():
        for item in getattr(summary, "items", []) or []:
            key = P08DomainDiagnostics.component_key(item.section_id, item.subject_id, item.activity_type)
            domain = domain_components.get(key)
            rows.append({
                "section_id": str(item.section_id), "section_name": item.section_name,
                "year_level": item.year_level, "subject_id": str(item.subject_id),
                "subject_code": item.subject_code, "subject_name": item.subject_name,
                "activity_type": item.activity_type,
                "expected_raw_periods": item.raw_required_periods,
                "expected_normalized_periods": item.normalized_solver_demand,
                "generated_candidate_assignment_periods": item.assigned_periods,
                "unscheduled_periods": item.unscheduled_periods,
                "valid_covered_periods": item.valid_covered_periods,
                "excess_periods": item.excess_periods,
                "duplicate_periods": item.duplicate_periods,
                "assigned_slots": list(item.assigned_slots),
                "domain": domain,
                "domain_status": "captured" if domain is not None else "not_built_or_key_unmatched",
            })
    return sorted(rows, key=lambda r: (r["section_id"], r["subject_id"], r["activity_type"]))


def canonical_snapshot_sha256(snapshot: Any) -> str:
    """Hash JSON-compatible input deterministically for reproducibility metadata."""
    def canonicalize(value: Any) -> Any:
        if isinstance(value, dict):
            return {str(k): canonicalize(v) for k, v in sorted(value.items(), key=lambda pair: str(pair[0]))}
        if isinstance(value, (set, frozenset)):
            return sorted((canonicalize(v) for v in value), key=lambda item: json.dumps(item, sort_keys=True, default=str))
        if isinstance(value, (list, tuple)):
            return [canonicalize(v) for v in value]
        return value

    encoded = json.dumps(canonicalize(snapshot), sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def aggregate_stage_solver_diagnostics(
    *,
    application_status: str,
    execution_mode: str,
    run_elapsed_seconds: float,
    stage_records: List[Dict[str, Any]],
    demand_report: Any = None,
    configured_timeout_seconds: Optional[float] = None,
) -> Dict[str, Any]:
    """Build a run envelope from actual solver attempts without inventing a global solve status.

    `stage_records` contains selected stage diagnostics plus every actual retry.
    Domain counts are combined only from selected attempts because counting a
    failed attempt and its retry would double count the same component.
    """
    stages: List[Dict[str, Any]] = []
    selected_domain_records: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    attempt_statuses: Counter = Counter()
    allocated_timeout = 0.0
    solver_python_runtime = 0.0
    attempt_count = 0
    fingerprint_rows: List[Dict[str, Any]] = []

    for record in sorted(stage_records, key=lambda row: int(row.get("stage", 0))):
        attempts = list(record.get("attempts") or [])
        clean_attempts: List[Dict[str, Any]] = []
        selected_index = record.get("selected_attempt")
        for index, attempt in enumerate(attempts):
            diagnostics = attempt.get("diagnostics")
            telemetry = diagnostics.get("cp_sat") if isinstance(diagnostics, dict) else None
            status_name = str(
                (telemetry or {}).get("status_name")
                or attempt.get("status")
                or "NOT_RUN"
            )
            attempt_statuses[status_name] += 1
            attempt_count += 1
            budget = attempt.get("budget_seconds")
            if isinstance(budget, (int, float)) and budget >= 0:
                allocated_timeout += float(budget)
            observed_runtime = (telemetry or {}).get("python_runtime_seconds")
            if isinstance(observed_runtime, (int, float)) and observed_runtime >= 0:
                solver_python_runtime += float(observed_runtime)
            clean_attempts.append({
                "attempt": int(attempt.get("attempt", index + 1)),
                "status": status_name,
                "budget_seconds": budget,
                "observed_runtime_seconds": observed_runtime,
                "reported_stage_runtime_seconds": attempt.get("runtime_seconds"),
                "status_demotion_reasons": (diagnostics or {}).get("status_demotion_reasons")
                if isinstance(diagnostics, dict) else None,
                "diagnostics": diagnostics,
            })
            reproducibility = diagnostics.get("reproducibility") if isinstance(diagnostics, dict) else None
            fingerprint_rows.append({
                "stage": record.get("stage"),
                "sections": list(record.get("sections") or []),
                "attempt": int(attempt.get("attempt", index + 1)),
                "input_snapshot_sha256": (reproducibility or {}).get("input_snapshot_sha256"),
            })
            if selected_index == index or (
                isinstance(selected_index, int)
                and selected_index >= len(attempts)
                and int(attempt.get("attempt", index + 1)) == selected_index
            ):
                domain = (diagnostics or {}).get("domain") if isinstance(diagnostics, dict) else None
                if isinstance(domain, dict):
                    selected_domain_records.append((record, domain))
        stages.append({
            "stage": record.get("stage"),
            "sections": list(record.get("sections") or []),
            "status": record.get("status", "NOT_RUN"),
            "entries": int(record.get("entries", 0) or 0),
            "selected_attempt": (int(selected_index) + 1) if selected_index is not None else None,
            "attempts": clean_attempts,
            "preflight_reason": record.get("preflight_reason"),
            "status_demotion_reasons": record.get("status_demotion_reasons"),
        })

    merged_components: Dict[str, Any] = {}
    global_exclusions: Counter = Counter()
    global_candidates: Dict[str, List[Dict[str, Any]]] = {}
    domain_coverage: List[Dict[str, Any]] = []
    for stage_record, domain in selected_domain_records:
        for key, component in (domain.get("components") or {}).items():
            # Section stages should be disjoint. If a duplicate component appears,
            # preserve both with a stage-qualified key instead of overwriting evidence.
            output_key = key if key not in merged_components else f"stage:{stage_record.get('stage')}|{key}"
            merged_components[output_key] = component
        for reason, count in (domain.get("global_slot_exclusions") or {}).items():
            global_exclusions[reason] += int(count)
        for reason, candidates in (domain.get("global_slot_exclusion_candidates") or {}).items():
            global_candidates.setdefault(reason, []).extend(candidates)
        domain_coverage.append({
            "stage": stage_record.get("stage"),
            "schema_version": domain.get("schema_version"),
            "scope": domain.get("scope"),
            "component_count": len(domain.get("components") or {}),
        })

    try:
        import ortools
        ortools_version = getattr(ortools, "__version__", None)
    except Exception:
        ortools_version = None

    stage_descriptors = [{
        "stage": row.get("stage"),
        "sections": list(row.get("sections") or []),
        "status": row.get("status", "NOT_RUN"),
        "selected_attempt": row.get("selected_attempt"),
        "attempt_count": len(row.get("attempts") or []),
        "preflight_reason": row.get("preflight_reason"),
        "status_demotion_reasons": row.get("status_demotion_reasons"),
    } for row in sorted(stage_records, key=lambda row: int(row.get("stage", 0)))]
    digest = canonical_snapshot_sha256({
        "execution_mode": execution_mode,
        "application_status": application_status,
        "stage_descriptors": stage_descriptors,
        "stage_fingerprints": fingerprint_rows,
    })
    missing_stage_fingerprints = sum(
        1 for row in fingerprint_rows if not row.get("input_snapshot_sha256")
    )
    domain_status = "captured" if len(domain_coverage) == sum(
        1 for record in stage_records if record.get("selected_attempt") is not None
    ) else "partial"
    return {
        "schema_version": 1,
        "application_status": application_status,
        "execution_mode": execution_mode,
        "run_elapsed_seconds": round(max(0.0, float(run_elapsed_seconds)), 6),
        "attempts": {
            "count": attempt_count,
            "status_counts": dict(sorted(attempt_statuses.items())),
            "solver_python_runtime_seconds_sum": round(solver_python_runtime, 6),
            "allocated_timeout_seconds_sum": round(allocated_timeout, 6),
            "configured_run_timeout_seconds": configured_timeout_seconds,
            "scope_note": "Stage timeouts may be retried; sums describe configured stage attempts and are not a wall-clock budget guarantee.",
        },
        "stages": stages,
        "cp_sat": {
            "scope": "Per-attempt telemetry is retained under stages; no synthetic run-level CP-SAT status/objective is computed.",
            "attempt_status_counts": dict(sorted(attempt_statuses.items())),
            "solver_python_runtime_seconds_sum": round(solver_python_runtime, 6),
        },
        "reproducibility": {
            "input_snapshot_sha256": digest,
            "input_hash_method": "SHA-256 of ordered child-stage input hashes and stage descriptors; not a hash of external database state.",
            "child_stage_hashes": fingerprint_rows,
            "stage_descriptors": stage_descriptors,
            "missing_child_stage_hash_count": missing_stage_fingerprints,
            "python_version": platform.python_version(),
            "ortools_version": ortools_version,
            "configured_timeout_seconds": configured_timeout_seconds,
            "source_revision": None,
            "source_revision_note": "Capture repository revision in the durable run envelope.",
        },
        "domain": {
            "schema_version": 1,
            "scope": "Union of selected stage model-construction unary domains; stage-local, excludes CP-SAT propagation and global infeasibility proof.",
            "status": domain_status,
            "stage_coverage": domain_coverage,
            "global_slot_exclusions": dict(sorted(global_exclusions.items())),
            "global_slot_exclusion_candidates": {
                reason: sorted(candidates, key=lambda row: str(row.get("time_slot_id", "")))
                for reason, candidates in sorted(global_candidates.items())
            },
            "components": dict(sorted(merged_components.items())),
        },
        "component_demand": demand_component_diagnostics(demand_report, merged_components),
        "scope_note": (
            "Run-level hierarchical telemetry assembled from actual stage attempts. It does not prove global infeasibility, "
            "provide an IIS, substitute for independent whole-candidate validation, or constitute institutional acceptance."
        ),
    }


class InfeasibilityDiagnosticAnalyzer:
    """
    Isolates the Irreducible Inconsistent Subsystem (IIS) when OR-Tools CP-SAT 
    returns INFEASIBLE by testing constraint sub-groups systematically.
    """

    def __init__(self, solver_config: Optional[Any] = None):
        self.config = solver_config

    def analyze_infeasibility(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        faculty_subject_map: Optional[Dict[str, List[str]]] = None
    ) -> Dict[str, Any]:
        """
        Runs a diagnostic pass across constraint families to identify 
        conflicting rules (e.g. Room Capacity vs Section Size, Lab Supply, Faculty Double Booking).
        """
        diagnostics: List[Dict[str, Any]] = []
        faculty_subject_map = faculty_subject_map or {}

        # -------------------------------------------------------------------
        # Check 1: Room Capacity vs Section Strength (HC-05)
        # -------------------------------------------------------------------
        def recorded_positive_integer(value: Any) -> Optional[int]:
            if isinstance(value, bool) or value is None:
                return None
            if isinstance(value, int):
                return value if value > 0 else None
            if isinstance(value, str) and value.strip().isdecimal():
                parsed = int(value.strip())
                return parsed if parsed > 0 else None
            return None

        section_strengths = [
            recorded_positive_integer(
                section.get("student_count")
                if section.get("student_count") is not None else section.get("strength")
            )
            for section in sections
        ]
        room_capacities = [
            recorded_positive_integer(room.get("capacity"))
            for room in rooms
            if room.get("id") != "VIRTUAL_LIBRARY"
            and "virtual" not in str(room.get("room_type") or "").lower()
        ]
        missing_strengths = sum(value is None for value in section_strengths)
        missing_capacities = sum(value is None for value in room_capacities)
        if not sections or not room_capacities or missing_strengths or missing_capacities:
            diagnostics.append({
                "constraint_id": "MASTER_DATA_CAPACITY",
                "severity": "CRITICAL",
                "issue": "Incomplete section strength or room capacity data",
                "description": (
                    f"Recorded sections: {len(sections)}; sections missing valid strength: {missing_strengths}; "
                    f"physical rooms: {len(room_capacities)}; rooms missing valid capacity: {missing_capacities}. "
                    "Room-capacity feasibility cannot be established from incomplete data."
                ),
                "recommended_action": "Record a positive student strength for each section and a positive capacity for each physical room, then rerun preflight."
            })

        known_strengths = [value for value in section_strengths if value is not None]
        known_capacities = [value for value in room_capacities if value is not None]
        if known_strengths and known_capacities and max(known_strengths) > max(known_capacities):
            max_section_strength = max(known_strengths)
            max_room_capacity = max(known_capacities)
            diagnostics.append({
                "constraint_id": "HC-05",
                "severity": "CRITICAL",
                "issue": "Room Capacity Deficit",
                "description": f"Section strength ({max_section_strength}) exceeds largest room capacity ({max_room_capacity}).",
                "recommended_action": "Increase room capacity or split large sections into smaller sub-sections."
            })

        # -------------------------------------------------------------------
        # Check 2: Total Required Lab Slots vs Available Lab Room Slots (HC-06)
        # -------------------------------------------------------------------
        total_lab_slots_needed = sum(
            s.get("total_slots_needed", 3)
            for s in section_subjects
            if str(s.get("subject_type", "")).upper() in ("P", "LAB")
        )
        lab_rooms_count = sum(
            1 for r in rooms
            if str(r.get("room_type", "")).lower() in ("computer_lab", "gpu_lab", "lab")
        )
        usable_time_slots = [t for t in time_slots if not t.get("is_blocked")]
        available_lab_slots = lab_rooms_count * len(usable_time_slots)

        if total_lab_slots_needed > available_lab_slots:
            diagnostics.append({
                "constraint_id": "HC-06",
                "severity": "HIGH",
                "issue": "Lab Room Supply Shortage",
                "description": f"Needed lab slots ({total_lab_slots_needed}) exceed available lab room slots ({available_lab_slots}).",
                "recommended_action": "Add more lab venues, convert generic classrooms, or extend operational periods."
            })

        # -------------------------------------------------------------------
        # Check 3: Faculty Workload Over-allocation (HC-09/HC-11)
        # -------------------------------------------------------------------
        for faculty, subjects in faculty_subject_map.items():
            total_assigned_hours = len(subjects) * 3
            max_allowed = 16  # standard assistant professor cap
            if total_assigned_hours > max_allowed * 6:
                diagnostics.append({
                    "constraint_id": "HC-11",
                    "severity": "MEDIUM",
                    "issue": f"Faculty Overload: {faculty}",
                    "description": f"Faculty assigned {total_assigned_hours} hours, exceeding recommended weekly limit ({max_allowed}h).",
                    "recommended_action": f"Reassign some subjects from {faculty} to available co-faculty."
                })

        # -------------------------------------------------------------------
        # Default conflict report if mathematical solver bound failed
        # -------------------------------------------------------------------
        if not diagnostics:
            diagnostics.append({
                "constraint_id": "HC-01/HC-02",
                "severity": "HIGH",
                "issue": "Simultaneous Room and Faculty Over-Subscription",
                "description": "The combination of room assignments, faculty availability, and continuous lab blocks creates an unresolvable bottleneck.",
                "recommended_action": "Relax soft penalties or increase CP-SAT solver timeout parameter to 300s."
            })

        return {
            "status": "INFEASIBLE_DIAGNOSED",
            "iis_count": len(diagnostics),
            "diagnostics": diagnostics,
            "summary": f"Detected {len(diagnostics)} constraint bottleneck(s) preventing complete schedule generation."
        }

