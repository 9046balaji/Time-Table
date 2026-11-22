import pytest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from backend.solver.constraints import ConstraintRules
from backend.solver.conflict_checker import ConflictChecker, IncrementalValidator
from backend.parser.excel_parser import ParsedSlot, ParsedResult


def test_hc01_room_conflict_detection():
    """HC-01: Detect when two different sections/subjects occupy the same physical room at the exact same time."""
    checker = ConflictChecker()

    slot1 = ParsedSlot(section="SEC-A", day="MON", period=1, subject_code="DS", room="604", subject_type="L")
    slot2 = ParsedSlot(section="SEC-B", day="MON", period=1, subject_code="DBMS", room="604", subject_type="L")

    result = ParsedResult(
        total_sections=2,
        total_slots=2,
        sections={"SEC-A": [slot1], "SEC-B": [slot2]},
        raw_entries=[slot1, slot2]
    )

    report = checker.detect(result)
    assert report.room_clashes >= 1, "Expected room clash to be detected for same room/period"
    assert report.physical_room_clashes == 1


def test_hc02_faculty_conflict_detection():
    """HC-02: Detect when a single faculty member is assigned to two different classes at the same time."""
    checker = ConflictChecker()

    slot1 = ParsedSlot(section="SEC-A", day="MON", period=1, subject_code="DS", room="604", subject_type="L", faculty_list=["Dr. Smith"])
    slot2 = ParsedSlot(section="SEC-B", day="MON", period=1, subject_code="DBMS", room="605", subject_type="L", faculty_list=["Dr. Smith"])

    result = ParsedResult(
        total_sections=2,
        total_slots=2,
        sections={"SEC-A": [slot1], "SEC-B": [slot2]},
        raw_entries=[slot1, slot2]
    )

    report = checker.detect(result)
    assert report.faculty_clashes >= 1, "Expected faculty clash to be detected for double-booked faculty"


def test_hc03_student_section_conflict_detection():
    """HC-03: Detect when a section is double-booked in two different rooms at the exact same time."""
    checker = ConflictChecker()

    slot1 = ParsedSlot(section="SEC-A", day="MON", period=1, subject_code="DS", room="604", subject_type="L")
    slot2 = ParsedSlot(section="SEC-A", day="MON", period=1, subject_code="DBMS", room="605", subject_type="L")

    result = ParsedResult(
        total_sections=1,
        total_slots=2,
        sections={"SEC-A": [slot1, slot2]},
        raw_entries=[slot1, slot2]
    )

    report = checker.detect(result)
    assert report.student_clashes == 1, "Expected student section clash to be detected for double-booked section"


def test_hc07_break_slot_conflict_detection():
    """HC-07: Detect when a class is scheduled during a break slot."""
    checker = ConflictChecker()

    slot1 = ParsedSlot(section="SEC-A", day="MON", period=3, subject_code="DS", room="604", subject_type="BREAK")

    result = ParsedResult(
        total_sections=1,
        total_slots=1,
        sections={"SEC-A": [slot1]},
        raw_entries=[slot1]
    )

    report = checker.detect(result)
    assert report.break_clashes == 1, "Expected break clash to be detected"


def test_hc06_room_type_compatibility():
    """HC-06: Check lab vs classroom room type compatibility."""
    assert ConstraintRules.is_room_compatible("P", "computer_lab") is True
    assert ConstraintRules.is_room_compatible("P", "gpu_lab") is True
    assert ConstraintRules.is_room_compatible("L", "classroom") is True


def test_hc07_break_block_protection():
    """HC-07: Verify break slot detection."""
    assert ConstraintRules.is_break_slot(3, "BREAK") is True
    assert ConstraintRules.is_break_slot(5, "LUNCH") is True
    assert ConstraintRules.is_break_slot(1, "LECTURE") is False


def test_hc08_lab_consecutiveness_rules():
    """HC-08: Verify lab pair validity, Saturday eligibility, and break guards."""
    assert ConstraintRules.is_valid_lab_pair(1, 2, "MON") is True
    assert ConstraintRules.is_valid_lab_pair(2, 3, "MON") is False
    assert ConstraintRules.is_valid_lab_pair(1, 2, "SAT") is True
    assert ConstraintRules.is_valid_lab_pair(7, 8, "SAT") is True
    assert ConstraintRules.is_valid_lab_pair(2, 3, "SAT") is False


def test_hc09_faculty_daily_cap():
    """HC-09: Verify faculty daily teaching cap (max 5 classes/day)."""
    assert ConstraintRules.check_faculty_daily_cap(4, max_cap=5) is True
    assert ConstraintRules.check_faculty_daily_cap(5, max_cap=5) is True
    assert ConstraintRules.check_faculty_daily_cap(6, max_cap=5) is False


def test_hc10_continuous_teaching_limit():
    """HC-10: Verify max continuous teaching hours (max 4 consecutive periods)."""
    assert ConstraintRules.check_continuous_teaching_limit(3, max_consecutive=4) is True
    assert ConstraintRules.check_continuous_teaching_limit(4, max_consecutive=4) is True
    assert ConstraintRules.check_continuous_teaching_limit(5, max_consecutive=4) is False


