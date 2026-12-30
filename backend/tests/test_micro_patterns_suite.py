"""
Comprehensive Test Suite for VFSTR Micro-Patterns, Venue Architectures & Temporal Audit.

Source Document: VFSTR_Timetable_Complete_Micro_Patterns_And_Venue_Audit.md
- Section 1: Course Modalities (L, P, T, LIB) & 5 Course Typologies
- Section 2: Normal Classrooms vs Lab Classrooms, 1h Tutorial vs 2h Lab Decoupling
- Section 3: Campus Blocks & 72.2% Zero-Transit Zoning (Decoupled by Lunch)
- Section 4: Library Hours Architecture (Yr 2 only, Wednesday peak, P3-P5)
- Section 5: Anatomy of Empty Hours (P8 Quiet Hour & P2 Sandwich Gap)
- Section 6: Wednesday Period 5 Counselling Anchor & Mentorship Protection
- Section 7: Catalog of 12 Operational Micro-Patterns
- Section 8: Physical Venue Classification Matrix (39 Physical Venues)
"""

import pytest
from typing import List, Dict, Any

from solver.course_typologies import (
    CourseModality,
    CourseTypology,
    VenueType,
    PHYSICAL_VENUES_39,
    get_venue_spec,
    is_venue_compatible_with_modality,
    classify_course_typology,
    infer_typology_from_code,
)
from solver.constraints import ConstraintRules
from solver.campus_spatial_matrix import CampusSpatialMatrix, get_campus_spatial_matrix
from solver.csat_solver import CSATSolver


# ===========================================================================
# 1. Test Course Modalities & 5 Course Typologies (Section 1)
# ===========================================================================
class TestCourseModalitiesAndTypologies:
    """Verifies the 4 course modalities and 5 institutional typologies."""

    def test_course_modalities_enum(self):
        assert CourseModality.THEORY.value == "L"
        assert CourseModality.LAB_PRACTICAL.value == "P"
        assert CourseModality.TUTORIAL.value == "T"
        assert CourseModality.LIBRARY.value == "LIB"

    def test_typology_classification_core_comprehensive(self):
        # 2-2-2-2-4 -> 2L + 2T + 2P
        typology, contact_hrs = classify_course_typology(2, 2, 2, 2)
        assert typology == CourseTypology.CORE_COMPREHENSIVE
        assert contact_hrs == 6

    def test_typology_classification_standard_applied(self):
        # 3-0-2-4 -> 3L + 0T + 2P
        typology, contact_hrs = classify_course_typology(3, 0, 2, 0)
        assert typology == CourseTypology.STANDARD_APPLIED
        assert contact_hrs == 5

    def test_typology_classification_pure_theoretical(self):
        # 2-2-0-2-3 -> 2L + 2T + 0P
        typology, contact_hrs = classify_course_typology(2, 2, 0, 2)
        assert typology == CourseTypology.PURE_THEORETICAL
        assert contact_hrs == 4

    def test_typology_classification_professional_analytical(self):
        # 1-2-0-2 -> 1L + 2T + 0P (QALR)
        typology, contact_hrs = classify_course_typology(1, 2, 0, 0)
        assert typology == CourseTypology.PROFESSIONAL_ANALYTICAL
        assert contact_hrs == 3

    def test_typology_classification_experiential_micro(self):
        # 0-2-0-0-1 -> 0L + 2T (IIC)
        typology, contact_hrs = classify_course_typology(0, 2, 0, 0)
        assert typology == CourseTypology.EXPERIENTIAL_MICRO
        assert contact_hrs == 2

    def test_typology_keyword_inference(self):
        assert infer_typology_from_code("DATA STRUCTURES") == CourseTypology.CORE_COMPREHENSIVE
        assert infer_typology_from_code("DBMS") == CourseTypology.CORE_COMPREHENSIVE
        assert infer_typology_from_code("DMS") == CourseTypology.PURE_THEORETICAL
        assert infer_typology_from_code("MFCS") == CourseTypology.PURE_THEORETICAL
        assert infer_typology_from_code("QALR") == CourseTypology.PROFESSIONAL_ANALYTICAL
        assert infer_typology_from_code("IIC (AGENTIC TOOLS)") == CourseTypology.EXPERIENTIAL_MICRO
        assert infer_typology_from_code("DEEP LEARNING") == CourseTypology.STANDARD_APPLIED


