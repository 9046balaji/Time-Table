from copy import deepcopy
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.v1.scenario import ScenarioSimulateRequest
from app.models.solve_job import SolveJob
from app.models.what_if_scenario import WhatIfScenarioEvidence
from app.services.durable_solve_jobs import canonical_hash


def test_scenario_request_only_accepts_room_disruption_and_explicit_baseline():
    payload = ScenarioSimulateRequest.model_validate({
        "scenario_name": "Room outage",
        "baseline_version_id": 12,
        "disruption": {"kind": "room_unavailable", "target_id": 5},
    })
    assert payload.baseline_version_id == 12
    with pytest.raises(ValidationError):
        ScenarioSimulateRequest.model_validate({
            "scenario_name": "Faculty outage",
            "baseline_version_id": 12,
            "disruption": {"kind": "faculty_unavailable", "target_id": 5},
        })
    with pytest.raises(ValidationError):
        ScenarioSimulateRequest.model_validate({
            "scenario_name": "Unsafe override",
            "baseline_version_id": 12,
            "disruption": {"kind": "room_unavailable", "target_id": 5},
            "max_daily_classes_override": 8,
        })


def test_scenario_evidence_is_tenant_and_baseline_version_linked():
    constraints = list(WhatIfScenarioEvidence.__table__.constraints)
    foreign_keys = [constraint for constraint in constraints if hasattr(constraint, "elements")]
    pairs = {tuple(element.parent.name for element in constraint.elements) for constraint in foreign_keys}
    assert ("institution_id", "job_id") in pairs
    assert ("institution_id", "baseline_version_id") in pairs
    status_check = next(check for check in SolveJob.__table__.constraints
                        if getattr(check, "name", None) == "ck_solve_jobs_status")
    assert "what_if_complete" in str(status_check.sqltext)


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _Result:
    def __init__(self, scalar=None, rows=None):
        self._scalar = scalar
        self._rows = rows or []

    def scalar_one_or_none(self):
        return self._scalar

    def scalars(self):
        return _Rows(self._rows)


class _DB:
    def __init__(self, version, room, rooms):
        self.results = [_Result(version), _Result(room), _Result(rows=rooms), _Result(rows=[])]
        self.info: dict[str, int] = {}

    async def execute(self, _statement):
        return self.results.pop(0)


@pytest.mark.asyncio
@pytest.mark.parametrize("hard_violations,expected_evidence,expected_candidate", [(0, "rejected", "NOT_EVALUATED"), (1, "rejected", "REJECTED")])
async def test_room_scenario_runs_local_solver_and_independent_validation(monkeypatch, hard_violations, expected_evidence, expected_candidate):
    from app.services import timetable_service
    from app.services.what_if_scenario_service import execute_room_unavailable

    baseline = [{
        "id": 41, "room_id": 5, "room": "NB605", "section": "II AIML-A",
        "subject": "Algorithms", "subject_code": "CS301", "entry_type": "L",
        "day": "MON", "period": 3, "faculty": ["Instructor"], "span_periods": 1,
    }]
    room = SimpleNamespace(id=5, code="NB605", room_type="classroom", capacity=60, gpu_capable=False, is_available=True)
    rooms = [room, SimpleNamespace(id=6, code="NB606", room_type="classroom", capacity=60, gpu_capable=False, is_available=True)]
    version = SimpleNamespace(id=12, version_label="V12")

    async def get_version_timetable(_db, version_id, section_name, bypass_cache):
        assert (version_id, section_name, bypass_cache) == (12, "ALL", True)
        return {"version_id": 12, "entries": deepcopy(baseline)}

    monkeypatch.setattr(timetable_service.TimetableService, "get_version_timetable", get_version_timetable)

    class Solver:
        def solve_local_repair(self, **kwargs):
            assert kwargs["disrupted_room_code"] == "NB605"
            return {
                "status": "OPTIMAL", "runtime_seconds": 0.012, "unrepaired_count": 0,
                "entries": [{**deepcopy(baseline[0]), "room": "NB606", "room_id": 6}],
            }

    class Checker:
        def detect(self, _entries, check_extended_rules=False):
            assert check_extended_rules is True
            return SimpleNamespace(total_hard_violations=hard_violations, room_type_clashes=0)

    monkeypatch.setattr("backend.solver.csat_solver.CPSATSolver", Solver)
    monkeypatch.setattr("backend.solver.conflict_checker.ConflictChecker", Checker)
    snapshot = {
        "scenario_name": "Room outage", "baseline_version_id": 12,
        "baseline_sha256": canonical_hash(baseline),
        "disruption": {"kind": "room_unavailable", "target_id": 5, "target_code": "NB605"},
    }
    result = await execute_room_unavailable(
        _DB(version, room, rooms), institution_id=1, snapshot=snapshot,
        cancel_check=lambda: _false(),
    )
    assert result["status"] == "COMPLETED"
    assert result["evidence_status"] == expected_evidence
    assert result["outcome"]["candidate_status"] == expected_candidate
    assert result["outcome"]["validation"]["candidate_hard_violations"] == hard_violations
    assert result["outcome"]["diff"]["relocated_entries"] == 1
    assert result["outcome"]["persistence_status"] == "NOT_ATTEMPTED"
    assert result["outcome"]["publishable"] is False


