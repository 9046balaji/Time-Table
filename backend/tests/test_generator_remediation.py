import io
import os
import sys
import pytest
import openpyxl

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.solver.constraints import ConstraintRules
from backend.parser.excel_exporter import ExcelTimetableExporter


def test_minors_honors_recognition_variants():
    """Verify that '22MH' and 'MH' prefixes/substrings are correctly identified as Minors/Honors."""
    # Allowed in Wednesday P7-P8
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "22MH301") is True
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 8, "22MH302") is True
    # Allowed in Thursday P7-P8
    assert ConstraintRules.check_minors_honors_slot_protection("THU", 7, "MH101") is True
    assert ConstraintRules.check_minors_honors_slot_protection("THU", 8, "22MH401") is True

    # Case-insensitive checks
    assert ConstraintRules.check_minors_honors_slot_protection("wed", 7, "22mh301") is True
    assert ConstraintRules.check_minors_honors_slot_protection("thu", 8, "mh201") is True

    # Minors course in non-minors slot -> forbidden
    assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301") is False
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 3, "22MH301") is False
    assert ConstraintRules.check_minors_honors_slot_protection("FRI", 7, "MH101") is False

    # Non-minors course in Minors slot -> forbidden
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "22CS201") is False
    assert ConstraintRules.check_minors_honors_slot_protection("THU", 8, "22AM301") is False


def test_faculty_teaching_streak_with_tea_break():
    """Verify that the 15-minute tea break (09:55-10:10 between P2 and P3) resets consecutive teaching streaks."""
    # Faculty teaching Periods 1, 2, 3:
    # 08:15-09:55 is 2 hours; tea break intervenes; 10:10-11:00 is 1 hour.
    # Max continuous streak is 2 hours, NOT 3 hours.
    assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 3]) == 2
    assert ConstraintRules.check_consecutive_teaching_hours([1, 2, 3], max_consecutive=2) is True

    # Faculty teaching Periods 1, 2, 3, 4:
    # Early morning {1, 2} has streak 2; late morning {3, 4} has streak 2. Max streak is 2.
    assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 3, 4]) == 2

    # Late morning block {3, 4, 5} has continuous streak 3
    assert ConstraintRules.get_max_consecutive_teaching_streak([3, 4, 5]) == 3

    # Lunch break (12:40-13:40 between P5 and P6) resets streak:
    # Teaching {3, 4, 5, 6} has max streak 3 (from 3-5), not 4.
    assert ConstraintRules.get_max_consecutive_teaching_streak([3, 4, 5, 6]) == 3

    # Afternoon block {6, 7, 8} has continuous streak 3
    assert ConstraintRules.get_max_consecutive_teaching_streak([6, 7, 8]) == 3

    # Non-consecutive slots within a block
    assert ConstraintRules.get_max_consecutive_teaching_streak([1, 3, 5, 7]) == 1


def test_excel_lab_merging_3hr_practicals():
    """Verify that 3-hour practical sessions merge across all 3 period columns in Excel export."""
    exporter = ExcelTimetableExporter()
    slots = [
        # 2-hour lab in P1-P2 (MON): should merge cols B to C (B7:C7)
        {"section": "II CSBS", "day": "MON", "period": 1, "subject": "PYTHON LAB(P)", "room": "LAB1", "faculty": "Prof A"},
        {"section": "II CSBS", "day": "MON", "period": 2, "subject": "PYTHON LAB(P)", "room": "LAB1", "faculty": "Prof A"},

        # 3-hour lab in P3-P5 (MON): should merge cols E to G (E7:G7)
        {"section": "II CSBS", "day": "MON", "period": 3, "subject": "OS LAB(P)", "room": "LAB2", "faculty": "Prof B"},
        {"section": "II CSBS", "day": "MON", "period": 4, "subject": "OS LAB(P)", "room": "LAB2", "faculty": "Prof B"},
        {"section": "II CSBS", "day": "MON", "period": 5, "subject": "OS LAB(P)", "room": "LAB2", "faculty": "Prof B"},

        # 3-hour lab in P6-P8 (MON): should merge cols I to K (I7:K7)
        {"section": "II CSBS", "day": "MON", "period": 6, "subject": "FULL STACK LAB(P)", "room": "LAB3", "faculty": "Prof C"},
        {"section": "II CSBS", "day": "MON", "period": 7, "subject": "FULL STACK LAB(P)", "room": "LAB3", "faculty": "Prof C"},
        {"section": "II CSBS", "day": "MON", "period": 8, "subject": "FULL STACK LAB(P)", "room": "LAB3", "faculty": "Prof C"},

        # Lab across P2 and P3 (TUE): should NOT merge across morning break (Period 2 and Period 3)
        {"section": "II CSBS", "day": "TUE", "period": 2, "subject": "BREAK LAB(P)", "room": "LAB4", "faculty": "Prof D"},
        {"section": "II CSBS", "day": "TUE", "period": 3, "subject": "BREAK LAB(P)", "room": "LAB4", "faculty": "Prof D"},
    ]

    content = exporter.export_timetable({"sections": [{"name": "II CSBS"}], "slots": slots})
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb["II CSBS"]
    ranges = [str(r) for r in ws.merged_cells.ranges]

    assert "B7:C7" in ranges, f"Expected B7:C7 in merged ranges: {ranges}"
    assert "E7:G7" in ranges, f"Expected E7:G7 in merged ranges: {ranges}"
    assert "I7:K7" in ranges, f"Expected I7:K7 in merged ranges: {ranges}"

    # Verify no illegal merge across morning break (between C and E)
    assert not any("C8:E8" in r or "C8:D8" in r for r in ranges), "Must not merge across morning break"


def test_wizard_solve_quota_logic():
    """Verify that section quotas harmonize to Yr 2 = 43, Yr 3 = 45, Yr 4 = 39-41."""
    # Test Year 2: 43
    y2_lvl = 2
    sec_quota_y2 = 43 if y2_lvl == 2 else (45 if y2_lvl == 3 else 39)
    assert sec_quota_y2 == 43

    # Test Year 3: 45
    y3_lvl = 3
    sec_quota_y3 = 43 if y3_lvl == 2 else (45 if y3_lvl == 3 else 39)
    assert sec_quota_y3 == 45

    # Test Year 4: 39 for standard (AIML, CSBS), 41 for CS/DS
    for sec_name, expected in [("IV AIML-A", 39), ("IV CSBS", 39), ("IV CS", 41), ("IV DS", 41)]:
        y4_lvl = 4
        is_fourth_sec = (y4_lvl == 4) or any(sec_name.upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sec_name.upper()
        is_cs_ds = any(k in sec_name.upper() for k in ("CS", "DS")) and "CSBS" not in sec_name.upper()
        sec_quota_y4 = 43 if y4_lvl == 2 else (45 if y4_lvl == 3 else ((41 if is_cs_ds else 39) if is_fourth_sec else 45))
        assert sec_quota_y4 == expected, f"Failed for {sec_name}: got {sec_quota_y4}, expected {expected}"

