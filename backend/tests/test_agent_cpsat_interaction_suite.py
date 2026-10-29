import pytest
import asyncio
from ortools.sat.python import cp_model

from backend.solver.conflict_explainer import SolverConflictExplainer
from backend.solver.reified_relaxation import ReifiedRelaxationManager
from backend.app.services.conflict_priority_ranker import ConflictPriorityRanker
from backend.app.services.agent_lns_negotiator import AgentNegotiatedLNS
from backend.app.services.multi_agent_scheduler import (
    AgentCritique,
    SectionCurriculumAgent,
    FacultyWorkloadAgent,
    VenueBlockAgent,
    TemporalFlowAgent,
    StudentWelfareAgent,
    LabTechInfraAgent,
    ValidatorAgent,
)
from backend.solver.csat_solver import CPSATSolver


def test_conflict_explainer_extracts_infeasibility_core():
    """Verify SolverConflictExplainer identifies the minimal unsatisfiable subset of assumptions."""
    model = cp_model.CpModel()
    
    # Create variables
    x = model.new_int_var(0, 10, "x")
    
    # Create contradicting constraints
    lit1 = model.new_bool_var("lit_x_ge_8")
    model.add(x >= 8).OnlyEnforceIf(lit1)
    
    lit2 = model.new_bool_var("lit_x_le_3")
    model.add(x <= 3).OnlyEnforceIf(lit2)
    
    lit3 = model.new_bool_var("lit_x_ge_0")
    model.add(x >= 0).OnlyEnforceIf(lit3)
    
    descriptions = {
        lit1.Index(): "Constraint: x must be >= 8",
        lit2.Index(): "Constraint: x must be <= 3",
        lit3.Index(): "Constraint: x must be >= 0",
    }
    
    explanations = SolverConflictExplainer.diagnose_infeasibility(
        model=model,
        assumption_literals=[lit1, lit2, lit3],
        literal_descriptions=descriptions
    )
    
    assert len(explanations) >= 2
    joined = " ".join(explanations)
    assert "x must be >= 8" in joined
    assert "x must be <= 3" in joined
    
    critique = SolverConflictExplainer.format_conflict_critique(explanations)
    assert critique["severity"] == "HARD_VETO"
    assert "Mathematical Infeasibility Core" in critique["message"]


def test_conflict_explainer_feasible_model():
    """Verify SolverConflictExplainer gracefully reports feasible or non-infeasible models."""
    model = cp_model.CpModel()
    x = model.new_int_var(0, 10, "x")
    lit = model.new_bool_var("lit_feasible")
    model.add(x == 5).OnlyEnforceIf(lit)
    
    explanations = SolverConflictExplainer.diagnose_infeasibility(
        model=model,
        assumption_literals=[lit],
        literal_descriptions={lit.Index(): "x == 5"}
    )
    assert any("feasible or optimal" in exp for exp in explanations)


def test_conflict_priority_ranker_4_tier_hierarchy():
    """Verify ConflictPriorityRanker correctly sorts critiques by structural bottleneck severity."""
    critique_room = AgentCritique(
        agent_name="VenueBlockAgent",
        rule_id="HC-01_ROOM_CLASH",
        severity="HARD_VETO",
        message="Room NB607 double-booked at Monday Period 3"
    )
    critique_faculty = AgentCritique(
        agent_name="FacultyWorkloadAgent",
        rule_id="HC-02_FACULTY_DOUBLE_BOOK",
        severity="HARD_VETO",
        message="Dr. Radhika double-booked"
    )
    critique_minors = AgentCritique(
        agent_name="SectionCurriculumAgent",
        rule_id="HC-09_MINORS_HONORS",
        severity="HARD_VETO",
        message="Minors slot violated"
    )
    critique_break = AgentCritique(
        agent_name="TemporalFlowAgent",
        rule_id="HC-07_BREAK_PROTECTION",
        severity="HARD_VETO",
        message="Lab session crosses lunch"
    )
    critique_quota = AgentCritique(
        agent_name="SectionCurriculumAgent",
        rule_id="SECTION_QUOTA",
        severity="HARD_VETO",
        message="Section II CSBS has 35 slots instead of 36"
    )
    
    vetoes = [critique_quota, critique_break, critique_minors, critique_room, critique_faculty]
    ranked = ConflictPriorityRanker.rank_critiques(vetoes)
    
    # Expected ordering: Room (1000) > Faculty (900) > Minors (700) > Break (500) > Quota (200)
    assert ranked[0].rule_id == "HC-01_ROOM_CLASH"
    assert ranked[1].rule_id == "HC-02_FACULTY_DOUBLE_BOOK"
    assert ranked[2].rule_id == "HC-09_MINORS_HONORS"
    assert ranked[3].rule_id == "HC-07_BREAK_PROTECTION"
    assert ranked[4].rule_id == "SECTION_QUOTA"
    
    root = ConflictPriorityRanker.select_root_bottleneck(vetoes)
    assert root is not None
    assert root.rule_id == "HC-01_ROOM_CLASH"


