"""
backend/tests/test_math_and_data_structures_suite.py
Verification suite for Timetable_Mathematical_Formulations_And_Data_Structures_Optimization_Report.md

Tests:
1. Bron-Kerbosch Maximum Clique & DSatur Graph Coloring (graph_feasibility.py)
2. Logarithmic Interval Search Tree & Break Guard Verification (interval_tree.py)
3. Disjoint Set Union with Path Compression & Rank (dsu_cohorts.py)
4. Logic-Based Benders Decomposition (benders_decomposer.py)
5. Contiguous NumPy 2D uint16 Distance Matrix (campus_spatial_matrix.py)
6. Multi-Objective Augmented Chebyshev Scalarization (pareto_optimizer.py)
7. Shannon Entropy Schedule Dispersion Metric (constraints.py)
8. CP-SAT Symmetry-Breaking Room Constraints & Warm-Start Hints (csat_solver.py)
9. Preflight Graph-Theoretic UNSAT Detection (preflight_analyzer.py)
"""

import pytest
import math
from typing import List, Dict, Any

from backend.solver.graph_feasibility import TimetableConflictGraph
from backend.solver.interval_tree import IntervalTree, IntervalNode, DailyIntervalSchedule
from backend.solver.dsu_cohorts import DSUCohorts
from backend.solver.benders_decomposer import LBBDTimetableSolver
from backend.solver.campus_spatial_matrix import CampusSpatialMatrix, NumPyCampusSpatialMatrix
from backend.app.services.pareto_optimizer import ParetoOptimizer
from backend.solver.constraints import ConstraintRules
from backend.solver.csat_solver import CPSATSolver
from backend.app.services.preflight_analyzer import PreflightAnalyzer


# ============================================================================
# 1. Graph Feasibility, Bron-Kerbosch & DSatur Tests
# ============================================================================

def test_bron_kerbosch_max_clique_detection():
    """Validates that Bron-Kerbosch detects complete conflict subgraphs."""
    sections = [{"id": "SEC_1"}]
    section_subjects = [
        {"section_id": "SEC_1", "subject_id": "CS101", "total_slots_needed": 5, "faculty_name": "FAC_A"}
    ]
    graph = TimetableConflictGraph(sections, section_subjects, max_slots_per_week=48)
    max_clique = graph.find_maximum_clique()
    assert len(max_clique) == 5

    audit = graph.audit_feasibility()
    assert audit["is_feasible"] is True
    assert audit["max_clique_size"] == 5


def test_bron_kerbosch_provable_unsat_certificate():
    """Theorem 3.3: If omega(G) > 48, graph is provably UNSAT in < 5 ms."""
    sections = [{"id": "SEC_OVERLOAD"}]
    section_subjects = [
        {"section_id": "SEC_OVERLOAD", "subject_id": "MASSIVE", "total_slots_needed": 50, "faculty_name": "FAC_B"}
    ]
    graph = TimetableConflictGraph(sections, section_subjects, max_slots_per_week=48)
    audit = graph.audit_feasibility()
    assert audit["is_feasible"] is False
    assert audit["max_clique_size"] == 50
    assert audit["max_allowed_slots"] == 48
    assert audit["certificate"] == "PROVABLY_UNSAT"


def test_dsatur_graph_coloring_and_warm_start():
    """Validates DSatur heuristic coloring and warm-start variable hints."""
    sections = [{"id": "SEC_1"}, {"id": "SEC_2"}]
    section_subjects = [
        {"section_id": "SEC_1", "subject_id": "SUB1", "total_slots_needed": 3, "faculty_name": "FAC_SHARED"},
        {"section_id": "SEC_2", "subject_id": "SUB2", "total_slots_needed": 3, "faculty_name": "FAC_SHARED"}
    ]
    graph = TimetableConflictGraph(sections, section_subjects, max_slots_per_week=48)
    coloring = graph.dsatur_coloring()
    assert len(coloring) == 6
    colors = set(coloring.values())
    assert len(colors) >= 6

    time_slots = [{"id": f"T_{i}", "period": (i % 8) + 1, "day": "MON", "is_blocked": False} for i in range(10)]
    rooms = [{"id": "R101"}, {"id": "R102"}]
    hints = graph.generate_warm_start_hints(time_slots, rooms)
    assert len(hints) == 6
    assert all("time_slot_id" in h and "room_id" in h for h in hints)


# ============================================================================
# 2. Interval Tree & Break Guard Verification Tests
# ============================================================================

