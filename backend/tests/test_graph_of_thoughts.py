"""
backend/tests/test_graph_of_thoughts.py
Test suite for Graph of Thoughts (GoT) Master Arbiter Engine and Multi-Agent Arbitration.
"""

import pytest
from app.services.graph_of_thoughts_arbiter import (
    GraphOfThoughtsArbiter,
    ThoughtVertex,
    GoTExecutionSummary,
)
from app.services.multi_agent_scheduler import MasterArbiterAgent
from backend.solver.conflict_checker import ConflictChecker


def test_got_root_and_branch_generation():
    """Verify that GoT initializes root and generates evaluated branch alternatives."""
    arbiter = GraphOfThoughtsArbiter()

    schedule = [
        {
            "id": "e_1",
            "day": "MON",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Discrete Math",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "e_2",
            "day": "MON",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-A",
            "faculty": "Dr. Ramesh",
            "subject": "Deep Learning",
            "enrollment": 65,
            "is_lab": False,
        }
    ]

    root = arbiter.create_root_vertex(schedule, rationale="Initial 2-slot clash")
    assert root.hard_violations == 1
    assert root.fitness_score < 0  # Severe penalty for hard violation

    candidate_options = [
        {"room": "NB608"},
        {"room": "NB609"},
    ]

    branches = arbiter.generate_branches(root, schedule[1], candidate_options)
    assert len(branches) == 2
    for b in branches:
        assert b.parent_ids == [root.vertex_id]
        assert b.operation == "BRANCH"
        # Since NB608 and NB609 are free, hard violations must drop to 0!
        assert b.hard_violations == 0
        assert b.fitness_score > 0
        assert len(arbiter.edges) >= 2


def test_got_aggregation_of_independent_cohort_repairs():
    """
    Test GoT Aggregation operation:
    Branch A repairs Cohort CSBS-A room collision.
    Branch B repairs Cohort AIML-B period collision.
    Aggregation merges both improvements into a single harmonious state with 2 parent IDs.
    """
    arbiter = GraphOfThoughtsArbiter()

    # Base schedule with two distinct disruptions
    base_schedule = [
        {
            "id": "slot_a1",
            "day": "TUE",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Algorithms",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "slot_a2",
            "day": "TUE",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-B",
            "faculty": "Dr. Prasad",
            "subject": "Database",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "slot_b1",
            "day": "WED",
            "period": 4,
            "room": "NB608",
            "roomCode": "NB608",
            "section": "AIML-B",
            "faculty": "Dr. Sitaram",
            "subject": "Computer Vision",
            "enrollment": 65,
            "is_lab": False,
        },
        {
            "id": "slot_b2",
            "day": "WED",
            "period": 4,
            "room": "NB608",
            "roomCode": "NB608",
            "section": "AIML-C",
            "faculty": "Dr. Rao",
            "subject": "Reinforcement Learning",
            "enrollment": 65,
            "is_lab": False,
        }
    ]

    root = arbiter.create_root_vertex(base_schedule)
    assert root.hard_violations == 2

    # Branch A: resolves TUE collision by moving slot_a2 to NB609
    branch_a_options = [{"room": "NB609"}]
    branches_a = arbiter.generate_branches(root, base_schedule[1], branch_a_options)
    vertex_a = branches_a[0]
    assert vertex_a.hard_violations == 1  # 1 violation remaining from WED

    # Branch B: resolves WED collision by moving slot_b2 to NB610
    branch_b_options = [{"room": "NB610"}]
    branches_b = arbiter.generate_branches(root, base_schedule[3], branch_b_options)
    vertex_b = branches_b[0]
    assert vertex_b.hard_violations == 1  # 1 violation remaining from TUE

    # Aggregate thoughts A and B
    aggregate_vertex = arbiter.aggregate_thoughts(
        vertex_a, vertex_b, rationale="Aggregate independent room repairs across TUE and WED"
    )

    assert aggregate_vertex is not None
    assert len(aggregate_vertex.parent_ids) == 2
    assert vertex_a.vertex_id in aggregate_vertex.parent_ids
    assert vertex_b.vertex_id in aggregate_vertex.parent_ids
    assert aggregate_vertex.operation == "AGGREGATE"
    # When merged, all violations must be 0!
    assert aggregate_vertex.hard_violations == 0
    assert aggregate_vertex.fitness_score > vertex_a.fitness_score
    assert aggregate_vertex.fitness_score > vertex_b.fitness_score


def test_got_refinement_capacity_matching():
    """Verify that GoT refinement operation polishes soft room capacity constraints."""
    arbiter = GraphOfThoughtsArbiter()

    # Candidate schedule valid but assigned to oversized auditorium 200 cap for 50 students
    schedule = [
        {
            "id": "s_single",
            "day": "THU",
            "period": 3,
            "room": "AUDITORIUM_1",
            "roomCode": "AUDITORIUM_1",
            "room_capacity": 200,
            "section": "DS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Statistics",
            "enrollment": 50,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "AUDITORIUM_1", "capacity": 200, "room_type": "AUDITORIUM"},
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
    ]

    root = arbiter.create_root_vertex(schedule)
    initial_fitness = root.fitness_score

    # Refine thought
    refined = arbiter.refine_thought(root, available_rooms=rooms)
    assert refined.operation == "REFINE"
    assert refined.parent_ids == [root.vertex_id]
    # Room should have been re-targeted to NB607 to eliminate auditorium soft penalty
    s_repaired = refined.schedule_entries[0]
    assert s_repaired["room"] == "NB607"
    assert refined.fitness_score > initial_fitness


def test_master_arbiter_got_arbitration_integration():
    """Verify MasterArbiterAgent.execute_got_arbitration integration end-to-end."""
    arbiter_agent = MasterArbiterAgent(db=None)

    schedule = [
        {
            "id": "e_x1",
            "day": "FRI",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Networks",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "e_x2",
            "day": "FRI",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-B",
            "faculty": "Dr. Ramesh",
            "subject": "AI Ethics",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB608", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB609", "capacity": 75, "room_type": "CLASSROOM"},
    ]

    disruptions = [schedule[1]]

    result = arbiter_agent.execute_got_arbitration(
        candidate_entries=schedule,
        disruptions=disruptions,
        available_rooms=rooms
    )

    assert result["resolved"] is True
    assert result["hard_violations"] == 0
    assert result["optimal_fitness"] > 0
    assert result["total_vertices"] >= 3
    assert len(result["dag_path"]) >= 2
    # Verify dialogue history recorded GoT event
    assert any(ev["message_type"] == "GOT_ARBITRATION_COMPLETE" for ev in arbiter_agent.dialogue_history)
