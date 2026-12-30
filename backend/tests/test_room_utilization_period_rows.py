"""Room utilization consumes persisted period projections, not durations."""
import io

import openpyxl
import pytest

from app.services.export_service import ExportService
from app.services.timetable_service import TimetableService


@pytest.mark.asyncio
async def test_two_period_lab_and_joint_sections_count_each_room_slot_once(monkeypatch):
    async def load_context(*args, **kwargs):
        return {
            "title_banner": "TEST",
            "version_label": "v1",
            "shift_calendars": {
                "REGULAR": {
                    "teaching_slots": [
                        {"day": "MON", "period": 3, "start_time": "10:00", "end_time": "10:50"},
                        {"day": "MON", "period": 4, "start_time": "10:50", "end_time": "11:40"},
                    ],
                    "blocked_intervals": [],
                }
            },
            "entries": [
                {"section": "A", "room_id": 607, "room": "607", "shift_code": "REGULAR", "day": "MON", "period": 3, "span_periods": 2},
                {"section": "A", "room_id": 607, "room": "607", "shift_code": "REGULAR", "day": "MON", "period": 4, "span_periods": 2},
                {"section": "B", "room_id": 607, "room": "607", "shift_code": "REGULAR", "day": "MON", "period": 3, "span_periods": 2},
            ],
        }

    async def load_rooms(*args, **kwargs):
        return {607: {"code": "607", "room_type": "lab", "capacity": 60}}

    monkeypatch.setattr(ExportService, "_load_version_export_context", load_context)
    monkeypatch.setattr(ExportService, "_load_export_room_records", load_rooms)
    result = await ExportService.generate_room_utilization_excel(db=object(), version_id=1)
    ws = openpyxl.load_workbook(io.BytesIO(result), data_only=True).active
    assert ws is not None
    assert ws.cell(row=3, column=4).value == 2
    assert ws.cell(row=3, column=6).value == "4.2%"


@pytest.mark.asyncio
async def test_missing_period_rejected(monkeypatch):
    from fastapi import HTTPException

    async def load_context(*args, **kwargs):
        return {
            "title_banner": "TEST",
            "version_label": "v1",
            "shift_calendars": {
                "REGULAR": {
                    "teaching_slots": [
                        {"day": "MON", "period": 3, "start_time": "10:00", "end_time": "10:50"},
                    ],
                    "blocked_intervals": [],
                }
            },
            "entries": [{"room_id": 607, "room": "607", "shift_code": "REGULAR", "day": "MON", "period": 99}],
        }

    async def load_rooms(*args, **kwargs):
        return {607: {"code": "607", "room_type": "lab", "capacity": 60}}

    monkeypatch.setattr(ExportService, "_load_version_export_context", load_context)
    monkeypatch.setattr(ExportService, "_load_export_room_records", load_rooms)
    with pytest.raises(HTTPException) as exc_info:
        await ExportService.generate_room_utilization_excel(db=object(), version_id=1)
    assert exc_info.value.status_code == 409