def test_incremental_validator():
    """Verify O(1) IncrementalValidator for fast drag-and-drop validation."""
    slot1 = ParsedSlot(section="SEC-A", day="MON", period=1, subject_code="DS", room="604", faculty_list=["Dr. Smith"])
    setattr(slot1, "id", 1)
    validator = IncrementalValidator([slot1])

    # Valid move to an empty slot
    valid, msg = validator.validate_move(entry_id=2, target_day="MON", target_period=2, target_room="605", faculty_name="Dr. Jones", section_name="SEC-B")
    assert valid is True
    assert msg is None

    # Invalid room collision
    valid, msg = validator.validate_move(entry_id=2, target_day="MON", target_period=1, target_room="604")
    assert valid is False
    assert msg is not None
    assert "occupied by SEC-A" in msg

    # Invalid faculty double-booking
    valid, msg = validator.validate_move(entry_id=2, target_day="MON", target_period=1, target_room="605", faculty_name="Dr. Smith")
    assert valid is False
    assert msg is not None
    assert "Dr. Smith is already teaching" in msg


def test_oe_sl_never_in_first_period():
    """Verify that Open Elective (OE) and Self-Learning (SL) classes never come first (Period 1 banned)."""
    # 1. Subject identification
    assert ConstraintRules.is_oe_subject("OE", "L") is True
    assert ConstraintRules.is_oe_subject("OE-1", "L") is True
    assert ConstraintRules.is_oe_subject("OPEN ELECTIVE", "L") is True
    assert ConstraintRules.is_oe_subject("DS", "OE") is True
    assert ConstraintRules.is_oe_subject("DS", "L") is False

    assert ConstraintRules.is_sl_subject("SL", "L") is True
    assert ConstraintRules.is_sl_subject("SL/EL", "L") is True
    assert ConstraintRules.is_sl_subject("SL_EL", "L") is True
    assert ConstraintRules.is_sl_subject("SELF-LEARNING", "L") is True
    assert ConstraintRules.is_sl_subject("DS", "SL") is True
    assert ConstraintRules.is_sl_subject("DS", "L") is False

    # 2. Rule validation (Period 1 banned)
    assert ConstraintRules.check_oe_sl_not_first_period(1, "OE", "L") is False
    assert ConstraintRules.check_oe_sl_not_first_period(1, "SL", "L") is False
    assert ConstraintRules.check_oe_sl_not_first_period(1, "SL/EL", "L") is False
    assert ConstraintRules.check_oe_sl_not_first_period(2, "OE", "L") is True
    assert ConstraintRules.check_oe_sl_not_first_period(3, "OE", "L") is True
    assert ConstraintRules.check_oe_sl_not_first_period(6, "SL", "L") is True
    assert ConstraintRules.check_oe_sl_not_first_period(1, "DS", "L") is True

    # 3. ConflictChecker integration
    checker = ConflictChecker()
    slot_oe_p1 = ParsedSlot(section="SEC-A", day="MON", period=1, subject_code="OE", room="604", subject_type="L")
    result_oe = ParsedResult(
        total_sections=1,
        total_slots=1,
        sections={"SEC-A": [slot_oe_p1]},
        raw_entries=[slot_oe_p1]
    )
    report_oe = checker.detect(result_oe, check_extended_rules=True)
    assert report_oe.special_slot_clashes >= 1, "Expected special slot clash for OE in Period 1"

    slot_sl_p1 = ParsedSlot(section="SEC-A", day="MON", period=1, subject_code="SL", room="604", subject_type="L")
    result_sl = ParsedResult(
        total_sections=1,
        total_slots=1,
        sections={"SEC-A": [slot_sl_p1]},
        raw_entries=[slot_sl_p1]
    )
    report_sl = checker.detect(result_sl, check_extended_rules=True)
    assert report_sl.special_slot_clashes >= 1, "Expected special slot clash for SL in Period 1"


def test_hc09_minors_honors_code_recognition_22mh():
    """Verify that '22MH' and 'MH' prefixes/substrings are properly recognized by HC-09 Minors/Honors rules."""
    # Minors slots are Wed P7-P8 and Thu P7-P8
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "22MH301") is True
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 8, "22MH301") is True
    assert ConstraintRules.check_minors_honors_slot_protection("THU", 7, "MH101") is True
    assert ConstraintRules.check_minors_honors_slot_protection("THU", 8, "MH_TEST") is True

    # 22MH / MH course in non-minors slot must be rejected
    assert ConstraintRules.check_minors_honors_slot_protection("MON", 1, "22MH301") is False
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 3, "22MH301") is False
    assert ConstraintRules.check_minors_honors_slot_protection("FRI", 7, "MH101") is False

    # Regular course (e.g. 22CS201) in Minors slot must be rejected
    assert ConstraintRules.check_minors_honors_slot_protection("WED", 7, "22CS201") is False
    assert ConstraintRules.check_minors_honors_slot_protection("THU", 8, "22AM301") is False


def test_sc04_morning_tea_break_teaching_streak_boundary():
    """Verify that morning tea break (09:55-10:10 between P2 and P3) acts as a boundary for faculty streak calculations."""
    # P1, P2, P3: bounded by tea break between P2 and P3 -> max streak is 2, not 3
    assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 3]) == 2
    assert ConstraintRules.check_consecutive_teaching_hours([1, 2, 3], max_consecutive=2) is True

    # P1, P2, P3, P4: early morning {1, 2} (streak 2), late morning {3, 4} (streak 2) -> max streak 2
    assert ConstraintRules.get_max_consecutive_teaching_streak([1, 2, 3, 4]) == 2

    # Late morning contiguous block: P3, P4, P5 -> streak 3
    assert ConstraintRules.get_max_consecutive_teaching_streak([3, 4, 5]) == 3

    # Lunch break splits P5 and P6: P3, P4, P5, P6 -> max(3, 1) = 3
    assert ConstraintRules.get_max_consecutive_teaching_streak([3, 4, 5, 6]) == 3

    # Afternoon contiguous block: P6, P7, P8 -> streak 3
    assert ConstraintRules.get_max_consecutive_teaching_streak([6, 7, 8]) == 3