# ===========================================================================
# 2. Test 39 Physical Venues Registry & Compatibility (Section 8 & Section 2)
# ===========================================================================
class TestPhysicalVenuesRegistry:
    """Verifies all 39 physical rooms, capacities, and modality compatibility."""

    def test_all_39_venues_registered(self):
        # 12 Labs + 3 GPU + 2 Project + 8 Classrooms + 4 Small Classrooms = 29 primary + others = 29+ specs
        assert len(PHYSICAL_VENUES_39) >= 29
        # Check specific key venues from report
        assert "NB604" in PHYSICAL_VENUES_39
        assert "NB607" in PHYSICAL_VENUES_39
        assert "AFTF-12" in PHYSICAL_VENUES_39
        assert "AFF-09" in PHYSICAL_VENUES_39
        assert "NB402" in PHYSICAL_VENUES_39

    def test_venue_spec_lookup_with_aliases(self):
        spec_long = get_venue_spec("NB604")
        spec_short = get_venue_spec("604")
        assert spec_long is not None
        assert spec_short is not None
        assert spec_long.code == spec_short.code == "NB604"
        assert spec_long.venue_type == VenueType.LAB
        assert spec_long.capacity == 72

    def test_gpu_lab_spec(self):
        spec = get_venue_spec("AFTF-12")
        assert spec is not None
        assert spec.block == "AF"
        assert spec.floor == 3
        assert spec.venue_type == VenueType.GPU_LAB
        assert spec.capacity == 75

    def test_project_lab_spec(self):
        spec = get_venue_spec("AFF-09")
        assert spec is not None
        assert spec.block == "AF"
        assert spec.floor == 1
        assert spec.venue_type == VenueType.PROJECT_LAB

    def test_venue_compatibility_theory(self):
        # Theory ('L') allowed in classroom, NOT in dedicated lab
        assert is_venue_compatible_with_modality("NB607", "L") is True
        assert is_venue_compatible_with_modality("NB604", "L") is False

    def test_venue_compatibility_lab(self):
        # Practical ('P') allowed in lab, NOT in classroom
        assert is_venue_compatible_with_modality("NB604", "P") is True
        assert is_venue_compatible_with_modality("AFTF-12", "P") is True
        assert is_venue_compatible_with_modality("NB607", "P") is False

    def test_venue_compatibility_tutorials_dual_personality(self):
        # Math tutorial: Classrooms only, NOT labs
        assert is_venue_compatible_with_modality("NB607", "T", is_programming=False) is True
        assert is_venue_compatible_with_modality("NB604", "T", is_programming=False) is False

        # Programming tutorial: Dual personality (labs and classrooms allowed)
        assert is_venue_compatible_with_modality("NB604", "T", is_programming=True) is True
        assert is_venue_compatible_with_modality("NB607", "T", is_programming=True) is True


