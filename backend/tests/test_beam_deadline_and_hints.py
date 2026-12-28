"""Beam search must distinguish interrupted search from an infeasibility proof."""

from types import SimpleNamespace

import pytest

from backend.solver import beam_search
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.solver.multi_scale_benchmark import generate_workload


def _problem():
    w = generate_workload("MEDIUM_MULTI_44", seed=42)
    sections = w.sections[:2]
    ids = {s["id"] for s in sections}
    return dict(
        sections=sections,
        section_subjects=[s for s in w.section_subjects if s["section_id"] in ids and s["subject_type"] == "L"],
        rooms=w.rooms[:4],
        time_slots=w.time_slots,
    )


@pytest.mark.parametrize("control", [{"warm_start_hints": []}, {"auto_warm_start": False}])
def test_explicit_hint_controls_reach_real_beam(monkeypatch, control):
    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator
    from backend.solver.independent_reference_validator import validate_schedule_independently

    monkeypatch.setenv("DISABLE_REDIS_BEAM_CACHE", "1")
    monkeypatch.setattr(LayaCPSATIntegrator, "generate_warm_start_hints",
                        lambda **kw: pytest.fail("unexpected automatic beam hints"))
    data = _problem()
    cfg = SolverConfig(timeout_seconds=12, num_search_workers=1, random_seed=42, use_beam_search=True,
                       allow_dynamic_calendar=True, inject_institutional_slots=False)
    result = CPSATSolver.solve_hierarchically(**data, config=cfg, **control)
    assert result["unattempted_stages"] == 0
    assert result["status"] == "FEASIBLE"
    assert len(result["entries"]) == sum(s["total_slots_needed"] for s in data["section_subjects"])
    assert validate_schedule_independently(result["entries"], **data).valid


@pytest.mark.parametrize("stop_after", [0, 1])
def test_expired_frontier_cannot_certify_global_status(monkeypatch, stop_after):
    monkeypatch.setenv("DISABLE_REDIS_BEAM_CACHE", "1")
    now = [0.0]
    monkeypatch.setattr(beam_search, "time", SimpleNamespace(monotonic=lambda: now[0]))
    data = _problem()
    stages = [[s] for s in data.pop("sections")]
    calls = []

    class Stage:
        def __init__(self, config):
            self.config = config

        def solve(self, **kw):
            calls.append(kw)
            now[0] += 10
            return {"status": "FEASIBLE", "entries": [
                {"section_id": 1, "subject_id": 1, "day": "MON", "period": 1, "room": "R"}
            ]}

    result = beam_search.HierarchicalBeamSearch(beam_width=1, branch_seeds=1).solve(
        solver_cls=Stage, base_config=SolverConfig(auto_warm_start=False), stages=stages,
        timeout_seconds=3 if stop_after else 0, **data,
    )
    assert len(calls) == stop_after
    assert result["unattempted_stages"] == 2 - stop_after
    assert result["status"] == ("PARTIAL" if stop_after else "UNKNOWN")
    assert result["optimality_scope"] == "NONE"
