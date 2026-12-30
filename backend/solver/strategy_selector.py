"""Centralized, workload-aware solver strategy selector.

Chooses between flat monolithic CP-SAT and hierarchical decomposition based on
estimated problem size, decomposition stage count, shared-resource contention,
and total timeout budget.

Key invariant: once a model exceeds ``flat_var_budget``, the selector NEVER
falls back to the larger monolithic flat model merely because the per-stage
time budget is tight (which previously routed 44-section / 443k-estimated-var
models into FLAT where CP-SAT returned UNKNOWN with 0 entries). Instead it
selects HIERARCHICAL and surfaces ``stage_budget_tight=True`` alongside
``recommended_min_timeout_s``.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional, Sequence


FLAT_BINARY_VAR_BUDGET = 250_000
MIN_VIABLE_STAGE_BUDGET_SECONDS = 1.5


@dataclass(frozen=True)
class StrategyDecision:
    use_hierarchical: bool
    strategy: str
    reason: str
    metrics: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _estimate_shared_faculty_ratio(section_subjects: Sequence[Dict[str, Any]]) -> float:
    fac_sections: Dict[str, set] = {}
    for ss in section_subjects:
        fac = str(ss.get("faculty_name") or ss.get("faculty") or "").strip().upper()
        sid = ss.get("section_id")
        if fac and sid is not None:
            fac_sections.setdefault(fac, set()).add(str(sid))
    if not fac_sections:
        return 0.0
    shared = sum(1 for secs in fac_sections.values() if len(secs) > 1)
    return round(shared / len(fac_sections), 3)


def select_solver_strategy(
    *,
    sections: Sequence[Dict[str, Any]],
    section_subjects: Sequence[Dict[str, Any]],
    rooms: Sequence[Dict[str, Any]],
    time_slots: Sequence[Dict[str, Any]],
    timeout_seconds: float,
    override: Optional[bool] = None,
    flat_var_budget: int = FLAT_BINARY_VAR_BUDGET,
    min_stage_budget_s: float = MIN_VIABLE_STAGE_BUDGET_SECONDS,
) -> StrategyDecision:
    """Select FLAT vs HIERARCHICAL CP-SAT strategy from measured problem characteristics."""
    sections_count = len(sections)
    assignments_count = len(section_subjects)
    rooms_count = max(1, len(rooms))
    usable_slots = [
        ts for ts in time_slots if not ts.get("is_blocked") and ts.get("period") is not None
    ]
    usable_slots_count = max(1, len(usable_slots) or len(time_slots))
    total_demand = sum(int(ss.get("total_slots_needed") or 0) for ss in section_subjects)
    estimated_binary_vars = assignments_count * usable_slots_count * rooms_count
    eff_timeout = max(0.0, float(timeout_seconds))
    # Mirror solve_hierarchically() staging: >20 sections run singleton stages;
    # <=20 sections may pair up to 2 sections sharing faculty.
    estimated_stages = max(
        1,
        sections_count if sections_count > 20 else math.ceil(sections_count / 2),
    )
    avg_stage_budget_s = eff_timeout / estimated_stages
    room_contention_ratio = round(total_demand / max(1, rooms_count * usable_slots_count), 3)
    shared_faculty_ratio = _estimate_shared_faculty_ratio(section_subjects)
    recommended_min_timeout_s = round(estimated_stages * min_stage_budget_s, 1)
    stage_budget_tight = avg_stage_budget_s < min_stage_budget_s

    max_practical_span = max(
        (
            int(ss.get("continuous_slots") or 1)
            for ss in section_subjects
            if str(ss.get("subject_type") or ss.get("activity_type") or "").strip().upper()
            in {"P", "LAB", "PRACTICAL"}
        ),
        default=1,
    )
    hybrid_eligible = max_practical_span <= 2
    interval_v2_multi_period_safe = max_practical_span <= 1

    metrics: Dict[str, Any] = {
        "sections_count": sections_count,
        "assignments_count": assignments_count,
        "rooms_count": len(rooms),
        "usable_slots_count": len(usable_slots),
        "total_demand_periods": total_demand,
        "max_practical_span": max_practical_span,
        "hybrid_eligible": hybrid_eligible,
        "interval_v2_multi_period_safe": interval_v2_multi_period_safe,
        "estimated_binary_vars": estimated_binary_vars,
        "estimated_stages": estimated_stages,
        "timeout_seconds": eff_timeout,
        "avg_stage_budget_s": round(avg_stage_budget_s, 3),
        "room_contention_ratio": room_contention_ratio,
        "shared_faculty_ratio": shared_faculty_ratio,
        "flat_var_budget": flat_var_budget,
        "min_stage_budget_s": min_stage_budget_s,
        "stage_budget_tight": stage_budget_tight,
        "recommended_min_timeout_s": recommended_min_timeout_s,
    }

    if override is not None:
        return StrategyDecision(
            use_hierarchical=bool(override),
            strategy="HIERARCHICAL" if override else "FLAT",
            reason="EXPLICIT_OVERRIDE",
            metrics=metrics,
        )

    if sections_count <= 1 or assignments_count == 0:
        return StrategyDecision(
            use_hierarchical=False,
            strategy="FLAT",
            reason="SINGLE_SECTION_OR_EMPTY_DEMAND",
            metrics=metrics,
        )

    if estimated_binary_vars <= flat_var_budget:
        return StrategyDecision(
            use_hierarchical=False,
            strategy="FLAT",
            reason="MODEL_WITHIN_FLAT_BUDGET",
            metrics=metrics,
        )

    # Above flat_var_budget, monolithic CP-SAT risks memory exhaustion and
    # UNKNOWN timeouts (verified empirically on MEDIUM_MULTI_44: flat UNKNOWN
    # 0/591 after 80.6s vs hierarchical 591/591 in 21.2s). Always prefer
    # decomposition and report whether the supplied total budget is tight.
    if stage_budget_tight:
        return StrategyDecision(
            use_hierarchical=True,
            strategy="HIERARCHICAL",
            reason="MODEL_SIZE_REQUIRES_DECOMPOSITION_TIGHT_BUDGET",
            metrics=metrics,
        )

    return StrategyDecision(
        use_hierarchical=True,
        strategy="HIERARCHICAL",
        reason="MODEL_SIZE_AND_BUDGET_FAVOR_DECOMPOSITION",
        metrics=metrics,
    )


def dispatch_fields(result, requested):
    """Expose the engine's actual decision without deriving execution from a request."""
    dispatch = (result.get("solver_diagnostics") or {}).get("dispatch") or {}
    return {
        "requested_solver": dispatch.get("requested_solver") or requested,
        "actual_executed_solver": dispatch.get("actual_executed_solver"),
        "selection_reason": dispatch.get("selection_reason") or "NO_DISPATCH_RECORDED",
        "fallback_reason": dispatch.get("fallback_reason"),
    }


