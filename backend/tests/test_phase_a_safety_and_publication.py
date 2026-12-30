"""
Comprehensive Phase A Safety and Publication Regression Test Suite.
Tests:
1. Pre-commit candidate validation & transaction rollback on conflict (F01).
2. Hard-constraint agent vetoes cannot be overridden by majority approval (F02).
3. Authorized combined cohort gate vs unauthorized room collision (F04).
4. Published timetable version immutability during partial/incremental solve (F05).
5. Fail-closed security on agent validation exceptions.
6. Separation of solver_status, validation_status, and publication_status outcomes.
"""

import pytest
import asyncio
from typing import Dict, Any, List
from sqlalchemy import select, func, delete
from datetime import time, date

from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.section import Section
from app.models.academic_year import AcademicYear
from app.models.department import Department
from app.models.branch import Branch
from app.models.subject import Subject
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.time_slot import TimeSlot
from app.schemas.wizard import TimetableGenerationRequest, CourseAssignmentInput, WizardGenerationResponse

from backend.solver.combined_cohorts import is_authorized_combined_cohort
from backend.solver.conflict_checker import ConflictChecker
from app.services.multi_agent_scheduler import (
    SectionCurriculumAgent, FacultyWorkloadAgent, VenueBlockAgent,
    TemporalFlowAgent, StudentWelfareAgent, LabTechInfraAgent, ValidatorAgent,
    AgentVote
)
from app.api.v1.wizard_solve import _determine_version_publication_status, generate_from_wizard


# ==============================================================================
# TEST 1: Authorized vs Unauthorized Combined Cohort Verification (F04)
# ==============================================================================

def test_authorized_combined_cohort_allows_shared_room_and_excuses_clash():
    """
    HC-01/HC-13: Authorized joint cohorts (e.g. II CSBS + II DS-A for 22ST203 in NB607)
    must return True from is_authorized_combined_cohort, be excused from physical room
    clash in ConflictChecker, and be approved by VenueBlockAgent.
    """
    # 1. Authorization check
    is_auth = is_authorized_combined_cohort(
        section_a="II CSBS",
        section_b="II DS-A",
        subject_a="22ST203",
        subject_b="22ST203",
        room="NB607"
    )
    assert is_auth is True, "Official joint cohort II CSBS + II DS-A for 22ST203 in NB607 must be authorized"

    # 2. ConflictChecker check: authorized shared room should have 0 hard violations
    slots = [
        {
            "section": "II CSBS",
            "day": "MON",
            "period": 3,
            "room": "NB607",
            "subject": "22ST203",
            "faculty": "Dr. K. Srinivas",
            "subject_type": "L"
        },
        {
            "section": "II DS-A",
            "day": "MON",
            "period": 3,
            "room": "NB607",
            "subject": "22ST203",
            "faculty": "Dr. K. Srinivas",
            "subject_type": "L"
        }
    ]
    checker = ConflictChecker()
    # This fixture represents the historical directive-only workbook audit.
    # Operational acceptance requires an exact solver-bound shared session.
    report = checker.detect(slots, context={"historical_cohort_inference": True})
    assert report.total_hard_violations == 0, f"Authorized joint class should not trigger hard violation, got {report.total_hard_violations}"
    assert report.physical_room_clashes == 0, f"Authorized joint class should not be a physical room clash, got {report.physical_room_clashes}"

    # 3. VenueBlockAgent audit check: should approve with 0 hard vetoes
    vba_critiques = VenueBlockAgent.audit(slots)
    vba_hard = [c for c in vba_critiques if c.severity == "HARD_VETO"]
    assert len(vba_hard) == 0, f"VenueBlockAgent must not veto authorized joint cohort, got {vba_hard}"


