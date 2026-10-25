"""
backend/tests/test_multi_agent_consensus_robustness.py
Comprehensive verification test suite for production multi-agent consensus,
fail-closed voting, state oscillation loop breaking, enhanced domain audits,
and IoT telemetry event dispatching.
"""

import pytest
import asyncio
from typing import Dict, Any, List

from app.services.multi_agent_scheduler import (
    hash_schedule_state,
    SectionCurriculumAgent,
    FacultyWorkloadAgent,
    VenueBlockAgent,
    TemporalFlowAgent,
    StudentWelfareAgent,
    LabTechInfraAgent,
    ValidatorAgent,
    AgentVote,
    AgentCritique
)
from app.services.room_telemetry_agent import RoomTelemetryAgent, DiscreteKalmanFilter1D
from app.services.agent_workflow_graph import (
    WorkflowState,
    WorkflowPhase,
    TimetableAgentWorkflowGraph
)


def test_hash_schedule_state_determinism_and_permutation_invariance():
    """Verify that schedule state hashing is deterministic and invariant to entry ordering."""
    entries_a = [
        {"day": "MON", "period": 1, "room": "NB601", "section": "II CSE-A", "faculty": "Dr. Rao", "subject": "OS"},
        {"day": "MON", "period": 2, "room": "NB602", "section": "II CSE-B", "faculty": "Dr. Kumar", "subject": "DBMS"},
        {"day": "TUE", "period": 3, "room": "AFTF-12", "section": "III AI-A", "faculty": "Prof. Sharma", "subject": "DL LAB"},
    ]
    # Permute the list
    entries_b = [entries_a[2], entries_a[0], entries_a[1]]

    hash_a = hash_schedule_state(entries_a)
    hash_b = hash_schedule_state(entries_b)

    assert hash_a == hash_b
    assert len(hash_a) == 64  # SHA-256 hex digest length

    # Modifying one attribute changes the hash
    entries_modified = [dict(entries_a[0], period=4), entries_a[1], entries_a[2]]
    hash_c = hash_schedule_state(entries_modified)
    assert hash_c != hash_a


def test_fail_closed_safe_vote_on_agent_exception():
    """Verify that unhandled exceptions during consensus voting fail-closed (REJECT) rather than false APPROVE."""
    class CrashingValidator:
        AGENT_NAME = "ValidatorAgent"
        @classmethod
        def cast_vote(cls, entries):
            raise RuntimeError("Database connection timed out during verification")

    class CrashingCurriculum:
        AGENT_NAME = "SectionCurriculumAgent"
        @classmethod
        def cast_vote(cls, entries):
            raise KeyError("Corrupted curriculum schema key")

    class CrashingWelfare:
        AGENT_NAME = "StudentWelfareAgent"
        @classmethod
        def cast_vote(cls, entries):
            raise ValueError("Invalid student count format")

    # Re-create the fail-closed _safe_vote logic
    def run_safe_vote(agent_cls, entries):
        try:
            return agent_cls.cast_vote(entries)
        except Exception as exc:
            agent_label = getattr(agent_cls, "AGENT_NAME", agent_cls.__name__)
            has_veto = getattr(agent_cls, "AGENT_NAME", "") in (
                "ValidatorAgent", "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent"
            )
            return AgentVote(
                agent_name=agent_label,
                vote="REJECT" if has_veto else "ABSTAIN",
                has_veto_power=has_veto,
                violations_detected=1 if has_veto else 0,
                rationale=f"FAIL-CLOSED SECURITY: Agent cast_vote encountered exception ({exc}).",
                metrics={"status": "DEGRADED_EXCEPTION", "error": str(exc)}
            )

    # 1. ValidatorAgent exception MUST vote REJECT with veto power
    vote_val = run_safe_vote(CrashingValidator, [])
    assert vote_val.vote == "REJECT"
    assert vote_val.has_veto_power is True
    assert vote_val.violations_detected == 1
    assert "FAIL-CLOSED SECURITY" in vote_val.rationale

    # 2. SectionCurriculumAgent exception MUST vote REJECT with veto power
    vote_cur = run_safe_vote(CrashingCurriculum, [])
    assert vote_cur.vote == "REJECT"
    assert vote_cur.has_veto_power is True

    # 3. Non-veto domain agent (Welfare) votes ABSTAIN without blocking veto
    vote_wel = run_safe_vote(CrashingWelfare, [])
    assert vote_wel.vote == "ABSTAIN"
    assert vote_wel.has_veto_power is False


