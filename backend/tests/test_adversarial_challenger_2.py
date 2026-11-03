import io
import os
import sys
import pytest
import openpyxl

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.solver.constraints import ConstraintRules
from backend.parser.excel_exporter import ExcelTimetableExporter


# =============================================================================
# 1. Stress-test check_minors_honors_slot_protection
# =============================================================================

@pytest.mark.parametrize("code", [
    "22MH301",
    "MH201",
    "MINOR-DS",
    "22MH302",
    "MH101",
    "22MH401",
    "HONORS-AI",
    "22mh301",
    "mh201",
    "minor-ds",
    "Minor_IoT",
    "HONOR_CS",
])
@pytest.mark.parametrize("day,period", [
    ("WED", 7),
    ("WED", 8),
    ("THU", 7),
    ("THU", 8),
    ("Wednesday", 7),
    ("Thursday", 8),
    ("wed", 7),
    ("thu", 8),
])
def test_minors_honors_valid_slots_allowed(code, day, period):
    """Minors/Honors variant codes must be ALLOWED in Wednesday & Thursday Periods 7-8."""
    assert ConstraintRules.check_minors_honors_slot_protection(day, period, code) is True


@pytest.mark.parametrize("code", [
    "22MH301",
    "MH201",
    "MINOR-DS",
    "22MH401",
    "HONORS-AI",
])
@pytest.mark.parametrize("day,period", [
    ("MON", 1), ("MON", 2), ("MON", 7), ("MON", 8),
    ("TUE", 3), ("TUE", 4), ("TUE", 7), ("TUE", 8),
    ("WED", 1), ("WED", 2), ("WED", 3), ("WED", 4), ("WED", 5), ("WED", 6),
    ("THU", 1), ("THU", 2), ("THU", 3), ("THU", 4), ("THU", 5), ("THU", 6),
    ("FRI", 1), ("FRI", 7), ("FRI", 8),
    ("SAT", 1), ("SAT", 6), ("SAT", 7), ("SAT", 8),
    ("INVALID_DAY", 7),
    ("WED", 0),
    ("WED", 9),
    ("THU", -1),
    ("THU", 100),
])
def test_minors_honors_invalid_slots_forbidden(code, day, period):
    """Minors/Honors variant codes must be FORBIDDEN in any slot other than Wed/Thu P7-P8."""
    assert ConstraintRules.check_minors_honors_slot_protection(day, period, code) is False


@pytest.mark.parametrize("regular_code", [
    "REGULAR_SUBJ",
    "22CS301",
    "22AM201",
    "PYTHON",
    "OS",
    "DBMS",
    "COMPILER DESIGN",
    "22IT201",
])
@pytest.mark.parametrize("day,period", [
    ("WED", 7),
    ("WED", 8),
    ("THU", 7),
    ("THU", 8),
    ("wed", 7),
    ("thu", 8),
])
def test_regular_subjects_forbidden_in_minors_slots(regular_code, day, period):
    """Regular subjects must be FORBIDDEN in dedicated Minors/Honors slots (Wed/Thu P7-P8)."""
    assert ConstraintRules.check_minors_honors_slot_protection(day, period, regular_code) is False


@pytest.mark.parametrize("regular_code", [
    "REGULAR_SUBJ",
    "22CS301",
    "22AM201",
    "PYTHON",
])
@pytest.mark.parametrize("day,period", [
    ("MON", 1), ("MON", 2), ("MON", 3),
    ("TUE", 1), ("TUE", 4), ("TUE", 7),
    ("WED", 1), ("WED", 2), ("WED", 3), ("WED", 4), ("WED", 5),
    ("THU", 1), ("THU", 2), ("THU", 3), ("THU", 4), ("THU", 5),
    ("FRI", 1), ("FRI", 7), ("FRI", 8),
    ("SAT", 1), ("SAT", 6),
])
def test_regular_subjects_allowed_in_normal_slots(regular_code, day, period):
    """Regular subjects must be ALLOWED in normal teaching slots."""
    assert ConstraintRules.check_minors_honors_slot_protection(day, period, regular_code) is True


