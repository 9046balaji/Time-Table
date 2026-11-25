"""Room utilization consumes persisted period projections, not durations."""
import io

import openpyxl
import pytest

from app.services.export_service import ExportService
from app.services.timetable_service import TimetableService


@pytest.mark.asyncio
async def test_two_period_lab_and_joint_sections_count_each_room_slot_once(monkeypatch):
    async def timetable(*args, **kwargs):
        return {"entries": [
            {"section": "A", "room": "607", "day": "MON", "period": 3, "span_periods": 2},
            {"section": "A", "room": "607", "day": "MON", "period": 4, "span_periods": 2},
            {"section": "B", "room": "607", "day": "MON", "period": 3, "span_periods": 2},
        ]}

    async def rooms(*args, **kwargs):
        return [{"code": "607", "room_type": "lab", "capacity": 60}]

    monkeypatch.setattr(TimetableService, "get_version_timetable", timetable)
    monkeypatch.setattr(ExportService, "_get_all_rooms", rooms)
    result = await ExportService.generate_room_utilization_excel(db=object(), version_id=1)
    ws = openpyxl.load_workbook(io.BytesIO(result), data_only=True).active
    assert ws.cell(row=3, column=4).value == 2
    assert ws.cell(row=3, column=6).value == 2


@pytest.mark.asyncio
async def test_missing_period_rejected(monkeypatch):
    async def timetable(*args, **kwargs):
        return {"entries": [{"room": "607", "day": "MON", "span_periods": 2}]}

    async def rooms(*args, **kwargs):
        return [{"code": "607", "room_type": "lab", "capacity": 60}]

    monkeypatch.setattr(TimetableService, "get_version_timetable", timetable)
    monkeypatch.setattr(ExportService, "_get_all_rooms", rooms)
    with pytest.raises(ValueError, match="explicit period"):
        await ExportService.generate_room_utilization_excel(db=object(), version_id=1)