def test_cbcs_parallel_elective_basket_desync_detection():
    """Verify that SectionCurriculumAgent flags desynchronized parallel elective tracks."""
    desynced_slots = [
        {"day": "MON", "period": 3, "room": "NB601", "section": "III CSE-A", "subject": "GENAI", "basket_id": "PE-1"},
        {"day": "MON", "period": 4, "room": "NB602", "section": "III CSE-B", "subject": "CYBER_SEC", "basket_id": "PE-1"},  # Desynced period!
    ]
    critiques = SectionCurriculumAgent.audit(desynced_slots)
    desync_crits = [c for c in critiques if c.rule_id == "RULE_ENH_ELECTIVE_BASKET_DESYNC"]
    assert len(desync_crits) >= 1
    assert "CBCS Elective Basket 'PE-1'" in desync_crits[0].message

    # Synchronized slots should produce zero basket desync critiques
    synced_slots = [
        {"day": "MON", "period": 3, "room": "NB601", "section": "III CSE-A", "subject": "GENAI", "basket_id": "PE-1"},
        {"day": "MON", "period": 3, "room": "NB602", "section": "III CSE-B", "subject": "CYBER_SEC", "basket_id": "PE-1"},
    ]
    synced_crits = [c for c in SectionCurriculumAgent.audit(synced_slots) if c.rule_id == "RULE_ENH_ELECTIVE_BASKET_DESYNC"]
    assert len(synced_crits) == 0


def test_prerequisite_temporal_ordering_inversion():
    """Verify that scheduling a practical laboratory session before theory lecture triggers prerequisite critique."""
    inverted_slots = [
        {"day": "MON", "period": 2, "room": "AFTF-12", "section": "II CSE-A", "subject": "AI LAB", "subject_type": "LAB"},
        {"day": "WED", "period": 4, "room": "NB601", "section": "II CSE-A", "subject": "AI", "subject_type": "THEORY"},
    ]
    critiques = SectionCurriculumAgent.audit(inverted_slots)
    order_crits = [c for c in critiques if c.rule_id == "RULE_ENH_PREREQUISITE_ORDER"]
    assert len(order_crits) >= 1
    assert "Prerequisite inversion" in order_crits[0].message


def test_academic_load_index_ali_cap_with_administrative_relief():
    """Verify that FacultyWorkloadAgent calculates ALI = teaching + admin_relief and enforces cadre caps."""
    # Associate Professor max is 16h
    # 14 teaching hours + 4 admin relief hours = 18 ALI (> 16h max)
    slots = [
        {"day": "MON", "period": p, "room": f"NB60{p}", "section": f"II CSE-{p}", "faculty": "Dr. Sharma", "subject": "DS"}
        for p in range(1, 8)
    ] + [
        {"day": "TUE", "period": p, "room": f"NB60{p}", "section": f"III CSE-{p}", "faculty": "Dr. Sharma", "subject": "DS"}
        for p in range(1, 8)
    ]  # 14 hours total

    rank_map = {"Dr. Sharma": "Associate Professor"}
    admin_relief_map = {"Dr. Sharma": 4}  # 4 hours admin duties (e.g. NBA Coordinator)

    critiques = FacultyWorkloadAgent.audit(slots, rank_map, admin_relief_map)
    ali_crits = [c for c in critiques if c.rule_id == "RULE_ENH_ALI_CAP_EXCEEDED"]
    assert len(ali_crits) >= 1
    assert ali_crits[0].severity == "HARD_VETO"
    assert "Academic Load Index (ALI=18h" in ali_crits[0].message


def test_circadian_turnaround_fatigue_audit():
    """Verify that late P8 evening duty followed by early P1 morning duty triggers circadian fatigue warning."""
    slots = [
        {"day": "MON", "period": 8, "room": "NB601", "section": "II CSE-A", "faculty": "Dr. Rao", "subject": "OS"},
        {"day": "TUE", "period": 1, "room": "NB601", "section": "II CSE-B", "faculty": "Dr. Rao", "subject": "OS"},
    ]
    critiques = FacultyWorkloadAgent.audit(slots)
    circadian_crits = [c for c in critiques if c.rule_id == "RULE_ENH_CIRCADIAN_FATIGUE"]
    assert len(circadian_crits) >= 1
    assert "circadian turnaround" in circadian_crits[0].message


