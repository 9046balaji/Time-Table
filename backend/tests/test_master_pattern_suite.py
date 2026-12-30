"""
backend/tests/test_master_pattern_suite.py

Comprehensive test suite verifying ALL empirical patterns, institutional constraints,
and architectural formulations extracted from VFSTR_Timetable_Master_Pattern_Report.md:

1. The 11 Normalized Faculty Cadres & Prescribed Limits (Section 1.1)
2. Administrative Duty Workload Relief: W_prescribed = W_base - R_admin (Section 1.2)
3. Multi-Faculty Lab Staffing Ratios (<= 25:1) (Section 2.5, HC-02, SC-09)
4. Faculty Course Preference Satisfaction (SC-02) (Section 2.6)
5. Faculty Daily Limits & Consecutive Teaching Caps (SC-03, SC-04) (Section 3.1)
6. The 26 Cross-Section Combined Class Directives (Section 4.4, HC-13)
7. Campus Floor Clustering & Transit Penalties (Section 5.2, SC-06)
8. Section Home Room / Venue Anchoring (Section 5.3, SC-05)
9. Student Schedule Compactness & Idle Gap Minimization (Section 9.2, SC-10)
10. End-to-End CP-SAT Solver Optimization with Master Pattern Objectives
"""

import pytest
from typing import Dict, List, Any

from backend.solver.constraints import ConstraintRules
from backend.solver.combined_cohorts import (
    OFFICIAL_COMBINED_COHORT_DIRECTIVES,
    SECTION_ANCHOR_ROOMS,
    get_official_combined_groups,
    get_section_anchor_room,
)
from backend.solver.campus_spatial_matrix import CampusSpatialMatrix
from backend.solver.csat_solver import CPSATSolver, SolverConfig


# ===========================================================================
# 1. The 11 Normalized Faculty Cadres & Workload Limits (Section 1.1 & 1.2)
# ===========================================================================