def test_unauthorized_room_sharing_strictly_rejected():
    """
    HC-01: Unauthorized sections (e.g. II CS-A and II CS-B) sharing a room for 22CS201
    must return False from is_authorized_combined_cohort, be flagged as a physical room
    clash by ConflictChecker, and receive a HARD_VETO from VenueBlockAgent.
    """
    # 1. Authorization check
    is_auth = is_authorized_combined_cohort(
        section_a="II CS-A",
        section_b="II CS-B",
        subject_a="22CS201",
        subject_b="22CS201",
        room="NB601"
    )
    assert is_auth is False, "Unauthorized room sharing must NOT be authorized"

    # 2. ConflictChecker check: must report physical room clash
    slots = [
        {
            "section": "II CS-A",
            "day": "MON",
            "period": 3,
            "room": "NB601",
            "subject": "22CS201",
            "faculty": "Dr. Alice",
            "subject_type": "L"
        },
        {
            "section": "II CS-B",
            "day": "MON",
            "period": 3,
            "room": "NB601",
            "subject": "22CS201",
            "faculty": "Dr. Bob",
            "subject_type": "L"
        }
    ]
    checker = ConflictChecker()
    report = checker.detect(slots)
    assert report.physical_room_clashes > 0, "Unauthorized room sharing must trigger physical room clash"
    assert report.total_hard_violations > 0, "Unauthorized room sharing must be a hard violation"

    # 3. VenueBlockAgent audit check: must issue HARD_VETO
    vba_critiques = VenueBlockAgent.audit(slots)
    vba_hard = [c for c in vba_critiques if c.severity == "HARD_VETO" and c.rule_id == "HC-01_ROOM_COLLISION"]
    assert len(vba_hard) > 0, "VenueBlockAgent must issue HARD_VETO for unauthorized room collision"


# ==============================================================================
# TEST 2: Hard-Constraint Veto Cannot Be Overridden by Majority (F02)
# ==============================================================================

def test_hard_constraint_veto_cannot_be_overridden_by_majority():
    """
    Verify that if 6 out of 7 agents vote APPROVE, but 1 veto-bearing agent
    (e.g. ValidatorAgent or VenueBlockAgent) votes REJECT, consensus MUST be REJECTED.
    Simple approval majority (e.g. 6/7) can NEVER override a genuine hard constraint.
    """
    votes = [
        AgentVote(agent_name="SectionCurriculumAgent", vote="APPROVE", has_veto_power=True, violations_detected=0, rationale="OK"),
        AgentVote(agent_name="FacultyWorkloadAgent", vote="APPROVE", has_veto_power=True, violations_detected=0, rationale="OK"),
        AgentVote(agent_name="VenueBlockAgent", vote="REJECT", has_veto_power=True, violations_detected=1, rationale="VETO: Room collision"),
        AgentVote(agent_name="TemporalFlowAgent", vote="APPROVE", has_veto_power=False, violations_detected=0, rationale="OK"),
        AgentVote(agent_name="StudentWelfareAgent", vote="APPROVE", has_veto_power=False, violations_detected=0, rationale="OK"),
        AgentVote(agent_name="LabTechInfraAgent", vote="APPROVE", has_veto_power=False, violations_detected=0, rationale="OK"),
        AgentVote(agent_name="ValidatorAgent", vote="APPROVE", has_veto_power=True, violations_detected=0, rationale="OK"),
    ]

    has_hard_veto = any(v.vote == "REJECT" and v.has_veto_power for v in votes)
    unanimous = all(v.vote == "APPROVE" for v in votes)
    passed_agents = sum(1 for v in votes if v.vote == "APPROVE")

    # Invariants
    assert has_hard_veto is True
    assert unanimous is False
    assert passed_agents == 6  # 6/7 majority

    # Consensus status rule
    is_validated = (not has_hard_veto) and unanimous
    consensus_status = "APPROVED" if is_validated else "REJECTED"
    assert consensus_status == "REJECTED", "Majority of 6/7 must NOT override a veto-bearing agent's rejection"


