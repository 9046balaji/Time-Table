from datetime import date, timedelta
import inspect
from pathlib import Path

import pytest

from app.services.exam_planner import (
    audit_exams,
    plan_exams,
    resolve_session_window,
    session_window,
    validate_options,
)
from app.services.exam_scheduler_agent import ExamSchedulerAgent


def _base_options(**overrides):
    opts = {
        "exam_type": "MID_TERM_1",
        "exam_mode": "THEORY",
        "start_date": (date.today() + timedelta(days=7)).isoformat(),
        "num_days": 2,
        "papers_per_section": 1,
        "max_exams_per_day": 1,
        "morning_start": "09:30",
        "morning_end": "12:30",
        "afternoon_start": "13:30",
        "afternoon_end": "16:30",
        "practical_minutes": 180,
    }
    opts.update(overrides)
    return opts


def _make_task(section, branch_code, subject, students=20):
    return {
        "section": section,
        "branch_code": branch_code,
        "subject": subject,
        "subject_name": f"{subject} Title",
        "component": "THEORY",
        "registered_students": students,
        "course_teachers": ["Prof Teacher"],
    }


def _make_room(code="R101", cap=60):
    return {"code": code, "room_type": "classroom", "capacity": cap}


def _make_faculty(fid, name):
    return {"id": fid, "name": name}


def test_precedence_section_over_branch_over_default():
    options = _base_options(
        session_time_overrides=[
            {
                "scope": "BRANCH",
                "target": "BR_A",
                "morning_start": "08:30",
                "morning_end": "11:30",
                "afternoon_start": "12:00",
                "afternoon_end": "15:00",
            },
            {
                "scope": "SECTION",
                "target": "S-A1",
                "morning_start": "10:00",
                "morning_end": "13:00",
                "afternoon_start": "14:00",
                "afternoon_end": "17:00",
            },
        ]
    )
    validate_options(options)

    assert resolve_session_window("MORNING", "THEORY", options, section="S-A1", branch_code="BR_A") == (
        600, 780, "10:00–13:00", "SECTION"
    )
    assert resolve_session_window("AFTERNOON", "THEORY", options, section="s-a1", branch_code="br_a") == (
        840, 1020, "14:00–17:00", "SECTION"
    )
    assert resolve_session_window("MORNING", "THEORY", options, section="S-A2", branch_code="BR_A") == (
        510, 690, "08:30–11:30", "BRANCH"
    )
    assert resolve_session_window("MORNING", "THEORY", options, section="S-B1", branch_code="BR_B") == (
        570, 750, "09:30–12:30", "DEFAULT"
    )
    assert session_window("MORNING", "THEORY", options, section="S-A2", branch_code="BR_A") == "08:30–11:30"


@pytest.mark.parametrize(
    "bad_overrides,match",
    [
        ([{"scope": "DEPT", "target": "BR_A"}], "BRANCH or SECTION"),
        ([{"scope": "BRANCH", "target": "   "}], "target"),
        (
            [
                {"scope": "BRANCH", "target": "BR_A", "morning_start": "09:00", "morning_end": "12:00", "afternoon_start": "13:00", "afternoon_end": "16:00"},
                {"scope": "branch", "target": "br_a", "morning_start": "10:00", "morning_end": "13:00", "afternoon_start": "14:00", "afternoon_end": "17:00"},
            ],
            "Duplicate",
        ),
        (
            [{"scope": "SECTION", "target": "S1", "morning_start": "09:05", "morning_end": "12:00", "afternoon_start": "13:00", "afternoon_end": "16:00"}],
            "15-minute",
        ),
        (
            [{"scope": "SECTION", "target": "S1", "morning_start": "09:00", "morning_end": "12:30", "afternoon_start": "12:00", "afternoon_end": "15:00"}],
            "ordered",
        ),
        (
            [{"scope": "BRANCH", "target": "BR_A", "morning_start": "09:00", "morning_end": "11:00", "afternoon_start": "12:00", "afternoon_end": "15:00"}],
            "Practical duration",
        ),
    ],
)
def test_validate_rejects_bad_overrides(bad_overrides, match):
    with pytest.raises(ValueError, match=match):
        validate_options(_base_options(session_time_overrides=bad_overrides))


def test_validate_rejects_more_than_200_overrides():
    too_many = [
        {"scope": "SECTION", "target": f"S{i}", "morning_start": "09:00", "morning_end": "12:00", "afternoon_start": "13:00", "afternoon_end": "16:00"}
        for i in range(201)
    ]
    with pytest.raises(ValueError, match="200"):
        validate_options(_base_options(session_time_overrides=too_many))


