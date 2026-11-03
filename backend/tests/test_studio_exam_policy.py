import pytest
from app.services.exam_planner import plan_exams, audit_exams, validate_options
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


def test_two_mid_papers_separate_sessions():
    result = plan_exams([paper("A"), paper("B")], ROOMS, FACULTY, dict(num_days=1, max_exams_per_day=2))
    assert result["status"] == "COMPLETED"
    assert {e["session"] for e in result["scheduled_exams"]} == {"MORNING", "AFTERNOON"}
    assert audit_exams(result["scheduled_exams"], 2, 2)["is_valid"]


def test_short_window_never_discards_papers():
    result = plan_exams([paper("A"), paper("B"), paper("C")], ROOMS, FACULTY, dict(num_days=1, max_exams_per_day=2))
    assert result["status"] == "INFEASIBLE"
    assert result["scheduled_exams"] == []
    assert result["requested_papers"] == 3


def test_practical_is_only_exam_that_day_and_requires_gpu():
    result = plan_exams([paper("Lab", "PRACTICAL", gpu=True), paper("Theory")], ROOMS, FACULTY, dict(num_days=2, max_exams_per_day=2))
    assert result["status"] == "COMPLETED"
    exams = result["scheduled_exams"]
    assert exams[0]["date"] != exams[1]["date"]
    lab = next(e for e in exams if e["component"] == "PRACTICAL")
    assert lab["allocated_rooms"] == ["G1"]
    assert "Course teacher" not in lab["invigilators"]


@pytest.mark.parametrize("rooms", [[], [dict(code="Virtual", capacity=1000, room_type="virtual_room")], [dict(code="Closed", capacity=1000, room_type="classroom", is_available=False)], [dict(code="Tiny", capacity=10, room_type="classroom")]])
def test_unsuitable_or_insufficient_capacity_is_infeasible(rooms):
    result = plan_exams([paper()], rooms, FACULTY, dict(num_days=1))
    assert result["status"] == "INFEASIBLE"
    assert result["total_exams_scheduled"] == 0


def test_semester_rejects_two_per_day():
    with pytest.raises(ValueError, match="Only mid-term"):
        validate_options(dict(exam_type="END_SEM", max_exams_per_day=2))


def test_independent_audit_detects_missing_papers_capacity_and_self_invigilation():
    ex = {**paper(), "date":"2026-11-03", "session":"MORNING", "allocated_rooms":["C"],
          "invigilators":["Course teacher"], "room_allocations":[dict(room="C", students_allocated=30, exam_capacity=10, room_type="classroom")]}
    report = audit_exams([ex], expected_count=2)
    assert not report["is_valid"]
    assert report["capacity_violations"] == 1
    assert report["self_invigilation_clashes"] == 1
    assert report["missing_papers"] == 1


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