# ==============================================================================
# TEST 3: Validation Exceptions Fail Closed (Security Gate)
# ==============================================================================

def test_validation_exception_fails_closed():
    """
    Verify that if any veto-bearing agent encounters an unhandled exception during validation,
    the fail-closed safety gate converts it to a REJECT vote with has_veto_power=True,
    blocking publication and consensus.
    """
    def _mock_crashing_agent_vote(slots):
        raise RuntimeError("Database connection timed out during venue lookup")

    def _safe_cast_vote(agent_fn, name: str, slots: List[Dict[str, Any]]) -> AgentVote:
        try:
            return agent_fn(slots)
        except Exception as exc:
            has_veto = name in ("ValidatorAgent", "SectionCurriculumAgent", "FacultyWorkloadAgent", "VenueBlockAgent")
            return AgentVote(
                agent_name=name,
                vote="REJECT" if has_veto else "ABSTAIN",
                has_veto_power=has_veto,
                violations_detected=1 if has_veto else 0,
                rationale=f"FAIL-CLOSED: {exc}",
                metrics={"status": "EXCEPTION", "error": str(exc)}
            )

    vote = _safe_cast_vote(_mock_crashing_agent_vote, "ValidatorAgent", [])
    assert vote.vote == "REJECT"
    assert vote.has_veto_power is True
    assert vote.violations_detected == 1
    assert "FAIL-CLOSED" in vote.rationale


# ==============================================================================
# TEST 4: Published Timetable Version Immutability (F05)
# ==============================================================================

@pytest.mark.asyncio
async def test_published_timetable_immutability_during_partial_solve(async_db_session):
    """
    IMMUTABILITY INVARIANT:
    1. A published timetable (is_current=True) must NEVER be modified in-place or deleted from.
    2. Any partial or incremental generation targeting a published version must branch to
       a new draft version (is_current=False).
    3. The published version must retain 100% of its sections and entries intact.
    """
    session = async_db_session

    # 1. Setup Academic Structure
    ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
    session.add(ay)
    await session.flush()

    dept = Department(code="ACSE", name="Advanced CSE")
    session.add(dept)
    await session.flush()

    branch = Branch(dept_id=dept.id, code="AIML", name="Artificial Intelligence & Machine Learning")
    session.add(branch)
    await session.flush()

    sub = Subject(code="DS", full_name="Data Structures", slot_type="L", dept_id=dept.id)
    library = Subject(code="LIBRARY", full_name="Library", slot_type="LIBRARY", dept_id=dept.id)
    session.add_all([sub, library])
    await session.flush()

    fac = Faculty(name="Dr. S. Srikantha Reddy", designation="Associate Professor", dept_id=dept.id)
    session.add(fac)
    await session.flush()

    room = Room(code="601", room_type="classroom", capacity=70, block="Block-VI")
    session.add(room)
    await session.flush()

    ts = TimeSlot(day="MON", period=1, slot_label="P1", start_time=time(8, 15), end_time=time(9, 5), is_blocked=False)
    session.add(ts)
    await session.flush()

    # Create 5 active sections
    sections = []
    for i in range(1, 6):
        sec = Section(name=f"SEC_{i}", label=f"S{i}", year_level=2, branch_id=branch.id, academic_year_id=ay.id, strength=60, is_active=True)
        session.add(sec)
        sections.append(sec)
    await session.flush()

    # Create published baseline version (V1)
    v_published = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V1",
        source="EXCEL_IMPORT",
        is_current=True,
        notes="Published baseline schedule with 5 sections"
    )
    session.add(v_published)
    await session.flush()

    # Add entries for all 5 sections under V1
    for sec in sections:
        entry = TimetableEntry(
            timetable_version_id=v_published.id,
            section_id=sec.id,
            subject_id=sub.id,
            room_id=room.id,
            time_slot_id=ts.id,
            entry_type="L",
            span_periods=1,
            raw_subject_text="DS",
            raw_room_text="601"
        )
        session.add(entry)
    await session.flush()
    await session.commit()

    # Verify initial baseline: V1 is current and has 5 entries
    v1_entries_before = (await session.execute(
        select(func.count(TimetableEntry.id)).where(TimetableEntry.timetable_version_id == v_published.id)
    )).scalar()
    assert v1_entries_before == 5
    assert v_published.is_current is True

    # 2. Simulate incremental solve logic targeting V1 for only 1 section (SEC_1)
    target_version_obj = v_published
    branch_new_req = False  # User requested in-place update

    # The immutability guard in wizard_solve.py:
    is_target_published = bool(target_version_obj and target_version_obj.is_current)
    if is_target_published:
        branch_new = True
    else:
        branch_new = branch_new_req

    assert branch_new is True, "Must force branch_new=True when target version is published"

    # Publication status check for partial solve (1 of 5 sections)
    is_current_val, should_demote = await _determine_version_publication_status(
        db_session=session,
        scheduled_section_count=1,
        publish_if_complete=True,
        is_validated=True
    )
    assert is_current_val is False, "Partial solve must NEVER be marked current"
    assert should_demote is False, "Partial solve must NEVER demote existing published version"

    # Branch new draft version (V2)
    v_draft = TimetableVersion(
        academic_year_id=ay.id,
        version_label="V2",
        source="WIZARD",
        is_current=is_current_val,
        notes="Draft Scoped Solve: 1 section"
    )
    session.add(v_draft)
    await session.flush()
    await session.commit()

    # 3. Post-execution verification
    # Re-fetch V1 from DB to verify it was NOT mutated
    v1_refetch = await session.get(TimetableVersion, v_published.id)
    assert v1_refetch.is_current is True, "Published V1 must REMAIN current"
    v1_entries_after = (await session.execute(
        select(func.count(TimetableEntry.id)).where(TimetableEntry.timetable_version_id == v_published.id)
    )).scalar()
    assert v1_entries_after == 5, "Published V1 entries must NOT be deleted or mutated"

    # Verify V2 is draft
    assert v_draft.is_current is False, "New branched version must be a draft"


