"""
Comprehensive Test Suite for VFSTR Advanced Temporal Patterns, Executive Exclusions & Operational Micro-Rules.

Source Document: VFSTR_Timetable_Advanced_Patterns_And_Temporal_Rules_Report.md
- Section 1: Executive & Administrative Leadership Morning Exclusion Pattern (HC-11)
- Section 2: Laboratory Starting Period Invariants ("Starting Labs" Rules, HC-08 Refinement)
- Section 3: Teaching vs Non-Teaching Hour Rhythm (Alternating Cadence SC-03 & 98.9% Daily Limit SC-04)
- Section 4: Diurnal Pedagogical Shift: Morning Theory vs Afternoon Active Learning (SC-06)
- Section 5: Additional Operational Micro-Patterns (Junior Loading SC-09 & Saturday Shift)
- Section 6: Master Constraint Matrix Integration & ConflictChecker Extended Rules
"""

import pytest
from typing import List, Dict, Any

from solver.constraints import ConstraintRules
from solver.conflict_checker import ConflictChecker, ClashReport
from solver.csat_solver import CSATSolver, SolverConfig


# ===========================================================================
# 1. Test Leadership Morning Exclusion (HC-11 & Section 1)
# ===========================================================================
class TestLeadershipMorningExclusion:
    """Verifies that Deans, HoDs, Academic Leads, and Senior Professors have 0% teaching in P1-P2."""

    def test_leadership_faculty_recognition_by_name(self):
        # Concrete verified leaders from Section 1.2
        assert ConstraintRules.is_leadership_faculty("Dr. D. Venkatesulu") is True
        assert ConstraintRules.is_leadership_faculty("Dr. M. Nirupama Bhat") is True
        assert ConstraintRules.is_leadership_faculty("Dr. B. Jyostna Devi") is True
        assert ConstraintRules.is_leadership_faculty("Dr. Eva Patel") is True
        assert ConstraintRules.is_leadership_faculty("Prof. P. L. N. Varma") is True

    def test_leadership_faculty_recognition_by_role_keywords(self):
        assert ConstraintRules.is_leadership_faculty("Dean R&D") is True
        assert ConstraintRules.is_leadership_faculty("Professor & HoD - CS & DS") is True
        assert ConstraintRules.is_leadership_faculty("Academic Lead - AIML") is True
        assert ConstraintRules.is_leadership_faculty("Senior Professor") is True
        assert ConstraintRules.is_leadership_faculty("Director Academics") is True

        # Regular faculty should not be flagged as leadership
        assert ConstraintRules.is_leadership_faculty("Mr. D. Pavan Kalyan") is False
        assert ConstraintRules.is_leadership_faculty("Assistant Professor") is False
        assert ConstraintRules.is_leadership_faculty("Teaching Associate") is False

    def test_check_leadership_morning_exclusion_boolean(self):
        # Forbidden in Period 1 and Period 2
        assert ConstraintRules.check_leadership_morning_exclusion("Dr. D. Venkatesulu", 1) is False
        assert ConstraintRules.check_leadership_morning_exclusion("Dr. D. Venkatesulu", 2) is False

        # Allowed in Period 3 to Period 8
        assert ConstraintRules.check_leadership_morning_exclusion("Dr. D. Venkatesulu", 3) is True
        assert ConstraintRules.check_leadership_morning_exclusion("Dr. D. Venkatesulu", 4) is True
        assert ConstraintRules.check_leadership_morning_exclusion("Dr. D. Venkatesulu", 6) is True

        # Non-leadership allowed in any period
        assert ConstraintRules.check_leadership_morning_exclusion("Mr. D. Pavan Kalyan", 1) is True

    def test_audit_leadership_morning_exclusion_clean(self):
        slots = [
            {"faculty": "Dr. D. Venkatesulu", "day": "MON", "period": 3, "subject": "DSA", "section": "I MTECH"},
            {"faculty": "Dr. M. Nirupama Bhat", "day": "MON", "period": 4, "subject": "CN", "section": "II CS-A"},
            {"faculty": "Dr. B. Jyostna Devi", "day": "THU", "period": 3, "subject": "TM", "section": "IV AIML-A"},
            {"faculty": "Dr. Eva Patel", "day": "FRI", "period": 4, "subject": "DL", "section": "III AIML-A"},
            {"faculty": "Prof. P. L. N. Varma", "day": "TUE", "period": 3, "subject": "MFCS", "section": "II CS-A"},
        ]
        audit = ConstraintRules.audit_leadership_morning_exclusion(slots)
        assert audit["is_compliant"] is True
        assert audit["morning_p1_p2_slots"] == 0
        assert audit["total_leadership_slots"] == 5
        assert audit["compliance_pct"] == 100.0

    def test_audit_leadership_morning_exclusion_catches_p1_p2_violations(self):
        slots = [
            {"faculty": "Dr. D. Venkatesulu", "day": "MON", "period": 1, "subject": "DSA", "section": "I MTECH"},  # P1 violation!
            {"faculty": "Dr. M. Nirupama Bhat", "day": "TUE", "period": 2, "subject": "CN", "section": "II CS-A"},  # P2 violation!
            {"faculty": "Dr. Eva Patel", "day": "FRI", "period": 4, "subject": "DL", "section": "III AIML-A"},     # Valid P4
        ]
        audit = ConstraintRules.audit_leadership_morning_exclusion(slots)
        assert audit["is_compliant"] is False
        assert audit["morning_p1_p2_slots"] == 2
        assert len(audit["violations"]) == 2


