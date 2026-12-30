import pytest
from httpx import AsyncClient, ASGITransport
try:
    from main import app
except ImportError:
    from app.main import app

from app.services.multi_agent_scheduler import (
    SectionCurriculumAgent,
    FacultyWorkloadAgent,
    VenueBlockAgent,
    TemporalFlowAgent,
    MasterArbiterAgent, 
)
try:
    from backend.solver.constraints import ConstraintRules
except ImportError:
    from solver.constraints import ConstraintRules


@pytest.mark.asyncio
async def test_section_curriculum_agent_audit():
    # 1. Valid slots
    valid_slots = [
        {"section": "II AIML A", "day": "MON", "period": 1, "subject": "SFCDS", "type": "L"},
        {"section": "II AIML A", "day": "THU", "period": 8, "subject": "MINORS/HONORS", "type": "SPECIAL"},
        {"section": "II AIML A", "day": "THU", "period": 7, "subject": "MINORS/HONORS", "type": "SPECIAL"},
        {"section": "II AIML A", "day": "FRI", "period": 4, "subject": "LIBRARY", "type": "LIBRARY"},
    ]
    critiques = SectionCurriculumAgent.audit(valid_slots)
    # Shouldn't have any minors/honors or library hard vetoes
    hard_vetoes = [c for c in critiques if c.rule_id in ("HC-09_MINORS_HONORS", "LIBRARY_RULE")]
    assert len(hard_vetoes) == 0

    # 2. Invalid Minors/Honors placed on Monday period 1
    invalid_slots = [
        {"section": "II AIML A", "day": "MON", "period": 1, "subject": "MINORS/HONORS", "type": "SPECIAL"},
    ]
    critiques_invalid = SectionCurriculumAgent.audit(invalid_slots)
    minors_veto = [c for c in critiques_invalid if c.rule_id == "HC-09_MINORS_HONORS"]
    assert len(minors_veto) > 0


@pytest.mark.no_db
def test_section_curriculum_agent_uses_explicit_hc09_enrollment_scope():
    ordinary_nonparticipant = [{
        "section": "II SYN-NO-MINORS", "day": "WED", "period": 7,
        "subject": "CS201", "subject_code": "CS201", "subject_type": "L",
    }]
    assert SectionCurriculumAgent.cast_vote(ordinary_nonparticipant).vote == "REJECT"
    scoped_nonparticipant = SectionCurriculumAgent.cast_vote(
        ordinary_nonparticipant,
        minors_honors_scope_mode="section_enrollment",
        minors_honors_participating_sections={"II SYN-WITH-MINORS"},
    )
    assert scoped_nonparticipant.vote == "APPROVE"

    participant_ordinary = [{
        "section": "II SYN-WITH-MINORS", "day": "THU", "period": 8,
        "subject": "CS202", "subject_code": "CS202", "subject_type": "L",
    }]
    scoped_participant = SectionCurriculumAgent.cast_vote(
        participant_ordinary,
        minors_honors_scope_mode="section_enrollment",
        minors_honors_participating_sections={"II SYN-WITH-MINORS"},
    )
    assert scoped_participant.vote == "REJECT"
    assert scoped_participant.metrics["finding_counts_by_rule_id"] == {"HC-09_MINORS_HONORS": 1}

    minor_outside_window = [{
        "section": "III SYN-WITH-MINORS", "day": "TUE", "period": 3,
        "subject": "22MH301", "subject_code": "22MH301", "subject_type": "MINORS",
    }]
    scoped_minor = SectionCurriculumAgent.cast_vote(
        minor_outside_window,
        minors_honors_scope_mode="section_enrollment",
        minors_honors_participating_sections={"III SYN-WITH-MINORS"},
    )
    assert scoped_minor.vote == "REJECT"


@pytest.mark.asyncio
async def test_faculty_workload_agent_fatigue():
    # SC-02 daily fatigue is soft, even above its configured 4/5-hour targets.
    periods = (1, 3, 4, 6, 7, 8)
    overworked_slots = [
        {"section": f"II AIML {chr(65+i)}", "day": "MON", "period": period, "subject": "SFCDS", "faculty": "Dr. P. Kalpana"}
        for i, period in enumerate(periods)
    ]
    critiques = FacultyWorkloadAgent.audit(overworked_slots)
    daily_veto = [c for c in critiques if c.rule_id == "APPROVED_FACULTY_DAILY_HARD_CAP"]
    fatigue = [c for c in critiques if c.rule_id == "SC-02_DAILY_FATIGUE"]
    assert len(daily_veto) == 0
    assert len(fatigue) == 1
    assert fatigue[0].severity == "SOFT_PENALTY"
    no_approved_cap_vote = FacultyWorkloadAgent.cast_vote(overworked_slots)
    assert no_approved_cap_vote.vote == "APPROVE"
    assert no_approved_cap_vote.metrics["daily_hard_cap_evaluation"] == "NOT_EVALUATED_NO_APPROVED_CAP"
    synthetic_cap8 = FacultyWorkloadAgent.audit(
        overworked_slots, approved_hard_daily_caps={"Dr. P. Kalpana": 8}
    )
    assert not any(c.severity == "HARD_VETO" for c in synthetic_cap8)
    assert FacultyWorkloadAgent.cast_vote(
        overworked_slots, approved_hard_daily_caps={"Dr. P. Kalpana": 8}
    ).vote == "APPROVE"

    # A separately supplied approved cap remains enforceable as a hard rule.
    approved_cap = FacultyWorkloadAgent.audit(
        overworked_slots, approved_hard_daily_caps={"Dr. P. Kalpana": 5}
    )
    assert any(
        c.rule_id == "APPROVED_FACULTY_DAILY_HARD_CAP" and c.severity == "HARD_VETO"
        for c in approved_cap
    )
    assert FacultyWorkloadAgent.cast_vote(
        overworked_slots, approved_hard_daily_caps={"Dr. P. Kalpana": 5}
    ).vote == "REJECT"

    # Test double booking
    double_booked_slots = [
        {"section": "II AIML A", "day": "TUE", "period": 2, "subject": "SFCDS", "faculty": "Dr. P. Kalpana"},
        {"section": "II AIML B", "day": "TUE", "period": 2, "subject": "SFCDS", "faculty": "Dr. P. Kalpana"},
    ]
    critiques_double = FacultyWorkloadAgent.audit(double_booked_slots)
    db_veto = [c for c in critiques_double if c.rule_id == "HC-02_DOUBLE_BOOKING"]
    assert len(db_veto) > 0


