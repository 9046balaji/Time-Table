"""P06 worker progress must describe real wizard/solver milestones."""
from __future__ import annotations

from datetime import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = pytest.mark.no_db


class ReachedSolver(Exception):
    """Sentinel raised by the solver boundary after recording call order."""


class PolicySnapshot(dict):
    policy_sha256 = "synthetic-policy-digest"
    academic_year_id = 1
    provenance = "database_verified_p02_events"


async def _seed_wizard_sqlite(monkeypatch, approved_quota: int):
    """Build the smallest real DB-backed wizard input set that reaches quota/solver gates."""
    import app.models  # Register all model tables with shared metadata.
    from app.models.base import BaseModel
    from app.models.institution import Institution
    from app.models.department import Department
    from app.models.branch import Branch
    from app.models.academic_year import AcademicYear
    from app.models.section import Section
    from app.models.subject import Subject
    from app.models.faculty import Faculty
    from app.models.section_subject import SectionSubject
    from app.models.room import Room
    from app.models.time_slot import TimeSlot

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as db:
        db.add(Institution(id=1, name="P06 Synthetic", short_name="P06S"))
        await db.flush()
        db.add_all([
            Department(id=1, institution_id=1, code="SYN", name="Synthetic"),
            AcademicYear(id=1, institution_id=1, year=2099, semester=1,
                         label="2099 synthetic", is_current=True),
        ])
        await db.flush()
        db.add(Branch(id=1, institution_id=1, dept_id=1, code="SYN", name="Synthetic"))
        await db.flush()
        db.add_all([
            Faculty(id=1, institution_id=1, name="Synthetic Faculty", max_hours_per_week=16,
                    max_daily_classes=5, relief_hours=0),
            Room(id=1, institution_id=1, code="SYN-R1", room_type="classroom", capacity=100,
                 is_available=True),
            Section(id=1, institution_id=1, branch_id=1, year_level=2, label="A",
                    name="II SYN-A", strength=30, academic_year_id=1, is_active=True),
        ])
        await db.flush()
        subjects = [
            Subject(id=1, institution_id=1, code="22TP202", full_name="Synthetic Tutorial",
                    slot_type="T", lecture_hours=0, tutorial_hours=4, lab_hours=0),
            Subject(id=2, institution_id=1, code="22ST203", full_name="Synthetic Lecture A",
                    slot_type="L", lecture_hours=5, tutorial_hours=0, lab_hours=0),
            Subject(id=3, institution_id=1, code="SYNCORE", full_name="Synthetic Lecture B",
                    slot_type="L", lecture_hours=36, tutorial_hours=0, lab_hours=0),
        ]
        db.add_all(subjects)
        await db.flush()
        db.add_all([
            SectionSubject(institution_id=1, section_id=1, subject_id=1,
                           lecture_slots_needed=0, tutorial_slots_needed=4,
                           tutorial_faculty_id=1),
            SectionSubject(institution_id=1, section_id=1, subject_id=2,
                           lecture_slots_needed=5, lecture_faculty_id=1),
            SectionSubject(institution_id=1, section_id=1, subject_id=3,
                           lecture_slots_needed=36, lecture_faculty_id=1),
        ])
        # The route requires a complete persisted calendar when Institution exists.
        days = ("MON", "TUE", "WED", "THU", "FRI", "SAT")
        for day in days:
            for period in range(1, 9):
                minute = 8 * 60 + 15 + (period - 1) * 50
                db.add(TimeSlot(
                    institution_id=1, day=day, period=period, slot_label=f"P{period}",
                    start_time=time(minute // 60, minute % 60),
                    end_time=time((minute + 50) // 60, (minute + 50) % 60),
                    is_blocked=False,
                ))
        await db.commit()

    from app.api.v1 import wizard_solve
    import app.services.academic_policy_compiler as compiler
    import app.services.academic_policy_solver_bridge as bridge
    from app.services.constraint_context_service import ConstraintContextService
    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator

    monkeypatch.setattr(wizard_solve, "async_session_factory", factory)

    async def resolve_scope(_db, _sections, _assignments):
        return set(), {"L", "T"}

    async def compile_snapshot(_db, **_kwargs):
        return PolicySnapshot({
            "WEEKLY_QUOTAS": {
                "parameters": {"periods_by_section": {"1": approved_quota}},
            },
        })

    monkeypatch.setattr(compiler, "resolve_policy_scope_dimensions", resolve_scope)
    monkeypatch.setattr(compiler, "compile_approved_policy_snapshot", compile_snapshot)
    monkeypatch.setattr(bridge, "annotate_solver_subjects", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(bridge, "apply_sat_p8_policy_to_calendar", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(bridge, "policy_topic_execution_coverage", lambda *_args, **_kwargs: {
        "blockers": [], "topics": {}, "combined_groups": [],
    })
    monkeypatch.setattr(ConstraintContextService, "refresh_if_needed", classmethod(
        lambda cls, *_args, **_kwargs: _async_noop()
    ))
    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", classmethod(lambda cls: []))
    monkeypatch.setattr(LayaCPSATIntegrator, "generate_warm_start_hints", lambda **_kwargs: [])
    return engine, factory


async def _async_noop():
    return None


def _capture_durable_events(monkeypatch, events: list[str]):
    from app.api.v1 import wizard_solve
    import app.services.durable_solve_jobs as durable_jobs

    class EventSession:
        info = {}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(wizard_solve, "async_session_factory", lambda: EventSession())

    async def append_event(_db, _institution_id, _job_id, event_type, *_args, **_kwargs):
        events.append(event_type)

    monkeypatch.setattr(durable_jobs, "append_job_event", append_event)


@pytest.mark.asyncio
async def test_empty_wizard_preflight_emits_no_solver_started(monkeypatch):
    from app.api.v1 import wizard_solve
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.services.solve_job_context import set_solve_job_id, reset_solve_job_id
    from app.schemas.wizard import TimetableGenerationRequest

    events: list[str] = []
    _capture_durable_events(monkeypatch, events)
    tenant_token = set_current_institution_id(1)
    job_token = set_solve_job_id("p06-empty-preflight", 1)
    try:
        with pytest.raises(HTTPException) as exc_info:
            await wizard_solve.execute_wizard_generation(TimetableGenerationRequest(sections=[]))
    finally:
        reset_solve_job_id(job_token)
        reset_current_institution_id(tenant_token)

    assert exc_info.value.status_code == 400
    assert events == ["wizard_inputs_loading"]
    assert "solver_started" not in events


@pytest.mark.asyncio
async def test_exact_source_demand_mismatch_is_rejected_without_component_mutation_or_solver(monkeypatch):
    from app.api.v1 import wizard_solve
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.services.solve_job_context import set_solve_job_id, reset_solve_job_id
    from app.schemas.wizard import TimetableGenerationRequest
    from backend.solver.csat_solver import CPSATSolver

    engine, _factory = await _seed_wizard_sqlite(monkeypatch, approved_quota=43)
    events: list[str] = []
    # Restore the real SQL session factory after the event sink is installed.
    import app.services.durable_solve_jobs as durable_jobs

    async def capture_event(_db, _institution_id, _job_id, event_type, *_args, **_kwargs):
        events.append(event_type)

    monkeypatch.setattr(durable_jobs, "append_job_event", capture_event)
    from sqlalchemy.ext.asyncio import async_sessionmaker
    factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(wizard_solve, "async_session_factory", factory)
    solver_calls: list[bool] = []

    def forbidden_solver(*_args, **_kwargs):
        solver_calls.append(True)
        raise AssertionError("solver must not run after source/quota mismatch")

    monkeypatch.setattr(CPSATSolver, "solve", forbidden_solver)
    tenant_token = set_current_institution_id(1)
    job_token = set_solve_job_id("p06-demand-mismatch", 1)
    try:
        with pytest.raises(HTTPException) as exc_info:
            await wizard_solve.execute_wizard_generation(TimetableGenerationRequest(
                sections=["II SYN-A"], generation_mode="fresh", is_incremental=False,
                rooms=[{"id": "SYN-R1", "code": "SYN-R1", "capacity": 100,
                        "room_type": "classroom"}],
            ))
    finally:
        reset_solve_job_id(job_token)
        reset_current_institution_id(tenant_token)
        await engine.dispose()

    assert exc_info.value.status_code == 422
    assert isinstance(exc_info.value.detail, dict)
    assert exc_info.value.detail["code"] == "APPROVED_WEEKLY_QUOTA_SOURCE_DEMAND_MISMATCH"
    assert exc_info.value.detail["canonical_source_demand"] == 45
    assert exc_info.value.detail["approved_weekly_quota"] == 43
    assert exc_info.value.detail["current_solver_demand"] == 45
    assert solver_calls == []
    assert events == ["wizard_inputs_loading"]


@pytest.mark.asyncio
async def test_solver_started_is_emitted_once_immediately_before_actual_wizard_solver_call(monkeypatch):
    from app.api.v1 import wizard_solve
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.services.solve_job_context import set_solve_job_id, reset_solve_job_id
    from app.schemas.wizard import TimetableGenerationRequest
    from backend.solver.csat_solver import CPSATSolver
    from app.core.redis_cache import RedisCacheManager

    engine, _factory = await _seed_wizard_sqlite(monkeypatch, approved_quota=45)
    events: list[str] = []
    import app.services.durable_solve_jobs as durable_jobs

    async def capture_event(_db, _institution_id, _job_id, event_type, *_args, **_kwargs):
        events.append(event_type)

    monkeypatch.setattr(durable_jobs, "append_job_event", capture_event)
    from sqlalchemy.ext.asyncio import async_sessionmaker
    monkeypatch.setattr(wizard_solve, "async_session_factory", async_sessionmaker(engine, expire_on_commit=False))

    def stop_at_solver(*_args, **_kwargs):
        events.append("solver_call")
        assert events.count("solver_started") == 1
        assert events[-2:] == ["solver_started", "solver_call"]
        raise ReachedSolver()

    monkeypatch.setattr(CPSATSolver, "solve", stop_at_solver)
    tenant_token = set_current_institution_id(1)
    job_token = set_solve_job_id("p06-solver-start", 1)
    try:
        with pytest.raises(ReachedSolver):
            await wizard_solve.execute_wizard_generation(TimetableGenerationRequest(
                sections=["II SYN-A"], generation_mode="fresh", is_incremental=False,
                solver_timeout_seconds=1,
                rooms=[{"id": "SYN-R1", "code": "SYN-R1", "capacity": 100,
                        "room_type": "classroom"}],
            ))
    finally:
        reset_solve_job_id(job_token)
        reset_current_institution_id(tenant_token)
        await engine.dispose()

    assert events.count("solver_started") == 1
    assert events.index("solver_started") < events.index("solver_call")