def wizard_solver_mode(requested: Optional[str], sections: int, pending_rooms: bool) -> str:
    """Preserve the wizard's existing room-allocation policy."""
    if requested is not None:
        if requested not in {"boolean", "interval_v2", "two_stage"}:
            raise ValueError("Unsupported solver mode")
        return requested
    return "two_stage" if sections > 20 and not pending_rooms else "boolean"


def resolve_dispatch(config: Any, *, custom_rules: bool, dynamic: bool,
                     availability: bool, locks: bool, blocked: bool,
                     max_practical_span: int = 1) -> Dict[str, Any]:
    """Resolve overlapping flags once, before entering a model builder."""
    algorithm = str(config.algorithm).upper()
    mode = config.solver_mode
    hierarchy = config.use_hierarchical or algorithm in {"HIERARCHICAL", "HIERARCHICAL_DECOMPOSITION"}
    recommended = "HIERARCHICAL" if hierarchy else "FLAT"
    reasons = []
    selected = recommended
    if algorithm in {"HYBRID", "HYBRID_INTERVAL", "INTERVAL"}:
        if max_practical_span > 2:
            # Explicit caller overrides still enter HYBRID and fail loudly with ValueError
            # at hybrid_cpsat_solver.py:306, rather than silently altering the requested engine.
            reasons.append("HYBRID_MAX_PRACTICAL_SPAN_EXCEEDED")
            selected = "HYBRID"
        elif custom_rules or dynamic or availability or locks or blocked:
            reasons.append("HYBRID_UNSUPPORTED_INPUT")
        else:
            selected = "HYBRID"
    if selected != "HYBRID" and (mode == "two_stage" or algorithm in {
        "TWO_STAGE", "TWO_STAGE_DECOMPOSED", "DECOMPOSED_ROOM_COLORING"
    }):
        if custom_rules or locks:
            reasons.append("TWO_STAGE_CUSTOM_RULES_OR_LOCKS")
        else:
            selected = "TWO_STAGE"
    if config.use_beam_search and selected != "HIERARCHICAL":
        reasons.append("BEAM_REQUIRES_HIERARCHY")
    if mode == "interval_v2" and selected in {"HYBRID", "TWO_STAGE"}:
        reasons.append("INTERVAL_V2_REQUIRES_BOOLEAN_MODEL")
    if mode == "interval_v2" and max_practical_span > 1:
        # interval_v2 builds unit-span optional interval vars (csat_solver.py:2833).
        reasons.append("INTERVAL_V2_ASSUMES_UNIT_SPAN")
    if selected == "TWO_STAGE":
        reason = "TWO_STAGE_PRECEDES_HIERARCHY_AND_BEAM"
    elif selected == "HYBRID":
        reason = "EXPLICIT_HYBRID_MAX_SPAN_EXCEEDED" if max_practical_span > 2 else "ELIGIBLE_EXPLICIT_HYBRID"
    else:
        reason = "COMPATIBLE_FALLBACK" if reasons else "CONFIGURED_" + selected
    return dict(
        selection_reason=reason, requested_solver=algorithm[:48], requested=algorithm[:48],
        requested_mode=mode, recommended=recommended, selected=selected,
        beam_requested=config.use_beam_search, reasons=reasons,
        max_practical_span=max_practical_span,
        hybrid_eligible=max_practical_span <= 2,
        interval_v2_multi_period_safe=max_practical_span <= 1,
    )
