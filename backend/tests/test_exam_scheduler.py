from datetime import date

import pytest
from app.services.exam_scheduler_agent import ExamSchedulerAgent


def test_exam_overview_year_groups_follow_configured_years_without_name_inference():
    sections = [
        {"id": 1, "name": "IV section label", "year_level": 7},
        {"id": 2, "name": "Year 2", "year_level": 9},
        {"id": 3, "name": "Year 6", "year_level": None},
        {"id": 4, "name": "Unknown", "year_level": 0},
    ]

    grouped = ExamSchedulerAgent._sections_by_configured_year(sections)

    assert list(grouped) == ["Year 7", "Year 9", "Year not recorded"]
    assert [section["id"] for section in grouped["Year 7"]] == [1]
    assert [section["id"] for section in grouped["Year 9"]] == [2]
    assert [section["id"] for section in grouped["Year not recorded"]] == [3, 4]


def test_exam_overview_never_invents_student_totals():
    complete, missing_complete = ExamSchedulerAgent._recorded_student_total([
        {"student_count": 42}, {"student_count": 55},
    ])
    incomplete, missing_incomplete = ExamSchedulerAgent._recorded_student_total([
        {"student_count": 42}, {"student_count": None, "strength": 60},
    ])

    assert complete == 97
    assert missing_complete == 0
    assert incomplete is None
    assert missing_incomplete == 1


def test_exam_invigilator_pool_accepts_any_non_empty_configured_name():
    faculty = [{"id": 1, "name": "Li", "designation": None, "department": None}]

    selected = ExamSchedulerAgent._configured_invigilator_pool(faculty)

    assert selected == [{"id": 1, "name": "Li", "designation": None, "department": ""}]