def test_agent_negotiated_lns_neighborhood():
    """Verify AgentNegotiatedLNS expands neighborhood across room and faculty competitors and bounds blast radius."""
    entries = [
        {"id": "slot_1", "day": "MON", "period": 3, "room": "NB607", "faculty": "Dr. Sailaja", "section": "II-CSBS"},
        {"id": "slot_2", "day": "MON", "period": 4, "room": "NB607", "faculty": "Dr. Reddy", "section": "II-DS-A"},
        {"id": "slot_3", "day": "MON", "period": 2, "room": "NB608", "faculty": "Dr. Sailaja", "section": "III-AI-A"},
        {"id": "slot_4", "day": "MON", "period": 5, "room": "NB607", "faculty": "Dr. Kumar", "section": "IV-CS-A"},
        {"id": "slot_5", "day": "TUE", "period": 3, "room": "NB607", "faculty": "Dr. Other", "section": "II-CSBS"},
        {"id": "slot_6", "day": "MON", "period": 1, "room": "NB607", "faculty": "Dr. Anand", "section": "II-CSBS"},
        {"id": "slot_7", "day": "MON", "period": 6, "room": "NB607", "faculty": "Dr. Priya", "section": "II-CSBS"},
    ]
    
    disrupted = entries[0]  # slot_1
    unfrozen = AgentNegotiatedLNS.negotiate_lns_neighborhood(
        disrupted_slot=disrupted,
        all_entries=entries,
        max_unfrozen=5
    )
    
    # Must contain the disrupted slot
    assert "slot_1" in unfrozen
    # Must contain room competitors on MON
    assert any(s in unfrozen for s in ("slot_2", "slot_4", "slot_6"))
    # Must contain faculty adjacent class on MON (slot_3 period 2)
    assert "slot_3" in unfrozen
    # Must NOT exceed upper bound of 5
    assert len(unfrozen) <= 5


def test_reified_relaxation_manager():
    """Verify ReifiedRelaxationManager enforces immutable physical invariants and weights relaxable constraints."""
    model = cp_model.CpModel()
    mgr = ReifiedRelaxationManager(model)
    
    # Physical invariants must NEVER be relaxed
    lit_hc01, relaxable_01 = mgr.add_reified_constraint("HC-01", "room_exclusivity", "Room exclusivity")
    assert lit_hc01 is None
    assert relaxable_01 is False
    assert mgr.is_immutable("HC-01") is True
    assert mgr.is_immutable("HC-07_BREAK_PROTECTION") is True
    
    # Relaxable constraints must receive indicator booleans and appropriate penalties
    lit_hc10, relaxable_10 = mgr.add_reified_constraint("HC-10", "sl_el_block", "4th year SL/EL")
    lit_hc05, relaxable_05 = mgr.add_reified_constraint("HC-05", "capacity_fit", "Room capacity 5% tolerance")
    
    assert lit_hc10 is not None
    assert relaxable_10 is True
    assert lit_hc05 is not None
    assert relaxable_05 is True
    
    # Verify penalty weighting hierarchy: Capacity (100,000) > SL/EL (10,000)
    assert mgr.get_penalty_weight("HC-05") > mgr.get_penalty_weight("HC-10")
    
    # Total penalty expression should exist and track both relaxable constraints
    penalty_expr = mgr.get_total_relaxation_penalty_expr()
    assert len(mgr.penalty_terms) == 2
    assert penalty_expr is not None


@pytest.mark.asyncio
async def test_asynchronous_concurrent_audits_and_consensus():
    """Verify SectionCurriculumAgent, FacultyWorkloadAgent, etc. can be audited concurrently."""
    sample_entries = [
        {"id": 1, "day": "MON", "period": 3, "room": "NB607", "faculty": "Dr. Rao", "section": "II CSBS", "subject": "DS", "course_type": "THEORY"},
        {"id": 2, "day": "MON", "period": 4, "room": "NB607", "faculty": "Dr. Kumar", "section": "II CSBS", "subject": "AI", "course_type": "THEORY"},
    ]
    
    # Run concurrent audits as in multi_agent_scheduler.py
    critiques = await asyncio.gather(
        asyncio.to_thread(SectionCurriculumAgent.audit, sample_entries),
        asyncio.to_thread(FacultyWorkloadAgent.audit, sample_entries),
        asyncio.to_thread(VenueBlockAgent.audit, sample_entries),
        asyncio.to_thread(TemporalFlowAgent.audit, sample_entries),
        asyncio.to_thread(StudentWelfareAgent.audit, sample_entries),
        asyncio.to_thread(LabTechInfraAgent.audit, sample_entries),
    )
    
    assert len(critiques) == 6
    for crit_list in critiques:
        assert isinstance(crit_list, list)

    # Run concurrent consensus voting
    votes = await asyncio.gather(
        asyncio.to_thread(SectionCurriculumAgent.cast_vote, sample_entries),
        asyncio.to_thread(FacultyWorkloadAgent.cast_vote, sample_entries),
        asyncio.to_thread(VenueBlockAgent.cast_vote, sample_entries),
        asyncio.to_thread(TemporalFlowAgent.cast_vote, sample_entries),
        asyncio.to_thread(StudentWelfareAgent.cast_vote, sample_entries),
        asyncio.to_thread(LabTechInfraAgent.cast_vote, sample_entries),
    )
    assert len(votes) == 6
    for v in votes:
        assert v.agent_name is not None
        assert v.vote in ("APPROVE", "REJECT")


def test_cpsat_solver_delegates_conflict_explainer_and_reification():
    """Verify CPSATSolver exposes diagnose_infeasibility and create_reification_manager."""
    model = cp_model.CpModel()
    mgr = CPSATSolver.create_reification_manager(model)
    assert mgr is not None
    assert isinstance(mgr, ReifiedRelaxationManager)
    
    # Test diagnosis call
    res = CPSATSolver.diagnose_infeasibility(model, [], {})
    assert isinstance(res, list)