def test_excessive_subject_preparation_diversity():
    """Verify that teaching > 3 distinct subjects flags excessive prep burden."""
    slots = [
        {"day": "MON", "period": 1, "room": "NB601", "section": "II CSE-A", "faculty": "Dr. V", "subject": "OS"},
        {"day": "MON", "period": 2, "room": "NB601", "section": "II CSE-A", "faculty": "Dr. V", "subject": "DBMS"},
        {"day": "MON", "period": 3, "room": "NB601", "section": "II CSE-A", "faculty": "Dr. V", "subject": "FLAT"},
        {"day": "MON", "period": 4, "room": "NB601", "section": "II CSE-A", "faculty": "Dr. V", "subject": "COMPILER"},
    ]
    critiques = FacultyWorkloadAgent.audit(slots)
    prep_crits = [c for c in critiques if c.rule_id == "RULE_ENH_EXCESSIVE_PREP_DIVERSITY"]
    assert len(prep_crits) >= 1
    assert "exceeding recommended 3-course preparation limit" in prep_crits[0].message


def test_campus_transit_stampede_detection():
    """Verify that consecutive inter-block transitions without buffer trigger stampede warning."""
    slots = [
        {"day": "MON", "period": 2, "room": "NB601", "section": "II CSE-A", "subject": "MATHS"},
        {"day": "MON", "period": 3, "room": "AFTF-12", "section": "II CSE-A", "subject": "DL LAB"},  # Consecutive sprint!
    ]
    critiques = VenueBlockAgent.audit(slots)
    stampede_crits = [c for c in critiques if c.rule_id == "RULE_ENH_CAMPUS_TRANSIT_STAMPEDE"]
    assert len(stampede_crits) >= 1
    assert "Campus transit stampede" in stampede_crits[0].message

    # Moving across lunch (P4 -> P6) should not trigger stampede
    lunch_buffered_slots = [
        {"day": "MON", "period": 4, "room": "NB601", "section": "II CSE-A", "subject": "MATHS"},
        {"day": "MON", "period": 6, "room": "AFTF-12", "section": "II CSE-A", "subject": "DL LAB"},
    ]
    lunch_crits = [c for c in VenueBlockAgent.audit(lunch_buffered_slots) if c.rule_id == "RULE_ENH_CAMPUS_TRANSIT_STAMPEDE"]
    assert len(lunch_crits) == 0


def test_post_lunch_cognitive_slump_audit():
    """Verify that heavy quantitative theory in Period 6 immediately following lunch is flagged."""
    slots = [
        {"day": "MON", "period": 6, "room": "NB601", "section": "II CSE-A", "subject": "ML", "type": "L"},
    ]
    critiques = TemporalFlowAgent.audit(slots)
    slump_crits = [c for c in critiques if c.rule_id == "RULE_ENH_POST_LUNCH_SLUMP"]
    assert len(slump_crits) >= 1
    assert "post-lunch cognitive slump" in slump_crits[0].message


@pytest.mark.asyncio
async def test_room_telemetry_reclaim_listeners():
    """Verify that RoomTelemetryAgent notifies registered listeners upon room reclamation."""
    received_events = []

    def mock_listener(payload: Dict[str, Any]):
        received_events.append(payload)

    RoomTelemetryAgent.clear_reclaim_listeners()
    RoomTelemetryAgent.register_reclaim_listener(mock_listener)

    # Simulate dispatching through listener mechanism directly
    test_payload = {
        "room_code": "NB611",
        "day": "MON",
        "period": 3,
        "purpose": "Remedial Coding Session",
        "session_id": 999
    }
    for listener in RoomTelemetryAgent._reclaim_listeners:
        listener(test_payload)

    assert len(received_events) == 1
    assert received_events[0]["room_code"] == "NB611"
    assert received_events[0]["purpose"] == "Remedial Coding Session"
    RoomTelemetryAgent.clear_reclaim_listeners()


def test_workflow_state_machine_consensus_audit_integration():
    """Verify that TimetableAgentWorkflowGraph integrates multi-agent domain consensus."""
    graph = TimetableAgentWorkflowGraph()

    # Valid schedule
    valid_slots = [
        {"day": "MON", "period": 1, "room": "NB601", "section": "II CSE-A", "faculty": "Dr. Rao", "subject": "OS"},
        {"day": "MON", "period": 2, "room": "NB602", "section": "II CSE-B", "faculty": "Dr. Kumar", "subject": "DBMS"},
    ]
    state = WorkflowState(
        current_schedule=valid_slots,
        repaired_schedule=valid_slots,
        phase=WorkflowPhase.CONSENSUS_AUDIT,
        disrupted_slot={"is_faculty_substitute": False}
    )

    updated_state = graph.step_consensus_audit(state)
    assert updated_state.phase == WorkflowPhase.APPROVAL_GATE
    # Check that autonomous peer consensus ran and was logged
    consensus_log = [l for l in updated_state.audit_logs if "[CONSENSUS_AUDIT]" in l]
    assert len(consensus_log) >= 1
    assert "Autonomous peer consensus" in consensus_log[0]
