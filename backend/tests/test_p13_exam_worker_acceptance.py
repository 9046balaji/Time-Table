"""P13 synthetic acceptance for the actual Celery exam worker lifecycle.

This test uses a per-test SQLite file and invokes Celery's eager task runner;
it never targets the configured live database or contacts a broker.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


@pytest.mark.asyncio
async def test_exam_worker_persists_completed_synthetic_result(tmp_path, monkeypatch):
    import app.models  # noqa: F401 - register all tables with BaseModel.metadata
    from app.core.config import settings
    from app.models.academic_year import AcademicYear
    from app.models.base import BaseModel
    from app.models.branch import Branch
    from app.models.department import Department
    from app.models.faculty import Faculty
    from app.models.institution import Institution
    from app.models.room import Room
    from app.models.section import Section
    from app.models.section_subject import SectionSubject
    from app.models.solver_run import SolverRun
    from app.models.subject import Subject
    from backend.tasks.exam_tasks import run_exam_task

    database_path = tmp_path / "p13-exam-worker.sqlite"
    database_url = f"sqlite+aiosqlite:///{database_path.as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", database_url)
    setup_engine = create_async_engine(database_url)
    try:
        async with setup_engine.begin() as connection:
            await connection.run_sync(BaseModel.metadata.create_all)
        factory = async_sessionmaker(setup_engine, expire_on_commit=False)
        async with factory() as db:
            db.add(Institution(id=1, name="P13 Synthetic", short_name="P13"))
            await db.flush()
            department = Department(institution_id=1, code="P13", name="Synthetic exams")
            db.add(department)
            await db.flush()
            year = AcademicYear(institution_id=1, year=2099, semester=1, is_current=True)
            branch = Branch(institution_id=1, dept_id=department.id, code="SYN", name="Synthetic")
            db.add_all([year, branch])
            await db.flush()
            section = Section(institution_id=1, branch_id=branch.id, academic_year_id=year.id,
                              year_level=2, label="A", name="II P13-SYN-A", strength=24)
            paper = Subject(institution_id=1, dept_id=department.id, code="P13-EX101",
                            full_name="Synthetic theory paper", lecture_hours=1,
                            tutorial_hours=0, lab_hours=0, is_lab=False, slot_type="L")
            db.add_all([section, paper,
                        Room(institution_id=1, dept_id=department.id, code="P13-EX-C1",
                             room_type="classroom", capacity=60, is_available=True),
                        Faculty(institution_id=1, dept_id=department.id, employee_id="P13-TEACH",
                                name="Synthetic course teacher"),
                        Faculty(institution_id=1, dept_id=department.id, employee_id="P13-INV1",
                                name="Synthetic invigilator one"),
                        Faculty(institution_id=1, dept_id=department.id, employee_id="P13-INV2",
                                name="Synthetic invigilator two")])
            await db.flush()
            teacher = (await db.execute(select(Faculty).where(Faculty.employee_id == "P13-TEACH"))).scalar_one()
            db.add(SectionSubject(institution_id=1, section_id=section.id, subject_id=paper.id,
                                  lecture_slots_needed=1, tutorial_slots_needed=0, lab_slots_needed=0,
                                  lecture_faculty_id=teacher.id))
            await db.commit()
    finally:
        await setup_engine.dispose()

    job_id = str(uuid4())
    options = {"institution_id": 1, "exam_type": "MID_TERM_1",
               "start_date": (date.today() + timedelta(days=2)).isoformat(),
               "num_days": 2, "spacing_factor": 0.5, "target_sections": ["II P13-SYN-A"],
               "exam_mode": "THEORY", "papers_per_section": 1}

    eager = await asyncio.to_thread(
        run_exam_task.apply, args=[options], task_id=job_id, throw=True,
    )
    result = eager.get()
    assert result["status"] == "COMPLETED"
    assert result["total_exams_scheduled"] == 1
    assert result["hard_violations"] == 0
    assert result["solver_run_id"] is not None

    # acks_late can redeliver after the result commits but before the ACK is
    # observed. The durable terminal row must prevent a second solver run.
    duplicate = await asyncio.to_thread(
        run_exam_task.apply, args=[options], task_id=job_id, throw=True,
    )
    assert duplicate.get()["status"] == "COMPLETED"
    assert duplicate.get()["solver_run_id"] == result["solver_run_id"]
    assert duplicate.get()["duplicate_delivery"] is True

    verify_engine = create_async_engine(database_url)
    try:
        async with async_sessionmaker(verify_engine, expire_on_commit=False)() as db:
            saved = (await db.execute(select(SolverRun).where(
                SolverRun.institution_id == 1,
                SolverRun.algorithm == "CP-SAT-EXAM",
                SolverRun.celery_job_id == job_id,
            ))).scalar_one()
            assert saved.status == "completed"
            assert saved.completed_at is not None
            assert saved.result_json["status"] == "COMPLETED"
            assert saved.result_json["solver_run_id"] == saved.id
            assert len(saved.result_json["scheduled_exams"]) == 1
    finally:
        await verify_engine.dispose()

@pytest.mark.asyncio
async def test_exam_worker_skips_solver_for_cancelled_queued_message(tmp_path, monkeypatch):
    import app.models  # noqa: F401 - register all tables with BaseModel.metadata
    from app.core.config import settings
    from app.models.base import BaseModel
    from app.models.institution import Institution
    from app.models.solver_run import SolverRun
    from app.services.exam_scheduler_agent import ExamSchedulerAgent
    from backend.tasks.exam_tasks import run_exam_task

    database_path = tmp_path / "p13-cancelled-exam-worker.sqlite"
    database_url = f"sqlite+aiosqlite:///{database_path.as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", database_url)
    setup_engine = create_async_engine(database_url)
    job_id = str(uuid4())
    try:
        async with setup_engine.begin() as connection:
            await connection.run_sync(BaseModel.metadata.create_all)
        async with async_sessionmaker(setup_engine, expire_on_commit=False)() as db:
            db.add(Institution(id=1, name="P13 Synthetic", short_name="P13"))
            await db.flush()
            db.add(SolverRun(
                institution_id=1, algorithm="CP-SAT-EXAM", status="cancelled",
                celery_job_id=job_id, completed_at=datetime.now(timezone.utc),
            ))
            await db.commit()
    finally:
        await setup_engine.dispose()

    solver_calls = []
    async def fail_if_solver_starts(*args, **kwargs):
        solver_calls.append(True)
        raise AssertionError("A cancelled exam job must not enter the solver")

    monkeypatch.setattr(ExamSchedulerAgent, "generate_exam_schedule", fail_if_solver_starts)
    options = {"institution_id": 1, "exam_type": "MID_TERM_1",
               "start_date": (date.today() + timedelta(days=2)).isoformat(),
               "num_days": 2, "spacing_factor": 0.5, "target_sections": ["II P13-SYN-A"]}
    eager = await asyncio.to_thread(
        run_exam_task.apply, args=[options], task_id=job_id, throw=True,
    )
    assert eager.get() == {"status": "CANCELLED", "solver_run_id": 1}
    assert solver_calls == []

    verify_engine = create_async_engine(database_url)
    try:
        async with async_sessionmaker(verify_engine, expire_on_commit=False)() as db:
            saved = (await db.execute(select(SolverRun).where(
                SolverRun.institution_id == 1,
                SolverRun.celery_job_id == job_id,
            ))).scalar_one()
            assert saved.status == "cancelled"
            assert saved.result_json is None
    finally:
        await verify_engine.dispose()


@pytest.mark.parametrize("has_started_at", [True, False])
@pytest.mark.asyncio
async def test_exam_worker_skips_solver_for_fresh_running_redelivery(tmp_path, monkeypatch, has_started_at):
    import app.models  # noqa: F401 - register all tables with BaseModel.metadata
    from app.core.config import settings
    from app.models.base import BaseModel
    from app.models.institution import Institution
    from app.models.solver_run import SolverRun
    from app.services.exam_scheduler_agent import ExamSchedulerAgent
    from backend.tasks.exam_tasks import run_exam_task

    database_path = tmp_path / "p13-running-exam-redelivery.sqlite"
    database_url = f"sqlite+aiosqlite:///{database_path.as_posix()}"
    monkeypatch.setattr(settings, "DATABASE_URL", database_url)
    setup_engine = create_async_engine(database_url)
    job_id = str(uuid4())
    try:
        async with setup_engine.begin() as connection:
            await connection.run_sync(BaseModel.metadata.create_all)
        async with async_sessionmaker(setup_engine, expire_on_commit=False)() as db:
            db.add(Institution(id=1, name="P13 Synthetic", short_name="P13"))
            await db.flush()
            db.add(SolverRun(
                institution_id=1, algorithm="CP-SAT-EXAM", status="running",
                celery_job_id=job_id,
                started_at=datetime.now(timezone.utc) if has_started_at else None,
            ))
            await db.commit()
    finally:
        await setup_engine.dispose()

    solver_calls = []
    scheduled = []
    monkeypatch.setattr(run_exam_task, "apply_async", lambda **kwargs: scheduled.append(kwargs))

    async def fail_if_solver_starts(*args, **kwargs):
        solver_calls.append(True)
        raise AssertionError("A fresh running exam job must not be claimed twice")

    monkeypatch.setattr(ExamSchedulerAgent, "generate_exam_schedule", fail_if_solver_starts)
    eager = await asyncio.to_thread(
        run_exam_task.apply,
        args=[{"institution_id": 1, "exam_type": "MID_TERM_1"}],
        task_id=job_id, throw=True,
    )
    assert eager.get() == {
        "status": "RUNNING", "solver_run_id": 1, "duplicate_delivery": True,
    }
    assert solver_calls == []
    assert len(scheduled) == 1
    assert scheduled[0]["task_id"] == job_id
    assert scheduled[0]["countdown"] > 0