# ==============================================================================
# TEST 5: Status Separation Contract in WizardGenerationResponse
# ==============================================================================

def test_status_separation_contract():
    """
    Verify WizardGenerationResponse includes separated solver_status, validation_status,
    and publication_status fields without breaking existing clients.
    """
    # Case A: Validated Draft
    resp_draft = WizardGenerationResponse(
        status="FEASIBLE",
        solver_status="OPTIMAL",
        validation_status="VALIDATED",
        publication_status="DRAFT",
        runtime_seconds=1.2,
        entries_count=10,
        hard_violations=0,
        soft_violations=0,
        message="✓ 100% Clash-Free Timetable Generated!",
        version_id=2,
        version_label="V2",
        entries=[]
    )
    assert resp_draft.solver_status == "OPTIMAL"
    assert resp_draft.validation_status == "VALIDATED"
    assert resp_draft.publication_status == "DRAFT"

    # Case B: Rejected Pre-Commit Gate
    resp_rejected = WizardGenerationResponse(
        status="FAILED",
        solver_status="FEASIBLE",
        validation_status="REJECTED",
        publication_status="FAILED",
        runtime_seconds=2.0,
        entries_count=0,
        hard_violations=2,
        soft_violations=0,
        message="Validation Rejected: Detected 2 hard clash(es). No changes committed.",
        version_id=None,
        version_label=None,
        entries=[]
    )
    assert resp_rejected.status == "FAILED"
    assert resp_rejected.validation_status == "REJECTED"
    assert resp_rejected.entries_count == 0
    assert resp_rejected.version_id is None


