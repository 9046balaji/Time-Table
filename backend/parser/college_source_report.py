"""Typed extraction of all records in the CSE fourth-year source-only report."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO
from typing import Any, Dict, List, Tuple

import openpyxl


SOURCE_SHEETS: Dict[str, int] = {
    "Sections": 19,
    "Subject Mapping": 8,
    "Observed Demand": 133,
    "Component Demand": 228,
    "Occurrences": 446,
    "Faculty Legend": 251,
    "Faculty Index": 113,
    "Faculty Mentions": 556,
    "Rooms": 44,
    "Shared Rooms": 20,
    "Bell Intervals": 54,
    "Time Header Evidence": 133,
    "Grid Positions": 798,
    "Raw Cells": 1257,
    "Merge Ranges": 637,
}
REQUIRED_SHEETS = {"Read Me", *SOURCE_SHEETS}


@dataclass(frozen=True)
class SourceReportPackage:
    """Loss-preserving, JSON-safe representation of the report's source rows."""

    records: List[Dict[str, Any]]
    readme_metadata: List[Dict[str, Any]]
    source_counts: Dict[str, int]
    diagnostics: List[str]


def _json_value(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _headers(values: Tuple[Any, ...], worksheet: str) -> List[str]:
    headers: List[str] = []
    counts: Dict[str, int] = {}
    for column_index, raw in enumerate(values, start=1):
        base = str(raw).strip() if raw is not None else f"column_{column_index}"
        if not base:
            base = f"column_{column_index}"
        count = counts.get(base, 0) + 1
        counts[base] = count
        headers.append(base if count == 1 else f"{base}__{count}")
    if not any(value.strip() for value in headers if not value.startswith("column_")):
        raise ValueError(f"Missing header row in {worksheet!r}")
    return headers


def extract_source_report_package(workbook_bytes: bytes) -> SourceReportPackage:
    """Extract every non-empty source row, retaining labels, types and source row numbers.

    The Read Me sheet is stored as metadata rather than mixed into the 4,697
    operational/evidence records expected across the fifteen tabular sheets.
    """
    try:
        from app.core.workbook_security import validate_xlsx_bytes
        validate_xlsx_bytes(workbook_bytes)
        workbook = openpyxl.load_workbook(BytesIO(workbook_bytes), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError("Unable to open source report workbook") from exc

    missing = REQUIRED_SHEETS - set(workbook.sheetnames)
    if missing:
        raise ValueError(f"Source report is missing required worksheet(s): {', '.join(sorted(missing))}")

    records: List[Dict[str, Any]] = []
    readme_metadata: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    diagnostics: List[str] = []

    readme = workbook["Read Me"]
    readme_rows = [tuple(row) for row in readme.iter_rows(values_only=True)]
    readme_headers = _headers(readme_rows[0], "Read Me")
    for row_number, row in enumerate(readme_rows[1:], start=2):
        if not any(value is not None for value in row):
            continue
        readme_metadata.append({
            "source_row": row_number,
            "values": {header: _json_value(row[idx] if idx < len(row) else None) for idx, header in enumerate(readme_headers)},
        })

    for worksheet_name, expected_count in SOURCE_SHEETS.items():
        worksheet = workbook[worksheet_name]
        iterator = worksheet.iter_rows(values_only=True)
        try:
            header_values = tuple(next(iterator))
        except StopIteration as exc:
            raise ValueError(f"Worksheet {worksheet_name!r} is empty") from exc
        headers = _headers(header_values, worksheet_name)
        count = 0
        for source_row, row in enumerate(iterator, start=2):
            if not any(value is not None for value in row):
                continue
            count += 1
            payload = {
                header: _json_value(row[index] if index < len(row) else None)
                for index, header in enumerate(headers)
            }
            first_value = next((value for value in payload.values() if value not in (None, "")), None)
            records.append({
                "worksheet": worksheet_name,
                "source_row": source_row,
                "record_key": str(first_value)[:200] if first_value is not None else None,
                "payload": payload,
            })
        counts[worksheet_name] = count
        if count != expected_count:
            diagnostics.append(
                f"{worksheet_name}: expected {expected_count} non-empty data rows, found {count}."
            )

    workbook.close()
    return SourceReportPackage(
        records=records,
        readme_metadata=readme_metadata,
        source_counts=counts,
        diagnostics=diagnostics,
    )