class TestCadreWorkloadAndRelief:
    """Verifies the 11 normalized cadres and W_prescribed = W_base - R_admin formula."""

    def test_all_11_cadres_exist(self):
        limits = ConstraintRules.FACULTY_CADRE_PRESCRIBED_LIMITS
        expected_cadres = [
            "DEAN", "ERA", "HOD", "ACADEMIC_LEAD", "ASSOC_PROF",
            "ASST_PROF_SR_ADMIN", "ASST_PROF_SR", "ASST_PROF",
            "CONTRACT", "TEACHING_ASSOCIATE", "TA"
        ]
        for c in expected_cadres:
            assert c in limits, f"Cadre {c} must exist in FACULTY_CADRE_PRESCRIBED_LIMITS"

    def test_cadre_prescribed_hour_ranges(self):
        # Dean / Top Leadership: 4-6 h/wk
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Dean R&D")
        assert (p_min, p_max) == (4, 6)
        assert abs_max == 8

        # ERA (Evaluator/Research): 6-8 h/wk
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("ERA")
        assert (p_min, p_max) == (6, 8)

        # HoD: 8-10 h/wk
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Head of Department")
        assert (p_min, p_max) == (8, 10)
        assert abs_max == 18  # Bleed reality up to 18h

        # Academic Lead: 12-14 h/wk
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Academic Lead (CAP)")
        assert (p_min, p_max) == (12, 14)

        # Associate Professor: 12-14 h/wk
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Associate Professor")
        assert (p_min, p_max) == (12, 14)

        # Asst Prof Sr Admin: 14-16 h/wk
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Asst. Prof. Senior Admin")
        assert (p_min, p_max) == (14, 16)

        # Asst Prof Sr Regular: 16-18 h/wk
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Asst. Prof. Senior Regular")
        assert (p_min, p_max) == (16, 18)

        # Assistant Professor Regular: 16-18 h/wk, max 24h
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Assistant Professor")
        assert (p_min, p_max) == (16, 18)
        assert abs_max == 24

        # Contract Faculty: 16-18 h/wk, overloaded max up to 26h
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Asst. Prof. (Contract)")
        assert (p_min, p_max) == (16, 18)
        assert abs_max == 26

        # Teaching Associate: 16-18 h/wk, max 22h
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Teaching Associate")
        assert (p_min, p_max) == (16, 18)
        assert abs_max == 22

        # TA / Programmer: 18-20 h/wk, max 31h
        p_min, p_max, abs_max = ConstraintRules.get_cadre_workload_bounds("Teaching Assistant")
        assert (p_min, p_max) == (18, 20)
        assert abs_max == 31

    def test_administrative_duty_relief_formulation(self):
        """W_prescribed = W_base - R_admin (Base = 16h)."""
        # Dean: R_admin = 12h -> Prescribed max = 16 - 12 = 4h
        p_min, p_max, _ = ConstraintRules.get_cadre_workload_bounds("Assistant Professor", admin_role="DEAN")
        assert p_max == 4

        # HoD: R_admin = 8h -> Prescribed max = 16 - 8 = 8h
        p_min, p_max, _ = ConstraintRules.get_cadre_workload_bounds("Assistant Professor", admin_role="HOD")
        assert p_max == 8

        # Academic Lead: R_admin = 4h -> Prescribed max = 16 - 4 = 12h
        p_min, p_max, _ = ConstraintRules.get_cadre_workload_bounds("Assistant Professor", admin_role="ACADEMIC_LEAD")
        assert p_max == 12

        # Deputy HoD / BoS member: R_admin = 2h -> Prescribed max = 16 - 2 = 14h
        p_min, p_max, _ = ConstraintRules.get_cadre_workload_bounds("Assistant Professor", admin_role="DEPUTY_HOD")
        assert p_max == 14

    def test_check_faculty_cadre_workload_audit(self):
        # Normal compliant regular faculty (17h in 16-18h)
        audit = ConstraintRules.check_faculty_cadre_workload("Dr. Rao", 17, cadre="ASST_PROF")
        assert audit["is_within_prescribed"] is True
        assert audit["is_overloaded"] is False
        assert audit["overload_hours"] == 0

        # Overloaded Contract Faculty (22h > 18h prescribed, but <= 26h absolute)
        audit = ConstraintRules.check_faculty_cadre_workload("Mr. Kumar", 22, cadre="CONTRACT")
        assert audit["is_within_prescribed"] is False
        assert audit["is_overloaded"] is True
        assert audit["is_severely_overloaded"] is False
        assert audit["overload_hours"] == 4

        # Severely Overloaded Contract Faculty (> 26h)
        audit = ConstraintRules.check_faculty_cadre_workload("Mr. Kumar", 28, cadre="CONTRACT")
        assert audit["is_severely_overloaded"] is True

        # Underloaded HoD (< 8h)
        audit = ConstraintRules.check_faculty_cadre_workload("Dr. Head", 6, cadre="HOD")
        assert audit["is_underloaded"] is True


# ===========================================================================
# 2. Lab Co-Teaching Staffing Ratio (Section 2.5, HC-02, SC-09)
# ===========================================================================

class TestLabCoTeachingRatio:
    """Verifies that multi-faculty lab sessions maintain <= 25:1 student:teacher ratio."""

    def test_single_faculty_overloaded_lab_fails(self):
        # 60 students with only 1 instructor: ratio 60:1 > 25:1
        assert ConstraintRules.check_lab_instructor_ratio(60, 1, max_ratio=25) is False

    def test_two_faculty_borderline_lab(self):
        # 60 students with 2 instructors: ratio 30:1 > 25:1
        assert ConstraintRules.check_lab_instructor_ratio(60, 2, max_ratio=25) is False
        # 50 students with 2 instructors: ratio 25:1 <= 25:1
        assert ConstraintRules.check_lab_instructor_ratio(50, 2, max_ratio=25) is True

    def test_three_faculty_compliant_lab(self):
        # 72 students with 3 instructors (1 lead + 2 TAs): ratio 24:1 <= 25:1
        assert ConstraintRules.check_lab_instructor_ratio(72, 3, max_ratio=25) is True
        # 60 students with 3 instructors: ratio 20:1 <= 25:1
        assert ConstraintRules.check_lab_instructor_ratio(60, 3, max_ratio=25) is True


# ===========================================================================
# 3. Faculty Course Preference Satisfaction (Section 2.6, SC-02)
# ===========================================================================

