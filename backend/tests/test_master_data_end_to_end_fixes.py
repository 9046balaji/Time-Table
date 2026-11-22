import inspect
import pytest

from app.services.calendar_sync_service import CalendarSyncService, CanonicalCalendarUnavailable
from backend.solver.csat_solver import CPSATSolver


pytestmark = pytest.mark.no_db


def test_calendar_requires_a_verified_canonical_snapshot():
    with pytest.raises(CanonicalCalendarUnavailable, match="verified canonical session snapshot"):
        CalendarSyncService._require_verified_snapshot({
            "entries": [{"day": "MON", "period": 1}],
            "session_contract_status": "UNAVAILABLE_LEGACY",
            "session_contract_snapshot": None,
        })


@pytest.mark.asyncio
async def test_empty_canonical_calendar_does_not_fabricate_placeholder_event(monkeypatch):
    from tests.test_p04_session_contract import make_bridge_fixture
    from app.services.timetable_service import TimetableService
    from app.services.export_service import ExportService

    _, _, _, _, _, snapshot = make_bridge_fixture()
    async def canonical_read(*args, **kwargs):
        return {
            "session_contract_status": "VERIFIED",
            "session_contract_snapshot": snapshot.model_dump(mode="json"),
        }

    monkeypatch.setattr(TimetableService, "get_version_timetable", canonical_read)
    content = await ExportService.generate_ical_export(object(), faculty_id=999, version_id=77)

    assert "BEGIN:VEVENT" not in content
    assert "Schedule Placeholder" not in content


def test_solver_accepts_persisted_faculty_policy_maps():
    parameters = inspect.signature(CPSATSolver.solve).parameters

    assert "faculty_weekly_caps" in parameters
    assert "faculty_daily_caps" in parameters
    assert "faculty_cadres" in parameters
