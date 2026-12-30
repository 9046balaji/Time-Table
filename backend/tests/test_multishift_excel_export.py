import io
import tempfile
from pathlib import Path

import openpyxl

from parser.excel_exporter import ExcelTimetableExporter


def test_all_sections_excel_uses_each_shift_calendar_and_roundtrips_shift_identity():
    exporter = ExcelTimetableExporter(title_banner="Synthetic College Timetable")
    workbook_bytes = exporter.export_timetable({
        "shift_calendars": {
            "MORNING": {
                "operating_days": ["MON"],
                "time_slots": [
                    {"shift_id": "MORNING", "day": "MON", "period": 1, "start_time": "08:00", "end_time": "08:50", "is_blocked": False},
                    {"shift_id": "MORNING", "day": "MON", "period": None, "start_time": "08:50", "end_time": "09:10", "is_blocked": True, "slot_label": "Morning meal"},
                    {"shift_id": "MORNING", "day": "MON", "period": 2, "start_time": "09:10", "end_time": "10:00", "is_blocked": False},
                ],
            },
            "EVENING": {
                "operating_days": ["MON"],
                "time_slots": [
                    {"shift_id": "EVENING", "day": "MON", "period": 1, "start_time": "14:00", "end_time": "14:50", "is_blocked": False},
                    {"shift_id": "EVENING", "day": "MON", "period": None, "start_time": "14:50", "end_time": "15:15", "is_blocked": True, "slot_label": "Evening meal"},
                    {"shift_id": "EVENING", "day": "MON", "period": 2, "start_time": "15:15", "end_time": "16:05", "is_blocked": False},
                ],
            },
        },
        "sections": [
            {"name": "MORNING-A", "shift_code": "MORNING"},
            {"name": "EVENING-A", "shift_code": "EVENING"},
        ],
        "slots": [
            {"section": "MORNING-A", "shift_code": "MORNING", "day": "MON", "period": 1, "subject": "Morning Course", "room": "M101", "faculty": "Dr. M"},
            {"section": "EVENING-A", "shift_code": "EVENING", "day": "MON", "period": 1, "subject": "Evening Course", "room": "E101", "faculty": "Dr. E"},
        ],
    })

    workbook = openpyxl.load_workbook(io.BytesIO(workbook_bytes), data_only=True)
    morning = workbook["MORNING-A"]
    evening = workbook["EVENING-A"]
    # Period header row 5, clock row 6. The identical MON/P1 coordinate uses
    # each shift's own clock bounds and does not alias the other calendar.
    assert morning.cell(6, 2).value == "08:00-08:50"
    assert evening.cell(6, 2).value == "14:00-14:50"
    assert morning.cell(6, 4).value == "09:10-10:00"
    assert evening.cell(6, 4).value == "15:15-16:05"
    morning_val = morning.cell(7, 2).value
    evening_val = evening.cell(7, 2).value
    assert isinstance(morning_val, str) and morning_val.startswith("Morning Course")
    assert isinstance(evening_val, str) and evening_val.startswith("Evening Course")

    metadata = workbook["_TT_ROUNDTRIP"]
    assert metadata.cell(3, 12).value == "shift_code"
    assert metadata.cell(4, 12).value == "MORNING"
    assert metadata.cell(5, 12).value == "EVENING"

    from parser.excel_parser import ExcelTimetableParser

    with tempfile.TemporaryDirectory(prefix=".pytest-multishift-export-") as temp_dir:
        path = Path(temp_dir) / "multi-shift-export.xlsx"
        path.write_bytes(workbook_bytes)
        parsed = ExcelTimetableParser().parse_file(str(path))
    parsed_shifts = {slot.section: slot.shift_code for slot in parsed.raw_entries}
    assert parsed_shifts == {"MORNING-A": "MORNING", "EVENING-A": "EVENING"}
