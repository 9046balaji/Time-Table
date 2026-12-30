"""
backend/tests/test_prm_mcts_and_consensus_advancements.py
Test suite for Process Reward Model (PRM) + MCTS Lookahead, ColMAD Pareto Atomic Writes,
and IoT-Coupled Dual Shadow Price Auctions.
"""

import pytest
from backend.solver.prm_mcts_scheduler import (
    ProcessRewardModel,
    MCTSLookaheadScheduler,
    PRMEvaluationResult,
)
from app.services.colmad_debate_engine import (
    ColMADDebateEngine,
    DebateVerdict,
    AgentUtilityReport,
)
from app.services.a2a_protocol_engine import A2AProtocolEngine, DualPriceBid
from backend.solver.conflict_checker import ConflictChecker


def test_prm_dense_evaluation_and_lunch_guard_pruning():
    """Verify that PRM immediately awards reward 0.0 to prune HC-08 violations and hard clashes."""
    prm = ProcessRewardModel(allowed_lab_starts=(1, 3, 4, 6, 7), max_lab_duration=2)

    current_schedule = [
        {
            "id": "e_base1",
            "day": "MON",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Algorithms",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    # Candidate 1: three-period labs violate the institutional two-period maximum.
    bad_lab_action = {
        "id": "e_bad_lab",
        "day": "MON",
        "period": 4,
        "room": "LAB_1",
        "roomCode": "LAB_1",
        "section": "CSBS-A",
        "faculty": "Dr. Ramesh",
        "subject": "Networks Lab",
        "is_lab": True,
        "duration": 3,
    }
    res_lab = prm.evaluate_step(current_schedule, bad_lab_action)
    assert not res_lab.is_valid
    assert res_lab.reward == 0.0
    assert "HC-08" in res_lab.rationale

    # Candidate 2: Room collision at same period
    bad_clash_action = {
        "id": "e_clash",
        "day": "MON",
        "period": 3,
        "room": "NB607",
        "roomCode": "NB607",
        "section": "AIML-B",
        "faculty": "Dr. Sitaram",
        "subject": "Deep Learning",
        "enrollment": 60,
        "is_lab": False,
    }
    res_clash = prm.evaluate_step(current_schedule, bad_clash_action)
    assert not res_clash.is_valid
    assert res_clash.reward == 0.0
    assert "PRUNED" in res_clash.rationale

    # Candidate 3: Valid, well-formed theory slot at Period 5
    good_action = {
        "id": "e_good",
        "day": "MON",
        "period": 5,
        "room": "NB608",
        "roomCode": "NB608",
        "section": "CSBS-A",
        "faculty": "Dr. Ramesh",
        "subject": "Operating Systems",
        "enrollment": 60,
        "room_capacity": 70,
        "is_lab": False,
    }
    res_good = prm.evaluate_step(current_schedule, good_action)
    assert res_good.is_valid
    assert res_good.reward >= 0.85
    assert res_good.hard_violations == 0


@pytest.mark.parametrize("period", [1, 3, 4, 6, 7])
def test_prm_accepts_two_period_labs_at_allowed_starts(period):
    result = ProcessRewardModel().evaluate_step([], {
        "id": f"lab-{period}",
        "day": "MON",
        "period": period,
        "room": "LAB_1",
        "section": "CSBS-A",
        "faculty": "Dr. Ramesh",
        "subject": "Networks Practical",
        "subject_type": "P",
        "span_periods": 2,
        "room_capacity": 70,
        "enrollment": 60,
    })

    assert result.is_valid
    assert result.hard_violations == 0


@pytest.mark.parametrize(
    "period,duration",
    [(2, 2), (8, 2), (3, 3)],
)
def test_prm_rejects_lab_start_or_duration_outside_hc08(period, duration):
    result = ProcessRewardModel(allowed_lab_starts=(1, 3, 4, 6, 7), max_lab_duration=2).evaluate_step([], {
        "id": f"invalid-lab-{period}-{duration}",
        "day": "MON",
        "period": period,
        "room": "LAB_1",
        "section": "CSBS-A",
        "faculty": "Dr. Ramesh",
        "subject": "Networks Practical",
        "subject_type": "P",
        "duration": duration,
    })

    assert not result.is_valid
    assert result.reward == 0.0
    assert result.hard_violations == 1
    assert result.penalties["HC-08"] == 1.0


def test_prm_defaults_lab_duration_to_two_periods():
    result = ProcessRewardModel().evaluate_step([], {
        "id": "default-lab-duration",
        "day": "MON",
        "period": 4,
        "room": "LAB_1",
        "section": "CSBS-A",
        "faculty": "Dr. Ramesh",
        "subject": "Networks Practical",
        "is_lab": True,
    })

    assert result.is_valid


def test_mcts_lookahead_scheduler_prunes_dead_ends():
    """Verify that MCTS lookahead scheduler prunes dead-end branches and resolves schedule."""
    scheduler = MCTSLookaheadScheduler()

    schedule = [
        {
            "id": "s_10",
            "day": "TUE",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Compiler Design",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "s_11",
            "day": "TUE",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-B",
            "faculty": "Dr. Ramesh",
            "subject": "Computer Vision",
            "enrollment": 65,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB608", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB609", "capacity": 75, "room_type": "CLASSROOM"},
    ]

    res = scheduler.search(
        base_schedule=schedule,
        disrupted_slots=[schedule[1]],
        available_rooms=rooms,
        iterations=20
    )

    assert res["resolved"] is True
    assert res["final_violations"] == 0
    assert res["pruned_branches_count"] > 0
    assert res["best_reward"] > 0.0

    checker = ConflictChecker()
    final_check = checker.detect(res["repaired_schedule"])
    assert final_check.is_valid
    assert final_check.total_hard_violations == 0


@pytest.mark.asyncio
async def test_colmad_pareto_consensus_write_rejection_on_deadlock():
    """Verify that execute_pareto_consensus_write strictly refuses to write when debate ends in DEADLOCK_REJECTED."""
    rejected_verdict = DebateVerdict(
        verdict="DEADLOCK_REJECTED",
        social_welfare_delta=-15.0,
        is_pareto_improvement=False,
        round_count=3,
        agent_reports=[],
        rationale="Net social welfare decreased."
    )

    with pytest.raises(ValueError, match="DEADLOCK_REJECTED"):
        await ColMADDebateEngine.execute_pareto_consensus_write(
            db=None,  # Should fail before touching db
            session_id=1,
            verdict=rejected_verdict,
            entries=[{"id": 1}],
            version_id=5
        )


@pytest.mark.no_db
def test_a2a_dual_shadow_price_coupled_to_iot_telemetry():
    """Verify that A2A Protocol dual shadow prices dynamically adapt to live IoT room telemetry."""
    # Baseline without IoT telemetry: 35 hours / 48 capacity = 0.729 scarcity (>0.70 threshold)
    scarcity_base, price_base = A2AProtocolEngine.calculate_shadow_price(demand_hours=35.0, base_cost=20.0)
    assert price_base > 20.0

    # 1. IoT Ghost Booking detected (room reserved on paper but empty) -> 50% discount
    iot_ghost = {"is_ghost_booking": True, "headcount": 0.0, "capacity": 70}
    _, price_ghost = A2AProtocolEngine.calculate_shadow_price(
        demand_hours=35.0, base_cost=20.0, iot_telemetry=iot_ghost
    )
    assert price_ghost == round(price_base * 0.50, 2)

    # 2. IoT Overcrowding detected (95% physical capacity) -> 1.8x escalation
    iot_overcrowded = {"is_ghost_booking": False, "headcount": 68.0, "capacity": 70, "occupancy_ratio": 0.97}
    _, price_overcrowded = A2AProtocolEngine.calculate_shadow_price(
        demand_hours=35.0, base_cost=20.0, iot_telemetry=iot_overcrowded
    )
    assert price_overcrowded > price_base

    # 3. Submit dual bid with IoT adjustment flag
    bid_envelope = A2AProtocolEngine.submit_dual_bid(
        agent_name="SectionCurriculumAgent",
        resource_id="NB607",
        proposed_cost=20.0,
        demand_hours=35.0,
        rationale="Priority lecture slot",
        iot_telemetry=iot_ghost
    )
    assert bid_envelope.payload["iot_telemetry_adjusted"] is True
    assert bid_envelope.payload["dual_shadow_price"] == price_ghost
