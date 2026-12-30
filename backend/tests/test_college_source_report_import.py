from pathlib import Path
from io import BytesIO

import openpyxl
import pytest

from app.models.college_workbook_import import (
    CollegeSourceComponentDemand,
    CollegeSourceObservedDemand,
    CollegeWorkbookImportBatch,
    CollegeWorkbookImportRecord,
)
from app.models.institution import Institution
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableVersion
from backend.parser.college_source_report import extract_source_report_package
from backend.parser.college_approval_mapping_report import extract_approval_mapping_package
from app.services.college_workbook_import_service import CollegeWorkbookImportService
from app.services.solver_calendar_inputs import load_tenant_solver_calendar_inputs
from app.services.wizard_generation_provenance import verify_period_config_snapshot


import os

_REPO_ROOT = Path(__file__).resolve().parents[2]


def _resolve_workbook_fixture(filename: str) -> Path:
    env_dir = os.getenv("TT_CSE4_FIXTURE_DIR", "").strip()
    if env_dir:
        cand = Path(env_dir) / filename
        if cand.is_file():
            return cand
    for base in (_REPO_ROOT, _REPO_ROOT / "unwanted"):
        cand = base / filename
        if cand.is_file():
            return cand
    return _REPO_ROOT / filename


REPORT_PATH = _resolve_workbook_fixture("CSE_4th_Year_Source_Only_Setup_Report.xlsx")
APPROVAL_MAPPINGS_PATH = _resolve_workbook_fixture("CSE4_Source_Based_Approval_Mappings.xlsx")


def test_cse4_approval_mappings_report_is_complete_and_stays_pending():
    if not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed CSE4 approval-mappings workbook is not present in this checkout")

    package = extract_approval_mapping_package(APPROVAL_MAPPINGS_PATH.read_bytes())

    assert package.diagnostics == []
    assert len(package.records) == 1423
    assert package.source_counts["Room Assignments"] == 446
    assert package.source_counts["36 Room Reviews"] == 36
    assert package.source_counts["Proposed Subject Demand"] == 133
    assert package.source_counts["Proposed Component Demand"] == 228
    assert package.source_counts["Joint Event Proposals"] == 20
    assert package.summary["room_proposals"] == 423
    assert package.summary["additional_room_proposals"] == 13
    assert package.summary["room_proposals_unresolved"] == 23
    assert package.summary["approved_room_values"] == 0
    assert package.summary["approved_room_type_values"] == 0
    assert package.summary["approved_floor_values"] == 0
    assert package.summary["approved_physical_room_ids"] == 0
    assert package.summary["approved_faculty_values"] == 0
    assert package.summary["approved_identity_values"] == 0
    assert package.summary["approved_joint_event_values"] == 0
    assert package.summary["pending_demand_and_joint_event_rows"] == 381
    assert package.summary["operational_configuration_applied"] is False
    assert package.summary["known_room_collision"]["occurrence"] == "sec14!H5"
    assert package.summary["known_room_collision"]["overlap_evidence"] == "N-506: 1"


def test_cse4_approval_mappings_parser_rejects_filled_approval_fields():
    if not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed CSE4 approval-mappings workbook is not present in this checkout")

    workbook = openpyxl.load_workbook(BytesIO(APPROVAL_MAPPINGS_PATH.read_bytes()))
    sheet = workbook["Room Types"]
    header = [cell.value for cell in sheet[1]]
    sheet.cell(row=2, column=header.index("Approved type") + 1, value="LAB")
    mutated = BytesIO()
    workbook.save(mutated)
    workbook.close()

    package = extract_approval_mapping_package(mutated.getvalue())

    assert any("explicit approval fields are populated: room type=1" in item for item in package.diagnostics)


