"""
backend/tests/test_alns_rl_and_quickxplain.py
Test suite for Reinforcement Learning-Guided ALNS and QuickXplain MUS.
"""

import pytest
from backend.solver.quickxplain import QuickXplain
from backend.solver.adaptive_lns_rl import (
    RLAdaptiveLNS,
    DestroyOperatorType,
    RepairOperatorType,
)
from backend.solver.conflict_checker import ConflictChecker


def test_quickxplain_isolates_minimal_unsatisfiable_subset():
    """
    Construct a set of 5 schedule slots where only slot_1 and slot_2 clash on MON Period 3 in NB607.
    QuickXplain must isolate the exact 2-element MUS {slot_1, slot_2} without including innocent slots.
    """
    qx = QuickXplain()

    slots = [
        # Clashing Pair
        {
            "id": "slot_1",
            "day": "MON",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Discrete Math",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "slot_2",
            "day": "MON",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-A",
            "faculty": "Dr. Ramesh",
            "subject": "Computer Networks",
            "enrollment": 60,
            "is_lab": False,
        },
        # Innocent, non-clashing background slots
        {
            "id": "slot_3",
            "day": "MON",
            "period": 4,
            "room": "NB608",
            "roomCode": "NB608",
            "section": "CSBS-A",
            "faculty": "Dr. Sitaram",
            "subject": "Operating Systems",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "slot_4",
            "day": "TUE",
            "period": 2,
            "room": "NB609",
            "roomCode": "NB609",
            "section": "DS-A",
            "faculty": "Dr. Anusha",
            "subject": "Data Structures",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "slot_5",
            "day": "WED",
            "period": 5,
            "room": "NB610",
            "roomCode": "NB610",
            "section": "CS-A",
            "faculty": "Dr. Rao",
            "subject": "Software Engineering",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    # Pre-condition: entire set is inconsistent
    assert not qx.is_consistent(slots)

    # Execute QuickXplain
    mus = qx.find_minimal_unsatisfiable_subset(background=[], constraints=slots)

    # MUS must have exactly 2 elements: slot_1 and slot_2
    assert len(mus) == 2
    mus_ids = {str(e["id"]) for e in mus}
    assert mus_ids == {"slot_1", "slot_2"}

    # Irreducible property: removing any single element from MUS renders it consistent
    assert qx.is_consistent([mus[0]])
    assert qx.is_consistent([mus[1]])

    # Generate human explanation
    explanations = qx.explain_conflict(mus)
    assert len(explanations) >= 1
    assert "HC-01" in explanations[0].violated_rule or "Room" in explanations[0].violated_rule
    assert len(explanations[0].actionable_remedies) > 0


def test_rl_alns_credit_assignment_and_operator_selection():
    """Verify RL-ALNS Multi-Armed Bandit credit assignment updates weights properly."""
    rl_alns = RLAdaptiveLNS()

    initial_destroy_weight = rl_alns.destroy_weights[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY]

    # Simulate positive reward for MUS destroy and CP-SAT repair
    rl_alns.update_operator_weights(
        DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY,
        RepairOperatorType.CPSAT_BOUNDED_REPAIR,
        reward=10.0
    )

    updated_destroy_weight = rl_alns.destroy_weights[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY]
    assert updated_destroy_weight > initial_destroy_weight
    assert rl_alns.operator_call_counts[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY.value] == 1
    assert rl_alns.operator_success_counts[DestroyOperatorType.CONFLICT_CORE_MUS_DESTROY.value] == 1

    # Simulate negative reward
    rl_alns.update_operator_weights(
        DestroyOperatorType.WORST_PENALTY_DESTROY,
        RepairOperatorType.GREEDY_BEST_FIT_INSERT,
        reward=-2.0
    )
    assert rl_alns.destroy_weights[DestroyOperatorType.WORST_PENALTY_DESTROY] < 10.0


def test_rl_alns_solves_multi_slot_room_disruption():
    """
    Construct a schedule with a room collision and run RL-ALNS optimization.
    Verify that RL-ALNS resolves the conflict to 0 hard clashes.
    """
    rl_alns = RLAdaptiveLNS()

    schedule = [
        {
            "id": "slot_m1",
            "day": "MON",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "AI",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "slot_m2",
            "day": "MON",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-B",
            "faculty": "Dr. Ramesh",
            "subject": "Deep Learning",
            "enrollment": 65,
            "is_lab": False,
        },
        {
            "id": "slot_m3",
            "day": "MON",
            "period": 3,
            "room": "NB608",
            "roomCode": "NB608",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "AI",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB608", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB609", "capacity": 75, "room_type": "CLASSROOM"},
        {"code": "NB610", "capacity": 75, "room_type": "CLASSROOM"},
    ]

    res = rl_alns.optimize_schedule(
        initial_schedule=schedule,
        available_rooms=rooms,
        max_iterations=5
    )

    assert res["resolved"] is True
    assert res["final_clashes"] == 0
    assert res["iterations_executed"] >= 1

    # ConflictChecker verifies 0 hard violations on output
    checker = ConflictChecker()
    final_report = checker.detect(res["repaired_schedule"])
    assert final_report.is_valid
    assert final_report.total_hard_violations == 0
