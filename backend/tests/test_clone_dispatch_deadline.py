"""No database required. Exercise the same entry point as wizard generation."""
import time
import pytest

from backend.solver.csat_solver import CPSATSolver, SolverConfig


def test_what_if_cannot_promote_an_unchecked_preview():
    from app.services.what_if_scenario_service import _preview_status
    assert _preview_status(True, {"status": "VALIDATED"}) == ("PREVIEW", "PASS")
    assert _preview_status(True, {"status": "NOT_EVALUATED"}) == ("NOT_EVALUATED", "NOT_EVALUATED")
    assert _preview_status(False, {"status": "VALIDATED"}) == ("REJECTED", "FAIL")
    assert _preview_status(True, {"status": "REJECTED"}) == ("REJECTED", "FAIL")


@pytest.mark.parametrize("cancelled", [False, True])
def test_nested_engines_stop_before_search(cancelled):
    from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver
    from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
    ctx = dict(cancel_check=lambda: cancelled, deadline_monotonic=time.monotonic() + (60 if cancelled else -1))
    expected = "CANCELLED" if cancelled else "TIMEOUT"
    result = HybridCPSATSolver().solve([], [], [], **ctx)
    assert result["status"] == expected and not result["entries"]
    assert result["solver_diagnostics"]["dispatch"]["actual_executed_solver"] == "HYBRID"
    result = LearnedLNSRepairSolver.solve_bounded_local_repair(
        [{"id": 1}], {1}, [], acceptance_context=ctx)
    assert result["status"] == expected and not result["accepted"]
    assert result["actual_executed_solver"] == "LEARNED_LNS"
    assert result["persistence_status"] == "NOT_ATTEMPTED"


def test_alternate_entrypoint_preserves_actual_dispatch():
    from backend.solver.strategy_selector import dispatch_fields
    result = {"solver_diagnostics": {"dispatch": {
        "actual_executed_solver": "FLAT", "selection_reason": "COMPATIBLE_FALLBACK",
        "fallback_reason": ["HYBRID_UNSUPPORTED_INPUT"]}}}
    fields = dispatch_fields(result, "HYBRID")
    assert fields["requested_solver"] == "HYBRID"
    assert fields["actual_executed_solver"] == "FLAT"
    assert fields["fallback_reason"] == ["HYBRID_UNSUPPORTED_INPUT"]
    assert dispatch_fields({}, "HYBRID")["actual_executed_solver"] is None


def test_unbound_graph_cannot_validate_clean_preview():
    from app.services.agent_workflow_graph import TimetableAgentWorkflowGraph, WorkflowState
    graph = TimetableAgentWorkflowGraph(repair_inputs=None)
    state = WorkflowState(current_schedule=[], disrupted_slot={}, available_rooms=[])
    graph.step_final_validation(state)
    assert state.completion_status == "NOT_EVALUATED"
    assert state.persistence_status == "NOT_ATTEMPTED"


@pytest.mark.parametrize("route", ["TWO_STAGE", "BEAM"])
def test_expired_portfolio_dispatch(route):
    config = SolverConfig(solver_mode="two_stage" if route == "TWO_STAGE" else "boolean",
                          allow_dynamic_calendar=True, use_hierarchical=True, use_beam_search=True,
                          auto_warm_start=False, inject_institutional_slots=False, timeout_seconds=30)
    sections = [dict(id=i, name=f"Group-{i}", year_level=i, student_count=20) for i in (1, 2, 3)]
    start = time.monotonic()
    result = CPSATSolver(config).solve(
        sections=sections,
        section_subjects=[dict(section_id=i, subject_id=i, subject_code=f"X{i}", subject_type="L",
                               total_slots_needed=1, continuous_slots=1, faculty_name=f"F{i}") for i in (1, 2, 3)],
        time_slots=[dict(id=1, day="SUN", period=1, start_time="09:00", end_time="09:45")],
        rooms=[dict(id=i, code=f"Z{i}", capacity=30, room_type="classroom") for i in (1, 2, 3)],
        deadline_monotonic=start-1, warm_start_hints=[],
    )
    assert time.monotonic() - start < 2
    assert not result.get("entries") and result["status"] in {"TIMEOUT", "UNKNOWN"}
    dispatch = result["solver_diagnostics"]["dispatch"]
    assert dispatch["actual_executed_solver"] == route
    assert "fallback_reason" in dispatch and dispatch["elapsed_seconds"] >= 0