def test_interval_tree_insertion_and_overlap():
    """Validates O(log P) interval tree search and collision detection."""
    tree = IntervalTree()
    tree.insert(1, 2, {"subject": "LAB_1", "room": "AFTF-12"})
    tree.insert(3, 5, {"subject": "LAB_2", "room": "AFTF-13"})

    assert tree.size == 2
    assert tree.has_overlap(2, 3) is True
    assert tree.has_overlap(6, 8) is False

    overlaps = tree.find_all_overlapping(4, 4)
    assert len(overlaps) == 1
    assert overlaps[0][2]["subject"] == "LAB_2"


def test_interval_tree_break_crossing_validation():
    """Validates logarithmic morning break and lunch boundary crossing detection."""
    assert IntervalTree.crosses_morning_break(1, 3) is True
    assert IntervalTree.crosses_morning_break(1, 2) is False
    assert IntervalTree.crosses_morning_break(3, 5) is False

    assert IntervalTree.crosses_lunch_break(4, 6) is True
    assert IntervalTree.crosses_lunch_break(5, 7) is True
    assert IntervalTree.crosses_lunch_break(3, 5) is False
    assert IntervalTree.crosses_lunch_break(6, 8) is False

    valid, reason = IntervalTree.validate_continuous_span(3, 3)
    assert valid is True

    valid, reason = IntervalTree.validate_continuous_span(4, 3)
    assert valid is False
    assert "Lunch Interval" in reason or "lunch" in reason.lower()


def test_daily_interval_schedule():
    """Validates per-day entity booking tracking with interval trees."""
    sched = DailyIntervalSchedule("II-CSE-A")
    # Book P3-P4 on Monday
    success, reason = sched.book_span("MON", 3, 4, {"course": "LAB1"})
    assert success is True

    # Overlapping booking on same day (P4-P5 overlaps P3-P4 at period 4)
    success, reason = sched.book_span("MON", 4, 5, {"course": "LAB2"})
    assert success is False
    assert "Clash detected" in reason

    # Booking that crosses lunch break (P4-P6)
    success, reason = sched.book_span("TUE", 4, 6, {"course": "LAB3"})
    assert success is False
    assert "Lunch Interval" in reason or "lunch" in reason.lower()


# ============================================================================
# 3. Disjoint Set Union (DSU) Cohort Clustering Tests
# ============================================================================

def test_dsu_cohort_union_and_find():
    """Validates O(alpha(N)) DSU path compression and rank operations."""
    dsu = DSUCohorts(["II-CSBS", "II-DS-A", "II-DS-B", "III-AI", "III-ML"])
    assert dsu.connected("II-CSBS", "II-DS-A") is False

    dsu.union("II-CSBS", "II-DS-A", {"designated_room": "NB607"})
    assert dsu.connected("II-CSBS", "II-DS-A") is True

    dsu.union("II-DS-A", "II-DS-B")
    assert dsu.connected("II-CSBS", "II-DS-B") is True
    assert dsu.get_component_size("II-CSBS") == 3

    comps = dsu.get_components()
    assert len(comps) == 3


def test_dsu_official_combined_groups():
    """Validates grouping across official combined cross-branch groups."""
    dsu = DSUCohorts()
    official_pairs = [
        ("II CSBS", "II DS-A", "NB607"),
        ("III AI-A", "III AI-B", "NB614"),
        ("IV CSE-A", "IV CSE-B", "NB618")
    ]
    for sec1, sec2, room in official_pairs:
        dsu.union(sec1, sec2, {"room": room})

    assert dsu.connected("II CSBS", "II DS-A") is True
    assert dsu.connected("III AI-A", "III AI-B") is True
    assert dsu.connected("II CSBS", "III AI-A") is False


# ============================================================================
# 4. Logic-Based Benders Decomposition (LBBD) Tests
# ============================================================================

def test_benders_decomposer_solve():
    """Validates LBBD decoupling between temporal allocation and Hopcroft-Karp matching."""
    solver = LBBDTimetableSolver(timeout_seconds=10, max_benders_iterations=3)

    sections = [{"id": "SEC_1"}, {"id": "SEC_2"}]
    section_subjects = [
        {"section_id": "SEC_1", "subject_id": "SUB1", "total_slots_needed": 2, "subject_type": "L"},
        {"section_id": "SEC_2", "subject_id": "SUB2", "total_slots_needed": 2, "subject_type": "L"}
    ]
    rooms = [
        {"id": "R601", "code": "NB601", "room_type": "classroom", "capacity": 60},
        {"id": "R602", "code": "NB602", "room_type": "classroom", "capacity": 60}
    ]
    time_slots = [
        {"id": "TS1", "day": "MON", "period": 1, "is_blocked": False},
        {"id": "TS2", "day": "MON", "period": 2, "is_blocked": False},
        {"id": "TS3", "day": "TUE", "period": 1, "is_blocked": False},
        {"id": "TS4", "day": "TUE", "period": 2, "is_blocked": False},
    ]

    res = solver.solve(sections, section_subjects, rooms, time_slots)
    assert res["status"] in ("OPTIMAL", "FEASIBLE")
    assert len(res["entries"]) == 4
    assert all(e["room"] in ("NB601", "NB602") for e in res["entries"])