class TestFacultyPreferenceSatisfaction:
    """Verifies scoring of faculty subject preferences (Theory-1 to Theory-5)."""

    def test_top_choice_yields_highest_score(self):
        prefs = ["Data Structures", "Database Management Systems", "Operating Systems", "Python", "Cloud"]
        # Top choice (Theory-1) gives 30 points
        score1 = ConstraintRules.calculate_faculty_preference_score("Data Structures", prefs)
        assert score1 == 30

        # Second choice (Theory-2) gives 25 points
        score2 = ConstraintRules.calculate_faculty_preference_score("Database Management Systems", prefs)
        assert score2 == 25

        # Third choice gives 20 points
        score3 = ConstraintRules.calculate_faculty_preference_score("Operating Systems", prefs)
        assert score3 == 20

        # Fourth choice gives 15 points
        score4 = ConstraintRules.calculate_faculty_preference_score("Python", prefs)
        assert score4 == 15

        # Fifth choice gives 10 points
        score5 = ConstraintRules.calculate_faculty_preference_score("Cloud", prefs)
        assert score5 == 10

        # Unranked course gives 0 points
        score_unranked = ConstraintRules.calculate_faculty_preference_score("Biomedical Engineering", prefs)
        assert score_unranked == 0


# ===========================================================================
# 4. Daily Hours & Consecutive Teaching Caps (Section 3.1, SC-03, SC-04)
# ===========================================================================

class TestDailyAndConsecutiveCaps:
    """Verifies maximum 4 contact hours/day and max 2 consecutive lectures."""

    def test_daily_teaching_hours_cap(self):
        assert ConstraintRules.check_faculty_daily_hours(3, max_daily_hours=4) is True
        assert ConstraintRules.check_faculty_daily_hours(4, max_daily_hours=4) is True
        assert ConstraintRules.check_faculty_daily_hours(5, max_daily_hours=4) is False

    def test_consecutive_teaching_hours_cap(self):
        # 2 consecutive lectures is allowed
        assert ConstraintRules.check_consecutive_teaching_hours([1, 2], max_consecutive=2) is True
        # 3 consecutive lectures violates SC-04
        assert ConstraintRules.check_consecutive_teaching_hours([3, 4, 5], max_consecutive=2) is False
        # Non-consecutive 3 lectures is allowed
        assert ConstraintRules.check_consecutive_teaching_hours([1, 3, 5], max_consecutive=2) is True


# ===========================================================================
# 5. The 26 Cross-Section Combined Class Directives (Section 4.4, HC-13)
# ===========================================================================

class TestCombinedCohortDirectives:
    """Verifies canonical registry of all 26 official cross-section combined directives."""

    def test_all_26_directives_registered(self):
        assert len(OFFICIAL_COMBINED_COHORT_DIRECTIVES) == 26

    def test_key_cross_branch_merges_present(self):
        directives_map = {d["id"]: d for d in OFFICIAL_COMBINED_COHORT_DIRECTIVES}

        # COMB_01: II CSBS-A + II DS-A: PS in NB607
        c1 = directives_map["COMB_01"]
        assert c1["primary_section"] in ("II CSBS", "II CSBS-A")
        assert "II DS-A" in c1["secondary_sections"]
        assert c1["designated_room"] in ("NB607", "607")

        # COMB_06: II IOT-A + II CS-B: DS in NB614
        c6 = directives_map["COMB_06"]
        assert c6["primary_section"] in ("II IOT", "II IOT-A")
        assert "II CS-B" in c6["secondary_sections"]
        assert c6["designated_room"] in ("NB614", "614")

        # COMB_08: III AIML-F + II MSC: DL in AFTF-12
        c8 = directives_map["COMB_08"]
        assert c8["primary_section"] == "III AIML-F"
        assert c8["designated_room"] in ("AFTF-12", "NBAFTF-12")

        # COMB_12: IV CSBS-A + II MSC: BDA in NB502
        c12 = directives_map["COMB_12"]
        assert c12["primary_section"] in ("IV CSBS", "IV CSBS-A")
        assert c12["designated_room"] in ("NB502", "502")

    def test_get_official_combined_groups_structure(self):
        groups = get_official_combined_groups()
        assert len(groups) == 26
        for g in groups:
            assert "section_ids" in g
            assert "subject_ids" in g
            assert "room_id" in g
            assert len(g["section_ids"]) >= 1


# ===========================================================================
# 6. Section Home Room / Venue Anchoring (Section 5.3, SC-05)
# ===========================================================================