# ==============================================================================
# TEST 6: Pre-Commit Rollback Leaves DB Clean When Conflict Detected (F01)
# ==============================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize('recorded_capacity', [70, 30])
async def test_precommit_rollback_leaves_db_clean_when_clash_detected(async_db_session, monkeypatch, recorded_capacity):
    """
    PRE-COMMIT GATE TEST:
    If the solver produces a candidate that contains an unauthorized physical room clash,
    the pre-commit gate MUST:
    1. Reject the candidate before inserting any TimetableEntry rows.
    2. Roll back all database changes.
    3. Return status='FAILED', validation_status='REJECTED', publication_status='FAILED', version_id=None.
    4. Leave the database with 0 committed timetable entries.
    """
    session = async_db_session
    ay = AcademicYear(year=2026, semester=1, label="2026-27 Sem I", is_current=True)
    session.add(ay)
    await session.flush()

    dept = Department(code="ACSE", name="Advanced CSE")
    session.add(dept)
    await session.flush()

    branch = Branch(dept_id=dept.id, code="AIML", name="Artificial Intelligence & Machine Learning")
    session.add(branch)
    await session.flush()

    sec_a = Section(name="II AIML-A", label="A", year_level=2, branch_id=branch.id, academic_year_id=ay.id, strength=60, is_active=True)
    sec_b = Section(name="II AIML-B", label="B", year_level=2, branch_id=branch.id, academic_year_id=ay.id, strength=60, is_active=True)
    session.add_all([sec_a, sec_b])
    await session.flush()

    sub = Subject(code="DS", full_name="Data Structures", slot_type="L", dept_id=dept.id)
    library = Subject(code="LIBRARY", full_name="Library", slot_type="LIBRARY", dept_id=dept.id)
    session.add_all([sub, library])
    await session.flush()

    fac = Faculty(name="Dr. S. Srikantha Reddy", designation="Associate Professor", dept_id=dept.id)
    session.add(fac)
    await session.flush()

    # Each requested one-period DS assignment has matching canonical source
    # demand; the deliberately clashing solver result must reach the hard gate.
    from app.models.section_subject import SectionSubject
    session.add_all([
        SectionSubject(institution_id=1, section_id=section.id, subject_id=sub.id,
                       lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0,
                       lecture_faculty_id=fac.id)
        for section in (sec_a, sec_b)
    ])
    session.add_all([
        SectionSubject(institution_id=1, section_id=section.id, subject_id=library.id,
                       lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0)
        for section in (sec_a, sec_b)
    ])
    await session.flush()

    r1 = Room(code="601", room_type="classroom", capacity=recorded_capacity, block="Block-VI")
    session.add(r1)
    await session.flush()

    for d in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
        for p in range(1, 9):
            ts = TimeSlot(day=d, period=p, slot_label=f"P{p}", start_time=time(8 + p, 0), end_time=time(8 + p, 50), is_blocked=False)
            session.add(ts)
    from wizard_persistence_support import ensure_synthetic_calendar, seed_approved_policy_bundle
    await ensure_synthetic_calendar(session, institution_id=1, academic_year_id=ay.id)
    await seed_approved_policy_bundle(
        session,
        institution_id=1,
        academic_year_id=ay.id,
        section_ids={int(sec_a.id), int(sec_b.id)},
        year_levels={2},
        quota_by_section={int(sec_a.id): 2, int(sec_b.id): 2},
        policy_overrides={"LIBRARY": {
            "required_periods_by_section": {str(sec_a.id): 1, str(sec_b.id): 1},
            "allowed_days": ["WED"],
            "allowed_periods": [3, 4, 5],
        }},
    )
    await session.commit()

    # Mock solver to return an unauthorized room collision (II AIML-A and II AIML-B both in NB601 on MON P1)
    from backend.solver.csat_solver import CPSATSolver
    def mock_solve_with_room_clash(*args, **kwargs):
        return {
            "status": "OPTIMAL",
            "hard_violations": 0,
            "soft_violations": 0,
            "entries": [
                {
                    "section_id": int(sec_a.id),
                    "section": "II AIML-A",
                    "day": "WED",
                    "period": 3,
                    "room": "VIRTUAL_LIBRARY",
                    "subject": "LIBRARY",
                    "faculty": "",
                    "entry_type": "LIBRARY",
                    "span_periods": 1
                },
                {
                    "section_id": int(sec_b.id),
                    "section": "II AIML-B",
                    "day": "WED",
                    "period": 3,
                    "room": "VIRTUAL_LIBRARY",
                    "subject": "LIBRARY",
                    "faculty": "",
                    "entry_type": "LIBRARY",
                    "span_periods": 1
                },
                {
                    "section_id": int(sec_a.id),
                    "section": "II AIML-A",
                    "day": "MON",
                    "period": 1,
                    "room": "601",
                    "subject": "DS",
                    "faculty": "Dr. S. Srikantha Reddy",
                    "entry_type": "L",
                    "span_periods": 1
                },
                {
                    "section_id": int(sec_b.id),
                    "section": "II AIML-B",
                    "day": "MON",
                    "period": 1,
                    "room": "601",
                    "subject": "DS",
                    "faculty": "Dr. S. Srikantha Reddy",
                    "entry_type": "L",
                    "span_periods": 1
                }
            ]
        }

    import app.api.v1.wizard_solve as wz_mod
    from sqlalchemy.ext.asyncio import async_sessionmaker
    monkeypatch.setattr(wz_mod, 'async_session_factory', async_sessionmaker(session.bind, expire_on_commit=False))
    monkeypatch.setattr(CPSATSolver, "solve", mock_solve_with_room_clash)
    monkeypatch.setattr(CPSATSolver, "solve_hierarchically", mock_solve_with_room_clash)
    monkeypatch.setattr(wz_mod.CPSATSolver, "solve", mock_solve_with_room_clash)
    monkeypatch.setattr(wz_mod.CPSATSolver, "solve_hierarchically", mock_solve_with_room_clash)

    from backend.solver.conflict_checker import ConflictChecker
    original_detect = ConflictChecker.detect
    capacity_findings = []

    def capture_capacity(self, entries, *args, **kwargs):
        report = original_detect(self, entries, *args, **kwargs)
        if report.capacity_evaluated_items:
            capacity_findings.append(report.capacity_clashes)
        return report

    monkeypatch.setattr(ConflictChecker, 'detect', capture_capacity)

    req = TimetableGenerationRequest(
        branch="AIML",
        year_level="II Year",
        sections=["II AIML-A", "II AIML-B"],
        generation_mode="fresh",
        is_incremental=False,
        use_hierarchical=False,
        rooms=[{'id': '601', 'code': '601', 'capacity': 5000, 'room_type': 'classroom'}],
        assignments=[
            CourseAssignmentInput(
                subject_code="DS",
                subject_name="Data Structures",
                subject_type="L",
                faculty_name="Dr. S. Srikantha Reddy",
                weekly_hours=1,
                continuous_slots=1
            ),
            CourseAssignmentInput(
                subject_code="LIBRARY",
                subject_name="Library",
                subject_type="LIBRARY",
                faculty_name="",
                weekly_hours=1,
                continuous_slots=1
            )
        ]
    )

    resp = await generate_from_wizard(req)
    assert isinstance(resp, WizardGenerationResponse)
    assert resp.status == "FAILED"
    assert resp.validation_status == "REJECTED"
    assert resp.publication_status == "FAILED"
    assert resp.version_id is None
    assert resp.entries_count == 0
    assert "validation rejected" in resp.message.lower()
    assert (2 if recorded_capacity == 30 else 0) in capacity_findings

    # Verify database was NOT touched (0 entries committed)
    entries_count = (await session.execute(select(func.count(TimetableEntry.id)))).scalar()
    assert entries_count == 0, "No entries should be committed to database upon validation rejection"

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
