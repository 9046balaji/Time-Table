import pytest
from app.services.exam_scheduler_agent import ExamSchedulerAgent


@pytest.mark.asyncio
async def test_generate_exam_schedule(async_db_session):
    # A schedule requires recorded curriculum; it must not invent papers from
    # unrelated sections when a fresh database has no assignments.
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.section_subject import SectionSubject
    from app.models.room import Room
    from app.models.faculty import Faculty
    sections = [Section(branch_id=1, year_level=2, academic_year_id=1, label=str(i), name=name, strength=30)
                for i, name in enumerate(["II AIML-A", "II AIML-B", "III AIML-A"])]
    subject = Subject(code="EX101", full_name="Recorded Theory Paper", dept_id=1)
    room = Room(dept_id=1, code="EX601", capacity=60, room_type="classroom", is_available=True)
    invigilator = Faculty(dept_id=1, employee_id="EX1", name="Independent Exam Faculty", designation="Assistant Professor")
    async_db_session.add_all([*sections, subject, room, invigilator])
    await async_db_session.flush()
    async_db_session.add_all([SectionSubject(section_id=sec.id, subject_id=subject.id,
        lecture_slots_needed=3, tutorial_slots_needed=0, lab_slots_needed=0) for sec in sections])
    await async_db_session.commit()
    result = await ExamSchedulerAgent.generate_exam_schedule(
        db=async_db_session,
        exam_type="MID_TERM_1",
        start_date="2026-10-12",
        num_days=4,
        spacing_factor=0.5,
        target_sections=["II AIML-A", "II AIML-B", "III AIML-A"]
    )
    assert result["status"] == "COMPLETED"
    assert result["total_exams_scheduled"] > 0
    assert result["hard_violations"] == 0
    assert len(result["scheduled_exams"]) > 0

    first_exam = result["scheduled_exams"][0]
    assert "section" in first_exam
    assert "subject" in first_exam
    assert "date" in first_exam
    assert "session" in first_exam
    assert len(first_exam["allocated_rooms"]) > 0
    assert len(first_exam["invigilators"]) > 0


def test_audit_exam_timetable_detects_clashes():
    # Test valid
    valid_exams = [
        {"section": "II AIML-A", "subject": "DS", "date": "2026-10-12", "session": "MORNING", "allocated_rooms": ["601"], "invigilators": ["Dr. A"]},
        {"section": "II AIML-A", "subject": "AI", "date": "2026-10-13", "session": "MORNING", "allocated_rooms": ["601"], "invigilators": ["Dr. B"]},
    ]
    report = ExamSchedulerAgent.audit_exam_timetable(valid_exams)
    assert report["is_valid"] is True
    assert report["hard_violations"] == 0

    # Test student clash (same day multiple exams)
    clash_exams = [
        {"section": "II AIML-A", "subject": "DS", "date": "2026-10-12", "session": "MORNING", "allocated_rooms": ["601"], "invigilators": ["Dr. A"]},
        {"section": "II AIML-A", "subject": "AI", "date": "2026-10-12", "session": "AFTERNOON", "allocated_rooms": ["602"], "invigilators": ["Dr. B"]},
    ]
    clash_report = ExamSchedulerAgent.audit_exam_timetable(clash_exams)
    assert clash_report["is_valid"] is False
    assert clash_report["student_clashes"] == 1

    # Test EC-05 self-invigilation clash
    self_inv_exams = [
        {"section": "II AIML-A", "subject": "DS", "date": "2026-10-12", "session": "MORNING", "allocated_rooms": ["601"], "invigilators": ["Dr. A"], "course_teachers": ["Dr. A"]},
    ]
    self_inv_report = ExamSchedulerAgent.audit_exam_timetable(self_inv_exams)
    assert self_inv_report["is_valid"] is False
    assert self_inv_report["self_invigilation_clashes"] == 1
    assert "EC-05" in self_inv_report["violations"][0]


@pytest.mark.asyncio
async def test_get_exam_overview(async_db_session):
    from app.models.subject import Subject
    sub1 = Subject(code="CS201", full_name="Data Structures", is_lab=False, dept_id=1)
    sub2 = Subject(code="CS202", full_name="Operating Systems", is_lab=False, dept_id=1)
    async_db_session.add_all([sub1, sub2])
    await async_db_session.commit()

    overview = await ExamSchedulerAgent.get_exam_overview(async_db_session)
    assert overview["total_sections"] >= 40
    assert overview["total_students"] > 0
    assert overview["total_faculty_invigilators"] > 0
    assert overview["total_exam_halls"] > 0
    assert len(overview["theory_subjects"]) >= 2
    assert "Year 2" in overview["sections_by_year"]
    assert len(overview["invigilator_pool"]) > 0


@pytest.mark.asyncio
async def test_get_faculty_schedule_summary(async_db_session):
    from app.services.substitute_dispatcher import SubstituteDispatcher
    summary = await SubstituteDispatcher.get_faculty_schedule_summary(
        db=async_db_session,
        faculty_name="Dr. Arnab De",
        version_id=46
    )
    assert summary["faculty_name"] == "Dr. Arnab De"
    assert summary["total_slots"] > 0
    assert len(summary["slots"]) > 0
    assert "day" in summary["slots"][0]
    assert "period" in summary["slots"][0]
    assert "subject" in summary["slots"][0]