class TestSectionHomeRoomAnchoring:
    """Verifies anchor classroom lookup and compliance auditing."""

    def test_anchor_room_lookups(self):
        assert get_section_anchor_room("4DS") in ("NB613", "613")
        assert get_section_anchor_room("IV CS") in ("NB218", "218", "NB606", "606")
        assert get_section_anchor_room("4CSBS") in ("NB502", "502")
        assert get_section_anchor_room("3CSBS") in ("NB502", "502")
        assert get_section_anchor_room("3IOT") in ("NB402", "402")
        assert get_section_anchor_room("2AC") in ("NB603", "603", "NB611", "611")
        assert get_section_anchor_room("2DSA") in ("NB607", "607", "NB613", "613")
        assert get_section_anchor_room("2CSBS") in ("NB607", "607")
        assert get_section_anchor_room("II AIML-A") in ("NB618", "618", "NB604", "604")
        assert get_section_anchor_room("II AIML-B") in ("NB602", "602", "NB605", "605")

    def test_anchor_room_compliance_audit(self):
        slots = [
            {"section": "4DS", "room": "NB613", "type": "L", "subject": "ML"},
            {"section": "4DS", "room": "NB613", "type": "L", "subject": "AI"},
            {"section": "4DS", "room": "NB218", "type": "L", "subject": "CNS"},  # drift
            {"section": "2CSBS", "room": "NB607", "type": "L", "subject": "DS"},
            {"section": "2CSBS", "room": "NB607", "type": "L", "subject": "DBMS"},
        ]
        audit = ConstraintRules.calculate_anchor_room_compliance(slots)
        assert audit["total_theory_slots"] == 5
        assert audit["total_anchored_slots"] == 4
        assert audit["overall_compliance_pct"] == 80.0
        assert audit["is_compliant"] is True


# ===========================================================================
# 7. Campus Floor Clustering & Locality (Section 5.2, SC-06, SC-07)
# ===========================================================================

class TestCampusSpatialMatrixFloors:
    """Verifies floor lookups and inter-floor transit penalties."""

    def setup_method(self):
        self.spatial = CampusSpatialMatrix()

    def test_floor_lookups(self):
        assert self.spatial.get_floor("NB215") == 2
        assert self.spatial.get_floor("NB218") == 2
        assert self.spatial.get_floor("NB402") == 4
        assert self.spatial.get_floor("NB501") == 5
        assert self.spatial.get_floor("NB607") == 6
        assert self.spatial.get_floor("AFTF-12") == 3
        assert self.spatial.get_floor("AFF-09") == 1

    def test_floor_transit_costs(self):
        # Same floor has 0 penalty
        assert self.spatial.get_floor_transit_cost("NB607", "NB614") == 0
        # Adjacent floor has 0 penalty
        assert self.spatial.get_floor_transit_cost("NB607", "NB514") == 0
        # 2nd floor to 6th floor has penalty (capped at 30 pts)
        cost = self.spatial.get_floor_transit_cost("NB218", "NB607")
        assert cost == 30


# ===========================================================================
# 8. Student Schedule Compactness & Idle Gaps (Section 9.2, SC-10)
# ===========================================================================

class TestScheduleCompactness:
    """Verifies detection of idle Swiss-cheese gaps in student schedules."""

    def test_compact_continuous_schedule(self):
        schedule = {
            "MON": [1, 2, 3, 4],  # Adjacent periods
            "TUE": [3, 4, 5],     # Adjacent periods
        }
        res = ConstraintRules.calculate_schedule_compactness(schedule)
        assert res["total_idle_gaps"] == 0
        assert res["is_compact"] is True

    def test_idle_hole_detected(self):
        schedule = {
            "MON": [1, 3, 4],  # Period 2 is an idle hole!
        }
        res = ConstraintRules.calculate_schedule_compactness(schedule)
        assert res["total_idle_gaps"] == 1
        assert res["is_compact"] is False
        assert len(res["gap_details"]) == 1
        assert res["gap_details"][0]["from_period"] == 1
        assert res["gap_details"][0]["to_period"] == 3


# ===========================================================================
# 9. End-to-End CP-SAT Solver Integration Test
# ===========================================================================

