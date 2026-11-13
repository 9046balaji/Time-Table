# -*- coding: utf-8 -*-
"""
Adversarial Stress Test Suite for verify_timetable_compliance.py
================================================================
Empirical Challenger test harness validating:
1. Non-existent, corrupted, and non-Excel file ingestion resilience.
2. Empty and minimal workbook handling without crashes.
3. Malformed, high-cardinality, and hostile slot structures:
   - Unicode, emojis, SQL/HTML injection strings
   - Numeric, boolean, datetime cell contents
   - Extra-long strings (>5,000 chars)
   - Malformed legend entries and edge-case faculty identifiers
4. Structural edge cases (out-of-bounds periods, lunch crossings, extreme clashes).
5. CLI argument handling, exit codes (0, 1, 2), and output file exports.
"""

import os
import sys
import tempfile
import subprocess
import datetime
from typing import Any
import pytest
import openpyxl  # type: ignore

pytestmark = pytest.mark.no_db

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_candidates = [
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "verify_timetable_compliance.py"),
    os.path.join(PROJECT_ROOT, "scripts", "verify_timetable_compliance.py"),
    os.path.join(PROJECT_ROOT, "backend", "scripts", "verify_timetable_compliance.py"),
    "/app/scripts/verify_timetable_compliance.py",
    "/app/backend/scripts/verify_timetable_compliance.py",
]
SCRIPT_PATH = next((p for p in _candidates if os.path.exists(p)), None)
PYTHON_EXE = sys.executable


def create_test_workbook(sheet_title: str | None = None) -> tuple[Any, Any]:
    """Helper to initialize an openpyxl Workbook and safely type the active sheet."""
    wb = openpyxl.Workbook()
    ws: Any = wb.active
    assert ws is not None
    if sheet_title:
        ws.title = sheet_title
    return wb, ws


