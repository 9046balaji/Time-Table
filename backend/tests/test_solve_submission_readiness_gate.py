from types import SimpleNamespace

import pytest
from fastapi import HTTPException


class _ScalarResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar_one_or_none(self):
        assert len(self._rows) <= 1
        return self._rows[0] if self._rows else None


class _ScopedReadinessDB:
    def __init__(self, results=None):
        self._results = results or [
            [SimpleNamespace(id=17, name="CSE-A", academic_year_id=2026, is_active=True)],
            [SimpleNamespace(section_id=17, shift_code="MORNING")],
        ]

    async def execute(self, _statement):
        if "solve_jobs" in str(_statement):
            return _ScalarResult([])
        return _ScalarResult(self._results.pop(0))


class _SolverScopeDB:
    def __init__(self, sections, profiles=(), assignments=()):
        self.info = {"institution_id": 91}
        self._results = [sections, profiles, assignments]

    async def execute(self, _statement):
        if "solve_jobs" in str(_statement):
            return _ScalarResult([])
        return _ScalarResult(self._results.pop(0))


@pytest.mark.asyncio
async def test_wizard_submission_requires_ready_scoped_readiness(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    observed = {}

    async def blocked_report(_db, institution_id, *, academic_year_id, shift_code):
        observed.update(institution_id=institution_id, academic_year_id=academic_year_id, shift_code=shift_code)
        return SimpleNamespace(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            shift_code=shift_code,
            gate_status="NEEDS_CONFIGURATION",
            readiness_score=65,
            blockers=["No active teaching time slots configured."],
            warnings=["Room profiles are incomplete."],
        )

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", blocked_report)
    request = SimpleNamespace(sections=["CSE-A"])

    with pytest.raises(HTTPException) as raised:
        await _require_wizard_readiness(_ScopedReadinessDB(), 91, request)

    assert raised.value.status_code == 409
    assert raised.value.detail["code"] == "INSTITUTION_READINESS_BLOCKED"
    assert raised.value.detail["blockers"] == ["No active teaching time slots configured."]
    assert raised.value.detail["remediation_target"] == "/institutions/{institution_id}/readiness"
    assert observed == {"institution_id": 91, "academic_year_id": 2026, "shift_code": "MORNING"}


@pytest.mark.asyncio
async def test_wizard_submission_allows_only_ready_scoped_readiness(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    async def ready_report(_db, institution_id, *, academic_year_id, shift_code):
        return SimpleNamespace(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            shift_code=shift_code,
            gate_status="READY",
            readiness_score=100,
            blockers=[],
            warnings=[],
        )

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    await _require_wizard_readiness(_ScopedReadinessDB(), 91, SimpleNamespace(sections=["CSE-A"]))


@pytest.mark.asyncio
async def test_wizard_submission_rejects_section_name_ambiguous_across_academic_years(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    async def should_not_evaluate(*_args, **_kwargs):
        raise AssertionError("ambiguous section names must be rejected before readiness evaluation")

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", should_not_evaluate)
    db = _ScopedReadinessDB([
        [
            SimpleNamespace(id=17, name="CSE-A", academic_year_id=2026, is_active=True),
            SimpleNamespace(id=18, name="CSE-A", academic_year_id=2027, is_active=True),
        ],
    ])

    with pytest.raises(HTTPException) as raised:
        await _require_wizard_readiness(db, 91, SimpleNamespace(sections=["CSE-A"]))

    assert raised.value.status_code == 422
    assert raised.value.detail["code"] == "READINESS_SCOPE_SECTIONS_AMBIGUOUS"
    assert raised.value.detail["sections"] == ["CSE-A"]


@pytest.mark.asyncio
async def test_legacy_submission_uses_default_readiness_gate(monkeypatch):
    from app.api.v1.solve_jobs import _require_default_readiness
    from app.services.institution_service import InstitutionService

    async def blocked_report(_db, institution_id):
        return SimpleNamespace(
            institution_id=institution_id,
            academic_year_id=2026,
            shift_code="REGULAR",
            gate_status="BLOCKED_UNSAT",
            readiness_score=40,
            blockers=["No active sections."],
            warnings=[],
        )

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", blocked_report)
    with pytest.raises(HTTPException) as raised:
        await _require_default_readiness(object(), 91)
    assert raised.value.status_code == 409
    assert raised.value.detail["code"] == "INSTITUTION_READINESS_BLOCKED"


@pytest.mark.asyncio
async def test_default_readiness_failure_fails_closed(monkeypatch):
    from app.api.v1.solve_jobs import _require_default_readiness
    from app.services.institution_service import InstitutionService

    async def unavailable(*_args, **_kwargs):
        raise RuntimeError("readiness database unavailable")

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", unavailable)
    with pytest.raises(HTTPException) as raised:
        await _require_default_readiness(object(), 91)
    assert raised.value.status_code == 503
    assert raised.value.detail["code"] == "INSTITUTION_READINESS_UNAVAILABLE"


@pytest.mark.asyncio
async def test_generic_solve_uses_selected_academic_year_and_shift_readiness(monkeypatch):
    from app.api.v1.solve_jobs import _require_solve_config_readiness
    from app.services.institution_service import InstitutionService

    observed = {}

    async def ready_report(_db, institution_id, *, academic_year_id, shift_code):
        observed.update(institution_id=institution_id, academic_year_id=academic_year_id, shift_code=shift_code)
        return SimpleNamespace(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            shift_code=shift_code,
            gate_status="READY",
            readiness_score=100,
            blockers=[],
            warnings=[],
        )

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    db = _SolverScopeDB(
        sections=[SimpleNamespace(id=17, name="II CSE-A", academic_year_id=2027, is_active=True)],
        profiles=[SimpleNamespace(section_id=17, shift_code="MORNING")],
        assignments=[SimpleNamespace(
            section_id=17, lecture_slots_needed=4, tutorial_slots_needed=0,
            lab_slots_needed=0, subject=SimpleNamespace(code="CS101"),
        )],
    )
    await _require_solve_config_readiness(
        db, 91,
        SimpleNamespace(academic_year_id=2027, shift_code=" morning "),
    )
    assert observed == {"institution_id": 91, "academic_year_id": 2027, "shift_code": "MORNING"}


@pytest.mark.asyncio
async def test_generic_solve_rejects_partial_calendar_scope():
    from app.api.v1.solve_jobs import _require_solve_config_readiness

    with pytest.raises(HTTPException) as raised:
        await _require_solve_config_readiness(
            object(), 91,
            SimpleNamespace(academic_year_id=2027, shift_code=None),
        )
    assert raised.value.status_code == 422
    assert raised.value.detail["code"] == "SOLVE_SCOPE_INCOMPLETE"


@pytest.mark.asyncio
async def test_generic_solve_rejects_missing_calendar_scope():
    from app.api.v1.solve_jobs import _require_solve_config_readiness

    with pytest.raises(HTTPException) as raised:
        await _require_solve_config_readiness(
            object(), 91,
            SimpleNamespace(academic_year_id=None, shift_code=None),
        )
    assert raised.value.status_code == 422
    assert raised.value.detail["code"] == "SOLVE_SCOPE_REQUIRED"


@pytest.mark.asyncio
async def test_generic_solve_rejects_scope_that_selects_no_sections(monkeypatch):
    from app.api.v1.solve_jobs import _require_solve_config_readiness
    from app.services.institution_service import InstitutionService

    async def ready_report(*_args, **_kwargs):
        return SimpleNamespace(gate_status="READY", blockers=[], warnings=[])

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    db = _SolverScopeDB(
        sections=[SimpleNamespace(id=17, name="II CSE-A", academic_year_id=2027, is_active=True)],
        profiles=[SimpleNamespace(section_id=17, shift_code="MORNING")],
    )

    with pytest.raises(HTTPException) as raised:
        await _require_solve_config_readiness(
            db, 91,
            SimpleNamespace(academic_year_id=2027, shift_code="MORNING", scope="IV"),
        )

    assert raised.value.status_code == 422
    assert raised.value.detail["code"] == "SOLVE_SCOPE_EMPTY"


@pytest.mark.asyncio
async def test_generic_solve_rejects_selected_sections_without_curriculum(monkeypatch):
    from app.api.v1.solve_jobs import _require_solve_config_readiness
    from app.services.institution_service import InstitutionService

    async def ready_report(*_args, **_kwargs):
        return SimpleNamespace(gate_status="READY", blockers=[], warnings=[])

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    db = _SolverScopeDB(
        sections=[SimpleNamespace(id=17, name="II CSE-A", academic_year_id=2027, is_active=True)],
        profiles=[SimpleNamespace(section_id=17, shift_code="MORNING")],
        assignments=[],
    )

    with pytest.raises(HTTPException) as raised:
        await _require_solve_config_readiness(
            db, 91,
            SimpleNamespace(academic_year_id=2027, shift_code="MORNING", scope="II"),
        )

    assert raised.value.status_code == 409
    assert raised.value.detail["code"] == "SOLVE_SCOPE_CURRICULUM_MISSING"
    assert raised.value.detail["sections"] == ["II CSE-A"]


@pytest.mark.asyncio
async def test_generic_solve_allows_selected_section_with_persisted_demand(monkeypatch):
    from app.api.v1.solve_jobs import _require_solve_config_readiness
    from app.services.institution_service import InstitutionService

    async def ready_report(*_args, **_kwargs):
        return SimpleNamespace(gate_status="READY", blockers=[], warnings=[])

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    db = _SolverScopeDB(
        sections=[SimpleNamespace(id=17, name="II CSE-A", academic_year_id=2027, is_active=True)],
        profiles=[SimpleNamespace(section_id=17, shift_code="MORNING")],
        assignments=[SimpleNamespace(
            section_id=17, lecture_slots_needed=4, tutorial_slots_needed=0,
            lab_slots_needed=0, subject=SimpleNamespace(code="CS101"),
        )],
    )

    await _require_solve_config_readiness(
        db, 91,
        SimpleNamespace(academic_year_id=2027, shift_code="MORNING", scope="II"),
    )


@pytest.mark.asyncio
async def test_generic_solve_route_rejects_invalid_persisted_demand_before_enqueue(monkeypatch):
    from app.api.v1 import solve_jobs
    from app.services.institution_service import InstitutionService
    from unittest.mock import AsyncMock

    async def ready_report(*_args, **_kwargs):
        return SimpleNamespace(gate_status="READY", blockers=[], warnings=[])

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    db = _SolverScopeDB(
        sections=[SimpleNamespace(id=17, name="II CSE-A", academic_year_id=2027, is_active=True)],
        profiles=[SimpleNamespace(section_id=17, shift_code="MORNING")],
        assignments=[SimpleNamespace(
            id=29, section_id=17, lecture_slots_needed=-2,
            tutorial_slots_needed=0, lab_slots_needed=0,
            subject=SimpleNamespace(code="CS101"),
        )],
    )

    enqueue = AsyncMock()
    monkeypatch.setattr(solve_jobs, "enqueue_solve_config", enqueue)
    from app.schemas.solve import ScopedSolverRequest
    with pytest.raises(HTTPException) as raised:
        await solve_jobs.enqueue_solve_job(
            ScopedSolverRequest(academic_year_id=2027, shift_code="MORNING", scope="II"),
            db=db,
            idempotency_key="invalid-demand-case",
        )

    assert raised.value.status_code == 409
    assert raised.value.detail["code"] == "SOLVE_SCOPE_INVALID_DEMAND"
    assert raised.value.detail["assignments"] == [{
        "assignment_id": 29,
        "invalid_components": {"lecture_slots_needed": -2},
    }]
    enqueue.assert_not_awaited()


@pytest.mark.asyncio
async def test_generic_solve_all_scope_still_rejects_sections_without_curriculum(monkeypatch):
    from app.api.v1.solve_jobs import _require_solve_config_readiness
    from app.services.institution_service import InstitutionService

    async def ready_report(*_args, **_kwargs):
        return SimpleNamespace(gate_status="READY", blockers=[], warnings=[])

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    db = _SolverScopeDB(
        sections=[SimpleNamespace(id=17, name="II CSE-A", academic_year_id=2027, is_active=True)],
        profiles=[SimpleNamespace(section_id=17, shift_code="MORNING")],
        assignments=[],
    )

    with pytest.raises(HTTPException) as raised:
        await _require_solve_config_readiness(
            db, 91,
            SimpleNamespace(academic_year_id=2027, shift_code="MORNING", scope="ALL"),
        )

    assert raised.value.status_code == 409
    assert raised.value.detail["code"] == "SOLVE_SCOPE_CURRICULUM_MISSING"


def test_solver_scope_selector_matches_existing_generic_semantics():
    from app.services.solver_scope import select_sections_for_solver_scope

    sections = [
        {"id": "II CSE-A", "name": "II CSE-A"},
        {"id": "III CSE-A", "name": "III CSE-A"},
        {"id": "IV CSE-A", "name": "IV CSE-A"},
    ]
    assert [row["name"] for row in select_sections_for_solver_scope(sections, "III")] == ["III CSE-A"]
    assert [row["name"] for row in select_sections_for_solver_scope(sections, ["IV CSE-A"])] == ["IV CSE-A"]


@pytest.mark.asyncio
async def test_mixed_shift_readiness_checks_every_shift_and_aggregates_blockers(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    db = _ScopedReadinessDB([
        [
            SimpleNamespace(id=17, name="CSE-M", academic_year_id=2026, is_active=True),
            SimpleNamespace(id=18, name="CSE-E", academic_year_id=2026, is_active=True),
        ],
        [
            SimpleNamespace(section_id=17, shift_code="MORNING"),
            SimpleNamespace(section_id=18, shift_code="EVENING"),
        ],
    ])
    evaluated = []

    async def shift_report(_db, institution_id, *, academic_year_id, shift_code):
        evaluated.append((institution_id, academic_year_id, shift_code))
        blocked = shift_code == "MORNING"
        return SimpleNamespace(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            shift_code=shift_code,
            gate_status="NEEDS_CONFIGURATION" if blocked else "READY",
            readiness_score=65 if blocked else 100,
            usable_weekly_slots=30 if blocked else 35,
            blockers=["Morning calendar has an invalid lab batch."] if blocked else [],
            warnings=["Morning shift has unused rooms."] if blocked else ["Evening calendar uses Sunday."],
        )

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", shift_report)
    with pytest.raises(HTTPException) as raised:
        await _require_wizard_readiness(db, 91, SimpleNamespace(sections=["CSE-M", "CSE-E"]))

    assert raised.value.status_code == 409
    detail = raised.value.detail
    assert detail["code"] == "INSTITUTION_READINESS_BLOCKED"
    assert detail["shift_codes"] == ["EVENING", "MORNING"]
    assert set(detail["readiness_by_shift"]) == {"EVENING", "MORNING"}
    assert detail["blockers"] == ["[MORNING] Morning calendar has an invalid lab batch."]
    assert detail["warnings"] == [
        "[EVENING] Evening calendar uses Sunday.",
        "[MORNING] Morning shift has unused rooms.",
    ]
    assert evaluated == [(91, 2026, "EVENING"), (91, 2026, "MORNING")]


@pytest.mark.asyncio
async def test_mixed_shift_readiness_allows_ready_shifts_for_joint_solver_validation(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    db = _ScopedReadinessDB([
        [
            SimpleNamespace(id=17, name="CSE-M", academic_year_id=2026, is_active=True),
            SimpleNamespace(id=18, name="CSE-E", academic_year_id=2026, is_active=True),
        ],
        [
            SimpleNamespace(section_id=17, shift_code="MORNING"),
            SimpleNamespace(section_id=18, shift_code="EVENING"),
        ],
    ])
    evaluated = []

    async def ready_report(_db, institution_id, *, academic_year_id, shift_code):
        evaluated.append(shift_code)
        return SimpleNamespace(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            shift_code=shift_code,
            gate_status="READY",
            readiness_score=100,
            usable_weekly_slots=35,
            blockers=[],
            warnings=[],
        )

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", ready_report)
    await _require_wizard_readiness(db, 91, SimpleNamespace(sections=["CSE-M", "CSE-E"]))

    assert evaluated == ["EVENING", "MORNING"]