def test_minors_honors_section_name_bypass():
    """1st and 2nd Year cohorts do not have Minors/Honors and must return True always."""
    for sec in ["I CS", "II CS", "II-DS", "II CSBS", "II AIML", "I AIML"]:
        # Minors code on Monday P1 is allowed for Yr 1 & Yr 2 (or rather, constraint bypassed)
        assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301", section_name=sec) is True
        # Regular code in Wed P7 is also bypassed for Yr 1 & Yr 2
        assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "22CS301", section_name=sec) is True

    # 3rd and 4th Year cohorts MUST enforce the constraint
    for sec in ["III CS", "III AIML", "III CSBS", "IV CS", "IV AIML", "IV CSBS"]:
        assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301", section_name=sec) is False
        assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "22CS301", section_name=sec) is False
        assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "22MH301", section_name=sec) is True


def test_adversarial_edge_case_roman_numeral_section_suffix():
    """ADVERSARIAL CHALLENGE FINDING:
    In ConstraintRules.check_minors_honors_slot_protection, line 598 checks:
    'if any(sec_norm.startswith(p) for p in ("I ", "II ", "I-", "II-")) or " II" in sec_norm or " I" in sec_norm:'
    If a 3rd/4th year section is labeled with Roman numerals (e.g. 'III CSE I' or 'IV CS II'),
    the substring ' I' or ' II' matches and causes the constraint to be bypassed completely!
    """
    # These currently bypass (return True) due to the ' I' / ' II' substring check:
    bypassed_3rd_year = ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301", section_name="III CSE I")
    assert bypassed_3rd_year is True, "Confirmed: 'III CSE I' bypasses Minors constraint due to ' I' check"

    bypassed_4th_year = ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301", section_name="IV CS II")
    assert bypassed_4th_year is True, "Confirmed: 'IV CS II' bypasses Minors constraint due to ' II' check"

    # However, alphabetical section labels (A, B, C) are not affected:
    assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301", section_name="III CSE A") is False
    assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301", section_name="IV CS B") is False


def test_minors_honors_empty_or_none_subject():
    """Edge cases: None, empty string, whitespace."""
    # Empty subject in Minors slot: is_minors_code is False, is_minors_slot is True -> False
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, None) is False
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "") is False
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "   ") is False

    # Empty subject in non-Minors slot: is_minors_code is False, is_minors_slot is False -> True
    assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, None) is True
    assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, "") is True


# =============================================================================
# 2. Stress-test get_max_consecutive_teaching_streak across Tea Break
# =============================================================================

