"""Test P14 Export Engine Fidelity, Bug B-01, Bug B-14 & RFC 5545 Line Folding.

Verifies:
1. Bug B-01: 2-period lab blocks merge horizontally and do NOT duplicate text into
   continuation cells, even when room is None/empty (roomless draft mode).
2. Bug B-14: LIBRARY slots display 'LIBRARY' with zero room code or newline.
3. RFC 5545: All generated .ics lines fold at <= 75 octets.
"""
import io
import openpyxl
import pytest

from parser.excel_exporter import ExcelTimetableExporter
from app.services.calendar_exception_contract import fold_content_line
from app.services.calendar_sync_service import CalendarSyncService


def test_span_metadata_does_not_hide_different_following_class():
    slots = [
        {"section": "A", "day": "MON", "period": 3, "subject": "AI(P)", "entry_type": "P", "span_periods": 2},
        {"section": "A", "day": "MON", "period": 4, "subject": "DATABASE", "entry_type": "L"},
    ]
    book = openpyxl.load_workbook(io.BytesIO(ExcelTimetableExporter().export_timetable({"sections": [{"name": "A"}], "slots": slots})))
    ws = book.active
    assert ws is not None
    monday = next(row for row in range(1, 40) if str(ws.cell(row=row, column=1).value or "").strip().upper() == "MON")
    assert "AI(P)" in str(ws.cell(row=monday, column=5).value)
    assert "DATABASE" in str(ws.cell(row=monday, column=6).value)


def test_unpaired_period_row_does_not_invent_continuation():
    slots = [{"section": "A", "day": "MON", "period": 3, "subject": "AI(P)", "entry_type": "P", "span_periods": 2}]
    book = openpyxl.load_workbook(io.BytesIO(ExcelTimetableExporter().export_timetable({"sections": [{"name": "A"}], "slots": slots})))
    ws = book.active
    assert ws is not None
    monday = next(row for row in range(1, 40) if str(ws.cell(row=row, column=1).value or "").strip().upper() == "MON")
    assert not any(ws.cell(row=monday, column=6).coordinate in merged for merged in ws.merged_cells.ranges)


def test_excel_export_roomless_lab_span_merging_b01_fix():
    """Verify Bug B-01 fix: 2-period lab in roomless mode merges across periods and does not duplicate text."""
    exporter = ExcelTimetableExporter()

    # Create mock timetable data for II AIML-A with roomless entries
    # Tuesday P1+P2 is AI(P) lab with room="" / None
    slots = [
        # Monday theory
        {"section": "II AIML-A", "day": "MON", "period": 1, "subject": "DS", "room": "", "entry_type": "L"},
        {"section": "II AIML-A", "day": "MON", "period": 2, "subject": "DBMS", "room": "", "entry_type": "L"},
        # Tuesday 2-period lab: AI(P) in P1 and P2 with empty room
        {"section": "II AIML-A", "day": "TUE", "period": 1, "subject": "AI(P)", "room": "", "entry_type": "P", "span_periods": 2},
        {"section": "II AIML-A", "day": "TUE", "period": 2, "subject": "AI(P)", "room": "", "entry_type": "P", "span_periods": 2},
        # Friday LIBRARY slot
        {"section": "II AIML-A", "day": "FRI", "period": 4, "subject": "LIBRARY", "room": "", "entry_type": "L"},
    ]

    data = {
        "sections": [{"name": "II AIML-A"}],
        "slots": slots,
    }

    excel_bytes = exporter.export_timetable(data)
    assert len(excel_bytes) > 0

    # Load workbook and inspect the sheet
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes))
    ws = wb.active
    assert ws is not None
    assert ws is not None

    # Find the row for TUE and FRI
    tue_row = None
    fri_row = None
    for r in range(1, 40):
        val = str(ws.cell(row=r, column=1).value or "").strip().upper()
        if val == "TUE":
            tue_row = r
        elif val == "FRI":
            fri_row = r

    assert tue_row is not None, "TUE row must exist in sheet"
    assert fri_row is not None, "FRI row must exist in sheet"

    # Tuesday: P1 is column 2 (B), P2 is column 3 (C)
    p1_cell = ws.cell(row=tue_row, column=2)
    p2_cell = ws.cell(row=tue_row, column=3)

    # P1 must contain the lab name
    assert "AI(P)" in str(p1_cell.value)
    # P2 must NOT duplicate AI(P) text (continuation cell remains empty in merged range)
    # Under openpyxl, merged secondary cells have value None or empty string
    assert p2_cell.value is None or str(p2_cell.value).strip() == ""

    # Verify that cells (tue_row, col 2) and (tue_row, col 3) are merged in ws.merged_cells
    merged_ranges = [str(rng) for rng in ws.merged_cells.ranges]
    expected_merged = f"B{tue_row}:C{tue_row}"
    assert any(expected_merged in rng for rng in merged_ranges), f"Expected {expected_merged} to be in {merged_ranges}"


def test_excel_export_library_slot_b14_fix():
    """Verify Bug B-14 fix: LIBRARY slots display 'LIBRARY' with zero room code or newline."""
    exporter = ExcelTimetableExporter()

    slots = [
        {"section": "II AIML-A", "day": "FRI", "period": 4, "subject": "LIBRARY", "room": "604", "entry_type": "L"},
    ]

    data = {
        "sections": [{"name": "II AIML-A"}],
        "slots": slots,
    }

    excel_bytes = exporter.export_timetable(data)
    wb = openpyxl.load_workbook(io.BytesIO(excel_bytes))
    ws = wb.active
    assert ws is not None

    fri_row = None
    for r in range(1, 40):
        if str(ws.cell(row=r, column=1).value or "").strip().upper() == "FRI":
            fri_row = r
            break

    assert fri_row is not None
    # Period 4 is column 6
    cell_p4 = ws.cell(row=fri_row, column=6)
    assert cell_p4.value == "LIBRARY"
    assert "604" not in str(cell_p4.value)
    assert "\n" not in str(cell_p4.value)


def test_rfc5545_line_folding_compliance():
    """Verify that fold_content_line and CalendarSyncService enforce <= 75 octets per line."""
    # Test folding a very long content line
    long_desc = "DESCRIPTION:This is an extremely long timetable event description meant to test strict compliance with RFC 5545 Section 3.1 line folding rules which require lines to not exceed 75 octets"
    folded = fold_content_line(long_desc)

    lines = folded.split("\r\n")
    assert len(lines) > 1
    for line in lines:
        assert len(line.encode("utf-8")) <= 75
        if line != lines[0]:
            assert line.startswith(" ") or line.startswith("\t")

    # Verify that single occurrence exception ical generator folds all lines
    sample_ical = CalendarSyncService.generate_exception_ical(
        event_uid="test-event-1234567890@timetable.vfstr.ac.in",
        occurrence_date="2026-11-18",
        period=3,
        sequence=3,
        timezone_name="Asia/Kolkata",
        subject="Advanced Computer Science & Engineering - Special Distributed Cloud Computing Lecture Session",
        section="II Year Computer Science & Engineering Special Cohort Alpha Prime",
        new_room="Special High Density Computing Lab 14 New Block",
        new_faculty="Dr. Venkata Ramana Krishna Murthy Senior Professor of Computer Engineering",
    )

    ical_physical_lines = sample_ical.split("\r\n")[:-1]
    assert len(ical_physical_lines) > 5
    for line in ical_physical_lines:
        assert len(line.encode("utf-8")) <= 75, f"Line exceeds 75 octets: {line}"
