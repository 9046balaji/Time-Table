"""Batch 15 regression tests: SR-02 behavioral retry cap, SR-07/SR-10 GA validation & penalty units, SR-12 legacy guard."""
from collections import Counter
from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.dispatch_outcome import measured
from backend.solver.genetic_algorithm import GeneticAlgorithmOptimizer


@pytest.mark.no_db
def test_sr02_behavioral_low_daily_cap_never_exceeded_across_retries():
    slots = [
        dict(id=f"{d}_{p}", day=d, period=p, start_time=f"{8+p:02}:00",
             end_time=f"{9+p:02}:00", shift_id="REG", is_blocked=False)
        for d in ("MON", "TUE") for p in (1, 2, 3)
    ]
    sections = [dict(id=1, section_record_id=1, name="S1", year_level=2,
                     student_count=30, strength=30, shift_id="REG")]
    # 5 single-period lectures by the same faculty over 2 days with cap=2 -> max 4 allowed!
    subjects = [
        dict(section_id=1, section_record_id=1, subject_id=100 + i,
             subject_code=f"C{i}", subject_name=f"Course {i}",
             subject_type="L", activity_type="L", total_slots_needed=1,
             continuous_slots=1, faculty_name="Dr. Capped", co_faculty=[])
        for i in range(5)
    ]
    rooms = [dict(id=1, code="R1", room_type="classroom", capacity=40, is_available=True)]
    cfg = SolverConfig(
        algorithm="CP-SAT", solver_mode="boolean", use_hierarchical=True,
        allow_dynamic_calendar=True, inject_institutional_slots=False,
        auto_warm_start=False, timeout_seconds=5, num_search_workers=1, random_seed=1,
    )
    res = CPSATSolver.solve_hierarchically(
        sections=sections, section_subjects=subjects, rooms=rooms, time_slots=slots,
        config=cfg, max_classes_per_teacher_per_day=2,
    )
    entries = res.get("entries") or []
    per_day = Counter((e.get("faculty") or e.get("faculty_name"), e["day"]) for e in entries)
    for (_fac, _day), cnt in per_day.items():
        assert cnt <= 2, f"Daily cap 2 violated: {cnt} classes on {_day}"


@pytest.mark.no_db
def test_sr07_and_sr10_ga_without_context_is_not_evaluated_with_standardized_metric():
    entries = [
        dict(id=1, section="S1", section_id=1, subject="CS1", subject_code="CS1",
             subject_type="L", entry_type="L", faculty="Dr. A", room="R1",
             day="MON", period=1, span_periods=1),
    ]
    opt = GeneticAlgorithmOptimizer(population_size=6, generations=1, mutation_rate=0.0, elite_size=1)
    res = opt.optimize(entries)
    assert res["validation_status"] == "NOT_EVALUATED"
    assert res["validation_source"] == "UNVERIFIED_NO_CONTEXT"
    assert res["hard_violations"] is None
    assert res["is_validated"] is False
    assert res["validation_passed"] is False
    assert res["soft_penalty_metric"] == "GA_FITNESS_PENALTY"
    assert res["soft_penalty_status"] == "MEASURED"

    # Empty input also returns standardized NOT_EVALUATED markers
    empty = opt.optimize([])
    assert empty["validation_status"] == "NOT_EVALUATED"
    assert empty["soft_penalty_metric"] == "NOT_EVALUATED"
    assert empty["soft_penalty_status"] == "NOT_EVALUATED"

    # Dispatch wrapper distinguishes numeric vs NOT_EVALUATED penalty cleanly
    @measured("BEAM")
    def fake_beam():
        return {"status": "FEASIBLE", "soft_penalty": None}

    b = fake_beam()
    assert b["soft_penalty"] == "NOT_EVALUATED"
    assert b["soft_penalty_metric"] == "NOT_EVALUATED"
    assert b["soft_penalty_status"] == "NOT_EVALUATED"


@pytest.mark.no_db
def test_sr12_legacy_local_repair_stays_not_evaluated_with_explicit_reason():
    from backend.tasks import solver_tasks

    fake_solver = NS(solve_local_repair=lambda **kw: {"status": "FEASIBLE", "entries": kw["current_entries"]})
    with patch.object(solver_tasks, "_hydrate_constraints", lambda inst_id: None), \
         patch.object(solver_tasks, "CPSATSolver", lambda: fake_solver):
        out = solver_tasks.run_async_local_repair.run(
            institution_id=1,
            session_id=1,
            current_entries=[{"id": 1, "institution_id": 1}],
            available_rooms=[{"id": 1, "code": "R1"}],
        )
    assert out["status"] == "NOT_EVALUATED"
    assert out["validation_status"] == "NOT_EVALUATED"
    assert out["selection_reason"] == "LEGACY_MISSING_AUTHORITATIVE_CONTEXT"
    assert out["reason"] == "LEGACY_MISSING_AUTHORITATIVE_CONTEXT"
    assert out["is_validated"] is False
    assert out["accepted"] is False
    assert out["repair_accepted"] is False
    assert out["persistence_status"] == "NOT_ATTEMPTED"