@pytest.mark.asyncio
async def test_venue_block_agent_and_gpu_priority(monkeypatch):
    # Test Lab placed in non-lab classroom 607
    bad_room_slots = [
        {"section": "II AIML A", "day": "MON", "period": 1, "subject": "SFCDS(P)", "type": "P", "room": "607", "room_type": "classroom"}
    ]
    critiques = VenueBlockAgent.audit(bad_room_slots)
    room_type_veto = [c for c in critiques if c.rule_id == "HC-06_ROOM_TYPE"]
    assert len(room_type_veto) > 0

    # Test GPU subject in standard classroom vs DB-backed GPU lab set
    import app.services.multi_agent_scheduler as mas
    monkeypatch.setattr(mas.ConstraintRules, "get_gpu_lab_rooms", classmethod(lambda cls: {"GPU-LAB-1"}))
    monkeypatch.setattr(mas.ConstraintRules, "get_lab_rooms", classmethod(lambda cls: {"604", "GPU-LAB-1"}))
    gpu_slots = [
        {"section": "III AIML A", "day": "WED", "period": 1, "subject": "DL(P)", "type": "P", "room": "604", "gpu_required": True}
    ]
    critiques_gpu = VenueBlockAgent.audit(gpu_slots)
    gpu_notice = [c for c in critiques_gpu if c.rule_id == "SC-06_GPU_PRIORITY"]
    assert len(gpu_notice) > 0


@pytest.mark.asyncio
async def test_temporal_flow_agent_and_breaks():
    # Lab span < 2
    single_period_lab = [
        {"section": "II AIML A", "day": "MON", "period": 1, "subject": "DS(P)", "type": "P", "spanPeriods": 1}
    ]
    critiques = TemporalFlowAgent.audit(single_period_lab)
    consec_critique = [c for c in critiques if c.rule_id == "HC-08_LAB_CONSECUTIVENESS"]
    assert len(consec_critique) > 0


@pytest.mark.asyncio
async def test_student_welfare_agent_cognitive_fatigue():
    from app.services.multi_agent_scheduler import StudentWelfareAgent
    overloaded_student_slots = [
        {"section": "II AIML A", "day": "MON", "period": p, "subject": "SFCDS"}
        for p in range(1, 9)
    ]
    critiques = StudentWelfareAgent.audit(overloaded_student_slots)
    fatigue_critiques = [c for c in critiques if c.rule_id == "STUDENT_COGNITIVE_OVERLOAD"]
    assert len(fatigue_critiques) > 0


@pytest.mark.asyncio
async def test_lab_tech_infra_agent_maintenance(monkeypatch):
    from app.services.multi_agent_scheduler import LabTechInfraAgent
    import app.services.multi_agent_scheduler as mas
    monkeypatch.setattr(mas.ConstraintRules, "get_gpu_lab_rooms", classmethod(lambda cls: {"AFTF-12"}))
    sat_aftf_slots = [
        {"section": "III AIML A", "day": "SAT", "period": 7, "subject": "DL(P)", "room": "AFTF-12"}
    ]
    critiques = LabTechInfraAgent.audit(sat_aftf_slots)
    maint_critiques = [c for c in critiques if c.rule_id == "INFRA_MAINTENANCE_WINDOW"]
    assert len(maint_critiques) > 0


@pytest.mark.asyncio
async def test_multi_agent_api_audit():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/api/v1/agent/multi-agent/audit?version_id=12")
        assert resp.status_code == 400
        assert "No timetable entries" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_multi_agent_api_sections():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.get("/api/v1/agent/multi-agent/sections?version_id=12")
        assert resp.status_code == 200
        data = resp.json()
        assert "total_sections" in data
        assert data["version_id"] is None
        assert data["total_sections"] == 0
        assert data["all_sections"] == []
        assert "by_year" in data
        assert data["by_year"] == {"II_YEAR": [], "III_YEAR": [], "IV_YEAR": [], "OTHER": []}


@pytest.mark.asyncio
async def test_multi_agent_api_synthesize():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        resp = await client.post("/api/v1/agent/multi-agent/synthesize", json={
            "version_id": 12,
            "max_rounds": 2,
            "scope": "II_YEAR",
            "user_directive": "Optimize II Year morning slots"
        })
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "NO_SOURCE_SCHEDULE"
        assert data["unanimous_consensus"] is False
        assert data["votes"] == []
        assert "dialogue_history" in data
        assert data["dialogue_history"] == []
        assert "summary" in data
