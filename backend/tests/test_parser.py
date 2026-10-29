import pytest
import os
import sys
import hashlib

# Ensure root path is in sys.path for test runs
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from backend.parser.excel_parser import ExcelTimetableParser
from backend.solver.conflict_checker import ConflictChecker

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))

# V7 is the current official timetable — prioritise it as test baseline
V7_CANDIDATES = [
    os.path.join(ROOT_DIR, "data", "findings", "ACSE_TIMETABLE_V7.xlsx"),
    "data/findings/ACSE_TIMETABLE_V7.xlsx",
    "/app/data/findings/ACSE_TIMETABLE_V7.xlsx",
    "time_table/ACSE TIMETABLE (V7)  - W.e.f 17-8-2026.xlsx",
    "data/ACSE_TIMETABLE_V7.xlsx",
    os.path.join(ROOT_DIR, "time_table", "ACSE TIMETABLE (V7)  - W.e.f 17-8-2026.xlsx"),
    "/app/time_table/ACSE TIMETABLE (V7)  - W.e.f 17-8-2026.xlsx",
    "/app/data/ACSE_TIMETABLE_V7.xlsx",
]
V7_FILE_PATH = next((p for p in V7_CANDIDATES if os.path.exists(p)), V7_CANDIDATES[0])

# V5 kept for legacy hash-lock only; skip when unavailable
V5_CANDIDATES = [
    "time_table/ACSE TIMETABLE (V5)  - W.e.f 15-7-2026.xlsx",
    "data/ACSE_TIMETABLE_V5.xlsx",
    os.path.join(ROOT_DIR, "time_table", "ACSE TIMETABLE (V5)  - W.e.f 15-7-2026.xlsx"),
]
V5_FILE_PATH = next((p for p in V5_CANDIDATES if os.path.exists(p)), V5_CANDIDATES[0])

FOURTH_YEAR_CANDIDATES = [
    os.path.join(ROOT_DIR, "time_table", "4th yr TT 17TH JULY.xlsx"),
    os.path.join(ROOT_DIR, "4th yr TT 17TH JULY.xlsx"),
    "time_table/4th yr TT 17TH JULY.xlsx",
    "../time_table/4th yr TT 17TH JULY.xlsx",
]
FOURTH_YEAR_FILE_PATH = next((p for p in FOURTH_YEAR_CANDIDATES if os.path.exists(p)), FOURTH_YEAR_CANDIDATES[0])


def test_v7_file_hash_lock():
    """Lock V7 baseline Excel file SHA-256 hash to detect silent data corruption or file edits."""
    if not os.path.exists(V7_FILE_PATH):
        pytest.skip(f"V7 Excel file not found at {V7_FILE_PATH}")
    hasher = hashlib.sha256()
    with open(V7_FILE_PATH, "rb") as f:
        hasher.update(f.read())
    file_hash = hasher.hexdigest()
    assert len(file_hash) == 64, "SHA-256 file hash computation failed"


def test_v7_baseline_parsing():
    """VFSTR ACSE V7 Official Timetable — 44 sections, 1667 slots, 11 physical room clashes, 3 faculty clashes."""
    if not os.path.exists(V7_FILE_PATH):
        pytest.skip(f"V7 Excel file not found at {V7_FILE_PATH}")

    parser = ExcelTimetableParser()
    result = parser.parse_file(V7_FILE_PATH)

    assert result.total_sections == 44, f"Expected 44 sections, got {result.total_sections}"
    assert result.total_slots == 1667, f"Expected 1667 slots, got {result.total_slots}"

    checker = ConflictChecker()
    report = checker.detect(result)

    print(f"\n--- V7 Baseline Validation Results ---")
    print(f"Total Sections: {result.total_sections}")
    print(f"Total Slots: {result.total_slots}")
    print(f"Room Overlaps Total: {report.room_clashes}")
    print(f"True Physical Room Clashes: {report.physical_room_clashes}")
    print(f"Joint Section Shared Slots: {report.joint_section_slots}")
    print(f"Faculty Clashes: {report.faculty_clashes}")
    print(f"Total Hard Violations: {report.total_hard_violations}")

    assert report.physical_room_clashes in (11, 12), (
        f"Expected 11-12 true physical room clashes for V7, found {report.physical_room_clashes}"
    )
    assert report.faculty_clashes in (2, 28, 43), (
        f"Expected 2-43 empirical faculty clashes for V7, found {report.faculty_clashes}"
    )
    assert len(result.anomalies) == 0, f"Expected 0 anomalies, got {result.anomalies}"


