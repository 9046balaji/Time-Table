import pytest
from typing import List, Dict, Any

from backend.solver.constraints import ConstraintRules
from backend.app.services.multi_agent_scheduler import FacultyWorkloadAgent
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


class TestFacultyConsecutiveHoursRule:
    """
    Test suite for the mandatory institutional rule:
    A faculty member must not be assigned >3 consecutive teaching hours in a day across all sections.
    - Morning tea break (between P2 and P3) is a 15-minute recess and is NOT treated as a gap.
    - Lunch break (between P5 and P6) is a 60-minute gap that resets the consecutive streak.
    - Any streak of >= 4 periods in a continuous block (e.g. P1-P4, P2-P5, or P1-P5) is strictly forbidden.
    """

    def test_get_max_consecutive_teaching_streak_unit(self):
        # Early morning block streaks
        assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2]) == 2
        # Morning tea break (09:55-10:10 between P2 and P3) bounds early morning from late morning:
        assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 3]) == 2
        assert ConstraintRules.get_max_consecutive_teaching_streak([3, 4, 5]) == 3
        assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 3, 4]) == 2
        assert ConstraintRules.get_max_consecutive_teaching_streak([2, 3, 4, 5]) == 3

        # P1, P2 + morning tea break + P3, P4, P5:
        # Early morning {1, 2} has streak 2; late morning {3, 4, 5} has streak 3 -> max is 3
        assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 3, 4, 5]) == 3

        # An idle period in between resets the streak
        assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 4, 5]) == 2

        # Lunch break (between P5 and P6) resets the streak
        assert ConstraintRules.get_max_consecutive_teaching_streak([4, 5, 6, 7]) == 2
        assert ConstraintRules.get_max_consecutive_teaching_streak([3, 4, 5, 6, 7, 8]) == 3

        # Afternoon block streaks
        assert ConstraintRules.get_max_consecutive_teaching_streak([6, 7]) == 2
        assert ConstraintRules.get_max_consecutive_teaching_streak([6, 7, 8]) == 3

    def test_check_consecutive_teaching_hours_limits(self):
        # 3 hours allowed by default
        assert ConstraintRules.check_consecutive_teaching_hours([1, 2, 3]) is True
        assert ConstraintRules.check_consecutive_teaching_hours([3, 4, 5]) is True
        assert ConstraintRules.check_consecutive_teaching_hours([6, 7, 8]) is True

        # Tea break bounds streaks: [1, 2, 3, 4] has streaks of 2 and 2, within limit
        assert ConstraintRules.check_consecutive_teaching_hours([1, 2, 3, 4]) is True
        assert ConstraintRules.check_consecutive_teaching_hours([2, 3, 4, 5]) is True
        assert ConstraintRules.check_consecutive_teaching_hours([1, 2, 3, 4, 5]) is True

        # Lunch break decouples morning and afternoon
        assert ConstraintRules.check_consecutive_teaching_hours([4, 5, 6, 7]) is True

    def test_multi_agent_faculty_workload_agent_soft_penalty_on_4_and_5_hours(self):
        # 1. User scenario: 5 consecutive hours (P1, P2 + morning break + P3, P4, P5)
        slots_5h = [
            {"day": "MON", "period": 1, "section": "SEC_A", "subject": "ML", "faculty": "Dr. Endurance"},
            {"day": "MON", "period": 2, "section": "SEC_A", "subject": "ML", "faculty": "Dr. Endurance"},
            {"day": "MON", "period": 3, "section": "SEC_A", "subject": "ML", "faculty": "Dr. Endurance"},
            {"day": "MON", "period": 4, "section": "SEC_A", "subject": "ML", "faculty": "Dr. Endurance"},
            {"day": "MON", "period": 5, "section": "SEC_A", "subject": "ML", "faculty": "Dr. Endurance"},
        ]
        critiques_5h = FacultyWorkloadAgent.audit(slots_5h)
        vetoes_5h = [c for c in critiques_5h if c.severity == "SOFT_PENALTY" and c.rule_id == "RULE_F11_EXCESSIVE_CONSECUTIVE_TEACHING"]
        assert len(vetoes_5h) == 1
        assert "5 consecutive teaching periods on MON (Periods 1-5)" in vetoes_5h[0].message
        assert "violating recommended max 3-hour limit" in vetoes_5h[0].message

        vote_5h = FacultyWorkloadAgent.cast_vote(slots_5h)
        assert vote_5h.vote == "APPROVE"
        assert vote_5h.violations_detected == 0

        # 2. 4 consecutive hours: P1 to P4
        slots_4h = [
            {"day": "TUE", "period": 1, "section": "SEC_A", "subject": "OS", "faculty": "Dr. Speed"},
            {"day": "TUE", "period": 2, "section": "SEC_A", "subject": "OS", "faculty": "Dr. Speed"},
            {"day": "TUE", "period": 3, "section": "SEC_A", "subject": "OS", "faculty": "Dr. Speed"},
            {"day": "TUE", "period": 4, "section": "SEC_A", "subject": "OS", "faculty": "Dr. Speed"},
        ]
        critiques_4h = FacultyWorkloadAgent.audit(slots_4h)
        vetoes_4h = [c for c in critiques_4h if c.severity == "SOFT_PENALTY" and c.rule_id == "RULE_F11_EXCESSIVE_CONSECUTIVE_TEACHING"]
        assert len(vetoes_4h) == 1
        assert "4 consecutive teaching periods on TUE (Periods 1-4)" in vetoes_4h[0].message

        vote_4h = FacultyWorkloadAgent.cast_vote(slots_4h)
        assert vote_4h.vote == "APPROVE"

    def test_multi_agent_multi_section_consecutive_aggregation(self):
        """Even if the faculty goes to multiple different sections, consecutive hours are strictly aggregated."""
        slots_multi_sec = [
            {"day": "WED", "period": 1, "section": "II AIML-A", "subject": "CN", "faculty": "Dr. MultiSec"},
            {"day": "WED", "period": 2, "section": "II AIML-B", "subject": "CN", "faculty": "Dr. MultiSec"},
            {"day": "WED", "period": 3, "section": "III AIML-A", "subject": "CN", "faculty": "Dr. MultiSec"},
            {"day": "WED", "period": 4, "section": "IV AIML-A", "subject": "CN", "faculty": "Dr. MultiSec"},
        ]
        critiques = FacultyWorkloadAgent.audit(slots_multi_sec)
        vetoes = [c for c in critiques if c.severity == "SOFT_PENALTY" and c.rule_id == "RULE_F11_EXCESSIVE_CONSECUTIVE_TEACHING"]
        assert len(vetoes) == 1
        assert "4 consecutive teaching periods on WED (Periods 1-4)" in vetoes[0].message

        vote = FacultyWorkloadAgent.cast_vote(slots_multi_sec)
        assert vote.vote == "APPROVE"

    def test_multi_agent_3_hours_approved_with_soft_penalty(self):
        """3 consecutive hours (e.g. 3-hour lab or 3 theory lectures) is legally permitted (approves vote)."""
        slots_3h = [
            {"day": "THU", "period": 1, "section": "II CS-A", "subject": "DS", "faculty": "Dr. Normal"},
            {"day": "THU", "period": 2, "section": "II CS-A", "subject": "DS", "faculty": "Dr. Normal"},
            {"day": "THU", "period": 3, "section": "II CS-A", "subject": "DS", "faculty": "Dr. Normal"},
        ]
        critiques = FacultyWorkloadAgent.audit(slots_3h)
        # No HARD_VETO
        hard_vetoes = [c for c in critiques if c.severity == "HARD_VETO"]
        assert len(hard_vetoes) == 0

        # Has SOFT_PENALTY informational notice
        soft_penalties = [c for c in critiques if c.rule_id == "RULE_F11_CONSECUTIVE_LECTURES"]
        assert len(soft_penalties) == 1
        assert "3 consecutive teaching periods on THU (Periods 1-3)" in soft_penalties[0].message

        vote = FacultyWorkloadAgent.cast_vote(slots_3h)
        assert vote.vote == "APPROVE"

    def test_multi_agent_lunch_break_decouples_consecutive_hours(self):
        """Lunch break between P5 and P6 separates morning and afternoon; does not cause a veto."""
        slots_lunch = [
            {"day": "FRI", "period": 4, "section": "II DS-A", "subject": "DB", "faculty": "Dr. LunchReset"},
            {"day": "FRI", "period": 5, "section": "II DS-A", "subject": "DB", "faculty": "Dr. LunchReset"},
            # Lunch Break: 12:40 to 13:40
            {"day": "FRI", "period": 6, "section": "II DS-B", "subject": "DB", "faculty": "Dr. LunchReset"},
            {"day": "FRI", "period": 7, "section": "II DS-B", "subject": "DB", "faculty": "Dr. LunchReset"},
        ]
        critiques = FacultyWorkloadAgent.audit(slots_lunch)
        hard_vetoes = [c for c in critiques if c.severity == "HARD_VETO"]
        assert len(hard_vetoes) == 0

        vote = FacultyWorkloadAgent.cast_vote(slots_lunch)
        assert vote.vote == "APPROVE"

    def test_conflict_checker_extended_audit_detects_consecutive_hours_violation(self):
        checker = ConflictChecker()
        slots_violation = [
            {"day": "MON", "period": 1, "section": "SEC_A", "subject": "ML", "faculty": "Dr. Heavy", "room": "NB-101"},
            {"day": "MON", "period": 2, "section": "SEC_B", "subject": "ML", "faculty": "Dr. Heavy", "room": "NB-102"},
            {"day": "MON", "period": 3, "section": "SEC_C", "subject": "ML", "faculty": "Dr. Heavy", "room": "NB-103"},
            {"day": "MON", "period": 4, "section": "SEC_D", "subject": "ML", "faculty": "Dr. Heavy", "room": "NB-104"},
        ]
        report = checker.detect(slots_violation, check_extended_rules=True)
        assert report.faculty_consecutive_clashes == 1
        assert report.is_valid is False
        consec_details = [d for d in report.details if d.clash_type == "FACULTY_CONSECUTIVE_LIMIT"]
        assert len(consec_details) == 1
        assert "exceeding max 3-hour limit" in consec_details[0].message

    def test_cp_sat_solver_hard_constraint_prevents_4_consecutive_hours(self):
        """CP-SAT solver model will not schedule 4 consecutive hours in morning block."""
        cfg = SolverConfig(timeout_seconds=5, use_hierarchical=False)
        solver = CPSATSolver(config=cfg)

        sections = [{"id": "SEC1", "name": "II AIML-A", "student_count": 60}]
        # 4 single-slot lectures demanding same faculty on Monday
        section_subjects = [
            {"id": "SUB1", "subject_id": "SUB1", "section_id": "SEC1", "subject_code": "SUB1", "faculty_name": "Dr. Strict", "slots_needed": 1, "continuous_slots": 1},
            {"id": "SUB2", "subject_id": "SUB2", "section_id": "SEC1", "subject_code": "SUB2", "faculty_name": "Dr. Strict", "slots_needed": 1, "continuous_slots": 1},
            {"id": "SUB3", "subject_id": "SUB3", "section_id": "SEC1", "subject_code": "SUB3", "faculty_name": "Dr. Strict", "slots_needed": 1, "continuous_slots": 1},
            {"id": "SUB4", "subject_id": "SUB4", "section_id": "SEC1", "subject_code": "SUB4", "faculty_name": "Dr. Strict", "slots_needed": 1, "continuous_slots": 1},
        ]
        rooms = [{"id": "R1", "code": "NB101", "room_type": "classroom", "capacity": 60}]
        # Only 4 morning slots available: P1, P2, P3, P4 on MON
        time_slots = [
            {"id": "TS1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "TS2", "day": "MON", "period": 2, "is_blocked": False},
            {"id": "TS3", "day": "MON", "period": 3, "is_blocked": False},
            {"id": "TS4", "day": "MON", "period": 4, "is_blocked": False},
        ]

        # The solver cannot schedule all 4 slots for Dr. Strict because sum(P1, P2, P3, P4) <= 3
        # It must prove INFEASIBLE or fail to assign all 4 slots
        res = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
        )
        assert res["status"] in ("INFEASIBLE", "MODEL_INVALID") or len(res.get("entries", [])) < 4

    def test_cp_sat_solver_hard_constraint_prevents_4_consecutive_hours_across_spelling_variants(self):
        """Cross-section spelling variants (Dr. Strict vs DR. STRICT) are canonically indexed and capped at 3 hours."""
        cfg = SolverConfig(timeout_seconds=5, use_hierarchical=False)
        solver = CPSATSolver(config=cfg)

        sections = [
            {"id": "SEC1", "name": "II AIML-A", "student_count": 60},
            {"id": "SEC2", "name": "II AIML-B", "student_count": 60},
        ]
        # 2 slots in Sec 1 with "Dr. Strict", 2 slots in Sec 2 with "DR. STRICT"
        section_subjects = [
            {"id": "SUB1", "subject_id": "SUB1", "section_id": "SEC1", "subject_code": "SUB1", "faculty_name": "Dr. Strict", "slots_needed": 2, "continuous_slots": 1},
            {"id": "SUB2", "subject_id": "SUB2", "section_id": "SEC2", "subject_code": "SUB2", "faculty_name": "DR. STRICT", "slots_needed": 2, "continuous_slots": 1},
        ]
        rooms = [
            {"id": "R1", "code": "NB101", "room_type": "classroom", "capacity": 60},
            {"id": "R2", "code": "NB102", "room_type": "classroom", "capacity": 60},
        ]
        # Only 4 morning slots available: P1, P2, P3, P4 on MON
        time_slots = [
            {"id": "TS1", "day": "MON", "period": 1, "is_blocked": False},
            {"id": "TS2", "day": "MON", "period": 2, "is_blocked": False},
            {"id": "TS3", "day": "MON", "period": 3, "is_blocked": False},
            {"id": "TS4", "day": "MON", "period": 4, "is_blocked": False},
        ]

        # Total needed is 4 slots, but Dr. Strict cannot teach >3 hours on MON
        res = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
        )
        assert res["status"] in ("INFEASIBLE", "MODEL_INVALID") or len(res.get("entries", [])) < 4

    def test_conflict_checker_ignores_room_numbers_in_faculty_field(self):
        """Room codes and numeric room numbers in faculty fields do not produce false consecutive faculty clashes."""
        checker = ConflictChecker()
        slots_with_room_as_faculty = [
            {"day": "FRI", "period": 1, "section": "III AIML-C", "subject": "CV", "faculty": "418", "room": "418"},
            {"day": "FRI", "period": 2, "section": "III AIML-C", "subject": "CRT-FSD", "faculty": "418", "room": "418"},
            {"day": "FRI", "period": 3, "section": "III AIML-C", "subject": "WT", "faculty": "418", "room": "418"},
            {"day": "FRI", "period": 4, "section": "III AIML-C", "subject": "ADS", "faculty": "418", "room": "418"},
            {"day": "TUE", "period": 1, "section": "III AIML-F", "subject": "QALR", "faculty": "NB-518", "room": "NB-518"},
            {"day": "TUE", "period": 2, "section": "III AIML-F", "subject": "FIP", "faculty": "NB-518", "room": "NB-518"},
            {"day": "TUE", "period": 3, "section": "III AIML-F", "subject": "DL", "faculty": "NB-518", "room": "NB-518"},
            {"day": "TUE", "period": 4, "section": "III AIML-F", "subject": "CRT-FSD", "faculty": "NB-518", "room": "NB-518"},
        ]
        report = checker.detect(slots_with_room_as_faculty, check_extended_rules=True)
        assert report.faculty_consecutive_clashes == 0

    def test_dynamic_calendar_4p_lab_honored_while_default_stays_3(self):
        slots_4h = [
            {"day": "MON", "period": p, "section": "G1", "subject": "MOD0", "subject_type": "P",
             "faculty": "Dr. LabFour", "room": "R1"}
            for p in (1, 2, 3, 4)
        ]
        # Default / unconfigured tenant strictly enforces <= 3
        rep_default = ConflictChecker().detect(slots_4h, check_extended_rules=True)
        assert rep_default.faculty_consecutive_clashes == 1

        # Dynamic-calendar tenant with explicit continuous_slots=4 practical allows Dr. LabFour
        ts = [{"id": f"MON_{p}", "day": "MON", "period": p, "start_time": f"{7+p:02}:00",
               "end_time": f"{8+p:02}:00", "shift_id": "EARLY", "is_blocked": False} for p in (1, 2, 3, 4)]
        ctx = {
            "section_subjects": [{"subject_type": "P", "continuous_slots": 4, "faculty_name": "Dr. LabFour"}],
            "time_slots": ts,
        }
        rep_dyn = ConflictChecker(time_slots=ts, allow_dynamic_calendar=True).detect(
            slots_4h, check_extended_rules=True, context=ctx
        )
        assert rep_dyn.faculty_consecutive_clashes == 0

        # Lecture-only faculty without a configured 4p practical STILL enforces <= 3
        lec_4h = [dict(r, subject="MOD1", subject_type="L", faculty="Dr. LecOnly") for r in slots_4h]
        rep_lec = ConflictChecker(time_slots=ts, allow_dynamic_calendar=True).detect(
            lec_4h, check_extended_rules=True, context=ctx
        )
        assert rep_lec.faculty_consecutive_clashes == 1