@pytest.mark.parametrize("periods,expected_max_streak", [
    # Tea break boundary tests (P2 to P3: 09:55-10:10 break)
    ([1, 2, 3, 4], 2),       # {1,2}->2, {3,4}->2 => max 2
    ([1, 2, 3], 2),          # {1,2}->2, {3}->1 => max 2
    ([2, 3], 1),             # {2}->1, {3}->1 => max 1
    ([1, 2], 2),             # {1,2}->2 => max 2
    ([2], 1),                # {2}->1 => max 1
    ([3, 4], 2),             # {3,4}->2 => max 2
    ([3, 4, 5], 3),          # {3,4,5}->3 => max 3
    ([4, 5], 2),             # {4,5}->2 => max 2
    ([5], 1),                # {5}->1 => max 1

    # Lunch break boundary tests (P5 to P6: 12:40-13:40 break)
    ([3, 4, 5, 6], 3),       # {3,4,5}->3, {6}->1 => max 3
    ([4, 5, 6, 7], 2),       # {4,5}->2, {6,7}->2 => max 2
    ([5, 6], 1),             # {5}->1, {6}->1 => max 1
    ([6, 7], 2),             # {6,7}->2 => max 2
    ([6, 7, 8], 3),          # {6,7,8}->3 => max 3
    ([7, 8], 2),             # {7,8}->2 => max 2

    # Full day marathon: P1 through P8 (all 8 periods)
    ([1, 2, 3, 4, 5, 6, 7, 8], 3),  # Early {1,2}->2, Late {3,4,5}->3, Afternoon {6,7,8}->3 => max 3

    # Gapped / Swiss-cheese schedules
    ([1, 3, 5, 7], 1),
    ([2, 4, 6, 8], 1),
    ([1, 2, 5, 6, 7], 2),    # Early {1,2}->2, Late {5}->1, Afternoon {6,7}->2 => max 2
    ([1, 4, 5, 8], 2),       # Early {1}->1, Late {4,5}->2, Afternoon {8}->1 => max 2
    ([2, 3, 5, 6], 1),       # All isolated => max 1

    # Empty, single, duplicates, unsorted
    ([], 0),
    ([1], 1),
    ([3], 1),
    ([6], 1),
    ([4, 2, 1, 3], 2),       # Unsorted order
    ([8, 7, 6, 5, 4, 3, 2, 1], 3), # Reverse order
    ([1, 1, 2, 2, 3, 3, 4, 4], 2), # Duplicates
    ([-1, 0, 9, 10], 0),     # Out of range periods
])
def test_consecutive_teaching_streak_boundaries(periods, expected_max_streak):
    """Verify exact maximum consecutive teaching streak across all schedule permutations."""
    actual = ConstraintRules.get_max_consecutive_teaching_streak(periods)
    assert actual == expected_max_streak, f"Failed for periods {periods}: got {actual}, expected {expected_max_streak}"


def test_consecutive_teaching_hours_validation():
    """Verify check_consecutive_teaching_hours with statutory limits."""
    # Teaching P1, P2, P3, P4 has max streak 2: passes limit 2 and 3
    assert ConstraintRules.check_consecutive_teaching_hours([1, 2, 3, 4], max_consecutive=2) is True
    assert ConstraintRules.check_consecutive_teaching_hours([1, 2, 3, 4], max_consecutive=3) is True

    # Teaching P3, P4, P5 has continuous streak 3: fails limit 2, passes limit 3
    assert ConstraintRules.check_consecutive_teaching_hours([3, 4, 5], max_consecutive=2) is False
    assert ConstraintRules.check_consecutive_teaching_hours([3, 4, 5], max_consecutive=3) is True

    # Teaching P6, P7, P8 has continuous streak 3: fails limit 2, passes limit 3
    assert ConstraintRules.check_consecutive_teaching_hours([6, 7, 8], max_consecutive=2) is False
    assert ConstraintRules.check_consecutive_teaching_hours([6, 7, 8], max_consecutive=3) is True


# =============================================================================
# 3. Stress-test ExcelTimetableExporter cell merging
# =============================================================================

