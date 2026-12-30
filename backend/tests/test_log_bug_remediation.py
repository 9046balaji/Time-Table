"""Regression tests for bugs identified in log.txt root-cause analysis."""
from types import SimpleNamespace
import pytest

from app.services.constraint_context_service import ConstraintContextService
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def _sample_inputs():
    sections = [
        {"id": 1, "institution_id": 1, "name": "II AIML-F", "year_level": 2, "student_count": 60},
    ]
    subjects = [
        {
            "id": 1,
            "institution_id": 1,
            "section_id": 1,
            "subject_id": 101,
            "subject_code": "CS201",
            "subject_name": "Data Structures",
            "subject_type": "L",
            "total_slots_needed": 2,
            "continuous_slots": 1,
            "faculty_name": "Faculty A",
        }
    ]
    rooms = [{"id": 1, "code": "NB601", "room_type": "classroom", "capacity": 70}]
    time_slots = [
        {"id": day_idx * 8 + period, "day": day, "period": period, "slot_name": f"P{period}"}
        for day_idx, day in enumerate(("MON", "TUE", "WED", "THU", "FRI", "SAT"))
        for period in range(1, 9)
    ]
    return sections, subjects, rooms, time_slots


@pytest.mark.no_db
def test_solver_runtime_stays_non_negative_on_backward_wall_clock_jump(monkeypatch):
    """BUG-01: Solver duration must rely on monotonic clocks, immune to NTP/WSL2 wall-clock steps."""
    from backend.solver import csat_solver

    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))

    # Simulate wall clock stepping backward by 10 seconds mid-solve while perf/monotonic advance.
    wall_calls = iter([2000.0, 1990.0, 1990.0, 1990.0])
    perf_vals = {"v": 100.0}

    def fake_time():
        return next(wall_calls, 1990.0)

    def fake_perf():
        perf_vals["v"] += 0.01
        return perf_vals["v"]

    monkeypatch.setattr(csat_solver.time, "time", fake_time)
    monkeypatch.setattr(csat_solver.time, "perf_counter", fake_perf)
    monkeypatch.setattr(csat_solver.time, "monotonic", fake_perf)

    sections, subjects, rooms, time_slots = _sample_inputs()
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=True, algorithm="CP-SAT")).solve(
        sections=sections,
        section_subjects=subjects,
        rooms=rooms,
        time_slots=time_slots,
    )

    assert result["runtime_seconds"] >= 0.0
    diagnostics = result.get("solver_diagnostics", {})
    assert diagnostics.get("run_elapsed_seconds", 0.0) >= 0.0
    for stage in result.get("stage_audit_manifest", []):
        assert stage["runtime_seconds"] >= 0.0


@pytest.mark.no_db
def test_hierarchical_continuation_preserves_relaxed_retry_bounds(monkeypatch):
    """BUG-02: Continuation pass after relaxed PARTIAL must retain relaxed bounds instead of forcing INFEASIBLE."""
    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", staticmethod(lambda: []))
    observed_calls = []

    def fake_solve(self, **kwargs):
        observed_calls.append({
            "attempt": len(observed_calls) + 1,
            "allow_soft_quota_slack": bool(kwargs.get("allow_soft_quota_slack", False)),
            "max_classes_per_teacher_per_day": kwargs.get("max_classes_per_teacher_per_day"),
            "has_hints": bool(kwargs.get("warm_start_hints")),
        })
        if not kwargs.get("allow_soft_quota_slack", False):
            return {"status": "INFEASIBLE", "entries": [], "runtime_seconds": 0.01}

        return {
            "status": "PARTIAL",
            "entries": [{
                "section_id": 1,
                "section": "II AIML-F",
                "subject_id": 101,
                "subject_code": "CS201",
                "day": "MON",
                "period": 3,
                "room": "NB601",
                "time_slot_id": 3,
            }],
            "valid_demand_covered_periods": 1,
            "runtime_seconds": 0.02,
        }

    monkeypatch.setattr(CPSATSolver, "solve", fake_solve)

    sections, subjects, rooms, time_slots = _sample_inputs()
    CPSATSolver.solve_hierarchically(
        sections=sections,
        section_subjects=subjects,
        rooms=rooms,
        time_slots=time_slots,
        max_classes_per_teacher_per_day=5,
        config=SolverConfig(timeout_seconds=10, use_hierarchical=True, algorithm="CP-SAT"),
    )

    assert len(observed_calls) == 3
    # Attempt 1: strict
    assert observed_calls[0]["allow_soft_quota_slack"] is False
    assert observed_calls[0]["max_classes_per_teacher_per_day"] == 5
    # Attempt 2: relaxed soft-quota slack retry with frozen daily faculty cap
    assert observed_calls[1]["allow_soft_quota_slack"] is True
    assert observed_calls[1]["max_classes_per_teacher_per_day"] == 5
    # Attempt 3: continuation preserves Attempt 2's soft-quota slack and frozen cap with warm-start hints
    assert observed_calls[2]["has_hints"] is True
    assert observed_calls[2]["allow_soft_quota_slack"] is True
    assert observed_calls[2]["max_classes_per_teacher_per_day"] == 5


@pytest.mark.no_db
@pytest.mark.asyncio
async def test_constraint_context_separates_canonical_rooms_from_aliases(monkeypatch):
    """BUG-05: Aliases stay in lookup sets without inflating canonical room counts."""
    from app.services import constraint_context_service as ccs_mod
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id

    fake_rooms = [
        SimpleNamespace(code="NB601", room_type="classroom", gpu_capable=False, aliases=["601", "N-601"], block="NB", floor="6", is_available=True),
        SimpleNamespace(code="AFTF-12", room_type="gpu_lab", gpu_capable=True, aliases=["GPU-LAB-1"], block="AF", floor="3", is_available=True),
    ]

    class _FakeScalarResult:
        def __init__(self, rows):
            self._rows = rows

        def all(self):
            return self._rows

    class _FakeExecuteResult:
        def __init__(self, rows):
            self._rows = rows

        def scalars(self):
            return _FakeScalarResult(self._rows)

        def scalar_one_or_none(self):
            if len(self._rows) > 1:
                raise AssertionError("Expected at most one fake scalar row")
            return self._rows[0] if self._rows else None

    class _FakeSession:
        def __init__(self):
            self.info = {"institution_id": 999}
            self.call = 0

        async def execute(self, _stmt):
            self.call += 1
            if self.call == 1:
                return _FakeExecuteResult(fake_rooms)
            return _FakeExecuteResult([])

    monkeypatch.setattr(ccs_mod, "compile_active_custom_rules", lambda _vals: [])
    token = set_current_institution_id(999)
    try:
        ConstraintContextService._tenant_caches.pop(999, None)
        await ConstraintContextService._load_from_db(_FakeSession())
        assert ConstraintContextService.get_canonical_classroom_rooms() == {"NB601"}
        assert ConstraintContextService.get_canonical_lab_rooms() == {"AFTF-12"}
        assert ConstraintContextService.get_canonical_gpu_lab_rooms() == {"AFTF-12"}
        # Lookup sets still recognize aliases cleanly
        assert "601" in ConstraintContextService.get_classroom_rooms()
        assert "GPU-LAB-1" in ConstraintContextService.get_lab_rooms()
        assert ConstraintContextService.get_room_aliases() == {"601": "NB601", "N-601": "NB601", "GPU-LAB-1": "AFTF-12"}
    finally:
        ConstraintContextService._tenant_caches.pop(999, None)
        reset_current_institution_id(token)
