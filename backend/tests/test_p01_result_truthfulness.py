"""Fault injection at persistence boundaries; not academic-policy certification.

The existing explicitly requested policy stub isolates the transaction outcome.
Physical/demand checks remain real. P07 must prove approval through real workflow.
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.main import app
from app.core.database import async_session_factory
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.timetable_entry_faculty import TimetableEntryFaculty


def _payload():
    return {
        "sections": ["III AIML-A"], "generation_mode": "fresh", "is_incremental": False,
        "assignments": [{"subject_code": "DS", "subject_name": "Data Structures",
                         "subject_type": "L", "faculty_name": "Dr. Faculty A", "weekly_hours": 3}],
    }


async def _prepare_wizard_source():
    """Use scoped synthetic Year-III demand/policy for route fault injection."""
    from wizard_persistence_support import configure_wizard_source_demand
    await configure_wizard_source_demand(
        section_names=["III AIML-A"],
        assignments=[{
            "subject_code": "DS", "subject_name": "Data Structures",
            "subject_type": "L", "faculty_name": "Dr. Faculty A", "weekly_hours": 3,
        }],
    )


async def _counts():
    async with async_session_factory() as session:
        return tuple([await session.scalar(select(func.count()).select_from(model))
                      for model in (TimetableVersion, TimetableEntry, TimetableEntryFaculty)])


@pytest.mark.asyncio
@pytest.mark.parametrize("endpoint", ["generate-from-wizard", "wizard"])
@pytest.mark.parametrize("stage", ["version", "entries", "faculty_links", "commit"])
async def test_wizard_rollback_cannot_report_saved_success(wizard_persistence_prerequisites, monkeypatch, stage, endpoint):
    await _prepare_wizard_source()
    before = await _counts()
    original_flush, original_commit = AsyncSession.flush, AsyncSession.commit
    reached = []
    target_class = {"version": TimetableVersion, "entries": TimetableEntry,
                    "faculty_links": TimetableEntryFaculty}.get(stage)

    async def failing_flush(session, *args, **kwargs):
        fail = target_class is not None and any(isinstance(row, target_class) for row in session.new)
        await original_flush(session, *args, **kwargs)
        if fail:
            reached.append(stage)
            raise RuntimeError("P01 injected post-flush failure")

    async def failing_commit(session):
        # Failure immediately before the DB commit, after all flushes.
        if stage == "commit" and any(isinstance(row, TimetableVersion) for row in session.identity_map.values()):
            reached.append(stage)
            raise RuntimeError("P01 injected commit failure")
        await original_commit(session)

    monkeypatch.setattr(AsyncSession, "flush", failing_flush)
    monkeypatch.setattr(AsyncSession, "commit", failing_commit)
    response = TestClient(app).post(f"/api/v1/solve/{endpoint}", json=_payload())
    assert response.status_code == 200, response.text
    data = response.json()
    assert reached, data
    assert data["status"] == "FAILED"
    assert data["solver_status"] in {"OPTIMAL", "FEASIBLE"}
    assert data["validation_status"] == "VALIDATED"
    assert data["persistence_status"] == "FAILED"
    assert data["publication_status"] == "FAILED"
    assert data["version_id"] is None and data["version_label"] is None
    assert data["persisted_entry_count"] == data["entries_count"] == 0
    assert data["excel_file_name"] is None
    assert data["newly_scheduled_sections"] == []
    assert data["total_version_sections"] == 0
    assert data["version_created_at_ist"] is None
    assert data["version_updated_at_ist"] is None
    assert data["candidate_entries_count"] > 0
    assert "Clash-Free" not in data["message"]
    assert await _counts() == before


@pytest.mark.asyncio
async def test_wizard_postcommit_summary_failure_preserves_committed_draft(wizard_persistence_prerequisites, monkeypatch):
    await _prepare_wizard_source()
    from app.services.executive_synthesis_service import ExecutiveTimetableSynthesizer

    def fail_summary(**kwargs):
        raise RuntimeError("P01 post-commit summary failure")

    monkeypatch.setattr(ExecutiveTimetableSynthesizer, "synthesize_report", fail_summary)
    response = TestClient(app).post("/api/v1/solve/generate-from-wizard", json=_payload())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["persistence_status"] == "COMMITTED"
    assert data["publication_status"] == "DRAFT"
    assert data["version_id"] is not None
    assert data["persisted_entry_count"] > 0
    assert data["warnings"]
    async with async_session_factory() as session:
        assert await session.get(TimetableVersion, data["version_id"])
        count = await session.scalar(select(func.count()).select_from(TimetableEntry).where(
            TimetableEntry.timetable_version_id == data["version_id"]))
        assert count == data["persisted_entry_count"]


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["section", "slot", "subject"])
async def test_wizard_missing_persistence_mapping_rolls_back_all_rows(wizard_persistence_prerequisites, monkeypatch, missing):
    await _prepare_wizard_source()
    from app.api.v1 import wizard_solve
    from app.models.section import Section
    from app.models.time_slot import TimeSlot
    from app.models.subject import Subject
    before = await _counts()
    original_publication = wizard_solve._determine_version_publication_status
    original_execute = AsyncSession.execute
    in_persistence = []
    observed = []
    target = {"section": Section, "slot": TimeSlot, "subject": Subject}[missing]

    async def mark_persistence(**kwargs):
        result = await original_publication(**kwargs)
        in_persistence.append(True)
        return result

    class MissingMapping:
        def scalars(self):
            return self

        def all(self):
            return []

    async def execute(session, statement, *args, **kwargs):
        descriptions = getattr(statement, "column_descriptions", [])
        if in_persistence and any(d.get("entity") is target and d.get("expr") is target for d in descriptions):
            observed.append(missing)
            return MissingMapping()
        return await original_execute(session, statement, *args, **kwargs)

    monkeypatch.setattr(wizard_solve, "_determine_version_publication_status", mark_persistence)
    monkeypatch.setattr(AsyncSession, "execute", execute)
    if missing == "slot":
        from app.services import version_calendar_slots

        async def empty_version_slots(*args, **kwargs):
            observed.append("slot")
            return {}

        monkeypatch.setattr(version_calendar_slots, "ensure_version_calendar_time_slots", empty_version_slots)
    response = TestClient(app).post("/api/v1/solve/generate-from-wizard", json=_payload())
    assert response.status_code == 200, response.text
    data = response.json()
    assert observed, data
    assert data["status"] == "FAILED"
    assert data["persistence_status"] == "FAILED"
    assert data["version_id"] is None
    assert data["persisted_entry_count"] == 0
    assert await _counts() == before


@pytest.mark.asyncio
async def test_empty_incremental_result_does_not_claim_existing_version_saved(wizard_persistence_prerequisites, monkeypatch):
    await _prepare_wizard_source()
    from backend.solver.csat_solver import CPSATSolver
    client = TestClient(app)
    base_payload = _payload()
    base_payload["publish_if_complete"] = False
    base = client.post("/api/v1/solve/wizard", json=base_payload).json()
    assert base["persistence_status"] == "COMMITTED", base
    before = await _counts()
    monkeypatch.setattr(CPSATSolver, "solve", lambda *args, **kwargs: {
        "status": "OPTIMAL", "entries": [], "hard_violations": 0, "soft_violations": 0,
    })
    payload = _payload()
    payload.update(generation_mode="incremental", is_incremental=True, target_version_id=base["version_id"])
    data = client.post("/api/v1/solve/wizard", json=payload).json()
    assert data["persistence_status"] == "NOT_ATTEMPTED"
    assert data["publication_status"] == "NOT_APPLICABLE"
    assert data["version_id"] is None and data["entries_count"] == 0
    assert data["newly_scheduled_sections"] == []
    assert await _counts() == before
    async with async_session_factory() as session:
        assert await session.get(TimetableVersion, base["version_id"]) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["draft", "failure", "unconfirmed", "files_fail", "empty"])
async def test_solve_service_completion_requires_confirmed_persistence(monkeypatch, outcome):
    """Publisher is mocked here to isolate state mapping, not certify SQL writes."""
    from app.services.solve_service import SolveService, CPSATSolver, SolverConfig
    from app.services import write_tools
    from app.services import solve_service
    from parser.excel_exporter import ExcelTimetableExporter
    events = []
    run_id = "p01-state-test"
    entries = [{"section": "II AIML-A", "subject": "DS", "room": "601", "day": "MON", "period": 3}]
    monkeypatch.setattr(SolveService, "_solver_runs_memory", {run_id: {"institution_id": 1, "status": "RUNNING"}})
    monkeypatch.setattr(CPSATSolver, "solve", lambda *args, **kwargs: {
        "status": "OPTIMAL", "entries": [] if outcome == "empty" else entries, "is_complete": True,
    })

    async def publish(**kwargs):
        current_status = SolveService.get_run_status(run_id, 1)
        assert current_status is not None
        assert current_status["status"] == "VALIDATING"
        events.append("publish")
        if outcome == "failure":
            raise RuntimeError("P01 publisher failure")
        return {"status": "draft", "version_id": 123, "entries_written": 1,
                "persistence_status": "COMMITTED" if outcome in {"draft", "files_fail"} else "NOT_ATTEMPTED",
                "publication_status": "DRAFT"}

    def export(*args):
        assert events == ["publish"]
        current_status = SolveService.get_run_status(run_id, 1)
        assert current_status is not None
        assert current_status["persistence_status"] == "COMMITTED"
        events.append("export")
        if outcome == "files_fail":
            return b"P01 workbook fixture"
        raise RuntimeError("P01 no filesystem export in state-only test")

    def fail_workbook_persist(*args, **kwargs):
        raise OSError("P01 workbook file failure")

    monkeypatch.setattr(write_tools, "publish_schedule", publish)
    monkeypatch.setattr(ExcelTimetableExporter, "export_timetable", export)
    monkeypatch.setattr(solve_service, "_persist_run_workbook", fail_workbook_persist)
    from app.services import solver_calendar_inputs

    async def test_calendar(_session, _institution_id, **_kwargs):
        return solver_calendar_inputs.SolverCalendarInputs(
            teaching_slots=solver_calendar_inputs.build_synthetic_solver_time_slots(),
            blocked_intervals=[],
        )

    monkeypatch.setattr(solver_calendar_inputs, "load_tenant_solver_calendar_inputs", test_calendar)
    await SolveService._execute_solver_async(run_id, SolverConfig(), 1, 1)
    state = SolveService.get_run_status(run_id, 1)
    assert state is not None
    if outcome in {"draft", "files_fail"}:
        assert state["status"] == "COMPLETED"
        assert state["publication_status"] == "DRAFT"
        assert state["version_id"] == 123 and state["persisted_entry_count"] == 1
        assert events == ["publish", "export"]
        assert state["excel_exported"] is False
        assert state["warnings"]
    elif outcome == "empty":
        assert state["status"] == "FAILED"
        assert state["persistence_status"] == "NOT_ATTEMPTED"
        assert state["version_id"] is None and state["entries_count"] == 0
        assert events == []
    else:
        assert state["status"] == "FAILED"
        assert state["publication_status"] == "FAILED"
        assert state["version_id"] is None and state["persisted_entry_count"] == 0
        assert events == ["publish"]


@pytest.mark.asyncio
async def test_solve_service_start_failure_does_not_leave_running_memory_job(monkeypatch):
    from app.services.solve_service import SolveService, SolverConfig
    from unittest.mock import AsyncMock
    monkeypatch.setattr(SolveService, "_solver_runs_memory", {})
    async with async_session_factory() as db:
        db.info["institution_id"] = 1
        monkeypatch.setattr(db, "flush", AsyncMock(side_effect=RuntimeError("P01 start failure")))
        with pytest.raises(RuntimeError, match="P01 start failure"):
            await SolveService.start_solve_job(db, SolverConfig())
    assert SolveService._solver_runs_memory == {}


def test_celery_candidate_has_unknown_initial_metrics_and_no_saved_version(monkeypatch):
    from backend.tasks import solver_tasks
    from app.services.constraint_context_service import ConstraintContextService
    events = []
    entries = [{"section": "II AIML-A", "subject": "DS", "subject_type": "L", "day": "MON", "period": 3}]
    monkeypatch.setattr(solver_tasks, "_hydrate_constraints", lambda institution_id: None)
    monkeypatch.setattr(ConstraintContextService, "get_active_custom_rules", lambda: [])
    monkeypatch.setattr(solver_tasks.CPSATSolver, "solve", lambda *args, **kwargs: {
        "status": "OPTIMAL", "entries": entries, "version_id": 999,
    })
    monkeypatch.setattr(solver_tasks.run_solver_task, "update_state", lambda **kwargs: events.append(kwargs["meta"]))
    monkeypatch.setattr(solver_tasks.redis, "Redis", lambda **kwargs: None)
    result = solver_tasks.run_solver_task.run(
        institution_id=1, config_dict={}, sections=[{"id": "II AIML-A"}],
        section_subjects=[{"section_id": "II AIML-A", "subject_code": "DS", "subject_type": "L", "total_slots_needed": 1}],
        rooms=[], time_slots=[],
    )
    assert events[0]["hard_violations"] is None
    assert events[0]["soft_violations"] is None
    assert events[0]["metrics_status"] == "NOT_MEASURED"
    assert events[-1]["version_id"] is None
    assert result["version_id"] is None
    assert result["persistence_status"] == "NOT_ATTEMPTED"
    assert result["persisted_entry_count"] == 0


@pytest.mark.asyncio
async def test_wizard_validator_error_does_not_invent_agent_approval(wizard_persistence_prerequisites, monkeypatch):
    await _prepare_wizard_source()
    from backend.solver.conflict_checker import ConflictChecker
    before = await _counts()

    def failed_matrix(*args, **kwargs):
        raise RuntimeError("P01 injected evaluator failure")

    monkeypatch.setattr(ConflictChecker, "generate_constraint_satisfaction_matrix", failed_matrix)
    data = TestClient(app).post("/api/v1/solve/wizard", json=_payload()).json()
    assert data["status"] == "FAILED"
    assert data["validation_status"] == "FAILED"
    assert data["persistence_status"] == "NOT_ATTEMPTED"
    assert data["version_id"] is None and data["persisted_entry_count"] == 0
    assert data["agent_audit"]["status"] == "NOT_EVALUATED"
    assert data["agent_audit"]["consensus"] == "NOT_EVALUATED"
    assert await _counts() == before


@pytest.mark.asyncio
async def test_empty_benchmark_does_not_fabricate_thousand_generated_rows(monkeypatch):
    from app.services.solve_service import SolveService, CPSATSolver
    monkeypatch.setattr(CPSATSolver, "solve", lambda *args, **kwargs: {"status": "UNKNOWN", "entries": []})
    result = await SolveService.run_benchmark_suite(total_sections=1)
    assert result["solver_status"] == "UNKNOWN"
    assert result["candidate_status"] == "EMPTY"
    assert result["total_slots_generated"] == 0
    assert result["publication_status"] == "NOT_APPLICABLE"
