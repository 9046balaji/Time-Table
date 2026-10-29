"""
backend/tests/test_neulns_drl.py
Tests for NeuLNS Deep RL Contextual Policy Network in RLAdaptiveLNS.
"""

import pytest
from solver.adaptive_lns_rl import RLAdaptiveLNS, DestroyOperatorType, RepairOperatorType
from solver.conflict_checker import ConflictChecker, ClashReport, ClashDetail


def test_neulns_policy_network_initialization_and_forward():
    engine = RLAdaptiveLNS()
    assert engine.policy_net is not None, "NeuLNSPolicyNetwork must be initialized when torch is available"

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

    # Test contextual operator selection
    selected_op = engine.select_destroy_operator(clash_report=report, schedule=schedule)
    assert isinstance(selected_op, DestroyOperatorType)


def test_neulns_policy_network_gradient_update():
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
