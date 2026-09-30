import pytest
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)


def test_export_excel_endpoint():
    response = client.post("/api/v1/export/excel")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert len(response.content) > 1000  # Non-empty binary Excel workbook file


def test_export_pdf_endpoint():
    response = client.post("/api/v1/export/pdf/sections")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert len(response.content) > 1000


def test_sync_smartclass_endpoint():
    response = client.post("/api/v1/timetable/sync-master")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "SUCCESS"
    assert data["sections_synced"] == 44
    assert data["master_slots_synced"] == 1000


def test_export_excel_lab_horizontal_merge():
    """Verify continuous lab sessions are horizontally merged in Excel export."""
    import io
    import openpyxl  # type: ignore

    response = client.post("/api/v1/export/excel")
    assert response.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(response.content))
    assert len(wb.sheetnames) >= 1
    has_merged = any(len(ws.merged_cells.ranges) > 0 for ws in wb.worksheets)
    assert has_merged is True


def test_export_head_request():
    """Verify HEAD requests on export endpoints succeed with 200 without 405 Method Not Allowed."""
    response = client.head("/api/v1/export/excel/section/II%20CSBS?version_id=5")
    assert response.status_code == 200
    assert "content-disposition" in response.headers


if __name__ == "__main__":
    test_export_excel_endpoint()
    test_export_pdf_endpoint()
    test_sync_smartclass_endpoint()
    test_export_excel_lab_horizontal_merge()
    test_export_head_request()
