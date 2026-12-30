"""P12 fail-fast tenant authority tests for wizard generation."""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from datetime import time
from types import SimpleNamespace

pytestmark = pytest.mark.no_db


def test_wizard_request_does_not_default_to_institution_one():
    from app.schemas.wizard import TimetableGenerationRequest

    request = TimetableGenerationRequest()
    assert request.institution_id is None
    assert request.sections == []
    assert request.section_ids == []


def test_wizard_generation_can_select_sections_by_stable_ids():
    from app.schemas.wizard import TimetableGenerationRequest
    from pydantic import ValidationError

    request = TimetableGenerationRequest(section_ids=[101, 205])

    assert request.section_ids == [101, 205]
    assert request.sections == []
    with pytest.raises(ValidationError, match="Provide section_ids or sections"):
        TimetableGenerationRequest(section_ids=[101], sections=["CSE-A"])


def test_wizard_generation_rejects_ambiguous_section_display_names():
    from app.api.v1.wizard_solve import _validate_selected_sections

    sections = [
        SimpleNamespace(id=101, name="CSE-A", strength=60),
        SimpleNamespace(id=205, name="CSE-A", strength=60),
    ]
    with pytest.raises(HTTPException) as ambiguous:
        _validate_selected_sections(["CSE-A"], sections, provisional=True)

    assert ambiguous.value.status_code == 409
    assert isinstance(ambiguous.value.detail, dict)
    assert ambiguous.value.detail["code"] == "AMBIGUOUS_SECTION_DISPLAY_NAME"
    assert ambiguous.value.detail["ambiguous_sections"] == [{
        "section_name": "CSE-A",
        "section_ids": [101, 205],
    }]


def test_wizard_generation_allows_duplicate_display_names_when_selection_uses_stable_ids():
    from app.api.v1.wizard_solve import _validate_selected_sections

    sections = [
        SimpleNamespace(id=101, name="CSE-A", strength=60),
        SimpleNamespace(id=205, name="CSE-A", strength=60),
    ]

    _validate_selected_sections(["CSE-A", "CSE-A"], sections, provisional=True, allow_duplicate_names=True)


def test_wizard_section_shift_uses_only_unambiguous_configured_calendar_when_profile_is_absent():
    from app.api.v1.wizard_solve import _resolve_selected_section_shifts

    sections = [SimpleNamespace(id=101, name="CSE-A")]

    assert _resolve_selected_section_shifts(sections, [], {"AFTERNOON"}) == {101: "AFTERNOON"}


def test_wizard_section_shift_keeps_explicit_profiles_for_multiple_shifts_by_stable_id():
    from app.api.v1.wizard_solve import _resolve_selected_section_shifts

    sections = [
        SimpleNamespace(id=101, name="CSE-A"),
        SimpleNamespace(id=205, name="CSE-B"),
    ]
    profiles = [
        SimpleNamespace(section_id=101, shift_code="MORNING"),
        SimpleNamespace(section_id=205, shift_code="EVENING"),
    ]

    assert _resolve_selected_section_shifts(
        sections,
        profiles,
        {"MORNING", "EVENING"},
    ) == {101: "MORNING", 205: "EVENING"}


def test_wizard_section_shift_requires_profile_when_multiple_calendars_are_configured():
    from app.api.v1.wizard_solve import _resolve_selected_section_shifts

    with pytest.raises(HTTPException) as incomplete:
        _resolve_selected_section_shifts(
            [SimpleNamespace(id=101, name="CSE-A")],
            [],
            {"MORNING", "EVENING"},
        )

    assert incomplete.value.status_code == 422
    assert isinstance(incomplete.value.detail, dict)
    assert incomplete.value.detail["code"] == "SECTION_SHIFT_CONFIGURATION_INCOMPLETE"
    assert incomplete.value.detail["sections_requiring_shift_profiles"] == [
        {"section_id": 101, "section_name": "CSE-A"}
    ]