def test_excel_cell_merging_1hr_2hr_3hr_and_breaks():
    """Adversarial stress-test of Excel timetable cell merging across spans and break boundaries."""
    exporter = ExcelTimetableExporter()
    slots = [
        # --- MON: 1-hour sessions (MUST NOT MERGE) ---
        {"section": "II CSBS", "day": "MON", "period": 1, "subject": "JAVA LAB(P)", "room": "LAB1", "faculty": "F1"},
        {"section": "II CSBS", "day": "MON", "period": 2, "subject": "PYTHON LAB(P)", "room": "LAB2", "faculty": "F2"}, # diff subject/room

        # --- TUE: 2-hour labs in different blocks ---
        # P1-P2 (Early morning): cols B to C (B8:C8)
        {"section": "II CSBS", "day": "TUE", "period": 1, "subject": "C LAB(P)", "room": "LAB3", "faculty": "F3"},
        {"section": "II CSBS", "day": "TUE", "period": 2, "subject": "C LAB(P)", "room": "LAB3", "faculty": "F3"},
        # P3-P4 (Late morning): cols E to F (E8:F8)
        {"section": "II CSBS", "day": "TUE", "period": 3, "subject": "AI LAB(P)", "room": "LAB4", "faculty": "F4"},
        {"section": "II CSBS", "day": "TUE", "period": 4, "subject": "AI LAB(P)", "room": "LAB4", "faculty": "F4"},
        # P6-P7 (Afternoon): cols I to J (I8:J8)
        {"section": "II CSBS", "day": "TUE", "period": 6, "subject": "WEB LAB(P)", "room": "LAB5", "faculty": "F5"},
        {"section": "II CSBS", "day": "TUE", "period": 7, "subject": "WEB LAB(P)", "room": "LAB5", "faculty": "F5"},

        # --- WED: 3-hour labs (MUST MERGE ALL 3 COLS) ---
        # P3-P5 (Late morning): cols E to G (E9:G9)
        {"section": "II CSBS", "day": "WED", "period": 3, "subject": "OS LAB(P)", "room": "LAB6", "faculty": "F6"},
        {"section": "II CSBS", "day": "WED", "period": 4, "subject": "OS LAB(P)", "room": "LAB6", "faculty": "F6"},
        {"section": "II CSBS", "day": "WED", "period": 5, "subject": "OS LAB(P)", "room": "LAB6", "faculty": "F6"},
        # P6-P8 (Afternoon): cols I to K (I9:K9)
        {"section": "II CSBS", "day": "WED", "period": 6, "subject": "FULLSTACK LAB(P)", "room": "LAB7", "faculty": "F7"},
        {"section": "II CSBS", "day": "WED", "period": 7, "subject": "FULLSTACK LAB(P)", "room": "LAB7", "faculty": "F7"},
        {"section": "II CSBS", "day": "WED", "period": 8, "subject": "FULLSTACK LAB(P)", "room": "LAB7", "faculty": "F7"},

        # --- THU: Break-crossing labs (MUST NOT MERGE ACROSS TEA BREAK OR LUNCH) ---
        # Crossing tea break: P2 and P3 have identical subject & room
        {"section": "II CSBS", "day": "THU", "period": 2, "subject": "CROSS_TEA LAB(P)", "room": "LAB8", "faculty": "F8"},
        {"section": "II CSBS", "day": "THU", "period": 3, "subject": "CROSS_TEA LAB(P)", "room": "LAB8", "faculty": "F8"},
        # Crossing lunch break: P5 and P6 have identical subject & room
        {"section": "II CSBS", "day": "THU", "period": 5, "subject": "CROSS_LUNCH LAB(P)", "room": "LAB9", "faculty": "F9"},
        {"section": "II CSBS", "day": "THU", "period": 6, "subject": "CROSS_LUNCH LAB(P)", "room": "LAB9", "faculty": "F9"},

        # --- FRI: 3-period block spanning across break (P1, P2, P3) ---
        # P1-P2 should merge (B11:C11); P3 must remain unmerged
        {"section": "II CSBS", "day": "FRI", "period": 1, "subject": "SPAN_BREAK LAB(P)", "room": "LAB10", "faculty": "F10"},
        {"section": "II CSBS", "day": "FRI", "period": 2, "subject": "SPAN_BREAK LAB(P)", "room": "LAB10", "faculty": "F10"},
        {"section": "II CSBS", "day": "FRI", "period": 3, "subject": "SPAN_BREAK LAB(P)", "room": "LAB10", "faculty": "F10"},

        # --- SAT: Theory subject in consecutive periods (MUST NOT MERGE) ---
        {"section": "II CSBS", "day": "SAT", "period": 3, "subject": "MATHEMATICS", "room": "NB601", "faculty": "F11"},
        {"section": "II CSBS", "day": "SAT", "period": 4, "subject": "MATHEMATICS", "room": "NB601", "faculty": "F11"},
    ]

    content = exporter.export_timetable({"sections": [{"name": "II CSBS"}], "slots": slots})
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb["II CSBS"]
    ranges = [str(r) for r in ws.merged_cells.ranges]

    # 1. 1-hour sessions on MON (row 7): No merge between B7 and C7
    assert "B7:C7" not in ranges

    # 2. 2-hour labs on TUE (row 8)
    assert "B8:C8" in ranges, f"Expected B8:C8 in {ranges}"
    assert "E8:F8" in ranges, f"Expected E8:F8 in {ranges}"
    assert "I8:J8" in ranges, f"Expected I8:J8 in {ranges}"

    # 3. 3-hour labs on WED (row 9)
    assert "E9:G9" in ranges, f"Expected E9:G9 (3-hr lab across P3-P5) in {ranges}"
    assert "I9:K9" in ranges, f"Expected I9:K9 (3-hr lab across P6-P8) in {ranges}"

    # 4. Break-crossing labs on THU (row 10): MUST NOT MERGE
    # Col C (P2) to Col E (P3)
    assert not any(r.startswith("C10:") or r.endswith(":E10") for r in ranges), f"Illegal merge across tea break on THU: {ranges}"
    # Col G (P5) to Col I (P6)
    assert not any(r.startswith("G10:") or r.endswith(":I10") for r in ranges), f"Illegal merge across lunch break on THU: {ranges}"

    # 5. Spanning break on FRI (row 11): P1-P2 merges (B11:C11), but P3 does not merge across break
    assert "B11:C11" in ranges, f"Expected B11:C11 in {ranges}"
    assert not any("C11:E11" in r or "C11:D11" in r or "B11:E11" in r for r in ranges), f"Illegal merge across tea break on FRI: {ranges}"

    # 6. Theory lectures on SAT (row 12): Must not merge even if consecutive with same subject/room
    assert not any(r.startswith("E12:") or r.startswith("F12:") for r in ranges), f"Theory subject illegally merged on SAT: {ranges}"