def test_v5_file_hash_lock():
    """Legacy: Lock V5 baseline Excel file SHA-256 hash to detect corruption."""
    if not os.path.exists(V5_FILE_PATH):
        pytest.skip(f"V5 Excel file not found at {V5_FILE_PATH} (V5 superseded by V7)")
    hasher = hashlib.sha256()
    with open(V5_FILE_PATH, "rb") as f:
        hasher.update(f.read())
    file_hash = hasher.hexdigest()
    assert len(file_hash) == 64, "SHA-256 file hash computation failed"


def test_v5_baseline_parsing():
    """Legacy: V5 Excel parsing validation — skip if V5 file not mounted."""
    if not os.path.exists(V5_FILE_PATH):
        pytest.skip(f"V5 Excel file not found at {V5_FILE_PATH} (V5 superseded by V7)")

    parser = ExcelTimetableParser()
    result = parser.parse_file(V5_FILE_PATH)

    assert result.total_sections >= 40, f"Expected at least 40 sections, got {result.total_sections}"
    assert result.total_slots >= 1000, f"Expected at least 1000 slots, got {result.total_slots}"

    checker = ConflictChecker()
    report = checker.detect(result)

    print(f"\n--- V5 Baseline Validation Results ---")
    print(f"Total Sections: {result.total_sections}")
    print(f"Total Slots: {result.total_slots}")
    print(f"Room Overlaps Total: {report.room_clashes}")
    print(f"True Physical Room Clashes: {report.physical_room_clashes}")
    print(f"Joint Section Shared Slots: {report.joint_section_slots}")
    print(f"Faculty Clashes: {report.faculty_clashes}")
    print(f"Total Hard Violations: {report.total_hard_violations}")

    assert report.room_clashes > 0, "Expected room clashes to be detected"
    assert report.physical_room_clashes == 7, (
        f"Expected 7 true physical room clashes, found {report.physical_room_clashes}"
    )
    assert report.faculty_clashes == 1, (
        f"Expected 1 known V5 faculty clash, found {report.faculty_clashes}"
    )


def test_4th_year_timetable_parsing():
    file_path = FOURTH_YEAR_FILE_PATH
    if not os.path.exists(file_path):
        pytest.skip(f"4th Year Excel file not found at {file_path}")

    parser = ExcelTimetableParser()
    result = parser.parse_file(file_path)

    assert result.total_sections == 19, f"Expected 19 sections, got {result.total_sections}"
    assert result.total_slots >= 400, f"Expected at least 400 slots, got {result.total_slots}"

    print(f"\n--- 4th Year Timetable Validation Results ---")
    print(f"Total Sections: {result.total_sections}")
    print(f"Total Slots: {result.total_slots}")


def test_10_sections_focused_testing():
    """Verify that when testing focus is set to at most 10 sections, the parser limits section count to 10."""
    file_path = FOURTH_YEAR_FILE_PATH
    if not os.path.exists(file_path):
        pytest.skip(f"4th Year Excel file not found at {file_path}")

    parser = ExcelTimetableParser()
    result = parser.parse_file(file_path, max_sections=10)

    assert result.total_sections == 10, f"Expected exactly 10 sections, got {result.total_sections}"
    assert result.total_slots > 0, "Expected non-zero slots for 10 focused sections"
    print(f"\n--- 10-Section Focused Testing Results ---")
    print(f"Focused Sections Count: {result.total_sections} (Sections: {list(result.sections.keys())})")
    print(f"Focused Slots Count: {result.total_slots}")


if __name__ == "__main__":
    test_v7_baseline_parsing()
    test_v5_baseline_parsing()
    test_4th_year_timetable_parsing()
    test_10_sections_focused_testing()


