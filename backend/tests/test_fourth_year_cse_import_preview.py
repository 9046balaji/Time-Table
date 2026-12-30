"""Focused import-preview coverage for fourth-year section and extraction workbooks."""

import io

import openpyxl
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.main import app
from backend.parser.excel_parser import ExcelTimetableParser


_WINDOWS = [
    "8.30-10.30", "10.50.-11.40", "11.40-12.30", "12.45-1.35",
    "1.30-2.20", "2.20-3.10", "3.10-4.00",
]
_WINDOW_TIMES = [
    ("08:30", "10:30"), ("10:50", "11:40"), ("11:40", "12:30"),
    ("12:45", "13:35"), ("13:30", "14:20"), ("14:20", "15:10"),
    ("15:10", "16:00"),
]
_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def _source_section_workbook_bytes():
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = "sec1"
    sheet["A1"] = "SECTION-1"
    sheet.cell(2, 2, "Day")
    for coordinate, window in enumerate(_WINDOWS, start=3):
        sheet.cell(2, coordinate, window)
    for row, day in enumerate(_DAYS, start=3):
        sheet.cell(row, 2, day)
    sheet.merge_cells("G3:G8")
    sheet["G3"] = "BREAK"
    sheet["C3"] = "AI(N-313)"
    sheet["D3"] = "PID [T]"
    sheet["F3"] = "CE"
    sheet["D4"] = "BDA [P]"
    sheet.merge_cells("D4:E4")
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _structured_extraction_workbook_bytes():
    workbook = openpyxl.Workbook()
    activity = workbook.active
    assert activity is not None
    activity.title = "Activity Blocks"
    activity_headers = [
        "Activity ID", "Section", "Source sheet", "Day", "Anchor cell", "Merge range",
        "Raw activity", "Grid abbreviation", "Printed type", "Classification",
        "Start grid col", "End grid col", "Start (24h)", "End (24h)", "Grid span",
        "Nominal minutes", "Explicit room", "Header room(s)", "Effective room (candidate)", "Room basis",
    ]
    activity.append(activity_headers)
    activity.append([
        "sec1!C3", "SECTION-1", "sec1", "Monday", "C3", "", "AI(N-313)", "AI", "",
        "Unmarked activity", 1, 1, "08:30", "10:30", 1, 120, "N-313", "", "N-313", "Explicit cell",
    ])
    activity.append([
        "sec1!D4", "SECTION-1", "sec1", "Tuesday", "D4", "D4:E4", "BDA [P]", "BDA", "P",
        "Practical", 2, 3, "10:50", "12:30", 2, 100, "", "N-301", "N-301", "Header fallback (inferred)",
    ])

    windows = workbook.create_sheet("Time Windows")
    windows.append(["Section", "Source sheet", "Header cell", "Grid column no.", "Raw header", "Start (24h)", "End (24h)", "Nominal minutes", "Printed header room", "Role"])
    for coordinate, (start, end) in enumerate(_WINDOW_TIMES, start=1):
        windows.append([
            "SECTION-1", "sec1", f"{openpyxl.utils.get_column_letter(coordinate + 2)}2", coordinate,
            _WINDOWS[coordinate - 1], start, end,
            (int(end[:2]) * 60 + int(end[3:])) - (int(start[:2]) * 60 + int(start[3:])),
            "", "Break column" if coordinate == 5 else "Schedule column",
        ])

    positions = workbook.create_sheet("All Grid Positions")
    positions.append([
        "Section", "Source sheet", "Day", "Grid column no.", "Physical cell", "Source anchor",
        "Merge range", "Raw activity", "Grid abbreviation", "Printed type", "Classification",
        "Start (24h)", "End (24h)", "Nominal minutes", "Explicit room", "Header room",
        "Effective room (candidate)", "Room basis", "Cell role",
    ])
    for day in _DAYS:
        for coordinate, (start, end) in enumerate(_WINDOW_TIMES, start=1):
            is_break = coordinate == 5
            positions.append([
                "SECTION-1", "sec1", day, coordinate, f"{openpyxl.utils.get_column_letter(coordinate + 2)}3",
                f"sec1!{openpyxl.utils.get_column_letter(coordinate + 2)}3", "G3:G8" if is_break else "",
                "BREAK" if is_break else "", "BREAK" if is_break else "", "",
                "Break" if is_break else "Empty", start, end, 50, "", "", "", "Not applicable", "Anchor",
            ])
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _configuration_report_workbook_bytes():
    workbook = openpyxl.Workbook()
    profiles = workbook.active
    assert profiles is not None
    profiles.title = "Calendar Profiles"
    profiles.append([
        "Calendar ID", "Study year", "Academic session year", "Term", "Shift ID", "Shift label",
        "Effective from", "Effective to", "Working days", "Status", "Notes",
    ])
    profiles.append(["CAL-Y4-01", 4, None, None, "SHIFT-Y4-01", "Proposed shift", None, None, "Mon", "Draft", "Preview only"])

    section_calendar = workbook.create_sheet("Section Calendar")
    section_calendar.append([
        "Section", "Source sheet", "Study year", "Academic session year", "Term", "Calendar ID",
        "Shift ID", "Effective from", "Effective to", "Working days", "Status",
    ])
    section_calendar.append(["SECTION-1", "sec1", 4, None, None, "CAL-Y4-01", "SHIFT-Y4-01", None, None, "Mon", "Proposed assignment"])

    intervals = workbook.create_sheet("Bell Intervals")
    intervals.append(["Calendar ID", "Day", "Interval ID", "Type", "Original start", "Original end", "Config start", "Config end", "Minutes", "Evidence / approval"])
    rows = [
        ("P1", "Teaching", "08:30", "10:30"),
        ("GAP1", "Unlabelled gap", "10:30", "10:50"),
        ("P2", "Teaching", "10:50", "11:40"),
        ("P3", "Teaching", "11:40", "12:30"),
        ("GAP2", "Unlabelled gap", "12:30", "12:45"),
        ("P4", "Teaching", "12:45", "13:30"),
        ("B1", "Break", "13:30", "14:20"),
        ("P5", "Teaching", "14:20", "15:10"),
        ("P6", "Teaching", "15:10", "16:00"),
    ]
    for label, kind, start, end in rows:
        duration = (int(end[:2]) * 60 + int(end[3:])) - (int(start[:2]) * 60 + int(start[3:]))
        intervals.append(["CAL-Y4-01", "Monday", label, kind, start, end, start, end, duration, "Draft evidence"])

    occurrences = workbook.create_sheet("Occurrences")
    occurrences.append([
        "Occurrence ID", "Section", "Day", "Start", "Config end", "Grid positions", "Corrected minutes",
        "Raw activity", "Canonical subject", "Config code", "Printed component", "Printed room",
        "Header room(s)", "Room candidate", "Room evidence", "Approved room ID", "Legend references",
        "Faculty candidates (raw)", "Faculty basis", "Approved faculty IDs", "Status",
    ])
    occurrences.append(["sec1!C3", "SECTION-1", "Monday", "08:30", "11:40", 2, 170, "AI(N-313)", "AAI", "22CS959", "Unmarked", "N-313", None, "N-313", "Explicit cell", None, "sec1!B20", None, "Unmarked candidate", None, "Pending approval"])

    positions = workbook.create_sheet("All Grid Positions")
    positions.append([
        "Section", "Day", "Physical cell", "Source anchor", "Grid column", "Raw activity", "Canonical subject",
        "Config code", "Classification", "Start", "Original end", "Config end", "Original min", "Config min",
        "Explicit room", "Header room", "Candidate room", "Room basis",
    ])
    for cell, coordinate, start, end in [("C3", 1, "08:30", "10:30"), ("D3", 2, "10:50", "11:40")]:
        positions.append([
            "SECTION-1", "Monday", cell, "sec1!C3", coordinate, "AI(N-313)", "AAI", "22CS959",
            "Unmarked activity", start, end, end,
            (int(end[:2]) * 60 + int(end[3:])) - (int(start[:2]) * 60 + int(start[3:])),
            (int(end[:2]) * 60 + int(end[3:])) - (int(start[:2]) * 60 + int(start[3:])),
            "N-313", None, "N-313", "Explicit cell",
        ])

    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def _source_only_setup_report_bytes():
    workbook = openpyxl.load_workbook(io.BytesIO(_configuration_report_workbook_bytes()))
    workbook["Section Calendar"].title = "Sections"
    workbook["All Grid Positions"].title = "Grid Positions"
    workbook["Sections"].cell(2, 5, "Semester 1")
    occurrences = workbook["Occurrences"]
    occurrences.cell(1, 22, "Parsed candidate names")
    occurrences.cell(1, 23, "Local candidate keys")
    occurrences.cell(1, 24, "Candidate count")
    occurrences.cell(2, 15, "Unspecified / mixed header")
    occurrences.cell(2, 19, "Candidate A / Candidate B")
    occurrences.cell(2, 22, "Candidate A / Candidate B")
    occurrences.cell(2, 24, 2)
    for row in workbook["Grid Positions"].iter_rows(min_row=2):
        workbook["Grid Positions"].cell(row[16].row, 17, "N-313")
        workbook["Grid Positions"].cell(row[17].row, 18, "Header fallback (inferred)")

    for name, headers, row in [
        ("Subject Mapping", ["Canonical alias"], ["AAI"]),
        ("Observed Demand", ["Section", "Status"], ["SECTION-1", "Observed only"]),
        ("Component Demand", ["Section", "Status"], ["SECTION-1", "Observed only; pending approval"]),
        ("Faculty Legend", ["Legend ID", "Status"], ["sec1!B1", "Candidate only"]),
        ("Faculty Index", ["Exact parsed name", "Generated local candidate key"], ["Candidate A", "CSE4-FAC-0001"]),
        ("Faculty Mentions", ["Parsed name (candidate)", "Local candidate key"], ["Candidate A", "CSE4-FAC-0001"]),
        ("Rooms", ["Printed room ID", "Review status"], ["N-313", "Observed code only"]),
        ("Shared Rooms", ["Room candidate", "Approval requirement"], ["N-313", "Unapproved"]),
        ("Time Header Evidence", ["Section", "Grid col"], ["SECTION-1", 1]),
        ("Raw Cells", ["Section", "Original value (text)"], ["SECTION-1", "source"]),
        ("Merge Ranges", ["Section", "Merge range"], ["SECTION-1", "C3:D3"]),
    ]:
        sheet = workbook.create_sheet(name)
        sheet.append(headers)
        sheet.append(row)
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