def test_wizard_section_shift_rejects_blank_persisted_profile():
    from app.api.v1.wizard_solve import _resolve_selected_section_shifts

    with pytest.raises(HTTPException) as incomplete:
        _resolve_selected_section_shifts(
            [SimpleNamespace(id=101, name="CSE-A")],
            [SimpleNamespace(section_id=101, shift_code="  ")],
            {"REGULAR"},
        )

    assert incomplete.value.status_code == 422
    assert isinstance(incomplete.value.detail, dict)
    assert incomplete.value.detail["invalid_profiles"] == [
        {"section_id": 101, "section_name": "CSE-A"}
    ]


def test_wizard_calendar_inherits_global_slots_for_each_matching_shift():
    from app.api.v1.wizard_solve import _calendar_slots_by_academic_year_shift

    global_morning = SimpleNamespace(id=1, academic_year_id=None, shift_code="MORNING")
    year_morning = SimpleNamespace(id=2, academic_year_id=2027, shift_code="MORNING")
    global_evening = SimpleNamespace(id=3, academic_year_id=None, shift_code="EVENING")

    actual = _calendar_slots_by_academic_year_shift(
        [global_morning, year_morning, global_evening],
        2027,
        {"MORNING", "EVENING"},
    )

    assert actual["MORNING"] == [year_morning]
    assert actual["EVENING"] == [global_evening]


def test_tenant_context_selects_tenant_b_when_request_omits_id():
    from app.api.v1.wizard_solve import resolve_wizard_institution_id

    assert resolve_wizard_institution_id(None, 2, "postgresql") == 2


def test_tenantless_fallback_is_restricted_to_sqlite_institution_one():
    from app.api.v1.wizard_solve import resolve_wizard_institution_id

    assert resolve_wizard_institution_id(None, None, "sqlite") == 1
    with pytest.raises(HTTPException) as explicit_other_tenant:
        resolve_wizard_institution_id(2, None, "sqlite")
    assert explicit_other_tenant.value.status_code == 403

    with pytest.raises(HTTPException) as no_postgres_tenant:
        resolve_wizard_institution_id(None, None, "postgresql")
    assert no_postgres_tenant.value.status_code == 403