@pytest.mark.asyncio
async def test_college_source_report_all_sheet_extraction_and_import_reconciliation(async_db_session):
    if not REPORT_PATH.is_file():
        pytest.skip("Reviewed source-only report workbook is not present in this checkout")

    workbook = REPORT_PATH.read_bytes()
    package = extract_source_report_package(workbook)
    assert package.diagnostics == []
    assert len(package.records) == 4697
    assert len(package.readme_metadata) == 24
    assert package.source_counts["Sections"] == 19
    assert package.source_counts["Occurrences"] == 446
    assert package.source_counts["Raw Cells"] == 1257

    result = await CollegeWorkbookImportService.persist_college_b_report(
        async_db_session,
        workbook_bytes=workbook,
        filename=REPORT_PATH.name,
    )

    assert result["status"] == "RECONCILED"
    assert result["counts"]["Occurrences"]["source"] == 446
    assert result["counts"]["Occurrences"]["readback"] == 446
    assert result["counts"]["Raw Cells"]["field_diff_count"] == 0
    assert result["counts"]["Observed Demand"]["persisted"] == 133
    assert result["counts"]["Observed Demand"]["field_diff_count"] == 0
    assert result["counts"]["Component Demand"]["persisted"] == 228
    assert result["counts"]["Component Demand"]["field_diff_count"] == 0
    assert result["readme_metadata_rows"] == 24
    assert result["draft"]["is_current"] is False
    assert result["draft"]["published"] is False
    assert async_db_session.info["institution_id"] == result["institution_id"]

    institution = await async_db_session.get(Institution, result["institution_id"])
    assert institution is not None and institution.short_name == "COLB"

    # All intervals are read back from the saved tenant calendar; P1-P2 is a
    # single 120-minute interval and blocked intervals use span one.
    from sqlalchemy import select

    slots = (await async_db_session.execute(
        select(TimeSlot).where(TimeSlot.institution_id == result["institution_id"])
    )).scalars().all()
    assert len(slots) == 54
    p1 = next(slot for slot in slots if slot.day == "MON" and slot.period == 1)
    assert p1.coordinate_span == 2
    assert p1.start_time.strftime("%H:%M") == "08:30"
    assert p1.end_time.strftime("%H:%M") == "10:30"
    assert all(slot.coordinate_span == 1 for slot in slots if slot.is_blocked)

    version = (await async_db_session.execute(
        select(TimetableVersion).where(
            TimetableVersion.institution_id == result["institution_id"],
            TimetableVersion.id == result["draft"]["version_id"],
        )
    )).scalar_one()
    assert verify_period_config_snapshot(version.period_config_snapshot)
    shift_calendar = version.period_config_snapshot["shift_calendars"]["SHIFT-Y4-01"]
    assert len(shift_calendar["teaching_slots"]) == 36
    p1_snapshot = next(item for item in shift_calendar["teaching_slots"] if item["day"] == "MON" and item["period"] == 1)
    assert p1_snapshot["coordinate_span"] == 2
    assert p1_snapshot["start_time"] == "08:30"
    assert p1_snapshot["end_time"] == "10:30"

    solver_calendar = await load_tenant_solver_calendar_inputs(
        async_db_session,
        result["institution_id"],
        shift_id="SHIFT-Y4-01",
        academic_year_id=result["academic_year_id"],
        allow_dynamic=True,
    )
    assert len(solver_calendar.teaching_slots) == 36
    solver_p1 = next(item for item in solver_calendar.teaching_slots if item["day"] == "MON" and item["period"] == 1)
    assert solver_p1["coordinate_span"] == 2
    assert solver_p1["start_time"] == "08:30" and solver_p1["end_time"] == "10:30"
    monday_breaks = [item for item in solver_calendar.blocked_intervals if item["day"] == "MON"]
    assert len(monday_breaks) == 3
    assert any(item["interval_type"] == "MEAL_INTERVAL" and item["start_time"] == "13:30" for item in monday_breaks)

    observed_count = (await async_db_session.execute(
        select(CollegeSourceObservedDemand).where(
            CollegeSourceObservedDemand.institution_id == result["institution_id"]
        )
    )).scalars().all()
    component_count = (await async_db_session.execute(
        select(CollegeSourceComponentDemand).where(
            CollegeSourceComponentDemand.institution_id == result["institution_id"]
        )
    )).scalars().all()
    evidence_count = (await async_db_session.execute(
        select(CollegeWorkbookImportRecord).where(
            CollegeWorkbookImportRecord.institution_id == result["institution_id"]
        )
    )).scalars().all()
    assert len(observed_count) == 133
    assert len(component_count) == 228
    assert len(evidence_count) == 4697

    repeated = await CollegeWorkbookImportService.persist_college_b_report(
        async_db_session,
        workbook_bytes=workbook,
        filename=REPORT_PATH.name,
    )
    assert repeated["batch_id"] == result["batch_id"]
    assert repeated["idempotent"] is True
    batches = (await async_db_session.execute(
        select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.institution_id == result["institution_id"]
        )
    )).scalars().all()
    assert len(batches) == 1