def test_original_section_import_skips_weekday_label_and_expands_merged_sessions():
    workbook_bytes = _source_section_workbook_bytes()
    from tempfile import TemporaryDirectory
    from pathlib import Path

    with TemporaryDirectory(prefix="fourth-year-source-") as directory:
        path = Path(directory) / "source.xlsx"
        path.write_bytes(workbook_bytes)
        result = ExcelTimetableParser().parse_file(str(path))

    assert result.total_sections == 1
    assert result.total_slots == 5
    assert all(slot.subject_code != "Monday" for slot in result.raw_entries)
    assert sorted((slot.day, slot.period) for slot in result.raw_entries) == [
        ("MON", 1), ("MON", 2), ("MON", 4), ("TUE", 2), ("TUE", 3),
    ]
    spanning = [slot for slot in result.raw_entries if slot.teaching_session_id == "sec1!D4"]
    assert [(slot.period, slot.session_start_period, slot.session_span_periods) for slot in spanning] == [
        (2, 2, 2), (3, 2, 2),
    ]
    assert result.calendar_evidence is not None
    profile = result.calendar_evidence["profiles"][0]
    assert profile["working_days"] == ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    assert profile["break_windows"][0]["days"] == profile["working_days"]
    assert result.calendar_evidence["diagnostics"][0]["overlap_minutes"] == 5
    assert result.calendar_evidence["scope_status"] == "UNRESOLVED"