class TestMasterPatternSolverRun:
    """Runs a targeted CP-SAT solve with combined cohorts, anchor rooms, and preferences."""

    def test_solver_with_combined_cohorts_and_anchors(self):
        solver = CPSATSolver(config=SolverConfig(timeout_seconds=10, use_hierarchical=False))

        sections = [
            {"id": "II CSBS-A", "name": "II CSBS-A", "student_count": 30},
            {"id": "II DS-A", "name": "II DS-A", "student_count": 30},
        ]

        # Shared subject "PS" (Probability and Statistics) per COMB_01 and section-specific subjects
        section_subjects = [
            {"section_id": "II CSBS-A", "subject_id": "PS", "subject_name": "Probability and Statistics", "subject_code": "PS", "subject_type": "L", "required_slots": 2, "faculty_name": "Dr. Rao"},
            {"section_id": "II DS-A", "subject_id": "PS", "subject_name": "Probability and Statistics", "subject_code": "PS", "subject_type": "L", "required_slots": 2, "faculty_name": "Dr. Rao"},
            {"section_id": "II CSBS-A", "subject_id": "MATH", "subject_name": "Maths", "subject_code": "MATH", "subject_type": "L", "required_slots": 2, "faculty_name": "Prof. Sharma"},
            {"section_id": "II DS-A", "subject_id": "STATS", "subject_name": "Statistics", "subject_code": "STATS", "subject_type": "L", "required_slots": 2, "faculty_name": "Dr. Gupta"},
        ]

        rooms = [
            {"id": "NB607", "code": "NB607", "capacity": 72, "room_type": "classroom", "block": "U-BLOCK"},
            {"id": "NB613", "code": "NB613", "capacity": 75, "room_type": "classroom", "block": "U-BLOCK"},
            {"id": "NB218", "code": "NB218", "capacity": 70, "room_type": "classroom", "block": "H-BLOCK"},
        ]

        time_slots = []
        for day in ["MON", "TUE", "WED"]:
            for p in range(1, 5):
                time_slots.append({"id": f"{day}_{p}", "day": day, "period": p, "is_blocked": False})

        # Faculty preferences: Dr. Rao's top choice is "PS"
        faculty_subject_preferences = {
            "Dr. Rao": ["PS", "DBMS", "OS"],
            "Prof. Sharma": ["MATH", "PHYSICS"],
        }

        # Cadres: Dr. Rao is ASSOC_PROF (max 14h), Prof. Sharma is DEAN (max 6h)
        faculty_cadres = {
            "Dr. Rao": "ASSOC_PROF",
            "Prof. Sharma": "DEAN",
        }

        # Run solve
        res = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
            faculty_subject_preferences=faculty_subject_preferences,
            faculty_cadres=faculty_cadres,
        )

        assert res["status"] in ("OPTIMAL", "FEASIBLE"), f"Solver failed with status {res['status']}"
        entries = res.get("schedule") or res.get("entries", [])
        assert len(entries) > 0

        # Verify combined cohort synchronization:
        # Whenever II CSBS-A has PS, II DS-A must have PS in the EXACT same room and slot!
        csbs_ps_entries = {e.get("time_slot_id"): e for e in entries if e["section"] in ("II CSBS-A", "II CSBS") and (e.get("subject") in ("PS", "Probability and Statistics") or e.get("subject_code") == "PS")}
        dsa_ps_entries = {e.get("time_slot_id"): e for e in entries if e["section"] in ("II DS-A", "II DS") and (e.get("subject") in ("PS", "Probability and Statistics") or e.get("subject_code") == "PS")}

        assert len(csbs_ps_entries) == 2, "II CSBS-A must have exactly 2 PS slots"
        assert len(dsa_ps_entries) == 2, "II DS-A must have exactly 2 PS slots"

        for slot_id, csbs_entry in csbs_ps_entries.items():
            assert slot_id in dsa_ps_entries, f"Secondary section II DS-A must be scheduled in same slot {slot_id}"
            assert csbs_entry["room"] == dsa_ps_entries[slot_id]["room"], "Both sections must share the same physical room"
            assert csbs_entry["room"] in ("NB607", "607"), "Combined PS cohort must be scheduled in designated venue NB607"

        # Verify Home Room Anchoring:
        # II CSBS-A anchor is NB607, II DS-A anchor is NB613
        csbs_rooms = [e["room"] for e in entries if e["section"] == "II CSBS-A"]
        assert any(r in ("NB607", "607") for r in csbs_rooms), "II CSBS-A should prefer its anchor room NB607"

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
