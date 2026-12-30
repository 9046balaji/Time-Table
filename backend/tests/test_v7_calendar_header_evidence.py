"""Focused tests for non-authoritative period-time evidence in legacy workbooks."""

import openpyxl

from backend.parser.excel_parser import ExcelTimetableParser, resolve_version_path


_PERIOD_COLUMNS = {
    2: 1,
    3: 2,
    5: 3,
    6: 4,
    7: 5,
    9: 6,
    10: 7,
    11: 8,
}


def _header_row(sheet, row, *, first_start="08:15"):
    starts = [first_start, "09:05", "10:10", "11:00", "11:50", "13:40", "14:30", "15:20"]
    ends = ["09:05", "09:55", "11:00", "11:50", "12:40", "14:30", "15:20", "16:05"]
    for period, column in enumerate(_PERIOD_COLUMNS, 0):
        sheet.cell(row, column, f"{starts[period]} - {ends[period]}")


def test_standard_day_rows_keep_complete_explicit_period_times():
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    _header_row(sheet, 2)
    sheet.cell(4, 1, "TUE")
    sheet.cell(4, 2, "CS101 101")
    sheet.cell(4, 5, "CS103 103")

    entries = []
    ExcelTimetableParser()._parse_day_row(
        sheet, 4, "II CS-A", "TUE", "Tuesday", {}, entries, []
    )

    assert [(entry.period, entry.time_window) for entry in entries] == [
        (1, "08:15 - 09:05"),
        (3, "10:10 - 11:00"),
    ]


def test_conflicting_nearby_period_headers_are_not_assigned():
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    _header_row(sheet, 1)
    _header_row(sheet, 2, first_start="08:30")
    sheet.cell(3, 1, "TUE")
    sheet.cell(3, 2, "CS101 101")

    entries = []
    ExcelTimetableParser()._parse_day_row(
        sheet, 3, "II CS-A", "TUE", "Tuesday", {}, entries, []
    )

    assert len(entries) == 1
    assert entries[0].time_window == ""


def test_incomplete_period_header_does_not_create_partial_calendar_evidence():
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    _header_row(sheet, 2)
    sheet.cell(2, 11, "Period 8")
    sheet.cell(4, 1, "TUE")
    sheet.cell(4, 2, "CS101 101")
    sheet.cell(4, 5, "CS103 103")

    entries = []
    ExcelTimetableParser()._parse_day_row(
        sheet, 4, "II CS-A", "TUE", "Tuesday", {}, entries, []
    )

    assert entries
    assert all(entry.time_window == "" for entry in entries)


def test_v7_parser_retains_explicit_period_times_when_the_header_is_complete():
    result = ExcelTimetableParser().parse_file(resolve_version_path("V7"))

    assert result.total_sections == 44
    assert result.total_slots == 1667
    assert any(entry.time_window for entry in result.raw_entries)
    assert any("Break intervals" in warning for warning in result.import_fidelity_warnings)