# ============================================================================
# 5. Contiguous NumPy 2D uint16 Distance Matrix Tests
# ============================================================================

def test_numpy_campus_spatial_matrix():
    """Validates flat contiguous uint16 distance matrix for L1 CPU cache performance."""
    from backend.solver.legacy_compat import legacy_policy_scope
    with legacy_policy_scope({"enable_legacy_vfstr_room_aliases": True}):
        np_matrix = NumPyCampusSpatialMatrix()
        assert np_matrix.matrix is not None
        assert np_matrix.matrix.dtype.name == "uint16"

        cost_same = np_matrix.get_cost("NB601", "NB602")
        assert cost_same == 0

        cost_diff = np_matrix.get_cost("NB601", "AFTF-12")
        assert cost_diff == 40

        assert np_matrix.get_cost("AFTF-12", "NB601") == 40


def test_campus_spatial_matrix_integration():
    """Validates CampusSpatialMatrix uses tenant-scoped transit costs with NumPy backend."""
    sm = CampusSpatialMatrix()
    sm._use_tenant_transit = True
    sm._transit_cost = {("NB", "AF"): 40, ("AF", "NB"): 40}
    assert NumPyCampusSpatialMatrix().matrix is not None
    assert sm.get_transit_cost("NB607", "AFTF-13") == 40
    assert sm.get_transit_cost("NB607", "NB614") == 0


# ============================================================================
# 6. Augmented Chebyshev Multi-Objective Scalarization Tests
# ============================================================================

def test_augmented_chebyshev_scalarization():
    """Validates Chebyshev scalarization on non-convex Pareto frontiers."""
    ideal_objs = {
        "faculty_fatigue_score": 100.0,
        "student_gap_score": 100.0,
        "campus_transit_score": 100.0,
        "afternoon_load_score": 100.0,
    }
    res_ideal = ParetoOptimizer.compute_augmented_chebyshev_scalarization(ideal_objs)
    assert res_ideal["chebyshev_metric"] == 0.0
    assert res_ideal["chebyshev_fitness"] == 100.0

    imbalanced_objs = {
        "faculty_fatigue_score": 60.0,
        "student_gap_score": 90.0,
        "campus_transit_score": 85.0,
        "afternoon_load_score": 80.0,
    }
    res_imb = ParetoOptimizer.compute_augmented_chebyshev_scalarization(imbalanced_objs)
    assert res_imb["chebyshev_metric"] > 0.0
    assert res_imb["chebyshev_fitness"] < 100.0
    assert res_imb["max_weighted_deviation"] == 0.10


def test_rank_candidates_chebyshev():
    """Validates ranking multiple timetable candidate solutions."""
    c1 = {"id": "cand_1", "objectives": {"faculty_fatigue_score": 95.0, "student_gap_score": 95.0, "campus_transit_score": 95.0, "afternoon_load_score": 95.0}}
    c2 = {"id": "cand_2", "objectives": {"faculty_fatigue_score": 70.0, "student_gap_score": 80.0, "campus_transit_score": 75.0, "afternoon_load_score": 70.0}}
    c3 = {"id": "cand_3", "objectives": {"faculty_fatigue_score": 85.0, "student_gap_score": 90.0, "campus_transit_score": 88.0, "afternoon_load_score": 86.0}}

    ranked = ParetoOptimizer.rank_candidates_chebyshev([c2, c1, c3])
    assert len(ranked) == 3
    assert ranked[0]["id"] == "cand_1"
    assert ranked[1]["id"] == "cand_3"
    assert ranked[2]["id"] == "cand_2"


# ============================================================================
# 7. Shannon Entropy Schedule Dispersion Metric Tests
# ============================================================================

def test_shannon_entropy_schedule_dispersion_uniform():
    """Validates perfect dispersion index E = 1.0 when lectures are spread across days."""
    slots = [
        {"section": "II-CSE-A", "subject": "DAA", "day": "MON"},
        {"section": "II-CSE-A", "subject": "DAA", "day": "WED"},
        {"section": "II-CSE-A", "subject": "DAA", "day": "FRI"},
    ]
    res = ConstraintRules.calculate_shannon_entropy_dispersion(slots)
    assert res["average_dispersion_index"] == 1.0
    assert res["is_well_dispersed"] is True
    assert res["crammed_subject_count"] == 0


