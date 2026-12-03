import pytest

from app.services.exam_inputs import attach_exam_inputs
from app.services.exam_scheduler_agent import ExamSchedulerAgent


@pytest.mark.no_db
def test_approved_examiner_id_is_rejected_when_name_maps_to_multiple_faculty():
    tasks = [{"subject": "CS101", "component": "PRACTICAL"}]
    faculty = [
        {"id": 73, "name": "Dr. Lee"},
        {"id": 74, "name": " dr. LEE "},
    ]

    with pytest.raises(ValueError, match="unique faculty identity"):
        ExamSchedulerAgent.attach_examiner_approvals(
            tasks,
            faculty,
            {"examiners": [{"faculty_id": 73, "subject": "CS101"}]},
        )


@pytest.mark.no_db
def test_same_faculty_id_alias_rows_keep_examiner_approval_unambiguous():
    tasks = [{"subject": "CS101", "component": "PRACTICAL"}]
    faculty = [
        {"id": 73, "name": "Dr. Lee"},
        {"id": 73, "name": " dr. LEE "},
    ]

    ExamSchedulerAgent.attach_examiner_approvals(
        tasks,
        faculty,
        {"examiners": [{"faculty_id": 73, "subject": "CS101"}]},
    )

    assert tasks[0]["approved_examiners"] == [" dr. LEE "]


@pytest.mark.no_db
@pytest.mark.parametrize("faculty_id", [True, 0, -1, 999])
def test_examiner_approval_requires_a_known_positive_integer_faculty_id(faculty_id):
    with pytest.raises(ValueError, match="known faculty_id"):
        ExamSchedulerAgent.attach_examiner_approvals(
            [{"subject": "CS101", "component": "PRACTICAL"}],
            [{"id": 73, "name": "Dr. Lee"}],
            {"examiners": [{"faculty_id": faculty_id, "subject": "CS101"}]},
        )


@pytest.mark.no_db
def test_attach_exam_inputs_normalizes_case_whitespace_and_preserves_leading_zeros():
    tasks = [{"section": "CSE-A", "subject": "CS101", "component": "THEORY"}]
    rooms = [{"code": "R101"}]
    inputs = {
        "enrolments": [
            {
                "section": "  cse-a ",
                "subject": " cs101 ",
                "component": " theory ",
                "student_id": " 00123a ",
                "name": "  Alice   Smith ",
                "accessible": False,
            },
            {
                "section": "CSE-A",
                "subject": "CS101",
                "component": "THEORY",
                "student_id": "123A",
                "name": "Bob Jones",
                "accessible": True,
            },
        ],
        "seats": [
            {"room": " r101 ", "seat": " a-01 ", "accessible": True},
        ],
    }

    prepared_tasks, prepared_rooms = attach_exam_inputs(tasks, rooms, inputs)
    assert [row["student_id"] for row in prepared_tasks[0]["roster"]] == ["00123A", "123A"]
    assert prepared_tasks[0]["roster"][0]["name"] == "Alice Smith"
    assert prepared_rooms[0]["layout"] == [("A-01", True)]


@pytest.mark.no_db
def test_attach_exam_inputs_rejects_unexpected_extra_enrolment_rows():
    tasks = [{"section": "CSE-A", "subject": "CS101", "component": "THEORY"}]
    rooms = [{"code": "R101"}]
    inputs = {
        "enrolments": [
            {
                "section": "CSE-A",
                "subject": "CS101",
                "component": "THEORY",
                "student_id": "00123A",
                "name": "Alice Smith",
            },
            {
                "section": "CSE-B",
                "subject": "CS999",
                "component": "THEORY",
                "student_id": "00999B",
                "name": "Extra Student",
            },
        ],
        "seats": [{"room": "R101", "seat": "A-01", "accessible": False}],
    }

    with pytest.raises(ValueError, match="Unexpected enrolment row for unknown exam task"):
        attach_exam_inputs(tasks, rooms, inputs)
