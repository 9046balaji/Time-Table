import pytest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from backend.main import app
from backend.parser.excel_parser import ExcelTimetableParser
from backend.solver.conflict_checker import ConflictChecker

client = TestClient(app)
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
V7_CANDIDATES = [
    os.path.join(ROOT_DIR, "data", "ACSE_TIMETABLE_V7.xlsx"),
    "data/ACSE_TIMETABLE_V7.xlsx",
    "/app/ACSE_TIMETABLE_V7.xlsx",
    "time_table/ACSE_TIMETABLE_V7.xlsx",
]
V7_FILE_PATH = next((p for p in V7_CANDIDATES if os.path.exists(p)), V7_CANDIDATES[0])


def test_import_excel_api():
    if not os.path.exists(V7_FILE_PATH):
        pytest.skip(f"V7 file missing at {V7_FILE_PATH}")

    with open(V7_FILE_PATH, "rb") as f:
        response = client.post(
            "/api/v1/import/excel",
            files={"file": ("ACSE_TIMETABLE_V7.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
        )

    assert response.status_code == 200, f"Import endpoint failed: {response.text}"
    data = response.json()

    print("\n--- Import Excel API Response ---")
    print("Filename:", data["filename"])
    print("Total Sections:", data["total_sections"])
    print("Total Slots:", data["total_slots"])
    print("Hard Violations:", data["hard_violations"])
    print("Room Clashes:", data["room_clashes"])
    print("Faculty Clashes:", data["faculty_clashes"])

    # This checks API/parser parity for the available V7 fixture. Independent
    # snapshot clash expectations remain in test_parser.py.
    expected = ExcelTimetableParser().parse_file(V7_FILE_PATH)
    report = ConflictChecker().detect(expected)
    assert data["total_sections"] == expected.total_sections == 44
    assert data["total_slots"] == expected.total_slots == 1667
    assert data["hard_violations"] == report.total_hard_violations
    assert data["physical_room_clashes"] == report.physical_room_clashes
    assert data["faculty_clashes"] == report.faculty_clashes
    assert data["joint_section_slots"] == report.joint_section_slots
    violations = [d for d in data["clash_details"] if d.get("is_violation", True)]
    assert len(violations) == data["hard_violations"]


if __name__ == "__main__":
    test_import_excel_api()