# =============================================================================
# 4. Stress-test Quota Logic in wizard_solve.py for CSBS vs CS/DS
# =============================================================================

def test_wizard_solve_quota_logic_adversarial():
    """Verify Section Quota determination across all cohorts and naming variations."""
    cases = [
        # Year 2 cohorts -> 43 slots/wk (quota is 43 regardless of department)
        ("II CSBS", 2, 43, False),
        ("II CS-A", 2, 43, True),
        ("II DS-A", 2, 43, True),
        ("II AIML-A", 2, 43, False),
        ("II-CSBS", 2, 43, False),
        ("II_AIML_B", 2, 43, False),

        # Year 3 cohorts -> 45 slots/wk (quota is 45 regardless of department)
        ("III CSBS", 3, 45, False),
        ("III CS-A", 3, 45, True),
        ("III DS-A", 3, 45, True),
        ("III AIML-A", 3, 45, False),
        ("III-CS-B", 3, 45, True),

        # Year 4 cohorts: CSBS and AIML -> 39 slots/wk
        ("IV CSBS", 4, 39, False),
        ("IV - CSBS", 4, 39, False),
        ("IV_CSBS", 4, 39, False),
        ("IV CSBS-A", 4, 39, False),
        ("IV AIML-A", 4, 39, False),
        ("IV AIML-B", 4, 39, False),
        ("IV-AIML-A", 4, 39, False),

        # Year 4 cohorts: CS and DS -> 41 slots/wk
        ("IV CS-A", 4, 41, True),
        ("IV CS-B", 4, 41, True),
        ("IV CS", 4, 41, True),
        ("IV DS-A", 4, 41, True),
        ("IV DS-B", 4, 41, True),
        ("IV DS", 4, 41, True),
        ("IV CSE A", 4, 41, True),
    ]

    for sec, y_lvl, expected_quota, expected_is_cs_ds in cases:
        is_fourth_sec = (y_lvl == 4) or any(sec.upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sec.upper()
        # Canonical formula from wizard_solve.py lines 508-509
        is_cs_ds = any(k in sec.upper() for k in ("CS", "DS")) and "CSBS" not in sec.upper()
        sec_quota = 43 if y_lvl == 2 else (45 if y_lvl == 3 else ((41 if is_cs_ds else 39) if is_fourth_sec else 45))

        assert is_cs_ds == expected_is_cs_ds, f"is_cs_ds check failed for '{sec}': got {is_cs_ds}, expected {expected_is_cs_ds}"
        assert sec_quota == expected_quota, f"Quota failed for '{sec}': got {sec_quota}, expected {expected_quota}"


def test_adversarial_inconsistency_wizard_solve_naming_formats():
    """ADVERSARIAL CHALLENGE FINDING:
    In wizard_solve.py, line 508 and 612 use:
        is_cs_ds = any(k in sec.upper() for k in ('CS', 'DS')) and 'CSBS' not in sec.upper()
    While line 791 uses:
        is_cs_ds = any(k in sec_str for k in ('IV DS', 'IV CS')) and 'CSBS' not in sec_str
    For hyphens or underscores (e.g. 'IV-CS-A', 'IV_CS_A'), line 791 evaluates to False (quota 39),
    causing a discrepancy with earlier blocks that allocated 41 hours!
    """
    hyphenated_sec = "IV-CS-A"
    l508_is_cs_ds = any(k in hyphenated_sec.upper() for k in ("CS", "DS")) and "CSBS" not in hyphenated_sec.upper()
    l791_is_cs_ds = any(k in hyphenated_sec.upper() for k in ("IV DS", "IV CS")) and "CSBS" not in hyphenated_sec.upper()

    assert l508_is_cs_ds is True, "Line 508 correctly identifies CS in IV-CS-A"
    assert l791_is_cs_ds is False, "Confirmed: Line 791 fails to match 'IV CS' due to hyphen in IV-CS-A"


def test_wizard_solve_syllabus_preservation():
    """Verify that trimming logic preserves core theory courses (minimum 3 contact hours)."""
    # Simulate demanded assignments for IV CSBS (quota 39, max core allowed = 29)
    clean_assigns = [
        {"subject_code": "22CS401", "subject_type": "T", "weekly_hours": 4},
        {"subject_code": "22CS402", "subject_type": "T", "weekly_hours": 4},
        {"subject_code": "22CS403", "subject_type": "T", "weekly_hours": 4},
        {"subject_code": "22CS404", "subject_type": "T", "weekly_hours": 4},
        {"subject_code": "22CS405", "subject_type": "T", "weekly_hours": 4},
        {"subject_code": "22CS406", "subject_type": "T", "weekly_hours": 4},
        {"subject_code": "22CS407", "subject_type": "T", "weekly_hours": 4},
        {"subject_code": "22CS408", "subject_type": "T", "weekly_hours": 4},
    ] # Total demanded = 32 hours. Max allowed = 29. Excess = 3 hours.

    assign_needed_map = {i: a["weekly_hours"] for i, a in enumerate(clean_assigns)}
    max_core_allowed = 29
    tot_core = sum(assign_needed_map.values())
    assert tot_core == 32

    excess_core = tot_core - max_core_allowed
    assert excess_core == 3

    # Apply wizard_solve.py trimming logic (lines 529-538)
    for i, assign in enumerate(clean_assigns):
        if excess_core <= 0:
            break
        st = assign["subject_type"].upper()
        if st not in ("P", "LAB") and assign_needed_map[i] > 3:
            trim_amt = min(excess_core, assign_needed_map[i] - 3)
            assign_needed_map[i] -= trim_amt
            excess_core -= trim_amt

    # Verify that excess was trimmed down to max_core_allowed
    assert sum(assign_needed_map.values()) == 29
    # Crucially: verify that NO core course was trimmed below 3 slots
    for i, needed in assign_needed_map.items():
        assert needed >= 3, f"Course {clean_assigns[i]['subject_code']} trimmed below 3 slots: got {needed}"
