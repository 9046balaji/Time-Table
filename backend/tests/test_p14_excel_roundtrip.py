"""Synthetic semantic round-trip through the real exporter and upload parser."""

import io
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
import openpyxl

from backend.main import app
from backend.parser.excel_exporter import ExcelTimetableExporter
from backend.parser.excel_parser import (
    ROUNDTRIP_METADATA_SHEET,
    ExcelTimetableParser,
)


SYNTHETIC_SECTIONS = [{"name": "II CS-A"}]
SYNTHETIC_SLOTS = [
    {
        "section": "II CS-A",
        "subject": "CS301",
        "subject_code": "CS301",
        "subject_type": "L",
        "room": "NB601",
        "facultyNames": ["Dr. Alpha"],
        "day": "MON",
        "period": 1,
        "spanPeriods": 1,
        "teaching_session_id": "synthetic-lecture-1",
    },
    {
        "section": "II CS-A",
        "subject": "CS302(P)",
        "subject_code": "CS302(P)",
        "subject_type": "P",
        "room": "604",
        "facultyNames": ["Dr. Beta"],
        "co_faculty": ["Dr. Gamma"],
        "day": "MON",
        "period": 3,
        "spanPeriods": 2,
        "entry_type": "P",
        "teaching_session_id": "synthetic-lab-1",
    },
    {
        "section": "II CS-A",
        "subject": "CS303",
        "subject_code": "CS303",
        "subject_type": "T",
        "room": "NB602",
        "faculty": "Dr. Delta",
        "day": "TUE",
        "period": 6,
        "spanPeriods": 1,
        "entry_type": "T",
        "teaching_session_id": "synthetic-tutorial-1",
    },
]


def _normalize_expected(slots):
    normalized = []
    for item in slots:
        names = item.get("facultyNames") or item.get("faculty_names") or item.get("faculty") or []
        if isinstance(names, str):
            names = [part.strip() for part in names.split(",") if part.strip()]
        co_names = item.get("co_faculty") or item.get("coFaculty") or []
        if isinstance(co_names, str):
            co_names = [part.strip() for part in co_names.split(",") if part.strip()]
        names = list(names) + [name for name in co_names if name not in names]
        normalized.append((
            item["section"],
            item.get("subject_code") or item["subject"],
            item.get("subject") or item.get("subject_code"),
            item.get("room", ""),
            tuple(names),
            item["day"].upper()[:3],
            int(item["period"]),
            int(item.get("spanPeriods") or item.get("continuous_slots") or 1),
            item.get("teaching_session_id") or item.get("session_id") or "",
        ))
    return sorted(normalized)


def _normalize_parsed(parsed):
    sessions = {}
    for slot in parsed.raw_entries:
        key = (
            slot.section,
            slot.subject_code,
            slot.raw_cell,
            slot.room,
            tuple(slot.faculty_list),
            slot.day,
            slot.session_start_period,
            slot.session_span_periods,
            slot.teaching_session_id,
        )
        sessions[key] = slot
    normalized = [
        (
            section,
            subject_code,
            subject,
            room,
            faculty,
            day,
            start_period,
            span,
            session_id,
        )
        for section, subject_code, subject, room, faculty, day, start_period, span, session_id in sessions
    ]
    return sorted(normalized)


def test_exported_workbook_roundtrips_through_import_upload_without_semantic_loss():
    workbook_bytes = ExcelTimetableExporter().export_timetable({
        "sections": SYNTHETIC_SECTIONS,
        "slots": SYNTHETIC_SLOTS,
    })
    workbook = openpyxl.load_workbook(io.BytesIO(workbook_bytes), data_only=True)
    assert ROUNDTRIP_METADATA_SHEET in workbook.sheetnames
    assert workbook[ROUNDTRIP_METADATA_SHEET].sheet_state == "veryHidden"

    with tempfile.TemporaryDirectory(prefix=".pytest-p14-roundtrip-") as temp_dir:
        path = Path(temp_dir) / "roundtrip.xlsx"
        path.write_bytes(workbook_bytes)
        parsed = ExcelTimetableParser().parse_file(str(path))

    assert parsed.total_sections == 1
    assert parsed.total_slots == 4  # the two-period practical expands into occupied periods
    assert _normalize_parsed(parsed) == _normalize_expected(SYNTHETIC_SLOTS)
    assert parsed.raw_entries[1].session_start_period == 3
    assert parsed.raw_entries[1].session_span_periods == 2
    assert parsed.raw_entries[2].session_start_period == 3
    assert parsed.raw_entries[2].session_span_periods == 2

    client = TestClient(app)
    response = client.post(
        "/api/v1/import/excel",
        files={
            "file": (
                "synthetic-roundtrip.xlsx",
                workbook_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert response.status_code == 200, response.text
    imported = response.json()
    assert imported["total_sections"] == 1
    assert imported["total_slots"] == 4
    assert imported["import_fidelity"] == {
        "status": "CANONICAL_ROUNDTRIP",
        "roundtrip_metadata_present": True,
        "warnings": [],
    }


def test_legacy_display_workbook_is_explicitly_marked_lossy():
    with tempfile.TemporaryDirectory(prefix=".pytest-p14-legacy-") as temp_dir:
        workbook = openpyxl.Workbook()
        assert workbook.active is not None
        workbook.active.title = "Monday"
        path = Path(temp_dir) / "legacy-display.xlsx"
        workbook.save(path)

        parsed = ExcelTimetableParser().parse_file(str(path))

        assert parsed.import_fidelity_status == "LEGACY_DISPLAY_ONLY"
        assert parsed.roundtrip_metadata_present is False
        assert len(parsed.import_fidelity_warnings) == 1
        warning = parsed.import_fidelity_warnings[0]
        assert ROUNDTRIP_METADATA_SHEET in warning
        assert "stable session IDs" in warning
        assert "not a lossless round-trip" in warning

        response = TestClient(app).post(
            "/api/v1/import/excel",
            files={
                "file": (
                    "legacy-display.xlsx",
                    path.read_bytes(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["import_fidelity"]["status"] == "LEGACY_DISPLAY_ONLY"
        assert response.json()["import_fidelity"]["roundtrip_metadata_present"] is False
        assert len(response.json()["import_fidelity"]["warnings"]) == 1
