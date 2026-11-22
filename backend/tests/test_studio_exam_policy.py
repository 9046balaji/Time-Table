from datetime import date, timedelta

import pytest
from app.services.exam_planner import plan_exams, audit_exams, validate_options, exam_preflight
from app.services.subject_competency import match_subject
from app.services.substitute_dispatcher import SubstituteDispatcher
from backend.solver.conflict_checker import faculty_identity_key


def paper(subject="AI", component="THEORY", section="II A", gpu=False):
    return dict(section=section, subject=subject, component=component, registered_students=30,
                course_teachers=["Course teacher"], gpu_required=gpu)


ROOMS = [dict(code="C1", capacity=60, room_type="classroom", is_available=True),
         dict(code="L1", capacity=60, room_type="computer_lab", is_available=True),
         dict(code="G1", capacity=60, room_type="gpu_lab", gpu_capable=True, is_available=True)]
FACULTY = [dict(name="Course teacher"), dict(name="Independent A"), dict(name="Independent B"), dict(name="Independent C")]


def options(**values):
    return {"start_date": date.today().isoformat(), **values}


def test_daily_section_limit_is_one_paper():
    result = plan_exams([paper("A"), paper("B")], ROOMS, FACULTY, options(num_days=1))
    assert result["status"] == "INFEASIBLE"
    assert result["scheduled_exams"] == []


def test_short_window_never_discards_papers():
    result = plan_exams([paper("A"), paper("B"), paper("C")], ROOMS, FACULTY, options(num_days=1))
    assert result["status"] == "INFEASIBLE"
    assert result["scheduled_exams"] == []
    assert result["requested_papers"] == 3
    assert result["hard_violations"] is None
    assert result["metrics_status"] == "NOT_MEASURED"
    assert result["audit_report"]["hard_violations"] is None


def test_practical_is_only_exam_that_day_and_requires_gpu():
    result = plan_exams([paper("Lab", "PRACTICAL", gpu=True), paper("Theory")], ROOMS, FACULTY, options(num_days=2))
    assert result["status"] == "COMPLETED"
    exams = result["scheduled_exams"]
    assert exams[0]["date"] != exams[1]["date"]
    lab = next(e for e in exams if e["component"] == "PRACTICAL")
    assert lab["allocated_rooms"] == ["G1"]
    assert "Course teacher" not in lab["invigilators"]


@pytest.mark.parametrize("rooms", [[], [dict(code="Virtual", capacity=1000, room_type="virtual_room")], [dict(code="Closed", capacity=1000, room_type="classroom", is_available=False)], [dict(code="Tiny", capacity=10, room_type="classroom")]])
def test_unsuitable_or_insufficient_capacity_is_infeasible(rooms):
    result = plan_exams([paper()], rooms, FACULTY, options(num_days=1))
    assert result["status"] == "INFEASIBLE"
    assert result["total_exams_scheduled"] == 0


def test_semester_rejects_two_per_day():
    with pytest.raises(ValueError, match="one paper per section per day"):
        validate_options(options(exam_type="END_SEM", max_exams_per_day=2))


def test_rejects_non_fifty_percent_seating_and_overlapping_times():
    with pytest.raises(ValueError, match="50% seating"):
        validate_options(options(spacing_factor=0.65))
    with pytest.raises(ValueError, match="must not overlap"):
        validate_options(options(morning_end="14:00", afternoon_start="13:30"))


def test_exam_start_date_is_required_and_must_not_be_past():
    with pytest.raises(ValueError, match="explicit exam start_date"):
        validate_options({})
    with pytest.raises(ValueError, match="YYYY-MM-DD format"):
        validate_options({"start_date": date.today().strftime("%Y%m%d")})
    with pytest.raises(ValueError, match="cannot be in the past"):
        validate_options({"start_date": (date.today() - timedelta(days=1)).isoformat()})
    with pytest.raises(ValueError, match="cannot be in the past"):
        exam_preflight([], [], {"start_date": (date.today() - timedelta(days=1)).isoformat()})


def test_custom_session_times_are_used_in_generated_plan():
    result = plan_exams(
        [paper()], ROOMS, FACULTY,
        options(num_days=1, morning_start="08:45", morning_end="11:45",
             afternoon_start="13:00", afternoon_end="16:00"),
    )
    assert result["status"] == "COMPLETED"
    assert result["scheduled_exams"][0]["time_window"] in {"08:45–11:45", "13:00–16:00"}


