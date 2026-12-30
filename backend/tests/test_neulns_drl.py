"""
backend/tests/test_neulns_drl.py
Tests for NeuLNS Deep RL Contextual Policy Network in RLAdaptiveLNS.
"""

from types import SimpleNamespace
import pytest
from solver.adaptive_lns_rl import HAS_TORCH, RLAdaptiveLNS, DestroyOperatorType, RepairOperatorType
from solver.conflict_checker import ConflictChecker, ClashReport, ClashDetail


class _MatrixChecker(ConflictChecker):
    """Keep clash detection real while making hard-matrix outcomes explicit."""
    matrix_error = False

    def generate_constraint_satisfaction_matrix(
        self, slots: list, demand_ledger=None, context=None,
    ) -> dict:
        if self.matrix_error:
            raise RuntimeError("synthetic evaluator failure")
        return {
            "is_valid": True,
            "rules": {"HC-TEST": {"category": "HARD", "status": "PASS"}},
            "hard_rules_summary": {"failed": 0, "not_evaluated": 0, "partial": 0},
        }


def _schedule(room_a="R1", room_b="R1"):
    return [
        {"id": "a", "institution_id": 1, "section": "S1", "subject_code": "C1", "type": "L", "day": "MON", "period": 1, "room": room_a, "faculty": "F1"},
        {"id": "b", "institution_id": 1, "section": "S2", "subject_code": "C2", "type": "L", "day": "MON", "period": 1, "room": room_b, "faculty": "F2"},
    ]


def _acceptance_inputs():
    return {
        "required_demand": {("S1", "C1", "L"): 1, ("S2", "C2", "L"): 1},
        "time_slots": [{"day": "MON", "period": 1, "is_blocked": False}],
        "acceptance_context": {
            "institution_id": 1,
            "academic_year_id": 1,
            "approved_policy_snapshot": SimpleNamespace(
                institution_id=1, academic_year_id=1, policy_sha256="test-policy-sha"
            ),
            "rooms": [
                {"code": "R1", "capacity": 60, "room_type": "classroom"},
                {"code": "R2", "capacity": 60, "room_type": "classroom"},
            ],
            "sections": [
                {"id": "S1", "name": "S1", "student_count": 30},
                {"id": "S2", "name": "S2", "student_count": 30},
            ],
        },
    }


def test_zero_clash_but_incomplete_demand_candidate_is_not_accepted():
    checker = _MatrixChecker()
    engine = RLAdaptiveLNS(checker=checker)
    initial = _schedule()
    engine.select_destroy_operator = lambda **kwargs: DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY
    engine.select_repair_operator = lambda: RepairOperatorType.GREEDY_BEST_FIT_INSERT
    engine.apply_destroy_operator = lambda *args: {"a", "b"}
    engine.apply_repair_operator = lambda *args, **kwargs: [dict(initial[0], room="R2")]

    result = engine.optimize_schedule(initial, [], max_iterations=1, **_acceptance_inputs())

    assert result["final_clashes"] == 1
    assert result["accepted"] is False
    assert result["validation_status"] == "REJECTED"
    assert result["repaired_schedule"] == initial


def test_acceptance_evaluator_failure_is_not_evaluated_and_keeps_baseline():
    checker = _MatrixChecker()
    checker.matrix_error = True
    engine = RLAdaptiveLNS(checker=checker)
    initial = _schedule("R1", "R2")
    engine.select_destroy_operator = lambda **kwargs: DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY
    engine.select_repair_operator = lambda: RepairOperatorType.GREEDY_BEST_FIT_INSERT
    engine.apply_destroy_operator = lambda *args: {"a", "b"}
    engine.apply_repair_operator = lambda *args, **kwargs: _schedule("R1", "R2")

    result = engine.optimize_schedule(initial, [], max_iterations=1, **_acceptance_inputs())

    assert result["accepted"] is False
    assert result["validation_status"] == "NOT_EVALUATED"
    assert result["repaired_schedule"] == initial


def test_zero_clash_candidate_requires_and_passes_exact_demand_and_matrix():
    engine = RLAdaptiveLNS(checker=_MatrixChecker())
    initial = _schedule()
    candidate = _schedule("R1", "R2")
    engine.select_destroy_operator = lambda **kwargs: DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY
    engine.select_repair_operator = lambda: RepairOperatorType.GREEDY_BEST_FIT_INSERT
    engine.apply_destroy_operator = lambda *args: {"a", "b"}
    engine.apply_repair_operator = lambda *args, **kwargs: candidate

    result = engine.optimize_schedule(initial, [], max_iterations=1, **_acceptance_inputs())

    assert result["accepted"] is True
    assert result["status"] == "VALIDATED_EXPERIMENTAL"
    assert result["validation_status"] == "VALIDATED"
    assert result["repaired_schedule"] == candidate


