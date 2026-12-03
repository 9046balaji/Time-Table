"""Preview and explicitly import the reviewed College B source report via the API.

The script keeps seed data in the application database. It does not contain
institution rows or bypass the API's SUPER_ADMIN authorization.

Example:
    $env:COLLEGE_IMPORT_SUPER_ADMIN_TOKEN = '...'
    python backend/scripts/import_college_source_report.py --workbook C:/path/report.xlsx
    python backend/scripts/import_college_source_report.py --workbook C:/path/report.xlsx --apply --confirm-target COLB
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx


EXPECTED_SOURCE_FORMAT = "CSE_FOURTH_YEAR_SOURCE_ONLY_SETUP_REPORT"
TOKEN_ENV = "COLLEGE_IMPORT_SUPER_ADMIN_TOKEN"


def _json_response(response: httpx.Response, action: str) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError(f"{action} returned a non-JSON response (HTTP {response.status_code}).") from exc
    if response.is_error:
        detail = payload.get("detail", "Request failed") if isinstance(payload, dict) else "Request failed"
        raise RuntimeError(f"{action} failed (HTTP {response.status_code}): {detail}")
    if not isinstance(payload, dict):
        raise RuntimeError(f"{action} returned an unexpected response shape.")
    return payload


def _validate_preview(payload: dict[str, Any], workbook: bytes) -> str:
    calendar = payload.get("calendar_configuration")
    if not isinstance(calendar, dict) or calendar.get("source_format") != EXPECTED_SOURCE_FORMAT:
        raise RuntimeError("The workbook is not the reviewed CSE fourth-year source-only setup report.")
    if payload.get("total_sections") != 19 or payload.get("total_slots") != 540:
        raise RuntimeError("The workbook does not match the reviewed 19-section, 540-position report signature.")
    expected_fingerprint = hashlib.sha256(workbook).hexdigest()
    if payload.get("source_fingerprint") != expected_fingerprint:
        raise RuntimeError("The preview fingerprint does not match the local workbook bytes.")
    return expected_fingerprint


def _reconciled(payload: dict[str, Any]) -> bool:
    if payload.get("status") != "RECONCILED":
        return False
    counts = payload.get("counts")
    if not isinstance(counts, dict) or not counts:
        return False
    return all(
        isinstance(value, dict)
        and value.get("missing") == 0
        and value.get("extra") == 0
        and value.get("field_diff_count") == 0
        for value in counts.values()
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Preview or seed the College B source report through the authorized API.")
    parser.add_argument("--workbook", type=Path, required=True, help="Reviewed CSE fourth-year source-only .xlsx report")
    parser.add_argument("--api-base-url", default="http://localhost/api/v1", help="Application API base URL")
    parser.add_argument("--apply", action="store_true", help="Persist data after preview and source checks")
    parser.add_argument("--confirm-target", choices=["COLB"], help="Required with --apply; confirms the College B tenant")
    parser.add_argument("--section-strength", type=int, default=60)
    parser.add_argument("--room-capacity", type=int, default=60)
    return parser


def _validate_api_base_url(value: str) -> str:
    normalized = value.rstrip("/")
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise RuntimeError("--api-base-url must be an absolute HTTP(S) URL.")
    if parsed.scheme != "https" and parsed.hostname.casefold() not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Bearer tokens may only be sent over HTTPS or to the local loopback app.")
    return normalized


def run(args: argparse.Namespace) -> dict[str, Any]:
    workbook_path = args.workbook.expanduser().resolve()
    if workbook_path.suffix.lower() != ".xlsx" or not workbook_path.is_file():
        raise RuntimeError("--workbook must point to an existing .xlsx file.")
    if args.section_strength < 1 or args.room_capacity < 1:
        raise RuntimeError("Section strength and room capacity must be positive.")
    if args.apply and args.confirm_target != "COLB":
        raise RuntimeError("--apply requires the explicit --confirm-target COLB guard.")
    if not args.apply and args.confirm_target:
        raise RuntimeError("--confirm-target is only valid together with --apply.")

    workbook = workbook_path.read_bytes()
    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        raise RuntimeError(f"Set {TOKEN_ENV} to an authorized bearer token before previewing or applying the import.")
    headers = {"Authorization": f"Bearer {token}"}
    base_url = _validate_api_base_url(args.api_base_url)
    with httpx.Client(base_url=base_url, timeout=180.0) as client:
        with workbook_path.open("rb") as file_handle:
            preview_response = client.post(
                "/import/excel",
                headers=headers,
                files={"file": (workbook_path.name, file_handle, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            )
        preview = _json_response(preview_response, "Workbook preview")
        fingerprint = _validate_preview(preview, workbook)
        result: dict[str, Any] = {
            "mode": "apply" if args.apply else "preview_only",
            "workbook": workbook_path.name,
            "source_fingerprint": fingerprint,
            "source_format": EXPECTED_SOURCE_FORMAT,
            "sections": preview["total_sections"],
            "positions": preview["total_slots"],
            "persisted": False,
        }

        if not args.apply:
            return result

        form = {
            "institution_name": "College B",
            "institution_short_name": "COLB",
            "academic_year": "2026",
            "semester": "1",
            "department_code": "CSE",
            "branch_code": "CSE",
            "year_level": "4",
            "section_strength": str(args.section_strength),
            "room_capacity": str(args.room_capacity),
            "employee_id_prefix": "COLB-FAC",
            "expected_sha256": fingerprint,
        }
        with workbook_path.open("rb") as file_handle:
            commit_response = client.post(
                "/import/excel/commit",
                headers=headers,
                data=form,
                files={"file": (workbook_path.name, file_handle, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            )
        committed = _json_response(commit_response, "College B import")
        batch_id = committed.get("batch_id")
        institution_id = committed.get("institution_id")
        if type(batch_id) is not int or type(institution_id) is not int:
            raise RuntimeError("Import response did not include valid tenant and batch identifiers.")

        readback_response = client.get(
            f"/import/excel/batches/{batch_id}",
            headers=headers,
            params={"institution_id": institution_id},
        )
        readback = _json_response(readback_response, "Database readback")
        if readback.get("batch_id") != batch_id or readback.get("institution_id") != institution_id:
            raise RuntimeError("Database readback does not match the imported batch scope.")
        if not _reconciled(readback):
            result.update({
                "persisted": True,
                "status": readback.get("status"),
                "batch_id": batch_id,
                "institution_id": institution_id,
                "draft": readback.get("draft"),
                "counts": readback.get("counts"),
            })
            raise RuntimeError("Import persisted, but source-to-database reconciliation is incomplete: " + json.dumps(result, default=str))

        result.update({
            "persisted": True,
            "status": readback.get("status"),
            "batch_id": batch_id,
            "institution_id": institution_id,
            "academic_year_id": readback.get("academic_year_id"),
            "draft": readback.get("draft"),
            "counts": readback.get("counts"),
        })
        return result


def main() -> int:
    args = _parser().parse_args()
    try:
        result = run(args)
    except (OSError, httpx.HTTPError, RuntimeError) as exc:
        print(f"Import stopped safely: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
