"""Policy mocks must never hide real capacity, demand or resource failures."""
import pytest

from backend.solver.conflict_checker import ConflictChecker
from backend.solver.demand_ledger import CurriculumDemandLedger


def _candidate(capacity=70):
    row = {"section": "II AIML-A", "subject": "DS", "subject_type": "L",
           "day": "MON", "period": 3, "room": "601", "faculty": "Dr. Faculty A",
           "section_strength": 60}
    if capacity is not None:
        row["room_capacity"] = capacity
    return row


def _demand(slots, required=1):
    ledger = CurriculumDemandLedger.build_from_section_subjects(
        [{"id": "II AIML-A", "name": "II AIML-A"}],
        [{"section_id": "II AIML-A", "subject_code": "DS", "subject_type": "L", "slots_needed": required}],
    )
    return ledger.reconcile_solution(slots)


@pytest.mark.no_db
def test_real_matrix_remains_blocked_without_academic_authority():
    slots = [_candidate()]
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(slots, demand_ledger=_demand(slots))
    assert matrix["rules"]["HC-04"]["status"] == "PASS"
    assert matrix["rules"]["HC-05"]["status"] == "PASS"
    for code in ("HC-09", "HC-12", "HC-13", "HC-14", "HC-15"):
        assert matrix["rules"][code]["status"] in {"NOT_EVALUATED", "PARTIAL"}
    assert matrix["is_valid"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("capacity,required,code,status", [
    (30, 1, "HC-05", "FAIL"),
    (None, 1, "HC-05", "NOT_EVALUATED"),
    (70, 2, "HC-04", "FAIL"),
])
async def test_mock_policy_boundary_preserves_other_gate_failures(
    wizard_persistence_prerequisites, capacity, required, code, status,
):
    slots = [_candidate(capacity)]
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix(slots, demand_ledger=_demand(slots, required))
    assert matrix["rules"][code]["status"] == status
    assert matrix["is_valid"] is False