# ===========================================================================
# 2. Test Laboratory Starting Period Invariants (HC-08 Refinement & Section 2)
# ===========================================================================
class TestLabStartingPeriodInvariants:
    """Verifies that labs are at most 2h and start ONLY at {1, 3, 4, 6, 7}."""

    def test_scalar_check_lab_start_period_invariant(self):
        # 2-hour labs: valid = {1, 3, 4, 6, 7}
        for valid_p in (1, 3, 4, 6, 7):
            assert ConstraintRules.check_lab_start_period_invariant(valid_p, duration_slots=2) is True

        # 2-hour labs: forbidden = {2, 5, 8}
        for forbidden_p in (2, 5, 8):
            assert ConstraintRules.check_lab_start_period_invariant(forbidden_p, duration_slots=2) is False

        # HC-08 forbids every 3-hour practical regardless of starting period.
        for period in range(1, 9):
            assert ConstraintRules.check_lab_start_period_invariant(period, duration_slots=3) is False

    def test_audit_lab_starting_periods_clean(self):
        # Valid sessions: P1-P2, P3-P4, and P6-P7 (all 2h)
        slots = [
            {"section": "II AIML-A", "day": "MON", "room": "NB604", "subject": "DBMS LAB", "subject_type": "P", "period": 1},
            {"section": "II AIML-A", "day": "MON", "room": "NB604", "subject": "DBMS LAB", "subject_type": "P", "period": 2},
            {"section": "II AIML-B", "day": "TUE", "room": "NB605", "subject": "OS LAB", "subject_type": "P", "period": 3},
            {"section": "II AIML-B", "day": "TUE", "room": "NB605", "subject": "OS LAB", "subject_type": "P", "period": 4},
            {"section": "III AIML-A", "day": "WED", "room": "AFTF-12", "subject": "DL LAB", "subject_type": "P", "period": 6},
            {"section": "III AIML-A", "day": "WED", "room": "AFTF-12", "subject": "DL LAB", "subject_type": "P", "period": 7},
        ]
        audit = ConstraintRules.audit_lab_starting_periods(slots)
        assert audit["is_compliant"] is True
        assert audit["violations_count"] == 0
        assert audit["total_lab_sessions"] == 3

    def test_multiple_contiguous_lab_sessions_for_one_course_are_checked_separately(self):
        # Two independent two-period sessions may share a day; the physical
        # room check is scoped to each block rather than the whole course/day.
        slots = [
            {"section": "II AIML-A", "day": "WED", "room": room,
             "subject": "TP202(P)", "subject_type": "P", "period": period,
             "span_periods": 2}
            for room, periods in (("LAB-A", (1, 2)), ("LAB-B", (7, 8)))
            for period in periods
        ]
        audit = ConstraintRules.audit_lab_starting_periods(slots)
        assert audit["is_compliant"] is True, audit["violations"]
        assert audit["total_lab_sessions"] == 2

    def test_lab_block_shorter_than_declared_span_is_split(self):
        slots = [
            {"section": "II AIML-A", "day": "MON", "room": "LAB-A",
             "subject": "TP202(P)", "subject_type": "P", "period": period,
             "span_periods": 2}
            for period in (1, 7)
        ]
        audit = ConstraintRules.audit_lab_starting_periods(slots)
        assert audit["is_compliant"] is False
        assert any("split across non-consecutive periods" in item["reason"] for item in audit["violations"])

    def test_lab_block_longer_than_two_periods_remains_invalid(self):
        slots = [
            {"section": "II AIML-A", "day": "MON", "room": "LAB-A",
             "subject": "TP202(P)", "subject_type": "P", "period": period,
             "span_periods": 2}
            for period in (1, 2, 3)
        ]
        audit = ConstraintRules.audit_lab_starting_periods(slots)
        assert audit["is_compliant"] is False
        assert any("exceeds maximum limit of 2 periods" in item["reason"] for item in audit["violations"])

    def test_audit_rejects_three_continuous_lab_periods(self):
        slots = [
            {"section": "III AIML-A", "day": "WED", "room": "AFTF-12", "subject": "DL LAB", "subject_type": "P", "period": p}
            for p in (6, 7, 8)
        ]
        audit = ConstraintRules.audit_lab_starting_periods(slots)
        assert audit["is_compliant"] is False
        assert any("exceeds maximum limit of 2 periods" in violation["reason"] for violation in audit["violations"])

    def test_audit_lab_starting_periods_catches_p2_and_p5_starts(self):
        slots = [
            # Session 1: Starts at P2 (runs P2-P3, hits morning break!)
            {"section": "II AIML-A", "day": "MON", "room": "NB604", "subject": "DBMS LAB", "subject_type": "P", "period": 2},
            {"section": "II AIML-A", "day": "MON", "room": "NB604", "subject": "DBMS LAB", "subject_type": "P", "period": 3},
            # Session 2: Starts at P5 (runs P5-P6, hits lunch break!)
            {"section": "II AIML-B", "day": "TUE", "room": "NB605", "subject": "OS LAB", "subject_type": "P", "period": 5},
            {"section": "II AIML-B", "day": "TUE", "room": "NB605", "subject": "OS LAB", "subject_type": "P", "period": 6},
        ]
        audit = ConstraintRules.audit_lab_starting_periods(slots)
        assert audit["is_compliant"] is False
        assert audit["violations_count"] >= 2
        assert audit["break_lunch_crossings"] >= 2