def test_preflight_reports_missing_approved_practical_examiner():
    result = exam_preflight(
        [{**paper("Lab", "PRACTICAL"), "approved_examiners": []}],
        ROOMS, options(num_days=1),
    )
    assert any("no approved practical examiner" in shortage for shortage in result["shortages"])


def test_independent_audit_detects_missing_papers_capacity_and_self_invigilation():
    ex = {**paper(), "date":"2026-11-03", "session":"MORNING", "allocated_rooms":["C"],
          "invigilators":["Course teacher"], "room_allocations":[dict(room="C", students_allocated=30, exam_capacity=10, room_type="classroom")]}
    report = audit_exams([ex], expected_count=2)
    assert not report["is_valid"]
    assert report["capacity_violations"] == 1
    assert report["self_invigilation_clashes"] == 1
    assert report["missing_papers"] == 1


def test_independent_audit_checks_room_occupancy_from_allocation_rows():
    exams = [
        {"section": section, "subject": "DB", "component": "THEORY",
         "registered_students": 10, "date": "2026-11-20", "session": "MORNING",
         "allocated_rooms": [], "invigilators": [f"I-{section}"],
         "room_allocations": [{"room": "C1", "students_allocated": 10,
                               "exam_capacity": 20, "room_type": "classroom"}]}
        for section in ("A", "B")
    ]

    report = audit_exams(exams, expected_count=2)

    assert report["is_valid"] is False
    assert report["room_clashes"] == 1
    assert report["venue_violations"] == 2
    assert any("allocated room list does not match" in item for item in report["violations"])


@pytest.mark.parametrize("allocations", [
    [{"room": "C1", "students_allocated": 10}],
    [{"room": "C1", "students_allocated": None, "exam_capacity": 20}],
    [{"room": "", "students_allocated": 10, "exam_capacity": 20}],
    {"room": "C1", "students_allocated": 10, "exam_capacity": 20},
])
def test_independent_audit_rejects_malformed_allocation_rows_without_crashing(allocations):
    exam = {
        **paper(), "date": "2026-11-20", "session": "MORNING",
        "allocated_rooms": ["C1"], "invigilators": ["Independent A"],
        "room_allocations": allocations,
    }

    report = audit_exams([exam], expected_count=1)

    assert report["is_valid"] is False
    assert report["venue_violations"] >= 1
    assert any("EC-06 malformed room allocation rows" in item for item in report["violations"])


def test_independent_audit_rejects_practical_examiner_who_teaches_the_course():
    exam = {**paper("Lab", "PRACTICAL"), "date": "2026-11-03", "session": "MORNING",
            "allocated_rooms": ["G1"], "invigilators": ["Independent A"],
            "examiner": " course teacher ", "room_allocations": []}
    report = audit_exams([exam], expected_count=1)
    assert not report["is_valid"]
    assert report["self_invigilation_clashes"] == 1
    assert any("EC-05 practical examiner is a course teacher" in item for item in report["violations"])


def test_faculty_identity_checks_are_case_insensitive_in_audit_and_assignment():
    exam = {**paper(), "date": "2026-11-03", "session": "MORNING",
            "allocated_rooms": ["C1"], "invigilators": [" COURSE TEACHER "],
            "room_allocations": []}
    report = audit_exams([exam], expected_count=1)
    assert report["self_invigilation_clashes"] == 1

    faculty = [dict(name="course TEACHER"), dict(name="Independent A")]
    result = plan_exams([paper()], ROOMS, faculty, options(num_days=1))
    assert result["status"] == "COMPLETED"
    assert result["scheduled_exams"][0]["invigilators"] == ["Independent A"]


def test_independent_audit_detects_alias_identity_collision_by_stable_id():
    exams = [
        {"section": "A", "date": "2026-11-03", "session": "MORNING",
         "allocated_rooms": ["C1"], "invigilators": ["Dr. Lee"], "invigilator_ids": [73],
         "room_allocations": None},
        {"section": "B", "date": "2026-11-03", "session": "MORNING",
         "allocated_rooms": ["C2"], "invigilators": [" dr. LEE "], "invigilator_ids": [73],
         "room_allocations": None},
    ]
    report = audit_exams(exams, expected_count=2)
    assert report["invigilator_clashes"] == 1
    assert any("EC-04" in item for item in report["violations"])