def test_overlapping_custom_timings_cannot_share_room_or_invigilator_same_day():
    # BR_A: AM 09:30-12:30, PM 13:30-16:30
    # BR_B: AM 12:00-15:00, PM 15:00-18:00
    # Out of all 4 (A, B) session pairs on 1 day, ONLY (A=MORNING 09:30-12:30, B=AFTERNOON 15:00-18:00) is disjoint.
    tasks = [_make_task("A1", "BR_A", "SUB1"), _make_task("B1", "BR_B", "SUB2")]
    rooms = [_make_room("R101", 60)]
    faculty = [_make_faculty(1, "Invig One")]
    options = _base_options(
        num_days=1,
        session_time_overrides=[
            {
                "scope": "BRANCH",
                "target": "BR_A",
                "morning_start": "09:30",
                "morning_end": "12:30",
                "afternoon_start": "13:30",
                "afternoon_end": "16:30",
            },
            {
                "scope": "BRANCH",
                "target": "BR_B",
                "morning_start": "12:00",
                "morning_end": "15:00",
                "afternoon_start": "15:00",
                "afternoon_end": "18:00",
            },
        ],
    )
    result = plan_exams(tasks, rooms, faculty, options)
    assert result["status"] == "COMPLETED"
    assert result["audit_report"]["is_valid"] is True
    by_sec = {e["section"]: e for e in result["scheduled_exams"]}
    assert by_sec["A1"]["session"] == "MORNING"
    assert by_sec["A1"]["time_window"] == "09:30–12:30"
    assert by_sec["B1"]["session"] == "AFTERNOON"
    assert by_sec["B1"]["time_window"] == "15:00–18:00"
    assert by_sec["A1"]["end_minutes"] <= by_sec["B1"]["start_minutes"]


def test_audit_exams_uses_real_clock_intervals():
    base = {
        "date": (date.today() + timedelta(days=7)).isoformat(),
        "subject": "CS101",
        "component": "THEORY",
        "registered_students": 20,
        "seats_allocated": 20,
        "allocated_rooms": ["R101"],
        "invigilators": ["Invig One"],
        "invigilator_ids": [1],
        "course_teachers": ["Prof Teacher"],
        "room_allocations": [{"room": "R101", "room_type": "classroom", "students_allocated": 20, "exam_capacity": 30, "invigilator": "Invig One"}],
    }
    overlapping = [
        {**base, "section": "A1", "session": "MORNING", "start_minutes": 570, "end_minutes": 750, "time_window": "09:30–12:30"},
        {**base, "section": "B1", "session": "AFTERNOON", "start_minutes": 720, "end_minutes": 900, "time_window": "12:00–15:00"},
    ]
    bad = audit_exams(overlapping, max_per_day=1, expected_count=2)
    assert not bad["is_valid"]
    assert bad["room_clashes"] == 1
    assert bad["invigilator_clashes"] == 1

    disjoint = [
        {**base, "section": "A1", "session": "MORNING", "start_minutes": 510, "end_minutes": 690, "time_window": "08:30–11:30"},
        {**base, "section": "B1", "session": "AFTERNOON", "start_minutes": 690, "end_minutes": 870, "time_window": "11:30–14:30"},
    ]
    good = audit_exams(disjoint, max_per_day=1, expected_count=2)
    assert good["is_valid"]
    assert good["hard_violations"] == 0


def test_plan_exams_emits_resolved_timing_source_and_shares_non_overlapping_custom_room():
    tasks = [
        _make_task("A1", "BR_A", "SUB1"),
        _make_task("B1", "BR_B", "SUB2"),
    ]
    rooms = [_make_room("R101", 60)]
    faculty = [_make_faculty(1, "Invig One")]
    options = _base_options(
        num_days=1,
        session_time_overrides=[
            {
                "scope": "BRANCH",
                "target": "BR_A",
                "morning_start": "08:00",
                "morning_end": "11:00",
                "afternoon_start": "11:00",
                "afternoon_end": "14:00",
            },
            {
                "scope": "SECTION",
                "target": "B1",
                "morning_start": "11:00",
                "morning_end": "14:00",
                "afternoon_start": "14:00",
                "afternoon_end": "17:00",
            },
        ],
    )
    result = plan_exams(tasks, rooms, faculty, options)
    assert result["status"] == "COMPLETED"
    assert result["audit_report"]["is_valid"] is True
    by_sec = {e["section"]: e for e in result["scheduled_exams"]}
    assert by_sec["A1"]["timing_source"] == "BRANCH"
    assert by_sec["B1"]["timing_source"] == "SECTION"
    assert by_sec["A1"]["start_minutes"] < by_sec["A1"]["end_minutes"]
    assert by_sec["B1"]["start_minutes"] < by_sec["B1"]["end_minutes"]
    assert by_sec["A1"]["end_minutes"] <= by_sec["B1"]["start_minutes"] or by_sec["B1"]["end_minutes"] <= by_sec["A1"]["start_minutes"]


def test_celery_and_agent_forward_timing_overrides():
    sig = inspect.signature(ExamSchedulerAgent.generate_exam_schedule)
    for param in ("morning_start", "morning_end", "afternoon_start", "afternoon_end", "session_time_overrides"):
        assert param in sig.parameters

    task_src = Path(__file__).resolve().parents[2] / "backend" / "tasks" / "exam_tasks.py"
    text = task_src.read_text(encoding="utf-8")
    for field in ("morning_start", "morning_end", "afternoon_start", "afternoon_end", "session_time_overrides"):
        assert f'"{field}"' in text
