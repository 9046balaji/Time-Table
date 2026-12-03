import pytest

from backend.solver.conflict_checker import ConflictChecker


def _calendar_slot(slot_id, shift, period, start, end):
    return {
        "id": slot_id,
        "shift_id": shift,
        "day": "MON",
        "period": period,
        "slot_label": f"P{period}",
        "start_time": start,
        "end_time": end,
        "is_blocked": False,
    }


def _candidate(section, shift, slot_id, period, *, span=1, room="SHARED-R", faculty="Shared Faculty"):
    return {
        "section": section,
        "section_id": 1 if shift == "MORNING" else 2,
        "subject_code": "THEORY101",
        "subject_type": "L",
        "day": "MON",
        "period": period,
        "room": room,
        "faculty": faculty,
        "room_capacity": 50,
        "student_count": 20,
        "span_periods": span,
        "shift_code": shift,
        "time_slot_id": slot_id,
    }


@pytest.mark.no_db
def test_same_coordinate_different_shift_clocks_do_not_false_flag_shared_resources():
    calendar = [
        _calendar_slot(101, "MORNING", 1, "08:00", "09:00"),
        _calendar_slot(202, "EVENING", 1, "14:00", "15:00"),
    ]
    entries = [
        _candidate("MORNING-A", "MORNING", 101, 1),
        _candidate("EVENING-A", "EVENING", 202, 1),
    ]

    report = ConflictChecker(time_slots=calendar).detect(entries)

    assert report.room_clashes == 0
    assert report.physical_room_clashes == 0
    assert report.faculty_clashes == 0
    assert report.candidate_coordinate_unevaluated_items == 0


@pytest.mark.no_db
def test_overlapping_clock_intervals_different_shift_periods_flag_room_and_faculty():
    calendar = [
        _calendar_slot(101, "MORNING", 1, "08:30", "09:30"),
        _calendar_slot(202, "EVENING", 2, "09:00", "10:00"),
    ]
    entries = [
        _candidate("MORNING-A", "MORNING", 101, 1),
        _candidate("EVENING-A", "EVENING", 202, 2),
    ]

    report = ConflictChecker(time_slots=calendar).detect(entries)

    assert report.room_clashes == 1
    assert report.physical_room_clashes == 1
    assert report.faculty_clashes == 1
    assert report.total_hard_violations >= 2
    assert any("overlapping clock intervals across shifts" in detail.message for detail in report.details)


@pytest.mark.no_db
def test_overlapping_same_coordinate_conflict_is_counted_once():
    calendar = [
        _calendar_slot(101, "MORNING", 1, "08:30", "09:30"),
        _calendar_slot(202, "EVENING", 1, "09:00", "10:00"),
    ]
    entries = [
        _candidate("MORNING-A", "MORNING", 101, 1),
        _candidate("EVENING-A", "EVENING", 202, 1),
    ]

    report = ConflictChecker(time_slots=calendar).detect(entries)

    assert report.room_clashes == 1
    assert report.physical_room_clashes == 1
    assert report.faculty_clashes == 1


@pytest.mark.no_db
def test_lab_span_clock_occupancy_includes_every_shift_period():
    calendar = [
        _calendar_slot(101, "MORNING", 1, "08:00", "09:00"),
        _calendar_slot(102, "MORNING", 2, "09:00", "10:00"),
        _calendar_slot(203, "EVENING", 3, "09:30", "10:30"),
    ]
    entries = [
        _candidate("MORNING-LAB", "MORNING", 101, 1, span=2),
        _candidate("EVENING-A", "EVENING", 203, 3),
    ]

    report = ConflictChecker(time_slots=calendar).detect(entries)

    assert report.room_clashes == 1
    assert report.physical_room_clashes == 1
    assert report.faculty_clashes == 1
    assert report.candidate_coordinate_unevaluated_items == 0


@pytest.mark.no_db
def test_projected_morning_lab_sibling_at_p5_does_not_expand_into_evening_p6():
    calendar = [
        _calendar_slot(104, "MORNING", 4, "10:00", "10:50"),
        _calendar_slot(105, "MORNING", 5, "10:50", "11:40"),
        _calendar_slot(206, "EVENING", 6, "11:00", "11:50"),
    ]
    entries = [
        _candidate("MORNING-LAB", "MORNING", 104, 4, span=2),
        _candidate("MORNING-LAB", "MORNING", 105, 5, span=2),
        _candidate("EVENING-A", "EVENING", 206, 6),
    ]

    report = ConflictChecker(time_slots=calendar).detect(entries)

    assert report.candidate_coordinate_unevaluated_items == 0
    assert report.room_clashes == 1
    assert report.physical_room_clashes == 1
    assert report.faculty_clashes == 1
    assert any("overlapping clock intervals across shifts" in detail.message for detail in report.details)


@pytest.mark.no_db
def test_compact_lab_span_cannot_borrow_next_period_from_another_shift():
    calendar = [
        _calendar_slot(104, "MORNING", 4, "10:00", "10:50"),
        _calendar_slot(205, "EVENING", 5, "10:50", "11:40"),
    ]
    entries = [
        _candidate("MORNING-LAB", "MORNING", 104, 4, span=2),
        _candidate("EVENING-A", "EVENING", 205, 5),
    ]

    report = ConflictChecker(time_slots=calendar).detect(entries)

    assert report.candidate_coordinate_unevaluated_items == 1
    assert not report.is_valid
    assert any(
        "shift calendar has no teaching slot at MON P5" in reason
        for detail in report.candidate_coordinate_details
        for reason in detail["reasons"]
    )


@pytest.mark.no_db
def test_missing_mixed_shift_slot_identity_fails_closed():
    calendar = [
        _calendar_slot(101, "MORNING", 1, "08:00", "09:00"),
        _calendar_slot(202, "EVENING", 1, "14:00", "15:00"),
    ]
    entries = [
        _candidate("MORNING-A", "MORNING", 999, 1),
        _candidate("EVENING-A", "EVENING", 202, 1),
    ]

    report = ConflictChecker(time_slots=calendar).detect(entries)

    assert report.candidate_coordinate_unevaluated_items == 1
    assert report.total_hard_violations >= 1
    assert not report.is_valid
    assert any(
        "time_slot_id is missing or ambiguous" in reason
        for detail in report.candidate_coordinate_details
        for reason in detail["reasons"]
    )