@pytest.mark.parametrize(
    ("time_slots", "expected_status", "expected_reason"),
    [
        ([{"day": "MON", "period": 1, "is_blocked": False}], "REJECTED", "absent from or blocked"),
        ([{"day": "MON", "period": 1, "is_blocked": True}], "NOT_EVALUATED", "no available teaching periods"),
    ],
    ids=["coordinate-absent", "coordinate-blocked"],
)
def test_zero_clash_schedule_outside_supplied_tenant_calendar_is_not_accepted(
    time_slots, expected_status, expected_reason,
):
    engine = RLAdaptiveLNS(checker=_MatrixChecker())
    # The rows are collision-free and exact-demand complete, but MON P2 is
    # outside the supplied calendar in both cases. The injected matrix checker
    # deliberately passes so this verifies RL-ALNS itself binds acceptance to
    # the authoritative calendar rather than relying on conflict counts.
    initial = [
        {"id": "a", "institution_id": 1, "section": "S1", "subject_code": "C1", "type": "L", "day": "MON", "period": 2, "room": "R1", "faculty": "F1"},
        {"id": "b", "institution_id": 1, "section": "S2", "subject_code": "C2", "type": "L", "day": "MON", "period": 2, "room": "R2", "faculty": "F2"},
    ]
    result = engine.optimize_schedule(
        initial, [], max_iterations=1,
        required_demand={("S1", "C1", "L"): 1, ("S2", "C2", "L"): 1},
        time_slots=time_slots,
        acceptance_context={
            "institution_id": 1,
            "academic_year_id": 1,
            "approved_policy_snapshot": SimpleNamespace(
                institution_id=1, academic_year_id=1, policy_sha256="test-policy-sha"
            ),
            "rooms": [
                {"code": "R1", "capacity": 60, "room_type": "classroom"},
                {"code": "R2", "capacity": 60, "room_type": "classroom"},
            ],
            "sections": [
                {"id": "S1", "name": "S1", "student_count": 30},
                {"id": "S2", "name": "S2", "student_count": 30},
            ],
        },
    )

    assert result["accepted"] is False
    assert result["validation_status"] == expected_status
    assert expected_reason in result["acceptance_reason"]
    assert result["repaired_schedule"] == initial


def test_greedy_fallback_without_acceptance_evidence_is_experimental_not_accepted():
    engine = RLAdaptiveLNS()
    initial = _schedule()
    result = engine.optimize_schedule(initial, [], max_iterations=1)

    assert result["accepted"] is False
    assert result["resolved"] is False
    assert result["status"] == "NOT_EVALUATED"
    assert result["repaired_schedule"] == initial


def test_neulns_policy_remains_disabled_without_verified_checkpoint():
    engine = RLAdaptiveLNS()
    assert engine.policy_net is None
    assert engine.optimizer is None
    assert engine.policy_status["available"] is False
    assert engine.policy_status["fallback"] == "adaptive_multi_armed_bandit"
    if HAS_TORCH:
        assert engine.policy_status["status"] == "disabled_untrained"
    else:
        assert engine.policy_status["status"] == "unavailable_torch_missing"

    # Construct mock clash report
    report = ClashReport(
        total_hard_violations=2,
        room_clashes=2,
        details=[
            ClashDetail(
                clash_type="ROOM",
                day="MON",
                period=1,
                key="NB601",
                section_a="II CS-A",
                subject_a="JAVA",
                section_b="II CS-B",
                subject_b="JAVA",
                message="Room collision",
            )
        ]
    )
    schedule = [{"id": "s1", "room": "NB601", "day": "MON", "period": 1}]

    # Extract state vector
    state_vec = engine.extract_state_features(report, schedule)
    assert len(state_vec) == 16
    assert state_vec[0] > 0.0  # total_hard_violations encoded
    assert state_vec[5] == 1.0  # ROOM clash flag

    # State extraction remains inspectable, but untrained policy weights are not used.
    selected_op = engine.select_destroy_operator(clash_report=report, schedule=schedule)
    assert isinstance(selected_op, DestroyOperatorType)


def test_neulns_policy_is_not_trained_from_online_reward_alone():
    engine = RLAdaptiveLNS()
    report = ClashReport(total_hard_violations=1, room_clashes=1)
    state_vec = engine.extract_state_features(report, [])

    # Record old weights
    old_dw = engine.destroy_weights[DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY]

    # Perform credit assignment and gradient update
    engine.update_operator_weights(
        DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY,
        RepairOperatorType.CPSAT_BOUNDED_REPAIR,
        reward=10.0,
        state_vector=state_vec,
    )

    new_dw = engine.destroy_weights[DestroyOperatorType.ROOM_NEIGHBORHOOD_DESTROY]
    assert new_dw > old_dw
    assert engine.policy_net is None
    assert engine.optimizer is None
