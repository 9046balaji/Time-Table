"""Unit tests for the centralized configuration-driven solver strategy selector."""

from __future__ import annotations

from backend.solver.strategy_selector import select_solver_strategy


def _mk_slots(n: int):
    return [{"id": f"MON_{i}", "day": "MON", "period": i, "is_blocked": False} for i in range(1, n + 1)]


def test_single_section_selects_flat():
    d = select_solver_strategy(
        sections=[{"id": 1}],
        section_subjects=[{"total_slots_needed": 4}] * 5,
        rooms=[{"id": 1}] * 5,
        time_slots=_mk_slots(35),
        timeout_seconds=90,
    )
    assert d.use_hierarchical is False
    assert d.strategy == "FLAT"
    assert d.reason == "SINGLE_SECTION_OR_EMPTY_DEMAND"


def test_small_model_within_var_budget_selects_flat():
    d = select_solver_strategy(
        sections=[{"id": i} for i in range(10)],
        section_subjects=[{"total_slots_needed": 3}] * 40,
        rooms=[{"id": i} for i in range(14)],
        time_slots=_mk_slots(35),
        timeout_seconds=90,
    )
    assert d.use_hierarchical is False
    assert d.reason == "MODEL_WITHIN_FLAT_BUDGET"
    assert d.metrics["estimated_binary_vars"] == 40 * 35 * 14


def test_large_model_with_sufficient_budget_selects_hierarchical():
    d = select_solver_strategy(
        sections=[{"id": i} for i in range(44)],
        section_subjects=[{"total_slots_needed": 3}] * 220,
        rooms=[{"id": i} for i in range(42)],
        time_slots=_mk_slots(48),
        timeout_seconds=120,
    )
    assert d.use_hierarchical is True
    assert d.strategy == "HIERARCHICAL"
    assert d.reason == "MODEL_SIZE_AND_BUDGET_FAVOR_DECOMPOSITION"


def test_large_model_with_tight_stage_budget_stays_hierarchical():
    d = select_solver_strategy(
        sections=[{"id": i} for i in range(44)],
        section_subjects=[{"total_slots_needed": 3}] * 220,
        rooms=[{"id": i} for i in range(42)],
        time_slots=_mk_slots(48),
        timeout_seconds=20,
    )
    assert d.use_hierarchical is True
    assert d.strategy == "HIERARCHICAL"
    assert d.reason == "MODEL_SIZE_REQUIRES_DECOMPOSITION_TIGHT_BUDGET"
    assert d.metrics["stage_budget_tight"] is True
    assert d.metrics["recommended_min_timeout_s"] == 44 * 1.5


def test_explicit_override_takes_precedence():
    d = select_solver_strategy(
        sections=[{"id": 1}],
        section_subjects=[{"total_slots_needed": 3}],
        rooms=[{"id": 1}],
        time_slots=_mk_slots(10),
        timeout_seconds=10,
        override=True,
    )
    assert d.use_hierarchical is True
    assert d.reason == "EXPLICIT_OVERRIDE"


def test_r13_r14_practical_span_guards_in_selector_and_dispatch():
    from types import SimpleNamespace
    from backend.solver.strategy_selector import resolve_dispatch

    d = select_solver_strategy(
        sections=[{"id": 1}, {"id": 2}],
        section_subjects=[{"subject_type": "P", "continuous_slots": 3, "total_slots_needed": 3}],
        rooms=[{"id": 1}],
        time_slots=_mk_slots(10),
        timeout_seconds=10,
    )
    assert d.metrics["max_practical_span"] == 3
    assert d.metrics["hybrid_eligible"] is False
    assert d.metrics["interval_v2_multi_period_safe"] is False

    # Explicit HYBRID with 3p stays selected so HybridCPSATSolver fails loudly with ValueError
    cfg_hyb = SimpleNamespace(algorithm="HYBRID", solver_mode="boolean", use_hierarchical=False, use_beam_search=False)
    r_hyb = resolve_dispatch(cfg_hyb, custom_rules=False, dynamic=False, availability=False,
                             locks=False, blocked=False, max_practical_span=3)
    assert r_hyb["selected"] == "HYBRID"
    assert r_hyb["selection_reason"] == "EXPLICIT_HYBRID_MAX_SPAN_EXCEEDED"
    assert "HYBRID_MAX_PRACTICAL_SPAN_EXCEEDED" in r_hyb["reasons"]

    # Explicit interval_v2 with multi-period span surfaces unit-span assumption honestly
    cfg_iv2 = SimpleNamespace(algorithm="CP-SAT", solver_mode="interval_v2", use_hierarchical=False, use_beam_search=False)
    r_iv2 = resolve_dispatch(cfg_iv2, custom_rules=False, dynamic=True, availability=False,
                             locks=False, blocked=False, max_practical_span=4)
    assert "INTERVAL_V2_ASSUMES_UNIT_SPAN" in r_iv2["reasons"]
    assert r_iv2["interval_v2_multi_period_safe"] is False