def test_structured_extraction_workbook_preserves_provenance_and_preview_only_scope():
    with __import__("tempfile").TemporaryDirectory(prefix="fourth-year-extract-") as directory:
        from pathlib import Path

        path = Path(directory) / "extraction.xlsx"
        path.write_bytes(_structured_extraction_workbook_bytes())
        result = ExcelTimetableParser().parse_file(str(path))

    assert result.total_sections == 1
    assert result.total_slots == 3
    assert [slot.period for slot in result.raw_entries if slot.subject_code == "BDA"] == [2, 3]
    assert all(slot.faculty_list == [] for slot in result.raw_entries)
    assert all(slot.room_candidate == "N-301" for slot in result.raw_entries if slot.subject_code == "BDA")
    evidence = result.calendar_evidence
    assert evidence is not None
    assert evidence["source_format"] == "STRUCTURED_EXTRACTION_WORKBOOK"
    assert evidence["academic_year_id"] is None
    assert evidence["shift_code"] is None
    assert evidence["profiles"][0]["break_windows"][0]["days"] == ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    assert evidence["diagnostics"][0]["overlap_minutes"] == 5


def test_structured_extraction_upload_exposes_evidence_without_claiming_calendar_import():
    response = TestClient(app).post(
        "/api/v1/import/excel",
        files={
            "file": (
                "fourth-year-extraction.xlsx",
                _structured_extraction_workbook_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 200, response.text
    calendar = response.json()["calendar_configuration"]
    assert calendar["status"] == "NOT_IMPORTED"
    assert calendar["preview_only"] is True
    assert calendar["scope_status"] == "UNRESOLVED"
    assert calendar["profiles"][0]["working_days"] == ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    assert calendar["diagnostics"][0]["overlap_minutes"] == 5


def test_configuration_report_upload_uses_corrected_dynamic_intervals_as_preview_only():
    response = TestClient(app).post(
        "/api/v1/import/excel",
        files={
            "file": (
                "fourth-year-configuration-report.xlsx",
                _configuration_report_workbook_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total_sections"] == 1
    assert payload["total_slots"] == 2
    assert payload["calendar_configuration"]["status"] == "NOT_IMPORTED"
    calendar = payload["calendar_configuration"]
    assert calendar["source_format"] == "FOURTH_YEAR_CONFIGURATION_REPORT"
    assert calendar["scope_status"] == "UNRESOLVED"
    assert calendar["academic_year_id"] is None
    assert calendar["shift_code"] is None
    profile = calendar["profiles"][0]
    assert profile["period_windows"][-1]["label"] == "P6"
    assert next(row for row in profile["period_windows"] if row["label"] == "P4")["end_time"] == "13:30"
    assert profile["break_windows"][0]["start_time"] == "13:30"
    assert [row["label"] for row in profile["other_windows"]] == ["GAP1", "GAP2"]
    assert calendar["diagnostics"] == []


def test_source_only_setup_report_keeps_candidates_unassigned_and_flags_grid_room_mismatch():
    with __import__("tempfile").TemporaryDirectory(prefix="cse4-source-only-") as directory:
        from pathlib import Path

        path = Path(directory) / "source-only.xlsx"
        path.write_bytes(_source_only_setup_report_bytes())
        parsed = ExcelTimetableParser().parse_file(str(path))

    assert parsed.calendar_evidence is not None
    assert parsed.calendar_evidence["source_format"] == "CSE_FOURTH_YEAR_SOURCE_ONLY_SETUP_REPORT"
    assert parsed.calendar_evidence["proposed_shift_code"] == "SHIFT-Y4-01"
    assert parsed.calendar_evidence["term"] == "Semester 1"
    assert parsed.calendar_evidence["source_data_status"]["grid_room_candidates_ignored"] == 2
    assert all(slot.room == "" and slot.room_candidate == "" for slot in parsed.raw_entries)
    assert all(slot.faculty_list == [] for slot in parsed.raw_entries)
    assert all(slot.faculty_candidates == ["Candidate A", "Candidate B"] for slot in parsed.raw_entries)


def test_source_only_setup_upload_exposes_pending_evidence_without_persisting():
    response = TestClient(app).post(
        "/api/v1/import/excel",
        files={
            "file": (
                "cse-fourth-year-source-only.xlsx",
                _source_only_setup_report_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 200, response.text
    payload = response.json()
    calendar = payload["calendar_configuration"]
    assert payload["total_sections"] == 1
    assert payload["total_slots"] == 2
    assert calendar["status"] == "NOT_IMPORTED"
    assert calendar["proposed_shift_code"] == "SHIFT-Y4-01"
    assert calendar["source_data_status"]["occurrences"] == 1
    assert calendar["source_data_status"]["grid_room_candidates_ignored"] == 2
    assert payload["faculty_candidates_report"][0]["candidate_only"] is True
    assert payload["faculty_report"] == []


@pytest.mark.no_db
@pytest.mark.parametrize(
    "generated_values",
    [False, {"cse4_approval_review": False}, {"cse4_approval_review": {"history": "bad"}}],
)
def test_cse4_review_readback_rejects_malformed_persisted_json(generated_values):
    from types import SimpleNamespace

    from app.services.college_workbook_import_service import CollegeWorkbookImportService

    record = SimpleNamespace(
        id=1,
        batch_id=2,
        worksheet="Faculty",
        source_row=3,
        record_key="faculty:3",
        payload={},
        generated_values=generated_values,
    )

    with pytest.raises(HTTPException) as error:
        CollegeWorkbookImportService._cse4_review_record(record)

    assert error.value.status_code == 409

