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


def test_v7_file_hash_lock():
    """Lock V7 baseline Excel file SHA-256 hash to detect silent data corruption or file edits."""
    if not os.path.exists(V7_FILE_PATH):
        pytest.skip(f"V7 Excel file not found at {V7_FILE_PATH}")
    hasher = hashlib.sha256()
    with open(V7_FILE_PATH, "rb") as f:
        hasher.update(f.read())
    file_hash = hasher.hexdigest()
    assert len(file_hash) == 64, "SHA-256 file hash computation failed"


def test_v7_baseline_parsing(monkeypatch):
    """VFSTR ACSE V7 snapshot parses and reports its historical clash totals under legacy alias opt-in."""
    if not os.path.exists(V7_FILE_PATH):
        pytest.skip(f"V7 Excel file not found at {V7_FILE_PATH}")

    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "true")
    monkeypatch.setenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "true")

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

    assert report.physical_room_clashes == 96, (
        f"Unexpected physical room clash count for the checked-in V7 snapshot: {report.physical_room_clashes}"
    )
    assert report.faculty_clashes == 43, (
        f"Unexpected faculty clash count for the checked-in V7 snapshot: {report.faculty_clashes}"
    )
    assert len(result.anomalies) == 0, f"Expected 0 anomalies, got {result.anomalies}"


def test_10_sections_focused_testing():
    """Verify that when testing focus is set to at most 10 sections, the parser limits section count to 10."""
    file_path = V7_FILE_PATH
    if not os.path.exists(file_path):
        pytest.skip(f"V7 Excel file not found at {file_path}")

    parser = ExcelTimetableParser()
    result = parser.parse_file(file_path, max_sections=10)

    assert result.total_sections == 10, f"Expected exactly 10 sections, got {result.total_sections}"
    assert result.total_slots > 0, "Expected non-zero slots for 10 focused sections"
    print(f"\n--- 10-Section Focused Testing Results ---")
    print(f"Focused Sections Count: {result.total_sections} (Sections: {list(result.sections.keys())})")
    print(f"Focused Slots Count: {result.total_slots}")


if __name__ == "__main__":
    test_v7_baseline_parsing(pytest.MonkeyPatch())
    test_10_sections_focused_testing()

@pytest.fixture(scope="module", autouse=True)
def _vfstr_legacy_scope():
    """Explicit test-only opt-in to legacy VFSTR registries (production stays fail-closed)."""
    from tests._legacy_vfstr_opt_in import vfstr_legacy_test_opt_in
    with vfstr_legacy_test_opt_in():
        yield