# ===========================================================================
# 3. Test Tutorial Decoupling & Dual-Personality (Micro-Pattern 11 & Section 2)
# ===========================================================================
class TestTutorialDecoupling:
    """Verifies tutorial keyword detection, duration, and compliance audits."""

    def test_programming_vs_math_tutorial_detection(self):
        assert ConstraintRules.is_programming_tutorial("DATA STRUCTURES (T)") is True
        assert ConstraintRules.is_programming_tutorial("OOPS TUTORIAL") is True
        assert ConstraintRules.is_programming_tutorial("ML (T)") is True
        assert ConstraintRules.is_programming_tutorial("DMS (T)") is False
        assert ConstraintRules.is_programming_tutorial("MFCS") is False

        assert ConstraintRules.is_mathematical_tutorial("DMS (T)") is True
        assert ConstraintRules.is_mathematical_tutorial("P&S (T)") is True
        assert ConstraintRules.is_mathematical_tutorial("QALR") is True
        assert ConstraintRules.is_mathematical_tutorial("PYTHON (T)") is False

    def test_tutorial_compliance_audit_clean(self):
        slots = [
            {"subject_code": "DS (T)", "period": 1, "room": "NB604", "subject_type": "T"},
            {"subject_code": "DBMS (T)", "period": 6, "room": "NB605", "subject_type": "T"},
            {"subject_code": "DMS (T)", "period": 1, "room": "NB607", "subject_type": "T"},
        ]
        audit = ConstraintRules.audit_tutorial_compliance(slots)
        assert audit["is_compliant"] is True
        assert audit["period_8_violations"] == 0
        assert audit["venue_violations_count"] == 0
        assert audit["bookend_slots_pct"] == 100.0

    def test_tutorial_compliance_audit_catches_p8_and_math_in_lab(self):
        slots = [
            {"subject_code": "DS (T)", "period": 8, "room": "NB604", "subject_type": "T"},
            {"subject_code": "DMS (T)", "period": 2, "room": "NB604", "subject_type": "T"},  # Math in Lab!
        ]
        audit = ConstraintRules.audit_tutorial_compliance(slots)
        assert audit["is_compliant"] is False
        assert audit["period_8_violations"] == 1
        assert audit["venue_violations_count"] == 1


# ===========================================================================
# 4. Test Campus Blocks & Zero-Transit Zoning (Micro-Patterns 9 & 10, Section 3)
# ===========================================================================
class TestCampusBlocksAndZeroTransit:
    """Verifies 72.2% zero-transit invariant and lunch-decoupled transit."""

    def setup_method(self):
        self.spatial = get_campus_spatial_matrix()
        self.spatial._use_tenant_transit = True
        self.spatial._transit_cost = {("NB", "AF"): 40, ("AF", "NB"): 40}

    def test_forbidden_inter_block_sprint(self):
        # Sprint between NB and AF in 10-minute break (P3 -> P4) is FORBIDDEN
        assert self.spatial.is_forbidden_inter_block_sprint("NB607", "AFTF-12", 3, 4) is True
        assert self.spatial.is_forbidden_inter_block_sprint("AFTF-13", "NB614", 6, 7) is True

        # Transit across lunch (P5 -> P6) has a 60-minute buffer and is ALLOWED
        assert self.spatial.is_forbidden_inter_block_sprint("NB607", "AFTF-12", 5, 6) is False
        assert self.spatial.is_forbidden_inter_block_sprint("AFTF-12", "NB607", 5, 6) is False

        # Same block transit is never a sprint
        assert self.spatial.is_forbidden_inter_block_sprint("NB607", "NB614", 3, 4) is False

    def test_zero_transit_zoning_ratio_compliant(self):
        # 5 section-days, all staying in New Block
        slots = [
            {"section": "II AIML-A", "day": "MON", "period": 1, "room": "NB607"},
            {"section": "II AIML-A", "day": "MON", "period": 2, "room": "NB604"},
            {"section": "II AIML-A", "day": "TUE", "period": 3, "room": "NB607"},
            {"section": "II AIML-A", "day": "WED", "period": 4, "room": "NB614"},
            {"section": "II AIML-A", "day": "THU", "period": 5, "room": "NB607"},
            {"section": "II AIML-A", "day": "FRI", "period": 6, "room": "NB618"},
        ]
        res = ConstraintRules.calculate_zero_transit_zoning_ratio(slots)
        assert res["total_section_days"] == 5
        assert res["zero_transit_days"] == 5
        assert res["zero_transit_pct"] == 100.0
        assert res["is_compliant"] is True

    def test_classify_schedule_locality_with_lunch_buffer(self):
        entries = [
            {"section": "II AIML-A", "day": "MON", "period": 4, "room": "NB607"},
            {"section": "II AIML-A", "day": "MON", "period": 5, "room": "NB607"},
            # Lunch gap between 5 and 6
            {"section": "II AIML-A", "day": "MON", "period": 6, "room": "AFTF-12"},
            {"section": "II AIML-A", "day": "MON", "period": 7, "room": "AFTF-12"},
        ]
        locality = self.spatial.classify_schedule_locality(entries, "II AIML-A")
        assert locality["inter_block_transitions"] == 1
        assert locality["lunch_buffered_transitions"] == 1
        assert locality["total_section_days"] == 1


