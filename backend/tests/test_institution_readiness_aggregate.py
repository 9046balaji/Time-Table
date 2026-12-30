from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api.v1.institutions import get_institution_readiness
from app.schemas.institution import InstitutionReadinessReport
from app.services import institution_service as service_module
from app.services.institution_service import InstitutionService


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _ScopeDb:
    def __init__(self, sections, profiles, active_shifts=None):
        items = [_Rows(sections), _Rows(profiles)]
        if active_shifts is not None:
            items.append(_Rows(active_shifts))
        self.results = iter(items)

    async def execute(self, _statement):
        return next(self.results)


def _report(institution_id, year_id, shift, gate, score, blockers):
    return InstitutionReadinessReport(
        institution_id=institution_id,
        institution_name="Test Institution",
        short_name="TEST",
        academic_year_id=year_id,
        shift_code=shift,
        readiness_score=score,
        gate_status=gate,
        operating_days=["MON", "TUE"],
        daily_periods=7,
        usable_weekly_slots=30,
        counts={},
        dimensions=[],
        preflight_diagnostics={},
        graph_audit={},
        blockers=blockers,
    )


@pytest.mark.asyncio
async def test_active_section_readiness_aggregates_every_shift_fail_closed(monkeypatch):
    db = _ScopeDb(
        sections=[
            SimpleNamespace(id=17, academic_year_id=2026, is_active=True),
            SimpleNamespace(id=18, academic_year_id=2026, is_active=True),
            SimpleNamespace(id=19, academic_year_id=2026, is_active=True),
        ],
        profiles=[
            SimpleNamespace(section_id=17, shift_code="MORNING"),
            SimpleNamespace(section_id=18, shift_code="EVENING"),
        ],
        active_shifts=[SimpleNamespace(code="REGULAR")],
    )

    async def activate_scope(_db, _institution_id):
        return None

    async def resolve_scope(_db, _institution_id, year_id, _shift):
        return year_id or 2026, "REGULAR"

    evaluated = []

    async def evaluate(_db, institution_id, *, academic_year_id, shift_code, institution_wide_calendar=False):
        evaluated.append((institution_id, academic_year_id, shift_code))
        if shift_code == "MORNING":
            return _report(institution_id, academic_year_id, shift_code, "NEEDS_CONFIGURATION", 65, ["Morning calendar missing."])
        return _report(institution_id, academic_year_id, shift_code, "READY", 100, [])

    monkeypatch.setattr(service_module, "_activate_tenant_scope", activate_scope)
    monkeypatch.setattr(service_module, "_resolve_calendar_scope", resolve_scope)
    monkeypatch.setattr(InstitutionService, "evaluate_readiness", evaluate)

    report = await InstitutionService.evaluate_active_section_shifts(db, 91, 2026)

    assert evaluated == [(91, 2026, "EVENING"), (91, 2026, "MORNING"), (91, 2026, "REGULAR")]
    assert report.aggregate_active_shifts is True
    assert report.academic_year_id == 2026
    assert report.shift_codes == ["EVENING", "MORNING", "REGULAR"]
    assert report.gate_status == "NEEDS_CONFIGURATION"
    assert report.readiness_score == 65
    assert report.blockers == ["[MORNING] Morning calendar missing."]


@pytest.mark.asyncio
async def test_readiness_route_selects_aggregate_only_when_requested(monkeypatch):
    expected = _report(91, 2026, None, "READY", 100, [])
    calls = []

    async def aggregate(_db, institution_id, *, academic_year_id, institution_wide_calendar=False):
        calls.append((institution_id, academic_year_id, institution_wide_calendar))
        return expected

    monkeypatch.setattr(InstitutionService, "evaluate_active_section_shifts", aggregate)
    result = await get_institution_readiness(
        institution_id=91,
        academic_year_id=2026,
        shift_code=None,
        aggregate_active_shifts=True,
        institution_wide_calendar=False,
        db=object(),
        current_user={"role": "INSTITUTION_ADMIN", "institution_id": 91},
    )
    assert result is expected
    assert calls == [(91, 2026, False)]

    with pytest.raises(HTTPException) as raised:
        await get_institution_readiness(
            institution_id=91,
            academic_year_id=2026,
            shift_code="MORNING",
            aggregate_active_shifts=True,
            institution_wide_calendar=False,
            db=object(),
            current_user={"role": "INSTITUTION_ADMIN", "institution_id": 91},
        )
    assert raised.value.status_code == 422


@pytest.mark.asyncio
async def test_readiness_route_preserves_explicit_institution_wide_calendar_scope(monkeypatch):
    expected = _report(91, None, "REGULAR", "NEEDS_CONFIGURATION", 60, ["Default grid incomplete."])
    calls = []

    async def evaluate(_db, institution_id, *, academic_year_id, shift_code, institution_wide_calendar=False):
        calls.append((institution_id, academic_year_id, shift_code, institution_wide_calendar))
        return expected

    monkeypatch.setattr(InstitutionService, "evaluate_readiness", evaluate)
    result = await get_institution_readiness(
        institution_id=91,
        academic_year_id=None,
        shift_code="REGULAR",
        aggregate_active_shifts=False,
        institution_wide_calendar=True,
        db=object(),
        current_user={"role": "INSTITUTION_ADMIN", "institution_id": 91},
    )
    assert result is expected
    assert calls == [(91, None, "REGULAR", True)]

    with pytest.raises(HTTPException) as raised:
        await get_institution_readiness(
            institution_id=91,
            academic_year_id=2026,
            shift_code="REGULAR",
            aggregate_active_shifts=False,
            institution_wide_calendar=True,
            db=object(),
            current_user={"role": "INSTITUTION_ADMIN", "institution_id": 91},
        )
    assert raised.value.status_code == 422
