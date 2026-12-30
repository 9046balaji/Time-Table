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
    assert isinstance(raised.value.detail, dict)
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
async def test_wizard_submission_resolves_canonical_section_ids_with_tenant_scope(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    class CapturingDB(_ScopedReadinessDB):
        statements = []

        async def execute(self, _statement):
            self.statements.append(str(_statement))
            return await super().execute(_statement)

    async def ready_report(_db, institution_id, *, academic_year_id, shift_code):
        assert (institution_id, academic_year_id, shift_code) == (91, 2026, "MORNING")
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
    db = CapturingDB()
    await _require_wizard_readiness(db, 91, SimpleNamespace(section_ids=[17]))

    section_query = db.statements[0]
    assert "sections.institution_id" in section_query
    assert "sections.is_active IS true" in section_query
    assert "sections.id IN" in section_query


@pytest.mark.asyncio
async def test_wizard_submission_rejects_section_ids_outside_active_tenant_scope(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    async def should_not_evaluate(*_args, **_kwargs):
        raise AssertionError("unresolved section IDs must be rejected before readiness evaluation")

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", should_not_evaluate)
    db = _ScopedReadinessDB([[]])

    with pytest.raises(HTTPException) as raised:
        await _require_wizard_readiness(db, 91, SimpleNamespace(section_ids=[404]))

    assert raised.value.status_code == 422
    assert isinstance(raised.value.detail, dict)
    assert raised.value.detail["code"] == "READINESS_SCOPE_SECTION_IDS_INVALID"
    assert raised.value.detail["section_ids"] == [404]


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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(raised.value.detail, dict)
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
    assert isinstance(detail, dict)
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


@pytest.mark.asyncio
async def test_wizard_submission_inherits_single_configured_shift_for_unprofiled_section(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    db = _ScopedReadinessDB([
        [
            SimpleNamespace(id=17, name="CSE-A", academic_year_id=2026, is_active=True),
            SimpleNamespace(id=18, name="CSE-B", academic_year_id=2026, is_active=True),
        ],
        [],  # no SectionProfile rows
        ["DAY"],  # CalendarShift.code
        ["DAY"],  # TimeSlot.shift_code
        ["DAY"],  # InstitutionPeriodConfig.shift_id
    ])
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
    await _require_wizard_readiness(db, 91, SimpleNamespace(sections=["CSE-A", "CSE-B"]))

    assert observed == {"institution_id": 91, "academic_year_id": 2026, "shift_code": "DAY"}


@pytest.mark.asyncio
async def test_wizard_submission_blocks_unprofiled_sections_in_multi_shift_period(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    async def should_not_evaluate(*_args, **_kwargs):
        raise AssertionError("unprofiled multi-shift sections must be rejected before readiness evaluation")

    db = _ScopedReadinessDB([
        [
            SimpleNamespace(id=17, name="CSE-A", academic_year_id=2026, is_active=True),
            SimpleNamespace(id=18, name="CSE-B", academic_year_id=2026, is_active=True),
        ],
        [SimpleNamespace(section_id=17, shift_code="MORNING")],
        ["MORNING", "EVENING"],  # CalendarShift.code
        [],  # TimeSlot.shift_code
        [],  # InstitutionPeriodConfig.shift_id
    ])
    monkeypatch.setattr(InstitutionService, "evaluate_readiness", should_not_evaluate)

    with pytest.raises(HTTPException) as raised:
        await _require_wizard_readiness(db, 91, SimpleNamespace(sections=["CSE-A", "CSE-B"]))

    assert raised.value.status_code == 409
    detail = raised.value.detail
    assert isinstance(detail, dict)
    assert detail["code"] == "SECTION_SHIFT_REQUIRED"
    assert detail["sections_requiring_shift_profiles"] == [{"section_id": 18, "section_name": "CSE-B"}]
    assert detail["configured_shift_codes"] == ["EVENING", "MORNING"]


@pytest.mark.asyncio
async def test_wizard_submission_blocks_blank_persisted_profile_even_in_single_shift(monkeypatch):
    from app.api.v1.solve_jobs import _require_wizard_readiness
    from app.services.institution_service import InstitutionService

    async def should_not_evaluate(*_args, **_kwargs):
        raise AssertionError("blank persisted shift profiles must fail closed")

    db = _ScopedReadinessDB([
        [SimpleNamespace(id=17, name="CSE-A", academic_year_id=2026, is_active=True)],
        [SimpleNamespace(section_id=17, shift_code="   ")],
    ])
    monkeypatch.setattr(InstitutionService, "evaluate_readiness", should_not_evaluate)

    with pytest.raises(HTTPException) as raised:
        await _require_wizard_readiness(db, 91, SimpleNamespace(sections=["CSE-A"]))

    assert raised.value.status_code == 409
    detail = raised.value.detail
    assert isinstance(detail, dict)
    assert detail["code"] == "SECTION_SHIFT_REQUIRED"
    assert detail["invalid_profiles"] == [{"section_id": 17, "section_name": "CSE-A"}]


@pytest.mark.asyncio
async def test_generic_solve_readiness_inherits_single_shift_for_unprofiled_section(monkeypatch):
    from app.api.v1.solve_jobs import _require_solve_config_readiness
    from app.services.institution_service import InstitutionService

    class _GenericScopeDB:
        def __init__(self, results):
            self.info = {"institution_id": 91}
            self._results = list(results)

        async def execute(self, _stmt):
            return _ScalarResult(self._results.pop(0))

    async def ready_report(_db, institution_id, *, academic_year_id, shift_code):
        assert (institution_id, academic_year_id, shift_code) == (91, 2026, "DAY")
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
    db = _GenericScopeDB([
        [SimpleNamespace(id=17, name="CSE-A", academic_year_id=2026, is_active=True)],
        [],  # no SectionProfile rows
        ["DAY"],  # CalendarShift.code
        ["DAY"],  # TimeSlot.shift_code
        ["DAY"],  # InstitutionPeriodConfig.shift_id
        [SimpleNamespace(
            id=1, section_id=17, subject_id=10,
            lecture_slots_needed=3, tutorial_slots_needed=0, lab_slots_needed=0,
            subject=SimpleNamespace(code="CS101"),
        )],
    ])
    config = SimpleNamespace(academic_year_id=2026, shift_code="DAY", scope="ALL")
    await _require_solve_config_readiness(db, 91, config)


@pytest.mark.asyncio
async def test_bulk_upsert_section_shifts_preserves_hierarchy_and_validates_tenant(async_db_session):
    from datetime import date, time
    from app.models.academic_year import AcademicYear
    from app.models.branch import Branch
    from app.models.campus import CalendarShift, Campus, SectionProfile
    from app.models.department import Department
    from app.models.institution import Institution
    from app.models.section import Section
    from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService

    db = async_db_session
    inst = Institution(
        name="Bulk Shift Inst", short_name="BULKSH",
        working_days=["MON", "TUE", "WED", "THU", "FRI"],
        daily_periods=7, period_duration_minutes=50, morning_start=time(8, 30), is_active=True,
    )
    db.add(inst)
    await db.flush()
    db.info["institution_id"] = inst.id

    yr = AcademicYear(
        institution_id=inst.id, year=2026, semester=1, label="2026-27",
        start_date=date(2026, 7, 1), end_date=date(2027, 5, 31), is_current=True,
    )
    dept = Department(institution_id=inst.id, code="CSE", name="CSE")
    campus = Campus(institution_id=inst.id, code="MAIN", name="Main Campus", is_default=True, is_active=True)
    db.add_all([yr, dept, campus])
    await db.flush()
    br = Branch(institution_id=inst.id, dept_id=dept.id, code="CSE", name="CSE")
    db.add(br)
    await db.flush()
    s1 = Section(institution_id=inst.id, branch_id=br.id, academic_year_id=yr.id, year_level=2, label="A", name="CSE-A", strength=60, is_active=True)
    s2 = Section(institution_id=inst.id, branch_id=br.id, academic_year_id=yr.id, year_level=2, label="B", name="CSE-B", strength=60, is_active=True)
    sh1 = CalendarShift(institution_id=inst.id, academic_year_id=yr.id, code="MORNING", name="Morning", start_time=time(8, 0), end_time=time(13, 0), is_default=True, is_active=True)
    sh2 = CalendarShift(institution_id=inst.id, academic_year_id=yr.id, code="EVENING", name="Evening", start_time=time(14, 0), end_time=time(19, 0), is_default=False, is_active=True)
    db.add_all([s1, s2, sh1, sh2])
    await db.flush()
    db.add(SectionProfile(institution_id=inst.id, section_id=s1.id, campus_id=campus.id, shift_code="MORNING", shift_profile_id=sh1.id))
    await db.commit()

    svc = MultiCampusTimeGridService(db, institution_id=inst.id)
    summary = await svc.bulk_upsert_section_shifts([s1.id, s2.id], "EVENING")
    assert summary["created_count"] == 1
    assert summary["updated_count"] == 1
    assert summary["shift_code"] == "EVENING"

    profiles = {p["section_id"]: p for p in await svc.list_section_profiles()}
    assert profiles[s1.id]["shift_code"] == "EVENING"
    assert profiles[s1.id]["campus_id"] == campus.id  # hierarchy preserved
    assert profiles[s2.id]["shift_code"] == "EVENING"