async def _false():
    return False


@pytest.mark.asyncio
async def test_scenario_api_validates_and_creates_tenant_scoped_async_job(monkeypatch):
    from app.api.v1 import scenario as scenario_api
    from app.services import timetable_service

    baseline_rows = [{"id": 7, "room_id": 5, "room": "NB605", "section": "II CS-A"}]
    version = SimpleNamespace(id=12, institution_id=1)
    room = SimpleNamespace(id=5, institution_id=1, code="NB605")
    db = _DB(version, room, [])
    db.info = {"institution_id": 1}
    async def get_version_timetable(_db, version_id, section_name, bypass_cache):
        assert (version_id, section_name, bypass_cache) == (12, "ALL", True)
        return {"version_id": 12, "entries": deepcopy(baseline_rows)}
    monkeypatch.setattr(timetable_service.TimetableService, "get_version_timetable", get_version_timetable)

    queued = SimpleNamespace(id="job-what-if", request_kind="what_if")
    created_request = {}
    async def create_job(_db, **kwargs):
        created_request.update(kwargs)
        return queued, True
    async def dispatch(_db, institution_id, job_id, sender):
        assert institution_id == 1 and job_id == "job-what-if"
        assert sender is scenario_api.dispatch_job
        return queued, None
    monkeypatch.setattr(scenario_api, "create_job", create_job)
    monkeypatch.setattr(scenario_api, "ensure_job_dispatched", dispatch)
    monkeypatch.setattr(scenario_api, "job_payload", lambda _job: {"run_id": "job-what-if", "status": "queued"})

    result = await scenario_api.simulate_what_if_scenario(
        ScenarioSimulateRequest.model_validate({
            "scenario_name": "Room outage", "baseline_version_id": 12,
            "disruption": {"kind": "room_unavailable", "target_id": 5},
        }), db, "scenario-idempotency-key",
    )
    assert created_request["request_kind"] == "what_if"
    assert created_request["institution_id"] == 1
    assert created_request["request_snapshot"]["baseline_sha256"] == canonical_hash(baseline_rows)
    assert created_request["idempotency_key"] == "scenario-idempotency-key"
    assert result["status"] == "queued" and result["publishable"] is False
    from fastapi.routing import APIRoute

    route = next(item for item in scenario_api.router.routes if getattr(item, "path", "").endswith("/simulate"))
    assert isinstance(route, APIRoute)
    assert route.status_code == 202


@pytest.mark.asyncio
async def test_what_if_durable_job_replay_and_terminal_transition(async_db_session):
    from app.services import durable_solve_jobs as jobs

    db = async_db_session
    snapshot = {"baseline_version_id": 12, "baseline_sha256": "a" * 64,
                "disruption": {"kind": "room_unavailable", "target_id": 5}}
    job, created = await jobs.create_job(
        db, institution_id=1, request_kind="what_if", request_snapshot=snapshot,
        idempotency_key="what-if-durable-replay",
    )
    assert created is True and job.status == "queued"
    replay, created_again = await jobs.create_job(
        db, institution_id=1, request_kind="what_if", request_snapshot=snapshot,
        idempotency_key="what-if-durable-replay",
    )
    assert created_again is False and replay.id == job.id
    with pytest.raises(Exception) as error:
        await jobs.create_job(
            db, institution_id=1, request_kind="what_if",
            request_snapshot={**snapshot, "baseline_version_id": 13},
            idempotency_key="what-if-durable-replay",
        )
    assert getattr(error.value, "status_code", None) == 409

    claimed = await jobs.claim_job(db, 1, job.id)
    assert claimed is not None and claimed.status == "running"
    completed = await jobs.transition_job(
        db, 1, job.id, "what_if_complete", outcome={"baseline_version_id": 12, "publishable": False},
        expected_attempt_count=1,
    )
    assert completed is not None
    assert completed.status == "what_if_complete"
    assert completed.committed_version_id is None
    assert completed.outcome_json["publishable"] is False
    assert await jobs.claim_job(db, 1, job.id) is None