# ===========================================================================
# 3. Test Diurnal Pedagogical Shift (SC-06 & Section 4)
# ===========================================================================
class TestDiurnalPedagogicalShift:
    """Verifies that theory concentrates in morning (P3-P5) and active learning in afternoon (P6-P8)."""

    def test_audit_diurnal_shift_compliant_pattern(self):
        slots = []
        # Morning P3-P5: 80% Theory lectures (Core Engineering)
        for i in range(8):
            slots.append({"period": 3, "subject": "MATH", "subject_type": "L"})
            slots.append({"period": 4, "subject": "DBMS", "subject_type": "L"})
        for i in range(2):
            slots.append({"period": 5, "subject": "OS LAB", "subject_type": "P"})

        # Afternoon P6-P8: 80% Active sessions (Labs, Tutorials, CRT, Minors/Honors)
        for i in range(8):
            slots.append({"period": 6, "subject": "DL LAB", "subject_type": "P"})
            slots.append({"period": 7, "subject": "CRT APTITUDE", "subject_type": "CRT"})
            slots.append({"period": 8, "subject": "MINORS/HONORS", "subject_type": "MINOR"})
        for i in range(2):
            slots.append({"period": 6, "subject": "SE", "subject_type": "L"})

        audit = ConstraintRules.audit_diurnal_pedagogical_shift(slots)
        assert audit["is_compliant"] is True
        assert audit["morning_theory_pct"] >= 70.0
        assert audit["afternoon_active_pct"] >= 70.0
        assert audit["afternoon_theory_pct"] <= 30.0

    def test_audit_diurnal_shift_catches_inverted_schedule(self):
        slots = []
        # Inverted: Morning has zero theory, Afternoon is 100% theory!
        for i in range(10):
            slots.append({"period": 3, "subject": "LAB", "subject_type": "P"})
        for i in range(10):
            slots.append({"period": 7, "subject": "THEORY", "subject_type": "L"})

        audit = ConstraintRules.audit_diurnal_pedagogical_shift(slots)
        assert audit["is_compliant"] is False
        assert audit["morning_theory_pct"] == 0.0
        assert audit["afternoon_theory_pct"] == 100.0


