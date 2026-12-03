import pytest
import os
import sys
from io import BytesIO
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from backend.main import app
from backend.parser.excel_parser import ExcelTimetableParser
from backend.solver.conflict_checker import ConflictChecker
from app.api.v1.import_excel import (
    _read_upload_content,
    _validate_excel_container_header,
    _validated_excel_extension,
)
from fastapi import HTTPException
from fastapi import UploadFile

client = TestClient(app)
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
V7_CANDIDATES = [
    os.path.join(ROOT_DIR, "data", "ACSE_TIMETABLE_V7.xlsx"),
    "data/ACSE_TIMETABLE_V7.xlsx",
    "/app/ACSE_TIMETABLE_V7.xlsx",
    "time_table/ACSE_TIMETABLE_V7.xlsx",
]
V7_FILE_PATH = next((p for p in V7_CANDIDATES if os.path.exists(p)), V7_CANDIDATES[0])
APPROVAL_MAPPINGS_PATH = Path(ROOT_DIR) / "CSE4_Source_Based_Approval_Mappings.xlsx"


@pytest.mark.asyncio
async def test_import_upload_reads_only_one_byte_past_configured_limit():
    class BoundedUpload:
        def __init__(self, content):
            self.content = content
            self.read_limit = None

        async def read(self, size=-1):
            self.read_limit = size
            return self.content[:size] if size >= 0 else self.content

    upload = BoundedUpload(b"x" * 1024)

    content = await _read_upload_content(upload, 32)

    assert upload.read_limit == 33
    assert len(content) == 33


def test_import_rejects_legacy_xls_before_parser_dispatch():
    assert _validated_excel_extension("table.XLSX") == ".xlsx"
    with pytest.raises(HTTPException) as error:
        _validated_excel_extension("legacy.xls")
    assert error.value.status_code == 415
    assert "save the workbook as .xlsx" in error.value.detail.lower()


def test_import_rejects_legacy_xls_container_renamed_as_xlsx():
    with pytest.raises(HTTPException) as error:
        _validate_excel_container_header(b"\xd0\xcf\x11\xe0" + b"legacy")

    assert error.value.status_code == 415
    assert "valid .xlsx workbook" in error.value.detail.lower()


def test_import_accepts_ooxml_zip_container_header():
    _validate_excel_container_header(b"PK\x03\x04" + b"xlsx")


@pytest.mark.asyncio
async def test_cse4_approval_mappings_preview_returns_pending_summary_without_writing():
    if not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed CSE4 approval-mappings workbook is not present in this checkout")

    from app.api.v1.import_excel import preview_cse4_approval_mappings

    upload = UploadFile(
        filename=APPROVAL_MAPPINGS_PATH.name,
        file=BytesIO(APPROVAL_MAPPINGS_PATH.read_bytes()),
    )
    result = await preview_cse4_approval_mappings(upload)

    assert result["total_source_records"] == 1423
    assert result["source_counts"]["Room Assignments"] == 446
    assert result["proposal_summary"]["proposal_state"] == "PENDING_APPROVAL"
    assert result["proposal_summary"]["operational_configuration_applied"] is False
    assert result["write_performed"] is False


@pytest.mark.asyncio
async def test_cse4_approval_mappings_commit_rejects_changed_file_before_db_access():
    if not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed CSE4 approval-mappings workbook is not present in this checkout")

    from app.api.v1.import_excel import commit_cse4_approval_mappings

    upload = UploadFile(
        filename=APPROVAL_MAPPINGS_PATH.name,
        file=BytesIO(APPROVAL_MAPPINGS_PATH.read_bytes()),
    )
    with pytest.raises(HTTPException) as error:
        await commit_cse4_approval_mappings(upload, "0" * 64)

    assert error.value.status_code == 409
    assert "changed after preview" in error.value.detail


def test_cse4_approval_mappings_preview_requires_super_admin_session():
    if not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed CSE4 approval-mappings workbook is not present in this checkout")

    response = client.post(
        "/api/v1/import/excel/approval-mappings/preview",
        files={
            "file": (
                APPROVAL_MAPPINGS_PATH.name,
                APPROVAL_MAPPINGS_PATH.read_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 403


def test_cse4_approval_mappings_commit_requires_super_admin_session():
    if not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed CSE4 approval-mappings workbook is not present in this checkout")

    response = client.post(
        "/api/v1/import/excel/approval-mappings/commit",
        data={"expected_sha256": "0" * 64},
        files={
            "file": (
                APPROVAL_MAPPINGS_PATH.name,
                APPROVAL_MAPPINGS_PATH.read_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )

    assert response.status_code == 403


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
    assert data["calendar_configuration"]["status"] == "NOT_IMPORTED"
    assert any("Break and lunch headers" in warning for warning in data["calendar_configuration"]["warnings"])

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
