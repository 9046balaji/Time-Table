from datetime import date

from app.services.exam_inputs import attach_exam_inputs
from app.services.exam_planner import plan_exams, exam_preflight
from app.services.studio_room_relocation import relocate_rooms
import pytest


def test_enrolment_conflicts_and_accessible_seat():
    tasks = [{"section": sec, "subject": "DB", "component": "THEORY", "registered_students": 20,
              "course_teachers": []} for sec in ("A", "B")]
    rooms = [{"code": r, "capacity": 20, "room_type": "classroom"} for r in ("X", "Y")]
    inputs = {"enrolments": [{"section": sec, "subject": "DB", "component": "THEORY",
                              "student_id": "S1", "name": "Fixture", "accessible": True} for sec in ("A", "B")],
              "seats": [{"room": r, "seat": "A1", "accessible": True} for r in ("X", "Y")]}
    tasks, rooms = attach_exam_inputs(tasks, rooms, inputs)
    result = plan_exams(tasks, rooms, [{"name": "Invigilator"}], {"start_date": date.today().isoformat(), "num_days": 1})
    assert result["status"] == "COMPLETED"
    assert result["audit_report"]["is_valid"] is True
    assert len({paper["session"] for paper in result["scheduled_exams"]}) == 2
    for paper in result["scheduled_exams"]:
        assert paper["room_allocations"][0]["student_seats"][0]["seat"] == "A1"
        assert paper["room_allocations"][0]["student_seats"][0]["accessible"] is True
        assert paper["seats_allocated"] == paper["registered_students"]
        assert paper["available_seats"] == sum(room["exam_capacity"] for room in paper["room_allocations"])
        assert "roster" not in paper


def test_duplicate_faculty_alias_rows_cannot_receive_simultaneous_exam_duties():
    tasks = [{"section": "A", "subject": "PAPER-A", "component": "THEORY",
              "registered_students": 20, "course_teachers": []}]
    rooms = [{"code": code, "capacity": 20, "room_type": "classroom"} for code in ("R1", "R2")]
    faculty = [{"id": 73, "name": "Dr. Lee"}, {"id": 73, "name": " dr. LEE "}]

    result = plan_exams(tasks, rooms, faculty, {"start_date": date.today().isoformat(), "num_days": 1})

    assert result["status"] == "INFEASIBLE"
    assert result["scheduled_exams"] == []
    assert any("invigilation" in reason.lower() for reason in result["diagnostics"])


def test_mixed_stable_and_legacy_faculty_rows_resolve_to_one_person():
    tasks = [{"section": "A", "subject": "PAPER-A", "component": "THEORY",
              "registered_students": 20, "course_teachers": []}]
    rooms = [{"code": "R1", "capacity": 40, "room_type": "classroom"}]
    faculty = [{"id": 73, "name": "Dr. Lee"}, {"name": " dr. LEE "}]

    result = plan_exams(tasks, rooms, faculty, {"start_date": date.today().isoformat(), "num_days": 1})

    assert result["status"] == "COMPLETED"
    assert result["scheduled_exams"][0]["invigilator_ids"] == [73]


def test_excluded_day_is_unavailable():
    today = date.today().isoformat()
    result = exam_preflight([], [], {"start_date": today, "num_days": 1,
                                    "excluded_dates": [today]})
    assert result["available_days"] == 0
    assert "No dates are available in the selected window." in result["shortages"]


def test_room_relocation_keeps_unaffected_period_and_block():
    original = [{"id": i, "section": "A", "day": "MON", "period": i, "room": "X"} for i in (1, 2)]
    rooms = [{"code": code, "capacity": 60, "room_type": "classroom", "building_block": block}
             for code, block in (("X", "N"), ("Y", "N"), ("A", "S"))]
    sections = [{"name": "A", "student_count": 40}]
    options = {"scope": "IMMEDIATE", "policy": "BLOCK_LOCALITY", "day": "MON", "period": 2}
    result = relocate_rooms(original, rooms, sections, "X", options)
    assert [e["room"] for e in result["entries"]] == ["X", "Y"]
    with pytest.raises(ValueError, match="No suitable free room"):
        relocate_rooms(original, [rooms[0], rooms[2]], sections, "X", options)