def test_independent_audit_detects_practical_examiner_invigilator_identity_collision():
    exam = {**paper("Lab", "PRACTICAL"), "date": "2026-11-03", "session": "MORNING",
            "allocated_rooms": ["G1"], "invigilators": ["Dr. Lee"], "invigilator_ids": [73],
            "examiner": "DR. LEE", "examiner_id": 73,
            "room_allocations": [dict(room="G1", students_allocated=30, exam_capacity=30,
                                       invigilator="Dr. Lee", invigilator_id=73,
                                       room_type="gpu_lab", gpu_capable=True)]}
    report = audit_exams([exam], expected_count=1)
    assert not report["is_valid"]
    assert report["invigilator_clashes"] == 1
    assert any("EC-09" in item for item in report["violations"])


def test_independent_audit_resolves_missing_id_duty_by_unique_stable_name_alias():
    exams = [
        {"section": "A", "date": "2026-11-20", "session": "MORNING",
         "allocated_rooms": ["C1"], "invigilators": ["Dr. Lee"], "invigilator_ids": [73],
         "room_allocations": None},
        {"section": "B", "date": "2026-11-20", "session": "MORNING",
         "allocated_rooms": ["C2"], "invigilators": [" dr. LEE "], "invigilator_ids": [None],
         "room_allocations": None},
    ]
    report = audit_exams(exams, expected_count=2)
    assert report["invigilator_clashes"] == 1
    assert any("EC-04" in item for item in report["violations"])


def test_independent_audit_resolves_mixed_examiner_id_and_invigilator_name():
    exam = {**paper("Lab", "PRACTICAL"), "date": "2026-11-20", "session": "MORNING",
            "allocated_rooms": ["G1"], "invigilators": ["Dr. Lee"], "invigilator_ids": [73],
            "examiner": " dr. LEE ", "examiner_id": None,
            "room_allocations": [dict(room="G1", students_allocated=30, exam_capacity=30,
                                       invigilator="Dr. Lee", invigilator_id=73,
                                       room_type="gpu_lab", gpu_capable=True)]}
    report = audit_exams([exam], expected_count=1)
    assert report["invigilator_clashes"] == 1
    assert any("EC-09" in item for item in report["violations"])


def test_independent_audit_checks_seat_inventory_and_accessibility():
    exam = {**paper(), "date": "2026-11-20", "session": "MORNING", "allocated_rooms": ["C1"],
            "invigilators": ["Independent A"], "room_allocations": [
                {"room": "C1", "students_allocated": 1, "exam_capacity": 1, "room_type": "classroom",
                 "student_seats": [{"student_id": "S-1", "seat": "X99", "accessible": True}]}
            ]}
    valid = audit_exams([exam], expected_count=1, room_inventory={"C1": {"A1": True}})
    assert valid["is_valid"] is False
    assert valid["seat_inventory_violations"] == 1
    assert valid["accessibility_violations"] == 1
    assert any("EC-10" in item for item in valid["violations"])
    assert any("EC-11" in item for item in valid["violations"])

    missing = audit_exams([exam], expected_count=1)
    assert missing["is_valid"] is False
    assert missing["seat_inventory_violations"] >= 1


def test_subject_matching_requires_recorded_domain_evidence():
    assert match_subject("Machine Learning (P)", {"Machine Learning"})[0] == "EXACT"
    assert match_subject("Machine Learning", {"Deep Learning"})[0] == "RELATED"
    assert match_subject("Machine Learning", {"English Communication"})[0] == "NONE"
    assert match_subject("AI", {"Data Analytics"})[0] == "NONE"


def test_candidate_ranking_excludes_unrelated_and_prioritizes_exact():
    faculty = [dict(id=1,name="Exact"),dict(id=2,name="Related"),dict(id=3,name="Unrelated")]
    taught = {faculty_identity_key("Exact"): {"Machine Learning"}, faculty_identity_key("Related"): {"Deep Learning"}, faculty_identity_key("Unrelated"): {"English"}}
    result = SubstituteDispatcher.rank_substitute_candidates(faculty,"Absent","Machine Learning", "MON", 3, faculty_taught_subjects=taught)
    assert [c["name"] for c in result] == ["Exact", "Related"]
    assert result[0]["match_tier"] == "EXACT"
    blocked = SubstituteDispatcher.rank_substitute_candidates(faculty,"Absent","Machine Learning", "MON", 3,
        faculty_taught_subjects=taught, faculty_busy_slots={(faculty_identity_key("Exact"),"MON",3)})
    assert blocked[0]["name"] == "Related"
    assert not blocked[1]["is_eligible"]