@pytest.mark.asyncio
async def test_exam_paper_preparation_rejects_missing_section_strength(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.services.tool_registry import ToolRegistry

    async def sections(_db):
        return [{"id": 1, "name": "Flexible Year Cohort", "year_level": 8, "student_count": None}]

    async def faculty(_db):
        return []

    monkeypatch.setattr(ToolRegistry, "get_sections", sections)
    monkeypatch.setattr(ToolRegistry, "get_faculty", faculty)
    db = SimpleNamespace(
        info={"institution_id": 918273},
        execute=AsyncMock(return_value=SimpleNamespace(all=lambda: [(
            SimpleNamespace(section_id=1, lecture_slots_needed=1, tutorial_slots_needed=0,
                            lab_slots_needed=0, lecture_faculty_id=None, tutorial_faculty_id=None,
                            lab_lead_faculty_id=None, lab_co_faculty_ids=[]),
            SimpleNamespace(slot_type="L", code="GEN101", full_name="General Paper", gpu_required=False),
        )])),
    )

    with pytest.raises(ValueError, match="no valid recorded student strength"):
        await ExamSchedulerAgent.prepare_papers(db, None, "THEORY", 0, None)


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
        start_date=date.today().isoformat(),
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
    assert isinstance(self_inv_report["violations"], list)
    assert "EC-05" in self_inv_report["violations"][0]


@pytest.mark.asyncio
async def test_get_exam_overview(async_db_session):
    from app.models.faculty import Faculty
    from app.models.room import Room
    from app.models.section import Section
    from app.models.subject import Subject
    sec1 = Section(institution_id=1, branch_id=1, year_level=2, label="A", name="II AIML-A", strength=60, academic_year_id=1)
    sec2 = Section(institution_id=1, branch_id=1, year_level=2, label="B", name="II AIML-B", strength=60, academic_year_id=1)
    fac1 = Faculty(institution_id=1, dept_id=1, employee_id="EX01", name="Dr. Invigilator", designation="Professor", cadre="PROFESSOR", max_hours_per_week=16)
    room1 = Room(institution_id=1, dept_id=1, code="H101", room_type="classroom", capacity=60, block="A", is_available=True)
    sub1 = Subject(code="CS201", full_name="Data Structures", is_lab=False, dept_id=1)
    sub2 = Subject(code="CS202", full_name="Operating Systems", is_lab=False, dept_id=1)
    async_db_session.add_all([sec1, sec2, fac1, room1, sub1, sub2])
    await async_db_session.commit()

    overview = await ExamSchedulerAgent.get_exam_overview(async_db_session)
    assert overview["total_sections"] >= 2
    assert overview["total_students"] > 0
    assert overview["total_faculty_invigilators"] > 0
    assert overview["total_exam_halls"] > 0
    assert len(overview["theory_subjects"]) >= 2
    assert "Year 2" in overview["sections_by_year"]
    assert len(overview["invigilator_pool"]) > 0


@pytest.mark.asyncio
async def test_exam_run_history_returns_saved_result(async_db_session):
    from app.models.solver_run import SolverRun
    from app.api.v1.agent import list_exam_runs, get_exam_run

    run = SolverRun(
        institution_id=1, algorithm="CP-SAT-EXAM", status="completed", celery_job_id="0f2d9d76-2c38-41c2-8d23-825f6c265384",
        config={"exam_type": "MID_TERM_1", "target_sections": ["II AIML-A"]},
        result_json={"status": "COMPLETED", "scheduled_exams": [{"time_window": "09:30–12:30"}]},
    )
    async_db_session.add(run)
    await async_db_session.commit()

    history = await list_exam_runs(limit=25, db=async_db_session, coordinator={"institution_id": 1})
    saved = next(item for item in history["runs"] if item["job_id"] == run.celery_job_id)
    assert saved["has_result"] is True

    reopened = await get_exam_run(run.id, db=async_db_session, coordinator={"institution_id": 1})
    assert reopened.get("result") is not None
    assert reopened["result"]["scheduled_exams"][0]["time_window"] == "09:30–12:30"


@pytest.mark.asyncio
async def test_exam_job_does_not_disclose_cross_tenant_celery_state(async_db_session, monkeypatch):
    from fastapi import HTTPException
    from app.models.institution import Institution
    from app.models.solver_run import SolverRun
    from app.api.v1.agent import get_exam_job
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    import celery.result

    tenant_two = set_current_institution_id(2)
    async_db_session.info["institution_id"] = 2
    try:
        async_db_session.add(Institution(id=2, name="Other Institution", short_name="OTHER"))
        run = SolverRun(
            institution_id=2, algorithm="CP-SAT-EXAM", status="running",
            celery_job_id="4d4ed831-9e8e-4cd9-9be4-6f933c7c3f0f",
        )
        async_db_session.add(run)
        await async_db_session.commit()
    finally:
        reset_current_institution_id(tenant_two)
        async_db_session.info["institution_id"] = 1
    celery_calls = []
    monkeypatch.setattr(celery.result, "AsyncResult", lambda *args, **kwargs: celery_calls.append(args))

    with pytest.raises(HTTPException) as rejected:
        await get_exam_job(run.celery_job_id, db=async_db_session, coordinator={"institution_id": 1})
    assert rejected.value.status_code == 404
    assert celery_calls == []


@pytest.mark.asyncio
async def test_exam_enqueue_creates_tenant_run_before_celery_publish(async_db_session, monkeypatch):
    from sqlalchemy import select
    from app.models.solver_run import SolverRun
    from app.api.v1.agent import generate_exam_schedule
    from backend.tasks.exam_tasks import run_exam_task

    publish_calls = []

    def inspect_owner_then_publish(*, args, task_id):
        owned = [row for row in async_db_session.identity_map.values()
                 if isinstance(row, SolverRun) and row.celery_job_id == task_id]
        assert len(owned) == 1
        assert owned[0].institution_id == 1
        assert owned[0].status == "pending"
        publish_calls.append(task_id)

    monkeypatch.setattr(run_exam_task, "apply_async", inspect_owner_then_publish)
    queued = await generate_exam_schedule(
        payload={"exam_type": "MID_TERM_1", "start_date": date.today().isoformat(), "num_days": 3,
                 "target_sections": ["II AIML-A"]},
        db=async_db_session,
        coordinator={"institution_id": 1},
    )
    run = (await async_db_session.execute(select(SolverRun).where(
        SolverRun.institution_id == 1,
        SolverRun.celery_job_id == queued["job_id"],
    ))).scalar_one()
    assert queued["status"] == "QUEUED"
    assert publish_calls == [queued["job_id"]]
    assert run.status == "pending"


@pytest.mark.asyncio
async def test_exam_cancel_is_tenant_scoped_audited_and_worker_safe(async_db_session, monkeypatch):
    from fastapi import HTTPException
    from sqlalchemy import select
    from app.models.audit_log import AuditLog
    from app.models.institution import Institution
    from app.models.solver_run import SolverRun
    from app.api.v1.agent import cancel_exam_job, get_exam_job
    from backend.tasks.celery_app import celery_app
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id

    pending_job_id = "96ae56b4-37be-42d1-94f8-589a706732d8"
    active_job_id = "a52ff7ca-b22b-4688-a1b9-a387453fb9b3"
    other_tenant_job_id = "c70fa7b9-3c1a-4ee4-b2e8-c007c67325e6"
    pending = SolverRun(institution_id=1, algorithm="CP-SAT-EXAM", status="pending", celery_job_id=pending_job_id)
    active = SolverRun(institution_id=1, algorithm="CP-SAT-EXAM", status="running", celery_job_id=active_job_id)
    tenant_two = set_current_institution_id(2)
    async_db_session.info["institution_id"] = 2
    try:
        async_db_session.add(Institution(id=2, name="Other Institution", short_name="OTHER"))
        other_tenant = SolverRun(institution_id=2, algorithm="CP-SAT-EXAM", status="pending",
                                 celery_job_id=other_tenant_job_id)
        async_db_session.add(other_tenant)
        await async_db_session.commit()
    finally:
        reset_current_institution_id(tenant_two)
        async_db_session.info["institution_id"] = 1
    async_db_session.add_all([pending, active])
    await async_db_session.commit()

    revoked = []
    monkeypatch.setattr(celery_app.control, "revoke", lambda task_id, terminate=False: revoked.append((task_id, terminate)))
    cancelled = await cancel_exam_job(
        pending_job_id, db=async_db_session,
        coordinator={"institution_id": 1, "sub": "coordinator@example.test"},
    )
    assert cancelled == {"status": "CANCELLED", "job_id": pending_job_id, "revoke_requested": True}
    await async_db_session.refresh(pending)
    assert pending.status == "cancelled"
    assert pending.completed_at is not None
    assert revoked == [(pending_job_id, False)]
    audit = (await async_db_session.execute(select(AuditLog).where(
        AuditLog.institution_id == 1,
        AuditLog.action == "CANCEL_EXAM_JOB",
        AuditLog.entity_id == str(pending.id),
    ))).scalar_one()
    assert audit.user_id == "coordinator@example.test"
    assert audit.old_values["status"] == "pending"
    assert audit.new_values["status"] == "cancelled"
    # The durable result is returned without consulting Celery state.
    assert (await get_exam_job(pending_job_id, db=async_db_session,
                               coordinator={"institution_id": 1}))["status"] == "REVOKED"

    # Duplicate requests are idempotent and may retry broker revoke, without
    # creating a second state-transition audit row.
    await cancel_exam_job(pending_job_id, db=async_db_session, coordinator={"institution_id": 1})
    assert revoked == [(pending_job_id, False), (pending_job_id, False)]
    assert len((await async_db_session.execute(select(AuditLog).where(
        AuditLog.institution_id == 1, AuditLog.action == "CANCEL_EXAM_JOB",
        AuditLog.entity_id == str(pending.id),
    ))).scalars().all()) == 1

    with pytest.raises(HTTPException) as active_rejected:
        await cancel_exam_job(active_job_id, db=async_db_session, coordinator={"institution_id": 1})
    assert active_rejected.value.status_code == 409
    with pytest.raises(HTTPException) as cross_tenant_rejected:
        await cancel_exam_job(other_tenant_job_id, db=async_db_session, coordinator={"institution_id": 1})
    assert cross_tenant_rejected.value.status_code == 404
    assert revoked == [(pending_job_id, False), (pending_job_id, False)]


@pytest.mark.asyncio
async def test_infeasible_exam_metric_round_trips_as_unmeasured(async_db_session):
    from app.models.solver_run import SolverRun
    from app.api.v1.agent import get_exam_run, list_exam_runs, get_exam_job

    job_id = "defe3120-185a-498d-aed7-dfcc23edaca5"
    run = SolverRun(
        institution_id=1, algorithm="CP-SAT-EXAM", status="failed", celery_job_id=job_id,
        hard_violations=0,
        result_json={"status": "INFEASIBLE", "metrics_status": "NOT_MEASURED",
                     "hard_violations": None,
                     "audit_report": {"is_valid": False, "metrics_status": "NOT_MEASURED",
                                      "hard_violations": None}},
    )
    async_db_session.add(run)
    await async_db_session.commit()
    tenant = {"institution_id": 1}

    detail = await get_exam_run(run.id, db=async_db_session, coordinator=tenant)
    assert detail["hard_violations"] is None
    assert detail["metrics_status"] == "NOT_MEASURED"
    assert detail["result"] is not None
    assert detail["result"]["hard_violations"] is None
    history = await list_exam_runs(limit=25, db=async_db_session, coordinator=tenant)
    saved = next(item for item in history["runs"] if item["job_id"] == job_id)
    assert saved["hard_violations"] is None
    assert saved["metrics_status"] == "NOT_MEASURED"
    status = await get_exam_job(job_id, db=async_db_session, coordinator=tenant)
    assert status["result"] is not None
    assert status["result"]["status"] == "INFEASIBLE"
    assert status["result"]["hard_violations"] is None


@pytest.mark.asyncio
async def test_get_faculty_schedule_summary(async_db_session):
    from app.services.substitute_dispatcher import SubstituteDispatcher
    summary = await SubstituteDispatcher.get_faculty_schedule_summary(
        db=async_db_session,
        faculty_name="Dr. Arnab De",
        version_id=46
    )
    assert summary["faculty_name"] == "Dr. Arnab De"
    assert summary["total_slots"] == 0
    assert summary["slots"] == []


@pytest.mark.asyncio
async def test_exam_overview_does_not_replace_empty_tenant_data_with_seed_records(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.services.tool_registry import ToolRegistry

    async def empty_rows(_db):
        return []

    monkeypatch.setattr(ToolRegistry, "get_rooms", empty_rows)
    monkeypatch.setattr(ToolRegistry, "get_sections", empty_rows)
    monkeypatch.setattr(ToolRegistry, "get_faculty", empty_rows)
    empty_subjects = SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))
    db = SimpleNamespace(info={"institution_id": 918273}, execute=AsyncMock(return_value=empty_subjects))

    overview = await ExamSchedulerAgent.get_exam_overview(db)

    assert overview["sections"] == []
    assert overview["subjects"] == []
    assert overview["exam_halls"] == []
    assert overview["invigilator_pool"] == []