def _calendar_fixture(*, blocked_period=None, break_row=None):
    days = ("TUE", "WED")
    slots = []
    slot_id = 1
    for day in days:
        for period in range(1, 4):
            start_minutes = 8 * 60 + (period - 1) * 45
            end_minutes = start_minutes + 45
            slots.append(SimpleNamespace(
                id=slot_id, day=day, period=period, slot_label=f"P{period}",
                start_time=time(start_minutes // 60, start_minutes % 60),
                end_time=time(end_minutes // 60, end_minutes % 60),
                is_blocked=(day, period) == blocked_period,
            ))
            slot_id += 1
    if break_row is not None:
        slots.append(break_row)
    institution = SimpleNamespace(working_days=list(days), daily_periods=3)
    return institution, slots


def test_solver_calendar_inputs_use_real_custom_days_period_count_and_keep_blocked_periods():
    from app.services.solver_calendar_inputs import build_solver_time_slots

    institution, persisted = _calendar_fixture(blocked_period=("WED", 2))
    actual = build_solver_time_slots(institution, persisted)

    assert [(slot["day"], slot["period"]) for slot in actual] == [
        (day, period) for day in ("TUE", "WED") for period in (1, 2, 3)
    ]
    assert all(slot["day"] != "MON" for slot in actual)
    assert actual[4]["is_blocked"] is True, "blocked numbered teaching periods remain solver inputs"


def test_solver_calendar_retains_break_rows_outside_domain_and_solves_custom_calendar(monkeypatch):
    from app.services.solver_calendar_inputs import build_solver_calendar_inputs
    from backend.solver.csat_solver import CPSATSolver, SolverConfig
    from backend.solver.conflict_checker import ConflictChecker
    from app.services.laya_cpsat_integrator import LayaCPSATIntegrator

    break_row = SimpleNamespace(
        id=99, day="WED", period=None, slot_label="LUNCH", start_time=time(10, 15),
        end_time=time(10, 45), is_blocked=True,
    )
    institution, persisted = _calendar_fixture(break_row=break_row)
    calendar_inputs = build_solver_calendar_inputs(institution, persisted)
    actual = calendar_inputs.teaching_slots

    assert len(actual) == 6
    assert all(slot["period"] is not None for slot in actual)
    assert calendar_inputs.blocked_intervals == [{
        "id": 99,
        "shift_id": "REGULAR",
        "day": "WED",
        "period": None,
        "slot_name": "LUNCH",
        "interval_type": "MEAL_INTERVAL",
        "start_time": "10:15",
        "end_time": "10:45",
        "duration_minutes": 30,
        "is_blocked": True,
    }]

    # Exercise the actual CP-SAT implementation with the two-day/three-period
    # tenant calendar. The null-period lunch record must not be coerced to P1.
    monkeypatch.setattr(LayaCPSATIntegrator, "generate_warm_start_hints", lambda **_kwargs: [])
    result = CPSATSolver(SolverConfig(algorithm="CP-SAT", timeout_seconds=2, use_hierarchical=False)).solve(
        sections=[{"id": 1, "name": "II MERIDIAN-A", "year_level": 2, "student_count": 24}],
        section_subjects=[{
            "section_id": 1, "subject_id": 11, "subject_code": "MERIDIAN-101",
            "subject_name": "Synthetic Course", "subject_type": "L", "total_slots_needed": 1,
            "faculty_name": "Synthetic Faculty",
        }],
        rooms=[{"id": 21, "code": "MERIDIAN-R1", "room_type": "classroom", "capacity": 40}],
        time_slots=actual,
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert result["entries_count"] == 1
    candidate = [{**result["entries"][0], "student_count": 24, "room_capacity": 40}]
    assert candidate[0]["day"] in {"TUE", "WED"}
    assert 1 <= candidate[0]["period"] <= 3
    assert ConflictChecker().detect(candidate, check_extended_rules=True).total_hard_violations == 0

    unblocked_break = SimpleNamespace(**{**vars(break_row), "is_blocked": False})
    institution, persisted = _calendar_fixture(break_row=unblocked_break)
    with pytest.raises(ValueError, match="blocked status"):
        build_solver_calendar_inputs(institution, persisted)


def test_solver_calendar_rejects_break_overlap_and_incomplete_slot_grid():
    from app.services.solver_calendar_inputs import build_solver_calendar_inputs

    overlapping_break = SimpleNamespace(
        id=99, day="WED", period=None, slot_label="BREAK", start_time=time(10, 0),
        end_time=time(10, 15), is_blocked=True,
    )
    institution, persisted = _calendar_fixture(break_row=overlapping_break)
    with pytest.raises(ValueError, match="overlaps teaching periods"):
        build_solver_calendar_inputs(institution, persisted)

    institution, persisted = _calendar_fixture()
    with pytest.raises(ValueError, match="missing persisted time slots"):
        build_solver_calendar_inputs(institution, persisted[:-1])


@pytest.mark.asyncio
async def test_omitted_id_reaches_first_tenant_session_as_authenticated_b(monkeypatch):
    from app.api.v1 import wizard_solve
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
    from app.schemas.wizard import TimetableGenerationRequest

    observed = {}

    class StopBeforeInputQuery(Exception):
        pass

    class DummySession:
        info = {}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(wizard_solve, "async_session_factory", lambda: DummySession())

    async def capture_tenant(_session, institution_id):
        observed["institution_id"] = institution_id
        raise StopBeforeInputQuery()

    monkeypatch.setattr(wizard_solve, "_safe_set_tenant_session", capture_tenant)
    token = set_current_institution_id(2)
    try:
        with pytest.raises(StopBeforeInputQuery):
            await wizard_solve.execute_wizard_generation(
                TimetableGenerationRequest(sections=["II MERIDIAN-A"])
            )
    finally:
        reset_current_institution_id(token)

    assert observed["institution_id"] == 2


@pytest.mark.asyncio
async def test_explicit_foreign_institution_is_rejected_before_db_or_solver(monkeypatch):
    from app.api.v1 import wizard_solve
    from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
    from app.schemas.wizard import TimetableGenerationRequest

    factory_calls = []

    def forbidden_database_session():
        factory_calls.append(True)
        raise AssertionError("Database input loading must not run for a tenant mismatch")

    monkeypatch.setattr(wizard_solve, "async_session_factory", forbidden_database_session)
    token = set_current_institution_id(2)
    try:
        with pytest.raises(HTTPException) as mismatch:
            await wizard_solve.execute_wizard_generation(
                TimetableGenerationRequest(sections=["II MERIDIAN-A"], institution_id=1)
            )
    finally:
        reset_current_institution_id(token)

    assert mismatch.value.status_code == 403
    assert factory_calls == []


@pytest.mark.asyncio
async def test_legacy_solve_calendar_loader_uses_only_persisted_tenant_grid():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.models.base import BaseModel
    from app.models.institution import Institution
    from app.models.time_slot import TimeSlot
    from app.services.solver_calendar_inputs import load_tenant_solver_calendar

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        db.add_all([
            Institution(id=1, name="Synthetic A", short_name="P12A", working_days=["MON"], daily_periods=2),
            Institution(id=2, name="Synthetic B", short_name="P12B", working_days=["TUE", "WED"], daily_periods=3),
        ])
        await db.commit()
        for institution_id, day in ((1, "MON"), (2, "TUE"), (2, "WED")):
            db.info["institution_id"] = institution_id
            for period in range(1, 3 if institution_id == 1 else 4):
                start_minutes = 8 * 60 + (period - 1) * 50
                end_minutes = start_minutes + 45
                db.add(TimeSlot(
                    institution_id=institution_id, day=day, period=period,
                    slot_label=f"P{period}",
                    start_time=time(start_minutes // 60, start_minutes % 60),
                    end_time=time(end_minutes // 60, end_minutes % 60), is_blocked=False,
                ))
            await db.commit()

        db.info["institution_id"] = 2
        actual = await load_tenant_solver_calendar(db, 2)

    assert [(slot["day"], slot["period"]) for slot in actual] == [
        (day, period) for day in ("TUE", "WED") for period in (1, 2, 3)
    ]
    assert all(slot["id"] != "MON_1" for slot in actual)
    await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_tenant_session_setup_fails_closed_on_rls_context_error():
    from app.api.v1.wizard_solve import _safe_set_tenant_session

    class FailedPostgresSession:
        def __init__(self):
            self.info = {}
            self.bind = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"))

        async def execute(self, *_args, **_kwargs):
            raise RuntimeError("synthetic set_config failure")

    session = FailedPostgresSession()
    with pytest.raises(RuntimeError, match="set_config failure"):
        await _safe_set_tenant_session(session, 2)
    assert session.info["institution_id"] == 2


@pytest.mark.asyncio
async def test_tenant_session_setup_rejects_invalid_institution_ids():
    from app.api.v1.wizard_solve import _safe_set_tenant_session

    class Session:
        info = {}
        bind = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

    for invalid in (0, -1, True, "2", None):
        with pytest.raises(ValueError, match="valid institution ID"):
            await _safe_set_tenant_session(Session(), invalid)


@pytest.mark.asyncio
async def test_legacy_solve_rejects_missing_or_unsupported_tenant_calendar():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from app.models.base import BaseModel
    from app.models.institution import Institution
    from app.models.time_slot import TimeSlot
    from app.services.solver_calendar_inputs import InvalidSolverCalendar, load_tenant_solver_calendar

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(BaseModel.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        db.add(Institution(id=1, name="Synthetic Sunday", short_name="P12SUN",
                           working_days=["SUN"], daily_periods=1))
        db.add(Institution(id=2, name="Synthetic Missing", short_name="P12MISS",
                           working_days=["TUE"], daily_periods=1))
        await db.commit()
        db.info["institution_id"] = 1
        db.add(TimeSlot(institution_id=1, day="SUN", period=1, slot_label="P1",
                        start_time=time(8, 0), end_time=time(8, 45), is_blocked=False))
        await db.commit()

        with pytest.raises(InvalidSolverCalendar, match="does not support weekdays"):
            await load_tenant_solver_calendar(db, 1)
        db.info["institution_id"] = 2
        with pytest.raises(InvalidSolverCalendar, match="no persisted teaching calendar"):
            await load_tenant_solver_calendar(db, 2)
    await engine.dispose()