# ===========================================================================
# 4. Test Junior & Contract Faculty Morning Loading (SC-09 & Section 5.1)
# ===========================================================================
class TestJuniorFacultyMorningLoading:
    """Verifies that Junior Assistant Professors, Contract Faculty, and TAs absorb bulk of P1-P2."""

    def test_junior_faculty_morning_loading_compliant(self):
        slots = [
            {"faculty": "Mr. D. Pavan Kalyan", "period": 1, "subject": "PYTHON LAB"},
            {"faculty": "Ms. K. Swathi", "period": 1, "subject": "DS (T)"},
            {"faculty": "Mr. T. Rajesh", "period": 2, "subject": "JAVA LAB"},
            {"faculty": "Ms. P. Anusha", "period": 2, "subject": "DBMS LAB"},
        ]
        cadre_map = {
            "Mr. D. Pavan Kalyan": "Asst. Prof. (Contract)",
            "Ms. K. Swathi": "Assistant Professor",
            "Mr. T. Rajesh": "Teaching Associate",
            "Ms. P. Anusha": "Teaching Assistant",
        }
        audit = ConstraintRules.audit_junior_faculty_morning_loading(slots, faculty_cadre_map=cadre_map)
        assert audit["is_compliant"] is True
        assert audit["junior_loading_pct"] == 100.0
        assert audit["senior_leader_slots"] == 0

    def test_junior_faculty_morning_loading_catches_senior_leader(self):
        slots = [
            {"faculty": "Dr. D. Venkatesulu", "period": 1, "subject": "DSA"},  # Senior leader in P1!
            {"faculty": "Mr. D. Pavan Kalyan", "period": 1, "subject": "PYTHON LAB"},
        ]
        audit = ConstraintRules.audit_junior_faculty_morning_loading(slots)
        assert audit["is_compliant"] is False
        assert audit["senior_leader_slots"] == 1