@pytest.mark.asyncio
async def test_exam_overview_propagates_tenant_subject_query_failures(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.services.tool_registry import ToolRegistry

    async def empty_rows(_db):
        return []

    monkeypatch.setattr(ToolRegistry, "get_rooms", empty_rows)
    monkeypatch.setattr(ToolRegistry, "get_sections", empty_rows)
    monkeypatch.setattr(ToolRegistry, "get_faculty", empty_rows)
    db = SimpleNamespace(info={"institution_id": 918273}, execute=AsyncMock(side_effect=RuntimeError("database unavailable")))

    with pytest.raises(RuntimeError, match="database unavailable"):
        await ExamSchedulerAgent.get_exam_overview(db)


@pytest.mark.asyncio
@pytest.mark.no_db
async def test_exam_session_update_requires_tenant_context_before_planning(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    monkeypatch.setattr("app.services.exam_scheduler_agent.current_institution_id", lambda: None)
    prepare = AsyncMock()
    monkeypatch.setattr(ExamSchedulerAgent, "prepare_papers", prepare)
    db = SimpleNamespace(info={})

    with pytest.raises(ValueError, match="Authenticated institution context"):
        await ExamSchedulerAgent.generate_exam_schedule(
            db=db, start_date="2026-12-03", num_days=4, session_id=123,
        )
    prepare.assert_not_awaited()

