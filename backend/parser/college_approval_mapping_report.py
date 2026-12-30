"""Typed extraction and integrity checks for the CSE4 approval-mappings report.

This workbook contains proposed values and human-review decisions. Extraction
preserves every non-empty row as provenance; it never promotes a proposed
value into operational timetable configuration.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Mapping, Tuple

import openpyxl


APPROVAL_MAPPING_SHEETS: Dict[str, int] = {
    "Start Here": 13,
    "Room Assignments": 446,
    "36 Room Reviews": 36,
    "Room Types": 44,
    "Faculty Assignments": 446,
    "Identity Review": 5,
    "AI and CE Legend Evidence": 43,
    "Proposed Subject Demand": 133,
    "Proposed Component Demand": 228,
    "Joint Event Proposals": 20,
    "Calendar": 9,
}

REQUIRED_HEADERS: Dict[str, set[str]] = {
    "Start Here": {"item", "extracted or proposed value", "basis / caution"},
    "Room Assignments": {"occurrence", "proposed room (pending)", "proposal basis", "status", "approved room"},
    "36 Room Reviews": {"occurrence", "proposed room (pending)", "options with no known overlap", "status", "approved room"},
    "Room Types": {"room", "observed classification", "approved type", "approved floor", "physical room id"},
    "Faculty Assignments": {"occurrence", "candidate count", "proposed single key", "action", "approved faculty"},
    "Identity Review": {"review group", "decision", "approved identity id"},
    "AI and CE Legend Evidence": {"section", "subject", "legend reference", "interpretation"},
    "Proposed Subject Demand": {"section", "subject", "proposed sessions", "proposed minutes", "approval"},
    "Proposed Component Demand": {"section", "subject", "component", "proposed blocks", "proposed minutes", "approval"},
    "Joint Event Proposals": {"day", "start", "end", "room", "subject", "sections", "approval"},
    "Calendar": {"coordinates", "start", "end", "minutes", "type", "basis"},
}


@dataclass(frozen=True)
class ApprovalMappingPackage:
    """Loss-preserving, JSON-safe representation of one mapping report."""

    records: List[Dict[str, Any]]
    start_here_metadata: List[Dict[str, Any]]
    source_counts: Dict[str, int]
    diagnostics: List[str]
    summary: Dict[str, Any]


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _header_map(values: Tuple[Any, ...], worksheet: str) -> Dict[str, int]:
    headers: Dict[str, int] = {}
    for index, raw in enumerate(values):
        name = str(raw).strip().casefold() if raw is not None else ""
        if not name:
            continue
        if name in headers:
            raise ValueError(f"Duplicate header {name!r} in worksheet {worksheet!r}")
        headers[name] = index
    missing = REQUIRED_HEADERS[worksheet] - set(headers)
    if missing:
        raise ValueError(
            f"Worksheet {worksheet!r} is missing required header(s): {', '.join(sorted(missing))}"
        )
    return headers


def _nonempty_rows(worksheet: Any, formula_cells: List[str]) -> List[Tuple[Any, ...]]:
    rows: List[Tuple[Any, ...]] = []
    for row in worksheet.iter_rows():
        values = tuple(cell.value for cell in row)
        if any(value is not None and value != "" for value in values):
            rows.append(values)
        formula_cells.extend(
            f"{worksheet.title}!{cell.coordinate}"
            for cell in row
            if cell.data_type == "f"
        )
    return rows


def extract_approval_mapping_package(
    workbook_bytes: bytes,
    *,
    enforce_reviewed_counts: bool = True,
) -> ApprovalMappingPackage:
    """Extract the 11-sheet mappings workbook without applying any proposal.

    ``enforce_reviewed_counts`` is disabled only for focused parser unit tests;
    the application preview and commit routes must use the reviewed signature.
    """
    try:
        from app.core.workbook_security import validate_xlsx_bytes
        validate_xlsx_bytes(workbook_bytes)
        workbook = openpyxl.load_workbook(BytesIO(workbook_bytes), data_only=False, read_only=True)
    except Exception as exc:
        raise ValueError("Unable to open CSE4 approval-mappings workbook") from exc

    missing_sheets = set(APPROVAL_MAPPING_SHEETS) - set(workbook.sheetnames)
    unexpected_sheets = set(workbook.sheetnames) - set(APPROVAL_MAPPING_SHEETS)
    if missing_sheets or unexpected_sheets:
        workbook.close()
        details = []
        if missing_sheets:
            details.append(f"missing worksheet(s): {', '.join(sorted(missing_sheets))}")
        if unexpected_sheets:
            details.append(f"unexpected worksheet(s): {', '.join(sorted(unexpected_sheets))}")
        raise ValueError("Workbook does not match the reviewed CSE4 mapping report (" + "; ".join(details) + ")")

    records: List[Dict[str, Any]] = []
    start_here_metadata: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    diagnostics: List[str] = []
    payloads: Dict[str, List[Dict[str, Any]]] = {}
    formula_cells: List[str] = []

    for sheet_name, expected_count in APPROVAL_MAPPING_SHEETS.items():
        rows = _nonempty_rows(workbook[sheet_name], formula_cells)
        if not rows:
            workbook.close()
            raise ValueError(f"Worksheet {sheet_name!r} is empty")
        columns = _header_map(rows[0], sheet_name)
        data = rows[1:]
        count = len(data)
        counts[sheet_name] = count
        if enforce_reviewed_counts and count != expected_count:
            diagnostics.append(f"{sheet_name}: expected {expected_count} non-empty data rows, found {count}.")

        for source_row, row in enumerate(data, start=2):
            payload = {
                str(rows[0][index]).strip(): _json_value(row[index] if index < len(row) else None)
                for index in range(len(rows[0]))
                if rows[0][index] is not None and str(rows[0][index]).strip()
            }
            key_value = next((value for value in payload.values() if value not in (None, "")), None)
            record = {
                "worksheet": sheet_name,
                "source_row": source_row,
                "record_key": str(key_value)[:200] if key_value is not None else None,
                "payload": payload,
            }
            records.append(record)
            payloads.setdefault(sheet_name, []).append(payload)
            if sheet_name == "Start Here":
                start_here_metadata.append({"source_row": source_row, "values": payload})

    workbook.close()
    if formula_cells:
        diagnostics.append(
            f"Formula cells are not allowed in the source evidence workbook ({len(formula_cells)} found)."
        )

    room_rows = payloads["Room Assignments"]
    faculty_rows = payloads["Faculty Assignments"]
    review_rows = payloads["36 Room Reviews"]
    room_ids = [str(row.get("Occurrence") or "").strip() for row in room_rows]
    faculty_ids = [str(row.get("Occurrence") or "").strip() for row in faculty_rows]
    review_ids = [str(row.get("Occurrence") or "").strip() for row in review_rows]
    if len(set(room_ids)) != len(room_ids) or len(set(faculty_ids)) != len(faculty_ids):
        diagnostics.append("Room or faculty occurrence IDs are duplicated.")
    if len(set(review_ids)) != len(review_ids):
        diagnostics.append("Room-review occurrence IDs are duplicated.")
    if set(room_ids) != set(faculty_ids):
        diagnostics.append("Room and faculty assignment occurrence IDs do not match.")
    if not set(review_ids).issubset(set(room_ids)):
        diagnostics.append("A room-review occurrence is not present in Room Assignments.")
    room_proposal_by_id = {
        str(row.get("Occurrence") or "").strip(): row.get("Proposed room (pending)")
        for row in room_rows
    }
    if any(
        room_proposal_by_id.get(str(row.get("Occurrence") or "").strip()) != row.get("Proposed room (pending)")
        for row in review_rows
    ):
        diagnostics.append("Room-review proposed values differ from their Room Assignments rows.")

    room_proposals = sum(bool(row.get("Proposed room (pending)")) for row in room_rows)
    extra_room_proposals = sum(bool(row.get("Proposed room (pending)")) for row in review_rows)
    approved_room_values = sum(
        bool(row.get("Approved room"))
        for row in room_rows + review_rows
    )
    approved_room_type_values = sum(bool(row.get("Approved type")) for row in payloads["Room Types"])
    approved_floor_values = sum(bool(row.get("Approved floor")) for row in payloads["Room Types"])
    approved_physical_room_ids = sum(bool(row.get("Physical room ID")) for row in payloads["Room Types"])
    approved_faculty_values = sum(bool(row.get("Approved faculty")) for row in faculty_rows)
    approved_identity_values = sum(bool(row.get("Approved identity ID")) for row in payloads["Identity Review"])
    approved_joint_event_values = sum(
        str(row.get("Approval") or "").strip().casefold() not in {"", "pending"}
        for row in payloads["Joint Event Proposals"]
    )
    pending_demand = sum(
        str(row.get("Approval") or "").strip().casefold() == "pending"
        for sheet in ("Proposed Subject Demand", "Proposed Component Demand", "Joint Event Proposals")
        for row in payloads[sheet]
    )
    missing_required_proposals = sum(
        row.get("Proposed sessions") in (None, "") or row.get("Proposed minutes") in (None, "")
        for row in payloads["Proposed Subject Demand"]
    )
    missing_component_proposals = sum(
        row.get("Proposed blocks") in (None, "") or row.get("Proposed minutes") in (None, "")
        for row in payloads["Proposed Component Demand"]
    )
    proposed_subject_blocks = sum(int(row.get("Proposed sessions") or 0) for row in payloads["Proposed Subject Demand"])
    proposed_subject_minutes = sum(int(row.get("Proposed minutes") or 0) for row in payloads["Proposed Subject Demand"])
    proposed_component_blocks = sum(int(row.get("Proposed blocks") or 0) for row in payloads["Proposed Component Demand"])
    proposed_component_minutes = sum(int(row.get("Proposed minutes") or 0) for row in payloads["Proposed Component Demand"])
    if enforce_reviewed_counts:
        if room_proposals != 423 or extra_room_proposals != 13:
            diagnostics.append(
                f"Unexpected room proposal coverage: expected 423 overall and 13 in room reviews; found {room_proposals} and {extra_room_proposals}."
            )
        approved_field_counts = {
            "room": approved_room_values,
            "room type": approved_room_type_values,
            "floor": approved_floor_values,
            "physical room ID": approved_physical_room_ids,
            "faculty": approved_faculty_values,
            "identity": approved_identity_values,
            "joint-event decision": approved_joint_event_values,
        }
        populated_approvals = {label: count for label, count in approved_field_counts.items() if count}
        if populated_approvals:
            diagnostics.append(
                "This evidence-only route accepts pending proposals only; explicit approval fields are populated: "
                + ", ".join(f"{label}={count}" for label, count in populated_approvals.items())
                + "."
            )
        non_pending_rows = sum(
            not str(row.get("Status") or "").strip().casefold().startswith("pending")
            for sheet in ("Room Assignments", "36 Room Reviews")
            for row in payloads[sheet]
        )
        non_pending_rows += sum(
            str(row.get("Decision") or "").strip().casefold() != "pending"
            for row in payloads["Identity Review"]
        )
        if non_pending_rows:
            diagnostics.append(f"Expected pending room/identity review states, found {non_pending_rows} non-pending row(s).")
        if missing_required_proposals:
            diagnostics.append(f"{missing_required_proposals} proposed subject-demand row(s) have blank target values.")
        if missing_component_proposals:
            diagnostics.append(f"{missing_component_proposals} proposed component-demand row(s) have blank target values.")
        if (proposed_subject_blocks, proposed_subject_minutes) != (446, 29860):
            diagnostics.append(
                f"Unexpected proposed subject-demand totals: {proposed_subject_blocks} blocks and {proposed_subject_minutes} minutes."
            )
        if (proposed_component_blocks, proposed_component_minutes) != (446, 29860):
            diagnostics.append(
                f"Unexpected proposed component-demand totals: {proposed_component_blocks} blocks and {proposed_component_minutes} minutes."
            )
        if pending_demand != 381:
            diagnostics.append(f"Expected 381 pending demand/joint-event rows, found {pending_demand}.")

    # Keep the known room collision visible in the summary while retaining all
    # raw details in the source rows. Never choose a room automatically.
    collision = next(
        (
            row for row in review_rows
            if str(row.get("Occurrence") or "").strip() == "sec14!H5"
        ),
        None,
    )
    summary = {
        "proposal_state": "PENDING_APPROVAL",
        "operational_configuration_applied": False,
        "room_proposals": room_proposals,
        "additional_room_proposals": extra_room_proposals,
        "room_proposals_unresolved": len(room_rows) - room_proposals,
        "approved_room_values": approved_room_values,
        "approved_room_type_values": approved_room_type_values,
        "approved_floor_values": approved_floor_values,
        "approved_physical_room_ids": approved_physical_room_ids,
        "approved_faculty_values": approved_faculty_values,
        "approved_identity_values": approved_identity_values,
        "approved_joint_event_values": approved_joint_event_values,
        "pending_demand_and_joint_event_rows": pending_demand,
        "known_room_collision": {
            "occurrence": "sec14!H5",
            "proposed_room": collision.get("Proposed room (pending)") if collision else None,
            "options_without_known_overlap": collision.get("Options with no known overlap") if collision else None,
            "overlap_evidence": collision.get("Known overlapping blocks per option") if collision else None,
        } if collision else None,
    }

    return ApprovalMappingPackage(
        records=records,
        start_here_metadata=start_here_metadata,
        source_counts=counts,
        diagnostics=diagnostics,
        summary=summary,
    )
