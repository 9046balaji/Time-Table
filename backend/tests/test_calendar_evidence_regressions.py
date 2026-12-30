import openpyxl
import pytest

from backend.parser.calendar_evidence import extract_section_sheet_calendar_evidence


pytestmark = pytest.mark.no_db


def _section_sheet(title, section, day, windows):
    sheet = openpyxl.Workbook().active
    assert sheet is not None
    sheet.title = title
    sheet["A1"] = section
    sheet["B2"] = "Day"
    for column, window in enumerate(windows, start=3):
        sheet.cell(2, column, window)
    sheet.cell(3, 2, day)
    return sheet


def test_overlap_diagnostics_keep_day_scope_per_section():
    sheets = [
        _section_sheet("sec1", "SECTION-1", "Monday", ["8:00-10:00", "9:00-11:00"]),
        _section_sheet("sec2", "SECTION-2", "Tuesday", ["8:00-10:00", "9:00-11:00"]),
    ]

    evidence = extract_section_sheet_calendar_evidence(sheets)

    assert [
        (diagnostic["sections"], diagnostic["days"])
        for diagnostic in evidence["diagnostics"]
    ] == [(["SECTION-1"], ["MON"]), (["SECTION-2"], ["TUE"])]


def test_equivalent_explicit_and_inferred_times_keep_provisional_evidence():
    sheets = [
        _section_sheet("sec1", "SECTION-1", "Monday", ["13:30-14:30"]),
        _section_sheet("sec2", "SECTION-2", "Monday", ["1:30-2:30"]),
    ]

    evidence = extract_section_sheet_calendar_evidence(sheets)

    provisional = [
        window["clock_interpretation_provisional"]
        for profile in evidence["profiles"]
        for window in profile["period_windows"]
    ]
    assert provisional == [False, True]
    assert any("provisional 24-hour candidates" in warning for warning in evidence["warnings"])