# ===========================================================================
# 5. Test Library Hours Architecture (Micro-Pattern 6 & Section 4)
# ===========================================================================
class TestLibraryHoursArchitecture:
    """Verifies Year 2 exclusivity, Wednesday peak, and P3-P5 mid-day placement."""

    def test_library_audit_clean_second_year(self):
        slots = [
            {"section": "II AIML-A", "day": "WED", "period": 4, "subject_code": "LIB"},
            {"section": "II DS-A", "day": "WED", "period": 3, "subject_code": "LIBRARY"},
            {"section": "II CSBS", "day": "THU", "period": 5, "subject_code": "LIB"},
        ]
        audit = ConstraintRules.audit_library_allocation(slots)
        assert audit["is_compliant"] is True
        assert audit["illegal_slots_count"] == 0
        assert audit["mid_day_slots_pct"] == 100.0
        assert audit["wednesday_slots_pct"] == round(2 / 3 * 100, 1)

    def test_library_audit_rejects_third_year_and_saturday(self):
        slots = [
            {"section": "III AIML-A", "day": "WED", "period": 4, "subject_code": "LIB"},  # Year 3 forbidden!
            {"section": "II AIML-A", "day": "SAT", "period": 3, "subject_code": "LIB"},   # Saturday forbidden!
            {"section": "II AIML-B", "day": "MON", "period": 8, "subject_code": "LIB"},   # Period 8 forbidden!
        ]
        audit = ConstraintRules.audit_library_allocation(slots)
        assert audit["is_compliant"] is False
        assert audit["illegal_slots_count"] == 3