# ===========================================================================
# 5. Test Subject Daily Frequency with 1.1% Exception (SC-04 & Section 3.2)
# ===========================================================================
class TestSubjectDailyFrequencyException:
    """Verifies 98.9% 1/day rule and the 1.1% Morning Lecture + Afternoon Tutorial exception."""

    def test_subject_daily_limit_strict_allows_single_lecture(self):
        slots = [
            {"section": "II AIML-A", "day": "MON", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "WED", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
        ]
        res = ConstraintRules.check_subject_daily_limit(slots)
        assert res["is_compliant"] is True
        assert res["violations_count"] == 0

    def test_subject_daily_limit_rejects_double_theory(self):
        slots = [
            {"section": "II AIML-A", "day": "MON", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "MON", "period": 4, "subject_code": "DBMS", "subject_type": "L"},
        ]
        res = ConstraintRules.check_subject_daily_limit(slots, allow_morning_lecture_afternoon_tutorial_pair=True)
        assert res["is_compliant"] is False
        assert res["violations_count"] == 1

    def test_subject_daily_limit_allows_morning_lecture_afternoon_tutorial_pair(self):
        # 1.1% Exception: 1 morning theory (P3) + 1 afternoon tutorial (P6)
        slots = [
            {"section": "II AIML-A", "day": "MON", "period": 3, "subject_code": "DBMS", "subject_type": "L"},
            {"section": "II AIML-A", "day": "MON", "period": 6, "subject_code": "DBMS", "subject_type": "T"},
        ]
        res = ConstraintRules.check_subject_daily_limit(slots, allow_morning_lecture_afternoon_tutorial_pair=True)
        assert res["is_compliant"] is True
        assert res["violations_count"] == 0
        assert res["exception_pairs_count"] == 1


# ===========================================================================
# 6. Test ConflictChecker Extended Rules Integration (Section 6)
# ===========================================================================
class TestConflictCheckerExtendedRules:
    """Verifies that ConflictChecker detects HC-11 (Leadership Morning) and HC-08 (Lab Starts) when enabled."""

    def test_conflict_checker_clean_extended_rules(self):
        slots = [
            {"day": "MON", "period": 3, "room": "NB607", "room_type": "classroom", "section": "II AIML-A", "subject_code": "DBMS", "subject_type": "L", "faculty": "Dr. D. Venkatesulu"},
            {"day": "TUE", "period": 6, "room": "NB604", "room_type": "computer_lab", "section": "II AIML-A", "subject_code": "DBMS LAB", "subject_type": "P"},
            {"day": "TUE", "period": 7, "room": "NB604", "room_type": "computer_lab", "section": "II AIML-A", "subject_code": "DBMS LAB", "subject_type": "P"},
        ]
        for slot in slots:
            slot.update(room_capacity=60, student_count=50)
        checker = ConflictChecker()
        report = checker.detect(slots, check_extended_rules=True)
        assert report.capacity_evaluated_items == len(slots)
        assert report.total_hard_violations == 0
        assert report.leadership_morning_clashes == 0
        assert report.lab_start_period_clashes == 0

    def test_conflict_checker_catches_leadership_and_lab_start_violations(self):
        slots = [
            # HC-11 violation: Leadership in P1
            {"day": "MON", "period": 1, "room": "NB607", "section": "II AIML-A", "subject_code": "DSA", "faculty": "Dr. D. Venkatesulu"},
            # HC-08 violation: Lab starts at P2
            {"day": "TUE", "period": 2, "room": "NB604", "section": "II AIML-A", "subject_code": "OS LAB", "subject_type": "P"},
            {"day": "TUE", "period": 3, "room": "NB604", "section": "II AIML-A", "subject_code": "OS LAB", "subject_type": "P"},
        ]
        checker = ConflictChecker()
        report = checker.detect(slots, check_extended_rules=True)
        assert report.leadership_morning_clashes == 1
        assert report.lab_start_period_clashes >= 1
        assert report.total_hard_violations >= 2


# ===========================================================================
# 7. End-to-End CP-SAT Solver Integration (Sections 1 to 6)
# ===========================================================================
class TestAdvancedTemporalSolverRun:
    """Verifies that CP-SAT solver automatically enforces leadership exclusion and diurnal rhythm."""

    def test_solver_enforces_leadership_morning_exclusion(self):
        solver = CSATSolver(config=SolverConfig(timeout_seconds=10))

        sections = [{"id": "SEC_1", "name": "II AIML-A", "student_count": 50}]
        section_subjects = [
            # Leadership course: 2 slots
            {"section_id": "SEC_1", "subject_id": 101, "subject_code": "DSA", "faculty_name": "Dr. D. Venkatesulu", "total_slots_needed": 2},
            # Junior course: 2 slots
            {"section_id": "SEC_1", "subject_id": 102, "subject_code": "PYTHON", "faculty_name": "Mr. D. Pavan Kalyan", "total_slots_needed": 2},
        ]
        rooms = [{"id": 1, "code": "NB607", "room_type": "classroom", "capacity": 60}]
        # Offer P1, P2, P3, P4 on Monday & Tuesday
        time_slots = []
        slot_id = 1
        for day in ["MON", "TUE"]:
            for p in range(1, 5):
                time_slots.append({"id": slot_id, "day": day, "period": p, "is_blocked": False})
                slot_id += 1

        res = solver.solve(sections, section_subjects, rooms, time_slots)
        assert res["status"] in ("OPTIMAL", "FEASIBLE")

        entries = res["schedule"]
        # Verify Dr. D. Venkatesulu is NEVER scheduled in Period 1 or Period 2
        venkatesulu_entries = [e for e in entries if "VENKATESULU" in str(e.get("faculty", "")).upper()]
        assert len(venkatesulu_entries) == 2
        for e in venkatesulu_entries:
            assert e["period"] not in (1, 2), f"Leadership faculty scheduled in morning Period {e['period']}"
            assert e["period"] in (3, 4)

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