def test_shannon_entropy_schedule_dispersion_crammed():
    """Validates that cramming 3 lectures into 1 day triggers E < 0.60 flag."""
    slots = [
        {"section": "II-CSE-A", "subject": "DAA", "day": "MON"},
        {"section": "II-CSE-A", "subject": "DAA", "day": "MON"},
        {"section": "II-CSE-A", "subject": "DAA", "day": "MON"},
    ]
    res = ConstraintRules.calculate_shannon_entropy_dispersion(slots)
    assert res["average_dispersion_index"] == 0.0
    assert res["is_well_dispersed"] is False
    assert res["crammed_subject_count"] == 1
    assert res["crammed_subjects"][0]["subject"] == "DAA"


# ============================================================================
# 8. CP-SAT Symmetry Breaking & Solver Tests
# ============================================================================

def test_cpsat_solver_with_symmetry_breaking(monkeypatch):
    """Validates that CP-SAT solver successfully schedules with symmetry-breaking room inequalities."""
    from backend.solver.legacy_compat import legacy_policy_scope
    # ConstraintRules.canonical_room_code also reads the process flag.
    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false")
    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false")
    with legacy_policy_scope({"enable_legacy_vfstr_room_aliases": False, "enable_legacy_vfstr_subject_aliases": False}):
        solver = CPSATSolver()
        sections = [{"id": "SEC_A", "name": "II CSE A", "student_count": 60}]
        section_subjects = [
            {"section_id": "SEC_A", "subject_id": "MATH", "subject_code": "MATH", "total_slots_needed": 2, "subject_type": "L", "faculty_name": "DR. SMITH"}
        ]
        rooms = [
            {"id": "R611", "code": "NB611", "room_type": "classroom", "building": "NB", "capacity": 60},
            {"id": "R612", "code": "NB612", "room_type": "classroom", "building": "NB", "capacity": 60},
        ]
        time_slots = [
            {"id": "TS1", "day": "MON", "period": 3, "is_blocked": False},
            {"id": "TS2", "day": "TUE", "period": 3, "is_blocked": False},
        ]

        res = solver.solve(sections, section_subjects, rooms, time_slots)
        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        assert len(res["entries"]) == 2
        assert all(e["room"] in ("NB611", "NB612") for e in res["entries"])


# ============================================================================
# 9. Preflight Graph-Theoretic Feasibility Tests
# ============================================================================

def test_preflight_analyzer_graph_feasibility():
    """Validates PreflightAnalyzer integration of Bron-Kerbosch and DSatur bounds."""
    sections = [{"id": "SEC_A"}]
    section_subjects = [
        {"section_id": "SEC_A", "subject_id": "COURSE_1", "total_slots_needed": 3, "faculty_name": "FAC_1"}
    ]
    rooms = [{"id": "R1", "room_type": "classroom", "capacity": 60}]
    time_slots = [{"id": f"T{i}", "period": 3, "is_blocked": False} for i in range(10)]

    res = PreflightAnalyzer.analyze_request(sections, section_subjects, rooms, time_slots)
    assert "graph_feasibility" in res
    assert res["graph_feasibility"]["is_feasible"] is True
    assert res["graph_feasibility"]["max_clique_size"] == 3


def test_preflight_graph_does_not_invent_sessions_for_explicit_zero_demand():
    sections = [{"id": 1, "name": "I CSE A", "year_level": 1}]
    section_subjects = [
        {"section_id": 1, "subject_id": 10, "total_slots_needed": 0, "faculty_name": "FAC_1"},
        {"section_id": 1, "subject_id": 11, "total_slots_needed": 1, "faculty_name": "FAC_2"},
    ]
    rooms = [
        {"id": "R1", "room_type": "classroom", "capacity": 60},
        {"id": "R2", "room_type": "classroom", "capacity": 60},
    ]
    time_slots = [{"id": "M1", "day": "MON", "period": 1, "is_blocked": False}]

    report = PreflightAnalyzer.analyze_request(sections, section_subjects, rooms, time_slots)

    assert report["is_feasible"] is True
    assert report["graph_feasibility"]["is_feasible"] is True
    assert report["graph_feasibility"]["max_clique_size"] == 1
    assert not any(item["type"] == "GRAPH_CLIQUE_UNSAT" for item in report["bottlenecks"])

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