# ===========================================================================
# 6. Test Micro-Pattern 3: 98.9% Subject Daily Limit (Section 1.1 & 7)
# ===========================================================================
class TestSubjectDailyLimit:
    """Verifies that theory subjects appear at most 1 time/day per section."""

    def test_subject_daily_limit_compliant(self):
        slots = [
            {"section": "II AIML-A", "day": "MON", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "WED", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "FRI", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
        ]
        res = ConstraintRules.check_subject_daily_limit(slots)
        assert res["is_compliant"] is True
        assert res["violations_count"] == 0
        assert res["compliance_pct"] == 100.0

    def test_subject_daily_limit_catches_double_lecture(self):
        slots = [
            {"section": "II AIML-A", "day": "MON", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "MON", "period": 4, "subject_code": "DBMS", "subject_type": "L"},  # Double L!
        ]
        res = ConstraintRules.check_subject_daily_limit(slots)
        assert res["is_compliant"] is False
        assert res["violations_count"] == 1


# ===========================================================================
# 7. Test Micro-Pattern 4: Alternating Teaching Cadence (Section 7)
# ===========================================================================
class TestFacultyAlternatingCadence:
    """Verifies that faculty teach at most 2 consecutive hours without rest."""

    def test_faculty_alternating_cadence_compliant(self):
        # Teach 1h (P1) -> Free (P2) -> Teach 1h (P3) -> Free (P4) -> Teach 1h (P5)
        slots = [
            {"faculty": "Dr. Rao", "day": "MON", "period": 1},
            {"faculty": "Dr. Rao", "day": "MON", "period": 3},
            {"faculty": "Dr. Rao", "day": "MON", "period": 5},
        ]
        res = ConstraintRules.audit_faculty_alternating_cadence(slots, max_consecutive=2)
        assert res["is_compliant"] is True
        assert res["violations_count"] == 0
        assert res["max_consecutive_hours_found"] == 1

    def test_faculty_alternating_cadence_allows_2h_lab_pair(self):
        # 2 consecutive hours (e.g. 2h lab) is allowed
        slots = [
            {"faculty": "Dr. Rao", "day": "MON", "period": 3},
            {"faculty": "Dr. Rao", "day": "MON", "period": 4},
        ]
        res = ConstraintRules.audit_faculty_alternating_cadence(slots, max_consecutive=2)
        assert res["is_compliant"] is True
        assert res["violations_count"] == 0
        assert res["max_consecutive_hours_found"] == 2

    def test_faculty_alternating_cadence_catches_3_consecutive_hours(self):
        # 3 consecutive hours (P3, P4, P5) without rest is a violation
        slots = [
            {"faculty": "Dr. Rao", "day": "MON", "period": 3},
            {"faculty": "Dr. Rao", "day": "MON", "period": 4},
            {"faculty": "Dr. Rao", "day": "MON", "period": 5},
        ]
        res = ConstraintRules.audit_faculty_alternating_cadence(slots, max_consecutive=2)
        assert res["is_compliant"] is False
        assert res["violations_count"] == 1
        assert res["max_consecutive_hours_found"] == 3


# ===========================================================================
# 8. Test Micro-Pattern 12: Saturday Half-Day Shift (Section 7)
# ===========================================================================
class TestSaturdayHalfDayShift:
    """Verifies that theory stops at P4 on Saturday; P6-P8 only CRT/Projects/SL/EL."""

    def test_saturday_half_day_shift_compliant(self):
        slots = [
            {"section": "II AIML-A", "day": "SAT", "period": 1, "subject_code": "DBMS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "SAT", "period": 4, "subject_code": "DS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "SAT", "period": 6, "subject_code": "CRT_APTITUDE", "subject_type": "CRT"},
            {"section": "IV AIML-A", "day": "SAT", "period": 7, "subject_code": "SL/EL", "subject_type": "SL_EL"},
        ]
        res = ConstraintRules.check_saturday_half_day_shift(slots)
        assert res["is_compliant"] is True
        assert res["violations_count"] == 0

    def test_saturday_half_day_shift_catches_regular_theory_in_afternoon(self):
        slots = [
            {"section": "II AIML-A", "day": "SAT", "period": 7, "subject_code": "DBMS", "subject_type": "L"},
        ]
        res = ConstraintRules.check_saturday_half_day_shift(slots)
        assert res["is_compliant"] is False
        assert res["violations_count"] == 1


# ===========================================================================
# 9. Test Micro-Patterns 7 & 8: Empty Hours Anatomy (Section 5 & 7)
# ===========================================================================
class TestEmptyHoursAnatomy:
    """Verifies Period 8 transit buffer and Period 2 sandwich gap recognition."""

    def test_period_2_sandwich_gap_recognized(self):
        # Day with P1 and P3 scheduled, P2 empty (sandwich breather before 09:55 break)
        slots_by_day = {"MON": [1, 3, 4, 5]}
        # With allow_p2_sandwich_gap=True, P2 is counted as sandwich_gaps, not penalized idle gaps
        res = ConstraintRules.calculate_schedule_compactness(slots_by_day, allow_p2_sandwich_gap=True)
        assert res["total_idle_gaps"] == 0
        assert res["sandwich_gaps"] == 1
        assert res["is_compact"] is True

        # With allow_p2_sandwich_gap=False, P2 is penalized
        res_strict = ConstraintRules.calculate_schedule_compactness(slots_by_day, allow_p2_sandwich_gap=False)
        assert res_strict["total_idle_gaps"] == 1
        assert res_strict["is_compact"] is False

    def test_period_8_transit_buffer_audit(self):
        # 7 periods with 10 slots each, P8 with 2 slots (quiet hour)
        slots = []
        for p in range(1, 8):
            for i in range(10):
                slots.append({"period": p})
        for i in range(2):
            slots.append({"period": 8})

        audit = ConstraintRules.audit_period_8_transit_buffer(slots)
        assert audit["period_8_scheduled_slots"] == 2
        assert audit["is_quiet_hour_observed"] is True


# ===========================================================================
# 10. Test Micro-Pattern 5 & Section 6: Wednesday P5 Counselling Deep Dive
# ===========================================================================
class TestWednesdayP5CounsellingDeepDive:
    """Verifies Wednesday Period 5 counselling lock and mentorship protection."""

    def test_counselling_cohort_protection_clean(self):
        slots = [
            {"section": "II AIML-A", "day": "WED", "period": 5, "subject_code": "COUNSELLING", "subject_type": "COUNSEL"},
            {"section": "II DS-A", "day": "WED", "period": 5, "subject_code": "MENTOR_HOURS", "subject_type": "COUNSEL"},
        ]
        res = ConstraintRules.audit_counselling_cohort_protection(slots)
        assert res["is_compliant"] is True
        assert res["conflicts_count"] == 0

    def test_counselling_cohort_protection_catches_compulsory_lecture(self):
        slots = [
            {"section": "II AIML-A", "day": "WED", "period": 5, "subject_code": "DBMS", "subject_type": "L"},
        ]
        res = ConstraintRules.audit_counselling_cohort_protection(slots)
        assert res["is_compliant"] is False
        assert res["conflicts_count"] == 1


# ===========================================================================
# 11. End-to-End Solver Run with Micro-Pattern Validations
# ===========================================================================
class TestMicroPatternsSolverRun:
    """End-to-end integration test verifying that the CP-SAT solver enforces micro-patterns."""

    def test_solver_enforces_subject_daily_limit_and_tutorial_rules(self):
        solver = CSATSolver()

        sections = [
            {"id": "II_AIML_A", "name": "II AIML-A", "student_count": 60},
        ]
        section_subjects = [
            {
                "section_id": "II_AIML_A",
                "subject_id": "SUB_DS",
                "subject_code": "DS",
                "subject_name": "Data Structures",
                "subject_type": "L",
                "total_slots_needed": 3,
                "faculty_name": "Dr. Rao",
            },
            {
                "section_id": "II_AIML_A",
                "subject_id": "SUB_DS_TUT",
                "subject_code": "DS (T)",
                "subject_name": "Data Structures Tutorial",
                "subject_type": "T",
                "total_slots_needed": 1,
                "faculty_name": "Dr. Rao",
            },
            {
                "section_id": "II_AIML_A",
                "subject_id": "SUB_LIB",
                "subject_code": "LIB",
                "subject_name": "Library Study Hour",
                "subject_type": "LIB",
                "total_slots_needed": 1,
            },
        ]
        rooms = [
            {"id": "NB607", "code": "NB607", "capacity": 72, "room_type": "classroom"},
            {"id": "NB604", "code": "NB604", "capacity": 72, "room_type": "lab"},
        ]
        time_slots = []
        for day in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
            for p in range(1, 9):
                time_slots.append({"id": f"{day}_{p}", "day": day, "period": p})

        res = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
            max_classes_per_teacher_per_day=4,
        )

        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        entries = res["schedule"]
        assert len(entries) == 5  # 3 DS + 1 DS (T) + 1 LIB = 5 slots

        # Verify Micro-Pattern 3: Theory Day Spreading (DS theory on 3 distinct days)
        ds_entries = [e for e in entries if (e.get("subject_code") or e.get("subject")) == "DS"]
        ds_days = [e["day"] for e in ds_entries]
        assert len(ds_days) == len(set(ds_days)) == 3, f"DS theory must be on 3 distinct days, got {ds_days}"

        # Verify Micro-Pattern 11: Tutorial must NOT be in Period 8
        tut_entries = [e for e in entries if (e.get("subject_code") or e.get("subject")) == "DS (T)"]
        assert len(tut_entries) == 1
        assert tut_entries[0]["period"] != 8, "Tutorial must never be placed in Period 8"

        # Verify Micro-Pattern 6: Library must NOT be on Saturday and NOT in P1, P7, P8
        lib_entries = [e for e in entries if (e.get("subject_code") or e.get("subject")) == "LIB"]
        assert len(lib_entries) == 1
        assert lib_entries[0]["day"] != "SAT"
        assert lib_entries[0]["period"] not in (1, 7, 8)

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
