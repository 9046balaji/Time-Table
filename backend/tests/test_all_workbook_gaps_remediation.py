import pytest
from backend.solver.constraints import ConstraintRules
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from backend.app.services.multi_agent_scheduler import (
    FacultyWorkloadAgent,
    SectionCurriculumAgent,
)


class TestWorkbookGapsRemediationSuite:
    """Comprehensive test suite covering all 25 items from the 8-workbook comparison report."""

    # -------------------------------------------------------------------------
    # Phase 1: Faculty Designation & Workload Hierarchy (Rule W1, F-01..F-04)
    # -------------------------------------------------------------------------
    def test_w1_all_11_faculty_designations(self):
        """Rule W1: All 11 academic designations must map to exact statutory caps and ranges."""
        expected_caps = {
            "Dean": 6,
            "Associate Dean": 6,
            "Head of Department": 10,
            "HOD": 10,
            "Associate Professor Academic Lead": 14,
            "Academic Lead": 14,
            "Professor": 14,
            "Associate Professor": 14,
            "CAP": 14,
            "Assistant Professor Senior": 18,
            "Senior Assistant Professor": 18,
            "Assistant Professor": 18,
            "Contract Faculty": 18,
            "Teaching Associate": 18,
            "ERA": 8,
            "Programmer / TA": 20,
            "Programmer": 20,
            "Teaching Assistant": 20,
            "TA": 20,
        }
        for desig, expected_cap in expected_caps.items():
            cap = ConstraintRules.get_max_faculty_hours(desig)
            assert cap == expected_cap, f"Expected {expected_cap}h cap for {desig}, got {cap}h"

    def test_w1_designation_normalization_aliases(self):
        """Rule W1: Alias resolution handles abbreviation variations gracefully."""
        assert ConstraintRules.normalize_faculty_rank("Assoc Prof") == "Associate Professor"
        assert ConstraintRules.normalize_faculty_rank("Asst Prof") == "Assistant Professor"
        assert ConstraintRules.normalize_faculty_rank("Sr. Asst Prof") == "Assistant Professor Senior"
        assert ConstraintRules.normalize_faculty_rank("Head of the Department") == "Head of Department"
        assert ConstraintRules.normalize_faculty_rank("HOD") == "Head of Department"
        assert ConstraintRules.normalize_faculty_rank("PROG/TA") == "Programmer / TA"
        assert ConstraintRules.normalize_faculty_rank("TA") == "Teaching Assistant"
        assert ConstraintRules.normalize_faculty_rank("ERA") == "ERA"
        assert ConstraintRules.normalize_faculty_rank("CAP") == "CAP"

    def test_w1_prescribed_workload_range_and_date_repair(self):
        """Rule F-14: Workload ranges like '16-18' and date-corrupted strings are correctly repaired."""
        # Range string
        res_range = ConstraintRules.parse_prescribed_workload("16-18")
        assert res_range["min_hours"] == 16
        assert res_range["max_hours"] == 18
        assert res_range["is_numeric"] is True

        # Excel date corruption e.g. "2026-08-10" -> "8-10"
        res_date1 = ConstraintRules.parse_prescribed_workload("2026-08-10")
        assert res_date1["min_hours"] == 8
        assert res_date1["max_hours"] == 10
        assert res_date1["date_repaired"] is True

        res_date2 = ConstraintRules.parse_prescribed_workload("2026-04-06")
        assert res_date2["min_hours"] == 4
        assert res_date2["max_hours"] == 6

        # Numeric value
        res_num = ConstraintRules.parse_prescribed_workload(14)
        assert res_num["min_hours"] == 14
        assert res_num["max_hours"] == 14

        # Non-numeric text comment
        res_comment = ConstraintRules.parse_prescribed_workload("Only CS Spl. courses")
        assert res_comment["is_comment"] is True
        assert res_comment["max_hours"] == 20

    # -------------------------------------------------------------------------
    # Phase 2: Room Inventory & Special Slots (Rule R-04, R-05, R-07, R-11)
    # -------------------------------------------------------------------------
    def test_r04_gpu_rooms_expansion(self):
        """Rule R-04: Confirmed GPU rooms include AFTF-7E, AFF-09, AFF-10."""
        gpu_rooms = ConstraintRules.get_gpu_lab_rooms()
        assert "AFTF-7E" in gpu_rooms
        assert "AFF-09" in gpu_rooms
        assert "AFF-10" in gpu_rooms
        assert "AFTF-12" in gpu_rooms
        assert "AFTF-13" in gpu_rooms
        assert "AFTF-14" in gpu_rooms

    def test_r05_library_labs_registered(self):
        """Rule R-05 & R-06: Central library labs (LIB-LAB-1, LIB-LAB-2) are registered lab rooms."""
        labs = ConstraintRules.get_lab_rooms()
        assert "LIB-LAB-1" in labs
        assert "LIB-LAB-2" in labs

    def test_r07_saturday_period_8_is_policy_controlled(self):
        """SAT/P8 has no static block; approved SAT_P8 policy controls it."""
        assert ConstraintRules.is_saturday_period_8_blocked("SAT", 8) is False
        assert ConstraintRules.is_saturday_period_8_blocked("SATURDAY", 8) is False
        assert ConstraintRules.is_saturday_period_8_blocked("SAT", 7) is False
        assert ConstraintRules.is_saturday_period_8_blocked("FRI", 8) is False

    def test_r11_reserved_room_nb219(self):
        """Rule R-11: Dynamic institutional reservation rejects NB-219 without blocking other tenants globally."""
        assert ConstraintRules.is_room_available("NB-219") is True
        prev = set(ConstraintRules.RESERVED_ROOM_CODES)
        try:
            ConstraintRules.RESERVED_ROOM_CODES.update({"219", "NB219", "NB-219"})
            assert ConstraintRules.is_room_available("NB-219") is False
            assert ConstraintRules.is_room_available("NB219") is False
            assert ConstraintRules.is_room_available("219") is False
            assert ConstraintRules.is_room_available("NB607") is True
            assert ConstraintRules.is_room_available("AFTF-12") is True
        finally:
            ConstraintRules.RESERVED_ROOM_CODES.clear()
            ConstraintRules.RESERVED_ROOM_CODES.update(prev)

    # -------------------------------------------------------------------------
    # Phase 3: Pedagogical & Curriculum Rules (Rules S11, Y2, Y3, G8, G9)
    # -------------------------------------------------------------------------
    def test_g09_blank_morning_senior_and_pg_cohorts(self):
        """Rule G9: Blank morning (P1-P2) applies to 4th-Year UG + all PG + all BS(DS)."""
        assert ConstraintRules.is_blank_morning_cohort("IV AIML-A") is True
        assert ConstraintRules.is_blank_morning_cohort("IV DS-A") is True
        assert ConstraintRules.is_blank_morning_cohort("I MTECH(DS)") is True
        assert ConstraintRules.is_blank_morning_cohort("II MSC(DS)") is True
        assert ConstraintRules.is_blank_morning_cohort("I BS(DS)") is True
        assert ConstraintRules.is_blank_morning_cohort("II AIML-A") is False
        assert ConstraintRules.is_blank_morning_cohort("III CSBS") is False

    def test_g08_iv_ds_thursday_p1_named_exception(self):
        """Rule G8: IV DS Thursday Period 1 is a whitelisted exception for TSAF class."""
        assert ConstraintRules.is_named_blank_morning_exception("IV DS-A", "THU", 1, "TSAF") is True
        assert ConstraintRules.is_named_blank_morning_exception("IV DS", "THURSDAY", 1, "TSAF") is True
        assert ConstraintRules.is_named_blank_morning_exception("IV DS-A", "MON", 1, "TSAF") is False
        assert ConstraintRules.is_named_blank_morning_exception("IV AIML-A", "THU", 1, "TSAF") is False

    def test_s11_wednesday_counselling_per_section_optional(self):
        """Rule S11: Counselling on Wednesday P5 is optional; sections with no counselling can hold classes."""
        # Section with counselling rejects regular subject on Wed P5
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "DATA STRUCTURES", section_has_counselling=True) is False
        # Section with counselling allows counselling/mentoring
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "COUNSELLING", section_has_counselling=True) is True
        # Section with NO counselling (like II DS-A) is permitted to schedule regular lectures
        assert ConstraintRules.check_wednesday_counselling_lock("WED", 5, "DATA STRUCTURES", section_has_counselling=False) is True

    # -------------------------------------------------------------------------
    # Phase 4 & 5: Session Lengths & Multi-Agent Audits (Rules G-05, G-06, F-18, T-08)
    # -------------------------------------------------------------------------
    def test_multi_agent_section_overload_audit(self):
        """Rule 10: FacultyWorkloadAgent alerts if faculty teaches 6+ distinct sections."""
        slots = [
            {"day": "MON", "period": i + 1, "section": f"SEC_{i}", "faculty": "Dr. High Load"}
            for i in range(7)
        ]
        critiques = FacultyWorkloadAgent.audit(slots)
        spread_critiques = [c for c in critiques if c.rule_id == "SC-01_SECTION_SPREAD"]
        assert len(spread_critiques) > 0
        assert "7 sections" in spread_critiques[0].message

    def test_multi_agent_large_lab_and_idp_staffing(self):
        """Rules F-18 & T-08: SectionCurriculumAgent audits lab staffing (>40 students) and IDP staffing."""
        # Large lab with only 1 instructor
        large_lab_slot = [
            {
                "day": "MON",
                "period": 3,
                "section": "II AIML-A",
                "subject": "AI LAB(P)",
                "subject_type": "P",
                "strength": 55,
                "faculty": "Dr. Lead Only",
            }
        ]
        critiques_lab = SectionCurriculumAgent.audit(large_lab_slot)
        lab_staff_critiques = [c for c in critiques_lab if c.rule_id == "RULE_F18_LAB_STAFFING"]
        assert len(lab_staff_critiques) > 0
        assert "requires Lab Lead + at least 1 TA" in lab_staff_critiques[0].message

        # IDP session with only 1 instructor
        idp_slot = [
            {
                "day": "TUE",
                "period": 3,
                "section": "III AIML-A",
                "subject": "IDP",
                "subject_type": "IDP",
                "faculty": "Dr. Solo",
            }
        ]
        critiques_idp = SectionCurriculumAgent.audit(idp_slot)
        idp_staff_critiques = [c for c in critiques_idp if c.rule_id == "RULE_T08_IDP_STAFFING"]
        assert len(idp_staff_critiques) > 0
        assert "Rule T-08 specifies 2 TAs" in idp_staff_critiques[0].message

    def test_multi_agent_subject_spread_and_fatigue_guardrails(self):
        """Rule 10 & F-10/F-11: FacultyWorkloadAgent audits 6+ subjects, >70% practicals, and 3+ consecutive lectures."""
        # 1. 6+ distinct subjects (e.g. Mr. Satyajeet Prakash)
        spread_slots = [
            {"day": "MON", "period": i + 1, "section": "SEC_A", "subject": f"SUBJ_{i}", "faculty": "Mr. Wide Scope"}
            for i in range(6)
        ]
        critiques_spread = FacultyWorkloadAgent.audit(spread_slots)
        subj_critiques = [c for c in critiques_spread if c.rule_id == "SC-01_SUBJECT_SPREAD"]
        assert len(subj_critiques) > 0
        assert "6 distinct subjects" in subj_critiques[0].message

        # 2. >70% practicals for regular faculty
        p_slots = [
            {"day": "MON", "period": 1, "section": "SEC_A", "subject": "OS", "subject_type": "L", "faculty": "Dr. Lab Heavy"},
            {"day": "MON", "period": 2, "section": "SEC_A", "subject": "OS LAB(P)", "subject_type": "P", "faculty": "Dr. Lab Heavy"},
            {"day": "TUE", "period": 3, "section": "SEC_A", "subject": "DS LAB(P)", "subject_type": "P", "faculty": "Dr. Lab Heavy"},
            {"day": "WED", "period": 4, "section": "SEC_A", "subject": "AI LAB(P)", "subject_type": "P", "faculty": "Dr. Lab Heavy"},
            {"day": "THU", "period": 5, "section": "SEC_A", "subject": "ML LAB(P)", "subject_type": "P", "faculty": "Dr. Lab Heavy"},
            {"day": "FRI", "period": 6, "section": "SEC_A", "subject": "CV LAB(P)", "subject_type": "P", "faculty": "Dr. Lab Heavy"},
            {"day": "SAT", "period": 7, "section": "SEC_A", "subject": "DL LAB(P)", "subject_type": "P", "faculty": "Dr. Lab Heavy"},
        ]
        critiques_p = FacultyWorkloadAgent.audit(p_slots)
        p_critiques = [c for c in critiques_p if c.rule_id == "RULE_F10_HIGH_P_RATIO"]
        assert len(p_critiques) > 0
        assert "high practical teaching ratio" in p_critiques[0].message

        # 3. 3+ consecutive lectures in one day (e.g. Sat P3-P4-P5)
        consec_slots = [
            {"day": "SAT", "period": 3, "section": "SEC_A", "subject": "MATHS", "faculty": "Mr. Marathon"},
            {"day": "SAT", "period": 4, "section": "SEC_B", "subject": "MATHS", "faculty": "Mr. Marathon"},
            {"day": "SAT", "period": 5, "section": "SEC_C", "subject": "MATHS", "faculty": "Mr. Marathon"},
        ]
        critiques_consec = FacultyWorkloadAgent.audit(consec_slots)
        consec_critiques = [c for c in critiques_consec if c.rule_id == "RULE_F11_CONSECUTIVE_LECTURES"]
        assert len(consec_critiques) > 0
        assert "3 consecutive teaching periods on SAT (Periods 3-5)" in consec_critiques[0].message

    def test_csat_solver_keeps_unapproved_activities_scheduled_and_skips_internship_sections(self):
        """Only approved Library/SL activities bypass resources; internships remain excluded."""
        # These labels alone do not establish an approved Library/SL exception.
        assert CPSATSolver.is_self_directed_subject("L", "NPTEL-AI") is False
        assert CPSATSolver.is_self_directed_subject("ONLINE", "MOOC-CLOUD") is False
        assert CPSATSolver.is_self_directed_subject("L", "NCC") is False
        assert CPSATSolver.is_self_directed_subject("L", "NSS") is False

        # 2. Solver skips full internship sections
        solver = CPSATSolver()
        sections = [
            {"id": "SEC_REGULAR", "name": "II AIML-A", "year_level": 2, "student_count": 60},
            {"id": "SEC_INTERN", "name": "II MTECH(DS)", "year_level": 2, "student_count": 60, "is_internship_semester": True},
        ]
        section_subjects = [
            {"section_id": "SEC_REGULAR", "subject_id": "SUB1", "subject_code": "OS", "subject_type": "L", "total_slots_needed": 3}
        ]
        rooms = [{"id": "R1", "code": "NB-601", "room_type": "classroom", "capacity": 60}]
        time_slots = [
            {"id": f"TS_{d}_{p}", "day": d, "period": p, "is_blocked": False}
            for d in ["MON", "TUE", "WED"]
            for p in range(1, 9)
        ]
        res = solver.solve(sections=sections, section_subjects=section_subjects, rooms=rooms, time_slots=time_slots)
        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        # Ensure only SEC_REGULAR entries are produced
        assigned_secs = {entry["section_id"] for entry in res["entries"]}
        assert "SEC_REGULAR" in assigned_secs
        assert "SEC_INTERN" not in assigned_secs

    # -------------------------------------------------------------------------
    # Phase 6: Code Audit & Verification Report Gaps (Fixes F1 - F8)
    # -------------------------------------------------------------------------
    def test_f02_tokenized_blank_morning_cohort(self):
        """Fix F2 / Conflict R7: Token-based blank morning matching avoids false positives on DIV-A."""
        # True senior/PG cohorts
        assert ConstraintRules.is_blank_morning_cohort("IV AIML-A") is True
        assert ConstraintRules.is_blank_morning_cohort("IV-AIML-B") is True
        assert ConstraintRules.is_blank_morning_cohort("IV CSBS") is True
        assert ConstraintRules.is_blank_morning_cohort("I MTECH(DS)") is True
        assert ConstraintRules.is_blank_morning_cohort("II MSC(DS)") is True
        assert ConstraintRules.is_blank_morning_cohort("I BS(DS)") is True
        assert ConstraintRules.is_blank_morning_cohort("II BS-DS") is True

        # Non-senior cohorts with substring 'IV' (e.g. DIV-A)
        assert ConstraintRules.is_blank_morning_cohort("DIV-A") is False
        assert ConstraintRules.is_blank_morning_cohort("ACTIVE-DIV-1") is False
        assert ConstraintRules.is_blank_morning_cohort("II AIML-A") is False
        assert ConstraintRules.is_blank_morning_cohort("III CSBS") is False

    def test_f03_is_sl_subject_excludes_bare_learning(self):
        """Fix F3 / Conflict R8: Bare 'LEARNING' is excluded; real courses not misclassified as SL/EL."""
        # Real curriculum courses containing 'Learning' must NOT be classified as SL
        assert ConstraintRules.is_sl_subject(sub_code="ML", name="MACHINE LEARNING") is False
        assert ConstraintRules.is_sl_subject(sub_code="DL", name="DEEP LEARNING") is False
        assert ConstraintRules.is_sl_subject(sub_code="RL", name="REINFORCEMENT LEARNING") is False
        assert ConstraintRules.is_sl_subject(sub_code="AML", name="APPLIED MACHINE LEARNING") is False

        # Legitimate Self-Learning subjects
        assert ConstraintRules.is_sl_subject(sub_code="SL") is True
        assert ConstraintRules.is_sl_subject(sub_code="SL/EL") is True
        assert ConstraintRules.is_sl_subject(sub_code="SL_EL") is True
        assert ConstraintRules.is_sl_subject(name="SELF-LEARNING") is True
        assert ConstraintRules.is_sl_subject(name="SELF LEARNING") is True

        # In 4th-year SL/EL protection check
        assert ConstraintRules.check_4th_year_slel_slot_protection("MON", 3, "MACHINE LEARNING", is_4th_year=True) is True
        assert ConstraintRules.check_4th_year_slel_slot_protection("MON", 3, "DEEP LEARNING", is_4th_year=True) is True

    def test_f05_section_weekly_quotas_empirical_slot_ranges(self):
        """Fix F5 / Conflict R3: Section quota validation accepts empirical timetable slot ranges."""
        # Ground truth realistic slot counts: 72 slots for 3rd year, 42 for 2nd year, 38 for 4th year
        slots = []
        for p in range(42):
            slots.append({"section": "II AIML-A", "subject": "CS201", "type": "L"})
        for p in range(72):
            slots.append({"section": "III AIML-A", "subject": "CS301", "type": "L"})
        for p in range(38):
            slots.append({"section": "IV AIML-A", "subject": "CS401", "type": "L"})

        res = ConstraintRules.validate_section_weekly_quotas(slots)
        assert res["is_compliant"] is True
        assert res["deviation_count"] == 0

    def test_gap05_library_lab_reserved_windows(self):
        """Rule R-05 & R-06 / Gap Row 5: Central Library computer labs have dedicated booking windows."""
        # LIB-LAB-1 reserved MON, THU, WED P3-P5
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-1", "MON", 3) is True
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-1", "MON", 5) is True
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-1", "THU", 4) is True
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-1", "WED", 3) is True
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-1", "MON", 1) is False
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-1", "FRI", 3) is False

        # LIB-LAB-2 reserved WED P3-P4
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-2", "WED", 3) is True
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-2", "WED", 4) is True
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-2", "WED", 5) is False
        assert ConstraintRules.is_library_lab_slot_reserved("LIB-LAB-2", "MON", 3) is False

    def test_year4_sl_window_is_p1_p2_for_every_section_on_all_six_days(self):
        """Year-4 SL occupies exactly its two first periods on every teaching day."""
        assert ConstraintRules.check_4th_year_slel_slot_protection("MON", 3, "SL/EL", is_4th_year=True, section_name="IV AIML-A") is False
        assert ConstraintRules.check_4th_year_slel_slot_protection("SAT", 1, "SL/EL", is_4th_year=True, section_name="IV AIML-A") is True
        assert ConstraintRules.check_4th_year_slel_slot_protection("SAT", 2, "SL/EL", is_4th_year=True, section_name="IV AIML-E") is True
        assert ConstraintRules.check_4th_year_slel_slot_protection("SAT", 6, "SL/EL", is_4th_year=True, section_name="IV AIML-E") is False
        assert ConstraintRules.check_4th_year_slel_slot_protection("SAT", 1, "CS401", is_4th_year=True) is False
        assert ConstraintRules.check_4th_year_slel_slot_protection("THU", 1, "TSAF", is_4th_year=True, section_name="IV DS") is False

    def test_gap10_lab_only_faculty_detection(self):
        """Rule F-15 / Action List 14: Confirmed L=0 faculty are detected as lab-only instructors."""
        # TAs and Programmers
        assert ConstraintRules.is_lab_only_faculty("B. VENKAT", faculty_cadre="Teaching Assistant") is True
        assert ConstraintRules.is_lab_only_faculty("Mr. N. Murali Krishna", faculty_cadre="Programmer / TA") is True

        # Confirmed L=0 regular faculty
        assert ConstraintRules.is_lab_only_faculty("Mr. Anirudh Khade") is True
        assert ConstraintRules.is_lab_only_faculty("Ms M Sravika") is True
        assert ConstraintRules.is_lab_only_faculty("Ms Manasa") is True
        assert ConstraintRules.is_lab_only_faculty("Mr K Phanindra") is True
        assert ConstraintRules.is_lab_only_faculty("Mr. S. Uday Kiran") is True

        # Regular theory professors
        assert ConstraintRules.is_lab_only_faculty("Dr. D. Venkatesulu", faculty_cadre="Dean") is False
        assert ConstraintRules.is_lab_only_faculty("Dr. Eva Patel", faculty_cadre="Professor") is False

    def test_gap07_3rd_year_curriculum_requirements(self):
        """Rule Y2 & Gap Row 7: Requirements come from approved institutional policy, never hardcoded defaults."""
        # Without approved institutional policy, no VFSTR demands are fabricated
        assert ConstraintRules.get_3rd_year_curriculum_requirements("III AIML") == {}
        assert ConstraintRules.get_3rd_year_curriculum_requirements("III BS(DS)") == {}

        eng_req = ConstraintRules.get_3rd_year_curriculum_requirements(
            "III AIML",
            policy_requirements={"IDP": 2, "CRT": 4, "QALR": 3, "MINOR_HONORS": 4},
        )
        assert eng_req == {"IDP": 2, "CRT": 4, "QALR": 3, "MINOR_HONORS": 4}

        bs_req = ConstraintRules.get_3rd_year_curriculum_requirements(
            "III BS(DS)",
            policy_requirements={"IDP": 0, "CRT": 0, "QALR": 3, "OE": 1, "MINOR_HONORS": 4, "SL": 0},
        )
        assert bs_req["IDP"] == 0
        assert bs_req["CRT"] == 0
        assert bs_req["QALR"] == 3
        assert bs_req["OE"] == 1
        assert bs_req["MINOR_HONORS"] == 4

    def test_parse_for_timetable_bundling(self):
        """Rule F1 / Gap Row 9 / Action List 14: Parser extracts 'For Time Table' directives from allotment sheets."""
        from backend.parser.excel_parser import ExcelTimetableParser
        import os

        allotment_file = "time_table/Section wise Faculty Allotment for 26 - 27 I Semester 01.09.2026 (2).xlsx"
        if os.path.exists(allotment_file):
            bundling = ExcelTimetableParser.parse_for_timetable_bundling(allotment_file)
            assert len(bundling) > 0
            # Confirm CSBS with DS directive is found
            csbs_links = [b for b in bundling if "CSBS" in b["source_sheet"].upper()]
            assert len(csbs_links) > 0
            assert any("DS" in b["partner_section"].upper() for b in csbs_links)

    def test_f01_blank_morning_cohort_skips_empty_p1_penalty(self):
        """Fix F1 / Conflict R2: Empty Period 1 penalty is skipped for blank morning cohorts."""
        solver = CPSATSolver()
        sections = [
            {"id": "SEC_SENIOR", "name": "IV AIML-A", "year_level": 4, "student_count": 60},
        ]
        section_subjects = [
            {"section_id": "SEC_SENIOR", "subject_id": "SUB1", "subject_code": "NLP", "subject_type": "L", "total_slots_needed": 3}
        ]
        rooms = [{"id": "R1", "code": "NB-601", "room_type": "classroom", "capacity": 60}]
        time_slots = [
            {"id": f"TS_{d}_{p}", "day": d, "period": p, "is_blocked": False}
            for d in ["MON", "TUE", "WED"]
            for p in range(1, 9)
        ]
        res = solver.solve(sections=sections, section_subjects=section_subjects, rooms=rooms, time_slots=time_slots)
        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        # In blank morning cohort (4th-year), P1 should NOT be occupied by regular lecture
        entries = res["entries"]
        p1_entries = [e for e in entries if e["time_slot_id"].endswith("_1")]
        assert len(p1_entries) == 0, f"Expected 0 P1 entries for senior cohort, got {len(p1_entries)}"

    def test_f04_faculty_workload_cap_in_solver(self):
        """Fix F4 / Gap Row 4: Weekly faculty workload is constrained by statutory cadre bounds."""
        solver = CPSATSolver(SolverConfig(algorithm="CP-SAT", use_hierarchical=False, timeout_seconds=10))
        sections = [
            {"id": f"SEC_{i}", "name": f"II AIML-{chr(65+i)}", "year_level": 2, "student_count": 60}
            for i in range(4)
        ]
        # Total needed = 8 slots, exactly equals Dean abs_max = 8
        section_subjects = [
            {
                "section_id": f"SEC_{i}",
                "subject_id": f"SUB_{i}",
                "subject_code": f"MATH_{i}",
                "subject_type": "L",
                "total_slots_needed": 2,
                "faculty_name": "Dr. Dean Faculty"
            }
            for i in range(4)
        ]
        rooms = [{"id": "R1", "code": "NB-601", "room_type": "classroom", "capacity": 60}]
        time_slots = [
            {"id": f"TS_{d}_{p}", "day": d, "period": p, "is_blocked": False}
            for d in ["MON", "TUE", "WED", "THU", "FRI"]
            for p in range(1, 9)
        ]
        faculty_cadres = {"Dr. Dean Faculty": "Dean"}
        res = solver.solve(
            sections=sections,
            section_subjects=section_subjects,
            rooms=rooms,
            time_slots=time_slots,
            faculty_cadres=faculty_cadres
        )
        assert res["status"] in ("OPTIMAL", "FEASIBLE")
        dean_slots = [e for e in res["entries"] if e.get("faculty_name") == "Dr. Dean Faculty"]
        # Absolute max for Dean is 8
        assert len(dean_slots) <= 8

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
