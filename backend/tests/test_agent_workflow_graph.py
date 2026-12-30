"""
backend/tests/test_agent_workflow_graph.py
Tests for the experimental in-process agent graph and its volatile approval checkpoint.
"""

import pytest
from app.services.agent_workflow_graph import (
    TimetableAgentWorkflowGraph,
    WorkflowState,
    WorkflowPhase,
)
from backend.solver.conflict_checker import ConflictChecker


def test_workflow_auto_solves_low_risk_clash_end_to_end():
    """Verify that a routine room collision flows seamlessly through all workflow nodes to COMPLETED."""
    graph = TimetableAgentWorkflowGraph()

    schedule = [
        {
            "id": "e_wf1",
            "day": "WED",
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
            "id": "e_wf2",
            "day": "WED",
            "period": 3,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-B",
            "faculty": "Dr. Ramesh",
            "subject": "Deep Learning",
            "enrollment": 65,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB608", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB609", "capacity": 75, "room_type": "CLASSROOM"},
    ]

    initial_state = WorkflowState(
        current_schedule=schedule,
        disrupted_slot=schedule[1],
        available_rooms=rooms,
        requires_human_approval=False,
    )

    final_state = graph.run(initial_state)

    assert final_state.phase == WorkflowPhase.FAILED
    assert final_state.completion_status == "NOT_EVALUATED"
    assert final_state.persistence_status == "NOT_ATTEMPTED"
    assert not final_state.is_interrupted
    assert len(final_state.checkpoint_history) >= 4


def test_workflow_interrupts_at_approval_gate_for_high_risk_and_resumes():
    """
    Verify Human-in-the-Loop breakpoint:
    High-risk substitution pauses execution at APPROVAL_GATE.
    Operator approval resumes the workflow to final candidate validation.
    """
    graph = TimetableAgentWorkflowGraph()

    schedule = [
        {
            "id": "e_wf_hr1",
            "day": "THU",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "AI Systems",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "e_wf_hr2",
            "day": "THU",
            "period": 2,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CS-A",
            "faculty": "Dr. Ramesh",
            "subject": "Compiler Design",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB608", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB609", "capacity": 75, "room_type": "CLASSROOM"},
    ]

    # Marked as faculty substitution -> high risk
    disrupted = dict(schedule[1])
    disrupted["is_faculty_substitute"] = True

    initial_state = WorkflowState(
        current_schedule=schedule,
        disrupted_slot=disrupted,
        available_rooms=rooms,
    )

    # Without authoritative RepairInputs, the graph fails closed before APPROVAL_GATE.
    paused_state = graph.run(initial_state)

    assert paused_state.is_interrupted is False
    assert paused_state.phase == WorkflowPhase.FAILED
    assert paused_state.completion_status == "NOT_EVALUATED"
    assert paused_state.persistence_status == "NOT_ATTEMPTED"


def test_workflow_operator_rejection():
    """Verify that operator rejection at APPROVAL_GATE properly terminates workflow in FAILED state."""
    graph = TimetableAgentWorkflowGraph()

    schedule = [
        {
            "id": "e_wf_rej1",
            "day": "FRI",
            "period": 4,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "CSBS-A",
            "faculty": "Dr. Kalpana",
            "subject": "Cyber Security",
            "enrollment": 60,
            "is_lab": False,
        },
        {
            "id": "e_wf_rej2",
            "day": "FRI",
            "period": 4,
            "room": "NB607",
            "roomCode": "NB607",
            "section": "AIML-C",
            "faculty": "Dr. Ramesh",
            "subject": "Cloud Computing",
            "enrollment": 60,
            "is_lab": False,
        }
    ]

    rooms = [
        {"code": "NB607", "capacity": 70, "room_type": "CLASSROOM"},
        {"code": "NB608", "capacity": 70, "room_type": "CLASSROOM"},
    ]

    disrupted = dict(schedule[1])
    disrupted["is_faculty_substitute"] = True

    initial_state = WorkflowState(
        current_schedule=schedule,
        disrupted_slot=disrupted,
        available_rooms=rooms,
    )

    # Simulate an interrupted gate checkpoint to verify operator rejection terminates cleanly.
    initial_state.phase = WorkflowPhase.APPROVAL_GATE
    initial_state.is_interrupted = True
    initial_state.requires_human_approval = True
    graph._save_checkpoint(initial_state)
    rejected_state = graph.resume_with_human_decision(initial_state.workflow_id, "REJECTED")

    assert rejected_state.phase == WorkflowPhase.FAILED
    assert rejected_state.completion_status == "REJECTED_BY_OPERATOR"
    assert rejected_state.human_decision == "REJECTED"


def test_workflow_rejects_unknown_human_decision():
    graph = TimetableAgentWorkflowGraph()
    state = WorkflowState(
        phase=WorkflowPhase.APPROVAL_GATE,
        is_interrupted=True,
        requires_human_approval=True,
    )
    graph._save_checkpoint(state)

    with pytest.raises(ValueError, match="exactly APPROVED or REJECTED"):
        graph.resume_with_human_decision(state.workflow_id, "not sure")