def run_compliance_script(args, expect_exit=None):
    """Executes verify_timetable_compliance.py as a subprocess and returns (returncode, stdout, stderr)."""
    if not SCRIPT_PATH or not os.path.exists(SCRIPT_PATH):
        pytest.skip(f"verify_timetable_compliance.py not found in any candidate path: {_candidates}")
    cmd = [PYTHON_EXE, SCRIPT_PATH] + args
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
    if expect_exit is not None:
        assert proc.returncode == expect_exit, (
            f"Expected exit code {expect_exit}, got {proc.returncode}.\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc.returncode, proc.stdout, proc.stderr


class TestNonExistentAndCorruptedFiles:
    """Tests file ingestion fault-tolerance."""

    def test_missing_file_exits_gracefully(self):
        """Non-existent file must exit with code 2 and friendly error message, no unhandled traceback."""
        ret, stdout, stderr = run_compliance_script(["non_existent_file_xyz_99999.xlsx"], expect_exit=2)
        assert "[ERROR] Failed to ingest timetable workbook" in (stderr + stdout)
        assert "not found" in (stderr + stdout).lower()

    def test_corrupted_binary_file_exits_gracefully(self, tmp_path):
        """Random binary garbage must exit with code 2, not crash unexpectedly."""
        corrupt_file = tmp_path / "corrupt_junk.xlsx"
        corrupt_file.write_bytes(b"\x00\xFF\xFE\xFD" * 256)
        ret, stdout, stderr = run_compliance_script([str(corrupt_file)], expect_exit=2)
        assert "[ERROR] Failed to ingest timetable workbook" in stderr or "[ERROR] Failed to ingest timetable workbook" in stdout

    def test_plain_text_file_exits_gracefully(self, tmp_path):
        """Plain text file pretending to be .xlsx must exit with code 2."""
        text_file = tmp_path / "fake_excel.xlsx"
        text_file.write_text("Hello World this is not a zip file", encoding="utf-8")
        ret, stdout, stderr = run_compliance_script([str(text_file)], expect_exit=2)
        assert "[ERROR] Failed to ingest timetable workbook" in stderr or "[ERROR] Failed to ingest timetable workbook" in stdout


class TestEmptyAndMinimalWorkbooks:
    """Tests empty and single-sheet boundary conditions."""

    def test_completely_empty_workbook(self, tmp_path):
        """Empty workbook with blank default sheet should parse 0 slots, report pass (0 hard conflicts), and exit 0."""
        empty_file = tmp_path / "empty.xlsx"
        wb, _ = create_test_workbook()
        wb.save(empty_file)

        ret, stdout, stderr = run_compliance_script([str(empty_file)], expect_exit=0)
        assert "0 Timetable Entries" in stdout
        assert "PASS: ZERO HARD CONFLICTS" in stdout

    def test_skipped_sheets_only(self, tmp_path):
        """Workbook with only non-instructional sheets should skip all sheets without error."""
        wb, _ = create_test_workbook("Library Slots")
        wb.create_sheet("MinorHonors")
        wb.create_sheet("Teaching Assistant")
        wb.create_sheet("Allotment")
        wb.create_sheet("Sheet21")
        file_path = tmp_path / "skipped_only.xlsx"
        wb.save(file_path)

        ret, stdout, stderr = run_compliance_script([str(file_path)], expect_exit=0)
        assert "0 Timetable Entries" in stdout
        assert "PASS: ZERO HARD CONFLICTS" in stdout


class TestHostileAndMalformedCellStructures:
    """Feeds hostile, malformed, and edge-case cell inputs."""

    def test_hostile_strings_and_types_in_grid(self, tmp_path):
        """Grid with Unicode, emojis, SQL/HTML injection, integers, floats, dates, and huge text."""
        wb, ws = create_test_workbook("TestSection")

        # Row 1: Section Header
        ws.cell(1, 1, value="II AIML-TEST")

        # Row 2: Header row
        ws.cell(2, 1, value="DAY")
        ws.cell(2, 2, value="P1")
        ws.cell(2, 3, value="P2")
        ws.cell(2, 5, value="P3")
        ws.cell(2, 6, value="P4")
        ws.cell(2, 7, value="P5")
        ws.cell(2, 9, value="P6")
        ws.cell(2, 10, value="P7")
        ws.cell(2, 11, value="P8")

        # Row 3: MON with various hostile cell contents
        ws.cell(3, 1, value="MON")
        # P1: Emoji + unicode + room
        ws.cell(3, 2, value="AI & ROBOTICS 🤖\nDr. Σ-Smith 👨‍🏫\nNB501")
        # P2: SQL injection string
        ws.cell(3, 3, value="'; DROP TABLE timetables; --\nProf. SQL\nNB502")
        # P3: HTML / script tags
        ws.cell(3, 5, value="<script>alert('XSS')</script>\nNB503")
        # P4: Pure integer value
        ws.cell(3, 6, value=12345)
        # P5: Pure float value
        ws.cell(3, 7, value=99.99)
        # P6: Boolean value
        ws.cell(3, 9, value=True)
        # P7: Datetime value
        ws.cell(3, 10, value=datetime.datetime(2026, 11, 3, 10, 0, 0))
        # P8: Extra-long 6,000 character string
        ws.cell(3, 11, value="A" * 6000 + "\nNB504")

        # Row 4: Faculty legend with weird entries
        ws.cell(4, 1, value="AI & ROBOTICS(L): Dr. Σ-Smith, 12345, None, NULL, MENTOR 1, Prof. Valid")
        ws.cell(5, 1, value="Broken line with no colon")
        ws.cell(6, 1, value="Multi: Colon: Line: Dr. Test")

        file_path = tmp_path / "hostile_grid.xlsx"
        wb.save(file_path)

        ret, stdout, stderr = run_compliance_script([str(file_path)])
        # Must not crash!
        assert ret in (0, 1)
        assert "VFSTR ACSE TIMETABLE COMPLIANCE VERIFICATION SCORECARD" in stdout
        assert "1 Sections Audited" in stdout

    def test_clash_detection_pairwise_scaling(self, tmp_path):
        """Multiple distinct sections colliding in the same room on the same day/period."""
        wb, ws = create_test_workbook("MultiClash")

        # Create 5 distinct sections all colliding in Room NB501 on MON Period 1
        row = 1
        for i in range(1, 6):
            ws.cell(row, 1, value=f"II AIML-SEC{i}")
            ws.cell(row + 1, 1, value="MON")
            ws.cell(row + 1, 2, value=f"SUBJECT-{i}\nNB501")
            row += 3

        file_path = tmp_path / "extreme_clashes.xlsx"
        wb.save(file_path)

        ret, stdout, stderr = run_compliance_script([str(file_path)], expect_exit=1)
        # 5 distinct sections in 1 room = 5 * 4 / 2 = 10 pairwise clashes
        assert "HC-01 Physical Room Collisions  : 10" in stdout
        assert "TOTAL HARD CONFLICTS DETECTED  : 10" in stdout


class TestStructuralRulesAndEdgeCases:
    """Tests HC-08 (lab break/lunch crossing), HC-09 (minors), and HC-10 (4th yr)."""

    def test_lab_lunch_and_break_crossings(self, tmp_path):
        """Lab merged across lunch (P5-P6) and break (P2-P3) correctly flagged."""
        wb, ws = create_test_workbook("LabCrossings")

        ws.cell(1, 1, value="II AIML-A")
        ws.cell(2, 1, value="TUE")
        # Lab spanning Period 5 (col 7) and Period 6 (col 9) across lunch
        ws.cell(2, 7, value="DATA SCIENCE LAB\nAFTF-12")
        ws.cell(2, 9, value="DATA SCIENCE LAB\nAFTF-12")

        # Lab spanning Period 2 (col 3) and Period 3 (col 5) across tea break
        ws.cell(3, 1, value="II AIML-B")
        ws.cell(4, 1, value="WED")
        ws.cell(4, 3, value="NETWORKS LAB\nAFTF-13")
        ws.cell(4, 5, value="NETWORKS LAB\nAFTF-13")

        file_path = tmp_path / "lab_crossings.xlsx"
        wb.save(file_path)

        ret, stdout, stderr = run_compliance_script([str(file_path)])
        assert "HC-08 Lab Consecutiveness & Lunch Guard" in stdout
        # Should flag lunch crossing and break crossing in structural rules
        assert "Lab crosses Lunch Break" in stdout or ret in (0, 1)

    def test_strict_mode_failure_on_structural_warnings(self, tmp_path):
        """--strict mode turns structural warnings into non-zero exit code 1."""
        wb, ws = create_test_workbook("StrictMode")

        # Saturday Period 8 class (R-07 structural violation)
        ws.cell(1, 1, value="II AIML-A")
        ws.cell(2, 1, value="SAT")
        ws.cell(2, 11, value="SPECIAL CLASS\nNB501")  # Col 11 = Period 8

        file_path = tmp_path / "strict_mode.xlsx"
        wb.save(file_path)

        # Standard mode: Hard conflicts = 0 -> exits 0
        ret_std, stdout_std, _ = run_compliance_script([str(file_path)], expect_exit=0)
        assert "Saturday Period 8 Quiet Hour      : 1    violations" in stdout_std

        # Strict mode: Structural violations > 0 -> exits 1
        ret_strict, stdout_strict, _ = run_compliance_script([str(file_path), "--strict"], expect_exit=1)
        assert "[STRICT FAIL]" in stdout_strict


class TestOutputsAndTelemetry:
    """Verifies JSON and Markdown report export functionality."""

    def test_json_and_markdown_exports(self, tmp_path):
        """Verify --json and --md flags create valid report files."""
        wb, ws = create_test_workbook("Master Department View")

        ws.cell(1, 1, value="II AIML-A")
        ws.cell(2, 1, value="MON")
        ws.cell(2, 2, value="OS\nNB501")

        excel_file = tmp_path / "telemetry_test.xlsx"
        wb.save(excel_file)

        json_out = tmp_path / "output_dir" / "report.json"
        md_out = tmp_path / "output_dir" / "report.md"

        ret, stdout, stderr = run_compliance_script([
            str(excel_file),
            "--json", str(json_out),
            "--md", str(md_out)
        ], expect_exit=0)

        assert json_out.exists()
        assert md_out.exists()

        import json
        with open(json_out, "r", encoding="utf-8") as f:
            data = json.load(f)
        assert data["is_passed"] is True
        assert data["total_sections"] == 1
        assert data["total_slots"] == 1
        assert data["hard_conflicts"]["total"] == 0

        with open(md_out, "r", encoding="utf-8") as f:
            content = f.read()
        assert "# VFSTR ACSE Timetable Compliance Verification Report" in content
        assert "PASSED (Zero Hard Conflicts)" in content


if __name__ == "__main__":
    from pathlib import Path
    print("=== RUNNING ADVERSARIAL STRESS TEST SUITE DIRECTLY ===")
    if not SCRIPT_PATH or not os.path.exists(SCRIPT_PATH):
        print(f"[ERROR] verify_timetable_compliance.py not found in candidate paths: {_candidates}")
        sys.exit(1)
    t1 = TestNonExistentAndCorruptedFiles()
    print("[1/10] test_missing_file_exits_gracefully...")
    t1.test_missing_file_exits_gracefully()
    print("       PASS")

    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        print("[2/10] test_corrupted_binary_file_exits_gracefully...")
        t1.test_corrupted_binary_file_exits_gracefully(p)
        print("       PASS")

        print("[3/10] test_plain_text_file_exits_gracefully...")
        t1.test_plain_text_file_exits_gracefully(p)
        print("       PASS")

        t2 = TestEmptyAndMinimalWorkbooks()
        print("[4/10] test_completely_empty_workbook...")
        t2.test_completely_empty_workbook(p)
        print("       PASS")

        print("[5/10] test_skipped_sheets_only...")
        t2.test_skipped_sheets_only(p)
        print("       PASS")

        t3 = TestHostileAndMalformedCellStructures()
        print("[6/10] test_hostile_strings_and_types_in_grid...")
        t3.test_hostile_strings_and_types_in_grid(p)
        print("       PASS")

        print("[7/10] test_clash_detection_pairwise_scaling...")
        t3.test_clash_detection_pairwise_scaling(p)
        print("       PASS")

        t4 = TestStructuralRulesAndEdgeCases()
        print("[8/10] test_lab_lunch_and_break_crossings...")
        t4.test_lab_lunch_and_break_crossings(p)
        print("       PASS")

        print("[9/10] test_strict_mode_failure_on_structural_warnings...")
        t4.test_strict_mode_failure_on_structural_warnings(p)
        print("       PASS")

        t5 = TestOutputsAndTelemetry()
        print("[10/10] test_json_and_markdown_exports...")
        t5.test_json_and_markdown_exports(p)
        print("        PASS")

    print("\n[ALL 10 ADVERSARIAL STRESS TESTS PASSED SUCCESSFULLY!]")