@pytest.mark.asyncio
async def test_approval_mappings_import_is_pending_evidence_only(async_db_session):
    if not REPORT_PATH.is_file() or not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed College B source and approval-mappings reports are not present in this checkout")

    base = await CollegeWorkbookImportService.persist_college_b_report(
        async_db_session,
        workbook_bytes=REPORT_PATH.read_bytes(),
        filename=REPORT_PATH.name,
    )
    from sqlalchemy import select
    from app.models.room import Room
    from app.models.timetable import TimetableEntry

    entries_before = (await async_db_session.execute(
        select(TimetableEntry).where(
            TimetableEntry.institution_id == base["institution_id"],
            TimetableEntry.timetable_version_id == base["draft"]["version_id"],
        )
    )).scalars().all()
    rooms_before = (await async_db_session.execute(
        select(Room).where(Room.institution_id == base["institution_id"])
    )).scalars().all()
    assert len(entries_before) == 446
    assert len(rooms_before) == 44

    result = await CollegeWorkbookImportService.persist_cse4_approval_mappings(
        async_db_session,
        workbook_bytes=APPROVAL_MAPPINGS_PATH.read_bytes(),
        filename=APPROVAL_MAPPINGS_PATH.name,
    )

    assert result["status"] == "RECONCILED"
    assert result["source_kind"] == "CSE4_SOURCE_BASED_APPROVAL_MAPPINGS"
    assert result["proposal_state"] == "PENDING_APPROVAL"
    assert result["operational_configuration_applied"] is False
    assert result["proposal_summary"]["room_proposals"] == 423
    assert result["proposal_summary"]["additional_room_proposals"] == 13
    assert result["proposal_summary"]["room_proposals_unresolved"] == 23
    assert result["proposal_summary"]["approved_room_values"] == 0
    assert result["proposal_summary"]["approved_faculty_values"] == 0
    assert sum(row["readback"] for row in result["counts"].values()) == 1423
    assert all(row["field_diff_count"] == 0 for row in result["counts"].values())

    entries_after = (await async_db_session.execute(
        select(TimetableEntry).where(
            TimetableEntry.institution_id == base["institution_id"],
            TimetableEntry.timetable_version_id == base["draft"]["version_id"],
        )
    )).scalars().all()
    rooms_after = (await async_db_session.execute(
        select(Room).where(Room.institution_id == base["institution_id"])
    )).scalars().all()
    assert len(entries_after) == len(entries_before)
    assert all(entry.room_id is None for entry in entries_after)
    assert len(rooms_after) == len(rooms_before)

    repeated = await CollegeWorkbookImportService.persist_cse4_approval_mappings(
        async_db_session,
        workbook_bytes=APPROVAL_MAPPINGS_PATH.read_bytes(),
        filename=APPROVAL_MAPPINGS_PATH.name,
    )
    assert repeated["batch_id"] == result["batch_id"]
    assert repeated["idempotent"] is True


@pytest.mark.asyncio
async def test_approval_mappings_import_rejects_non_college_b_or_wrong_semester():
    if not APPROVAL_MAPPINGS_PATH.is_file():
        pytest.skip("Reviewed CSE4 approval-mappings workbook is not present in this checkout")

    with pytest.raises(ValueError, match=r"only to College B \(COLB\), 2026–27, Semester 1"):
        await CollegeWorkbookImportService.persist_cse4_approval_mappings(
            None,
            workbook_bytes=APPROVAL_MAPPINGS_PATH.read_bytes(),
            filename=APPROVAL_MAPPINGS_PATH.name,
            institution_short_name="COLA",
        )

