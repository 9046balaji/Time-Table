"""
backend/tests/test_react_reflexion_agent.py
Unit and Integration Test Suite for ReAct Solver Agent and Episodic Reflection Memory.
"""

import pytest
from app.services.episodic_memory import (
    EpisodicMemoryBuffer,
    EpisodicMemoryRecord,
    get_episodic_memory_buffer,
)
from app.services.react_solver_agent import (
    ReActTimetableAgent,
    ReActActionType,
    ReActExecutionTrace,
)
from backend.solver.conflict_checker import ConflictChecker


def test_episodic_memory_buffer_search_and_retrieval():
    """Verify that episodic memory retrieves relevant lessons and critiques by token/type matching."""
    buffer = EpisodicMemoryBuffer()  # in-memory

    # Record a custom failure and reflection
    test_record = EpisodicMemoryRecord(
        conflict_type="HC-01_ROOM_CLASH",
        signature="NB607_MON_P3_COLLISION",
        disrupted_slot={"room": "NB607", "day": "MON", "period": 3, "section": "CSBS-A"},
        attempted_action="MOVE_ROOM",
        action_parameters={"target_room": "NB501"},
        success=False,
        clash_count_before=1,
        clash_count_after=1,
        verbal_critique="Failed room shift to NB501 because NB501 was already reserved for II-AIML-B.",
        generalized_rule="Verify physical room reservation bitmap before committing unilateral room swap.",
        context_tags=["nb607", "mon", "csbs-a", "room"]
    )
    buffer.record_experience(test_record)

    # Search relevant memories
    results = buffer.search_relevant_memories(
        conflict_type="HC-01_ROOM_CLASH",
        context={"room": "NB607", "day": "MON", "section": "CSBS-A"},
        limit=2
    )

    assert len(results) > 0
    top = results[0]
    assert "NB607" in top.signature or top.conflict_type == "HC-01_ROOM_CLASH"

    # Verify synthesized prompt output
    guidance = buffer.synthesize_guidance_prompt(
        conflict_type="HC-01_ROOM_CLASH",
        context={"room": "NB607", "day": "MON"}
    )
    assert "Episodic Reflection & Lessons Learned" in guidance
    assert len(guidance) > 50


def test_react_agent_solves_room_collision():
    """
    Construct a schedule with a deliberate room clash between two sections on MON Period 3 in NB607.
    Verify that ReActTimetableAgent uses Thought-Action-Observation to resolve the clash.
    """
    buffer = EpisodicMemoryBuffer()
    agent = ReActTimetableAgent(memory_buffer=buffer)

    # Schedule with an intentional room clash in NB607 on MON Period 3
    clashing_schedule = [
        {
            "id": "slot_101",
            "day": "MON",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "facultyName": "Dr. Kalpana",
            "subject": "Compiler Design",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "slot_102",
            "day": "MON",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-B",
            "faculty": "Dr. Ramesh",
            "facultyName": "Dr. Ramesh",
            "subject": "Deep Learning",
            "enrollment": 65,
            "is_lab": False,
        },
        {
            "id": "slot_103",
            "day": "MON",
            "period": 4,
            "room": "NB608",
            "roomCode": "NB608",
            "section": "CSBS-A",
            "faculty": "Dr. Sitaram",
            "facultyName": "Dr. Sitaram",
            "subject": "Operating Systems",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    checker = ConflictChecker()
    # Pre-condition: ConflictChecker detects exactly 1 room clash
    initial_check = checker.detect(clashing_schedule)
    assert initial_check.room_clashes == 1
    assert initial_check.total_hard_violations == 1

    # Candidate rooms available in the department
    available_rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB608", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB609", "capacity": 75, "room_type": "CLASSROOM"},
        {"code": "NB610", "capacity": 75, "room_type": "CLASSROOM"},
    ]

    # Run ReAct solver
    trace: ReActExecutionTrace = agent.solve_disrupted_schedule(
        disrupted_slot=clashing_schedule[1],  # slot_102
        current_schedule=clashing_schedule,
        available_rooms=available_rooms,
        max_steps=6,
    )

    # Assertions on ReAct execution
    assert trace.status == "RESOLVED"
    assert trace.final_violations == 0
    assert len(trace.steps) >= 2

    # Check step types: Step 1 should be RECALL_EPISODIC_MEMORY
    assert trace.steps[0].action == ReActActionType.RECALL_EPISODIC_MEMORY
    assert "recall episodic reflections" in trace.steps[0].thought.lower()

    # Repaired schedule must pass ConflictChecker with 0 clashes
    final_check = checker.detect(trace.repaired_entries)
    assert final_check.is_valid
    assert final_check.total_hard_violations == 0

    # Ensure slot_102 was moved to an available room (e.g. NB608, NB609, NB610)
    slot_102_repaired = next(e for e in trace.repaired_entries if e["id"] == "slot_102")
    assert slot_102_repaired["room"] in ("NB608", "NB609", "NB610")
    assert slot_102_repaired["room"] != "NB607"


def test_react_agent_reflexion_records_persisted():
    """Verify that when ReAct resolves a conflict, a reflexion record is persisted into EpisodicMemory."""
    buffer = EpisodicMemoryBuffer()
    agent = ReActTimetableAgent(memory_buffer=buffer)

    initial_count = len(buffer._records)

    schedule = [
        {
            "id": "s_1",
            "day": "TUE",
            "period": 5,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "DS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Data Mining",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "s_2",
            "day": "TUE",
            "period": 5,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CS-A",
            "faculty": "Dr. Anusha",
            "subject": "Networks",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB609", "capacity": 70, "room_type": "CLASSROOM"},
    ]

    trace = agent.solve_disrupted_schedule(
        disrupted_slot=schedule[1],
        current_schedule=schedule,
        available_rooms=rooms,
        max_steps=5,
    )

    assert trace.status == "RESOLVED"
    # A new memory record should have been added
    assert len(buffer._records) > initial_count
    latest_record = buffer._records[-1]
    assert latest_record.success is True
    assert "room" in latest_record.context_tags or "ROOM" in latest_record.conflict_type
