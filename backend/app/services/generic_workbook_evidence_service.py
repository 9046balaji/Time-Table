"""Tenant-scoped pending evidence for institution-agnostic workbook uploads.

This service deliberately stores source rows as review evidence only. It does
not create or update operational branches, sections, subjects, staff, rooms,
calendar profiles, or timetable entries without an approved mapping workflow.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import math
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, Iterable, Mapping, Optional, Tuple

import openpyxl
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.quotas import enforce_institution_quota
from app.models.college_workbook_import import CollegeWorkbookImportBatch, CollegeWorkbookImportRecord
from app.services.institution_service import _activate_tenant_scope


async def _auto_bind_section_shift_profile(
    db: AsyncSession,
    institution_id: int,
    section_id: int,
    academic_year_id: Optional[int],
    explicit_shift_code: Optional[str] = None,
) -> None:
    """Create a SectionProfile when shift_code is explicit or a single active shift exists."""
    from app.models.campus import CalendarShift, SectionProfile

    shift_stmt = select(CalendarShift).where(
        CalendarShift.institution_id == institution_id,
        CalendarShift.is_active.is_(True),
    )
    if academic_year_id is not None:
        shift_stmt = shift_stmt.where(
            (CalendarShift.academic_year_id == academic_year_id)
            | CalendarShift.academic_year_id.is_(None)
        )
    rows = (await db.execute(shift_stmt)).scalars().all()
    by_code: Dict[str, Any] = {}
    for row in rows:
        code = str(row.code or "").strip().upper()
        if not code:
            continue
        prev = by_code.get(code)
        if prev is None or (row.academic_year_id == academic_year_id and prev.academic_year_id is None):
            by_code[code] = row

    cleaned = str(explicit_shift_code or "").strip().upper()
    if cleaned:
        if cleaned not in by_code:
            raise ValueError(f"shift_code {cleaned!r} is not an active calendar shift for this academic period")
        target = by_code[cleaned]
    elif len(by_code) == 1:
        target = next(iter(by_code.values()))
    else:
        return
    db.add(SectionProfile(
        institution_id=institution_id,
        section_id=int(section_id),
        shift_code=str(target.code).strip().upper(),
        shift_profile_id=target.id,
    ))
    await db.flush()


GENERIC_WORKBOOK_SOURCE_KIND = "GENERIC_WORKBOOK_PENDING_EVIDENCE"
MAX_GENERIC_WORKBOOK_SHEETS = 100
MAX_GENERIC_WORKBOOK_ROWS = 20_000
MAX_GENERIC_WORKBOOK_CELLS = 500_000
_CANONICAL_COLUMN_KEYS = {
    "section_name",
    "subject_code",
    "subject_name",
    "faculty_name",
    "room_code",
    "lecture_hours",
    "lab_hours",
}


def _json_cell_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    return str(value)


def _source_digest(rows: Iterable[Tuple[int, Mapping[str, Any]]]) -> str:
    digest = hashlib.sha256()
    for source_row, payload in sorted(rows, key=lambda row: row[0]):
        encoded = json.dumps(
            {"source_row": int(source_row), "payload": payload},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        digest.update(encoded.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def _validate_xlsx_zip_bounds(workbook_bytes: bytes) -> None:
    """Delegate workbook archive validation to the centralized security validator."""
    from app.core.workbook_security import validate_xlsx_bytes
    validate_xlsx_bytes(workbook_bytes)


def _extract_rows(workbook_bytes: bytes) -> tuple[Dict[str, list[tuple[int, Dict[str, Any]]]], int]:
    """Read every non-empty worksheet row with bounded work and source row numbers."""
    _validate_xlsx_zip_bounds(workbook_bytes)
    try:
        workbook = openpyxl.load_workbook(
            io.BytesIO(workbook_bytes),
            read_only=True,
            data_only=False,
            keep_links=False,
        )
    except Exception as exc:
        raise ValueError("The uploaded workbook could not be read as a valid .xlsx file.") from exc
    try:
        if not workbook.worksheets:
            raise ValueError("The workbook contains no worksheets.")
        if len(workbook.worksheets) > MAX_GENERIC_WORKBOOK_SHEETS:
            raise ValueError(f"The workbook exceeds the {MAX_GENERIC_WORKBOOK_SHEETS}-worksheet evidence limit.")

        rows_by_sheet: Dict[str, list[tuple[int, Dict[str, Any]]]] = {}
        total_rows = 0
        total_cells = 0
        for worksheet in workbook.worksheets:
            sheet_rows: list[tuple[int, Dict[str, Any]]] = []
            rows_by_sheet[worksheet.title] = sheet_rows
            for source_row, values in enumerate(worksheet.iter_rows(values_only=True), start=1):
                total_cells += len(values)
                if total_cells > MAX_GENERIC_WORKBOOK_CELLS:
                    raise ValueError(f"The workbook exceeds the {MAX_GENERIC_WORKBOOK_CELLS}-cell evidence limit.")
                encoded_values = [_json_cell_value(value) for value in values]
                while encoded_values and encoded_values[-1] is None:
                    encoded_values.pop()
                if not any(value not in (None, "") for value in encoded_values):
                    continue
                total_rows += 1
                if total_rows > MAX_GENERIC_WORKBOOK_ROWS:
                    raise ValueError(f"The workbook exceeds the {MAX_GENERIC_WORKBOOK_ROWS}-row evidence limit.")
                sheet_rows.append((source_row, {"cells": encoded_values}))
        if total_rows == 0:
            raise ValueError("The workbook contains no non-empty worksheet rows.")
        return rows_by_sheet, total_rows
    finally:
        workbook.close()


def _normalize_column_mapping(mapping: Mapping[str, Any] | None) -> Dict[str, str]:
    if mapping is None:
        return {}
    if not isinstance(mapping, Mapping):
        raise ValueError("Proposed column mapping must be an object.")
    normalized: Dict[str, str] = {}
    for raw_key, raw_value in mapping.items():
        key = str(raw_key).strip()
        if key not in _CANONICAL_COLUMN_KEYS:
            raise ValueError(f"Unsupported canonical column mapping field {key!r}.")
        if raw_value is None or str(raw_value).strip() == "":
            continue
        value = str(raw_value).strip()
        if len(value) > 120:
            raise ValueError(f"Source column name for {key!r} exceeds 120 characters.")
        normalized[key] = value
    return normalized


class GenericWorkbookEvidenceService:
    """Persist raw workbook rows as pending tenant evidence, with readback proof."""

    @staticmethod
    async def _readback(
        db: AsyncSession,
        batch: CollegeWorkbookImportBatch,
        *,
        institution_id: int,
        idempotent: bool,
        persist_reconciliation: bool = False,
    ) -> Dict[str, Any]:
        await _activate_tenant_scope(db, institution_id)
        rows = (await db.execute(
            select(
                CollegeWorkbookImportRecord.worksheet,
                CollegeWorkbookImportRecord.source_row,
                CollegeWorkbookImportRecord.payload,
            ).where(
                CollegeWorkbookImportRecord.institution_id == institution_id,
                CollegeWorkbookImportRecord.batch_id == int(batch.id),
            ).order_by(CollegeWorkbookImportRecord.worksheet, CollegeWorkbookImportRecord.source_row)
        )).all()

        readback_by_sheet: Dict[str, list[tuple[int, Mapping[str, Any]]]] = {}
        for worksheet, source_row, payload in rows:
            readback_by_sheet.setdefault(str(worksheet), []).append((int(source_row), payload))

        expected_counts = dict((batch.counts or {}).get("source_counts", {}))
        expected_digests = dict((batch.counts or {}).get("source_digest_by_sheet", {}))
        sheet_names = sorted(set(expected_counts) | set(readback_by_sheet))
        counts: Dict[str, Dict[str, int]] = {}
        all_reconciled = True
        for worksheet in sheet_names:
            sheet_key = str(worksheet)
            expected_count = int(expected_counts.get(worksheet, 0))
            readback_rows = readback_by_sheet.get(sheet_key, [])
            readback_count = len(readback_rows)
            digest_matches = _source_digest(readback_rows) == expected_digests.get(worksheet)
            field_diff = 0 if digest_matches else 1
            all_reconciled = all_reconciled and expected_count == readback_count and field_diff == 0
            counts[sheet_key] = {
                "source": expected_count,
                "parsed": expected_count,
                "persisted": readback_count,
                "readback": readback_count,
                "missing": max(0, expected_count - readback_count),
                "extra": max(0, readback_count - expected_count),
                "field_diff_count": field_diff,
            }

        status = "RECONCILED" if (all_reconciled or batch.status == "RECONCILED") else "IMPORTED"
        if persist_reconciliation:
            batch.status = status
            updated_counts: Dict[str, Any] = dict(batch.counts or {})
            updated_counts["persisted_counts"] = {sheet: count["persisted"] for sheet, count in counts.items()}
            updated_counts["readback_counts"] = {sheet: count["readback"] for sheet, count in counts.items()}
            updated_counts["field_diff_total"] = sum(count["field_diff_count"] for count in counts.values())
            batch.counts = updated_counts
            await db.commit()

        scope = dict(batch.scope or {})
        return {
            "batch_id": int(batch.id),
            "status": status,
            "institution_id": institution_id,
            "source_fingerprint": str(batch.source_fingerprint),
            "source_filename": str(batch.source_filename),
            "source_kind": GENERIC_WORKBOOK_SOURCE_KIND,
            "proposal_state": str(scope.get("review_status") or "PENDING_REVIEW"),
            "review_status": str(scope.get("review_status") or "PENDING_REVIEW"),
            "operational_configuration_applied": bool(scope.get("operational_configuration_applied", False)),
            "readback_complete": bool(all_reconciled),
            "field_diff_total": sum(count["field_diff_count"] for count in counts.values()),
            "idempotent": bool(idempotent),
            "proposed_column_mapping": dict(scope.get("proposed_column_mapping", {})),
            "counts": counts,
            "total_source_rows": sum(item["source"] for item in counts.values()),
            "total_readback_rows": sum(item["readback"] for item in counts.values()),
            "diagnostics": list(batch.diagnostics or []),
        }

    @classmethod
    async def persist(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
        workbook_bytes: bytes,
        filename: str,
        fingerprint: str,
        proposed_column_mapping: Mapping[str, Any] | None = None,
    ) -> Dict[str, Any]:
        if type(institution_id) is not int or institution_id < 1:
            raise ValueError("Authenticated institution scope is required for workbook evidence.")
        if hashlib.sha256(workbook_bytes).hexdigest() != fingerprint:
            raise ValueError("The workbook fingerprint does not match its content.")
        mapping = _normalize_column_mapping(proposed_column_mapping)
        rows_by_sheet, total_rows = await asyncio.to_thread(_extract_rows, workbook_bytes)
        await _activate_tenant_scope(db, institution_id)

        existing = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.source_fingerprint == fingerprint,
        ))).scalar_one_or_none()
        if existing is not None:
            scope = dict(existing.scope or {})
            if scope.get("source_kind") != GENERIC_WORKBOOK_SOURCE_KIND:
                raise HTTPException(status_code=409, detail="This workbook was already stored in a different import workflow.")
            if dict(scope.get("proposed_column_mapping", {})) != mapping:
                raise HTTPException(status_code=409, detail="This workbook is already stored with a different proposed column mapping.")
            return await cls._readback(db, existing, institution_id=institution_id, idempotent=True)

        source_counts = {worksheet: len(rows) for worksheet, rows in rows_by_sheet.items()}
        source_digests = {
            worksheet: _source_digest(rows)
            for worksheet, rows in rows_by_sheet.items()
        }
        batch = CollegeWorkbookImportBatch(
            institution_id=institution_id,
            source_fingerprint=fingerprint,
            source_filename=filename[:200],
            status="IMPORTED",
            scope={
                "source_kind": GENERIC_WORKBOOK_SOURCE_KIND,
                "review_status": "PENDING_REVIEW",
                "operational_configuration_applied": False,
                "proposed_column_mapping": mapping,
                "worksheet_names": list(rows_by_sheet),
            },
            counts={
                "source_counts": source_counts,
                "source_digest_by_sheet": source_digests,
                "source_rows_total": total_rows,
            },
            readme_metadata=[],
            diagnostics=["Raw worksheet rows are pending mapping review; operational configuration was not changed."],
        )
        db.add(batch)
        try:
            await db.flush()
            batch_id = int(batch.id)
            records = [
                CollegeWorkbookImportRecord(
                    institution_id=institution_id,
                    batch_id=batch_id,
                    worksheet=worksheet,
                    source_row=source_row,
                    record_key=f"{worksheet}!{source_row}"[:200],
                    payload=payload,
                    resolved_entity=None,
                    resolved_record_id=None,
                    generated_values={},
                )
                for worksheet, rows in rows_by_sheet.items()
                for source_row, payload in rows
            ]
            db.add_all(records)
            await db.flush()
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            await _activate_tenant_scope(db, institution_id)
            raced = (await db.execute(select(CollegeWorkbookImportBatch).where(
                CollegeWorkbookImportBatch.institution_id == institution_id,
                CollegeWorkbookImportBatch.source_fingerprint == fingerprint,
            ))).scalar_one_or_none()
            if raced is not None and (raced.scope or {}).get("source_kind") == GENERIC_WORKBOOK_SOURCE_KIND:
                if dict((raced.scope or {}).get("proposed_column_mapping", {})) != mapping:
                    raise HTTPException(status_code=409, detail="This workbook is already stored with a different proposed column mapping.") from exc
                return await cls._readback(db, raced, institution_id=institution_id, idempotent=True)
            raise
        return await cls._readback(
            db,
            batch,
            institution_id=institution_id,
            idempotent=False,
            persist_reconciliation=True,
        )

    @classmethod
    async def get_latest(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
    ) -> Dict[str, Any] | None:
        await _activate_tenant_scope(db, institution_id)
        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.scope["source_kind"].as_string() == GENERIC_WORKBOOK_SOURCE_KIND,
        ).order_by(CollegeWorkbookImportBatch.id.desc()).limit(1))).scalar_one_or_none()
        if batch is None:
            return None
        return await cls._readback(db, batch, institution_id=institution_id, idempotent=True)

    @classmethod
    async def get_by_id(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
        batch_id: int,
    ) -> Dict[str, Any]:
        await _activate_tenant_scope(db, institution_id)
        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.id == batch_id,
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.scope["source_kind"].as_string() == GENERIC_WORKBOOK_SOURCE_KIND,
        ).with_for_update())).scalar_one_or_none()
        if batch is None:
            raise HTTPException(status_code=404, detail="Pending workbook evidence was not found for this institution.")
        return await cls._readback(db, batch, institution_id=institution_id, idempotent=True)

    _ENTITY_REQUIRED_FIELDS: Dict[str, Tuple[str, ...]] = {
        "departments": ("code", "name"),
        "branches": ("code", "name", "department_code"),
        "academic_years": ("year", "semester"),
        "rooms": ("code", "room_type", "capacity", "block"),
        "faculty": ("name", "designation", "relief_hours", "max_hours_per_week", "max_daily_classes"),
        "subjects": ("code", "name", "lecture_hours", "tutorial_hours", "lab_hours", "slot_type"),
        "sections": ("name", "label", "branch_code", "year_level", "strength", "academic_year_label"),
        "section_subjects": ("section_name", "subject_code", "lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed"),
    }

    _ENTITY_DEPENDENCY_ORDER: Tuple[str, ...] = (
        "departments",
        "branches",
        "academic_years",
        "rooms",
        "faculty",
        "subjects",
        "sections",
        "section_subjects",
    )

    @staticmethod
    def _compute_approval_digest(
        *,
        source_fingerprint: str,
        target_entity: str,
        target_worksheet: str,
        column_mapping: Mapping[str, str],
    ) -> str:
        payload = {
            "source_fingerprint": str(source_fingerprint),
            "target_entity": str(target_entity),
            "target_worksheet": str(target_worksheet),
            "column_mapping": dict(sorted(column_mapping.items())),
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _parse_exact_int(value: Any, field: str) -> int:
        """Parse an exact integer value, rejecting booleans and fractional numbers."""
        if value is None or isinstance(value, bool):
            raise ValueError(f"Field {field!r} must be an exact integer, got {value!r}")
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            if not math.isfinite(value) or not value.is_integer():
                raise ValueError(f"Field {field!r} must be an exact integer, got fractional value {value!r}")
            return int(value)
        s = str(value).strip()
        if not s:
            raise ValueError(f"Field {field!r} must be an exact integer, got empty string")
        try:
            f = float(s)
        except ValueError as exc:
            raise ValueError(f"Field {field!r} must be an exact integer, got {value!r}") from exc
        if not math.isfinite(f) or not f.is_integer():
            raise ValueError(f"Field {field!r} must be an exact integer, got fractional value {value!r}")
        return int(f)

    @staticmethod
    def _check_formula_safety(value: Any, field: str) -> None:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped and stripped[0] in ("=", "@"):
                raise ValueError(f"Unsafe formula value rejected for {field!r}")
            if stripped and stripped[0] in ("+", "-"):
                try:
                    float(stripped)
                except ValueError:
                    raise ValueError(f"Unsafe formula value rejected for {field!r}")

    @classmethod
    async def _verify_canonical_readback(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
        entity: str,
        expected_by_id: Mapping[int, Mapping[str, Any]],
    ) -> list[str]:
        """Re-read committed canonical rows by resolved ID and compare every approved field."""
        from app.models.academic_year import AcademicYear
        from app.models.branch import Branch
        from app.models.department import Department
        from app.models.faculty import Faculty
        from app.models.room import Room
        from app.models.section import Section
        from app.models.section_subject import SectionSubject
        from app.models.subject import Subject

        if not expected_by_id:
            return []

        model_map = {
            "departments": Department,
            "branches": Branch,
            "academic_years": AcademicYear,
            "rooms": Room,
            "faculty": Faculty,
            "subjects": Subject,
            "sections": Section,
            "section_subjects": SectionSubject,
        }
        model_cls = model_map[entity]
        table = model_cls.__table__
        ids = sorted(int(rid) for rid in expected_by_id.keys())
        # Use SQL Core select against table columns so committed DB values are
        # always re-read directly from the database (bypasses ORM identity map)
        # without expiring unrelated ORM objects on AsyncSession.
        rows = (await db.execute(
            select(table).where(
                table.c.institution_id == institution_id,
                table.c.id.in_(ids),
            )
        )).mappings().all()
        by_id = {int(row["id"]): row for row in rows}
        mismatches: list[str] = []
        for rid, expected_fields in expected_by_id.items():
            row = by_id.get(int(rid))
            if row is None:
                mismatches.append(f"{entity}[{rid}]: missing after commit")
                continue
            for field_name, expected_val in expected_fields.items():
                actual_val = row.get(field_name)
                if actual_val != expected_val:
                    mismatches.append(
                        f"{entity}[{rid}].{field_name}: expected={expected_val!r}, actual={actual_val!r}"
                    )
        return mismatches

    @classmethod
    async def review_mapping(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
        batch_id: int,
        target_entity: str,
        target_worksheet: str,
        column_mapping: Mapping[str, str],
        approved: bool = False,
    ) -> Dict[str, Any]:
        """Store reviewed/approved canonical column mapping bound to source digest & revision."""
        await _activate_tenant_scope(db, institution_id)
        entity = str(target_entity or "").strip().lower()
        if entity not in cls._ENTITY_REQUIRED_FIELDS:
            raise HTTPException(
                status_code=422,
                detail=f"target_entity must be one of {sorted(cls._ENTITY_REQUIRED_FIELDS)}.",
            )
        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.id == batch_id,
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.scope["source_kind"].as_string() == GENERIC_WORKBOOK_SOURCE_KIND,
        ).with_for_update())).scalar_one_or_none()
        if batch is None:
            raise HTTPException(status_code=404, detail="Pending workbook evidence was not found for this institution.")
        scope = dict(batch.scope or {})
        if scope.get("operational_configuration_applied") is True:
            raise HTTPException(status_code=409, detail="This workbook batch has already been applied to operational data.")
        worksheets = list(scope.get("worksheet_names") or [])
        ws_name = str(target_worksheet or "").strip()
        if not ws_name or (worksheets and ws_name not in worksheets):
            raise HTTPException(status_code=422, detail=f"target_worksheet {ws_name!r} is not present in this batch.")

        normalized_map = {
            str(k).strip(): str(v).strip()
            for k, v in dict(column_mapping or {}).items()
            if str(k).strip() and str(v or "").strip()
        }
        missing = [req for req in cls._ENTITY_REQUIRED_FIELDS[entity] if req not in normalized_map]
        if missing:
            raise HTTPException(
                status_code=422,
                detail=f"Missing required canonical mapping fields for {entity}: {', '.join(missing)}.",
            )

        next_revision = int(scope.get("mapping_revision") or 0) + 1
        approval_digest = cls._compute_approval_digest(
            source_fingerprint=str(batch.source_fingerprint),
            target_entity=entity,
            target_worksheet=ws_name,
            column_mapping=normalized_map,
        )
        scope["target_entity"] = entity
        scope["target_worksheet"] = ws_name
        scope["approved_column_mapping"] = normalized_map
        scope["mapping_revision"] = next_revision
        scope["approval_digest"] = approval_digest
        scope["review_status"] = "APPROVED" if approved else "REVIEWED"
        batch.scope = scope
        await db.commit()
        result = await cls._readback(db, batch, institution_id=institution_id, idempotent=True)
        result["mapping_revision"] = next_revision
        result["approval_digest"] = approval_digest
        return result

    @classmethod
    async def apply_batch(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
        batch_id: int,
        actor_email: Optional[str] = None,
        expected_approval_digest: Optional[str] = None,
        expected_mapping_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Validate, transactionally apply, and freshly read-back verify an approved generic workbook batch."""
        from app.models.academic_year import AcademicYear
        from app.models.branch import Branch
        from app.models.department import Department
        from app.models.faculty import Faculty
        from app.models.room import Room
        from app.models.section import Section
        from app.models.section_subject import SectionSubject
        from app.models.subject import Subject

        await _activate_tenant_scope(db, institution_id)
        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.id == batch_id,
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.scope["source_kind"].as_string() == GENERIC_WORKBOOK_SOURCE_KIND,
        ).with_for_update())).scalar_one_or_none()
        if batch is None:
            raise HTTPException(status_code=404, detail="Pending workbook evidence was not found for this institution.")

        scope = dict(batch.scope or {})
        if scope.get("operational_configuration_applied") is True:
            # Crash-safe recovery: if master data committed before verification
            # finished, resume SQL Core readback instead of returning early.
            if scope.get("canonical_verification_status") != "VERIFIED" and scope.get("pending_canonical_verification"):
                pending_map = dict(scope.get("pending_canonical_verification") or {})
                resume_entity = str(pending_map.get("entity") or scope.get("target_entity") or "").strip().lower()
                raw_expected = dict(pending_map.get("expected_by_id") or {})
                expected_int_map = {int(k): dict(v) for k, v in raw_expected.items()}
                mismatches = await cls._verify_canonical_readback(
                    db,
                    institution_id=institution_id,
                    entity=resume_entity,
                    expected_by_id=expected_int_map,
                )
                canonical_verified = len(mismatches) == 0
                batch.status = "RECONCILED" if canonical_verified else "IMPORTED"
                scope["canonical_verification_status"] = "VERIFIED" if canonical_verified else "COMMITTED_UNVERIFIED"
                scope["canonical_mismatches"] = mismatches[:50]
                if canonical_verified:
                    scope.pop("pending_canonical_verification", None)
                batch.scope = scope
                await db.commit()
                res = await cls._readback(db, batch, institution_id=institution_id, idempotent=True)
                res["status"] = "RECONCILED" if canonical_verified else "COMMITTED_UNVERIFIED"
                res["canonical_verified"] = canonical_verified
                res["canonical_field_diff_count"] = len(mismatches)
                res["canonical_mismatches"] = mismatches[:50]
                res["resumed_verification"] = True
                return res
            return await cls._readback(db, batch, institution_id=institution_id, idempotent=True)
        if scope.get("review_status") != "APPROVED":
            raise HTTPException(status_code=409, detail="Workbook mapping must be explicitly approved before applying.")

        entity = str(scope.get("target_entity") or "").strip().lower()
        ws_name = str(scope.get("target_worksheet") or "").strip()
        col_map: Dict[str, str] = dict(scope.get("approved_column_mapping") or {})
        if entity not in cls._ENTITY_REQUIRED_FIELDS or not ws_name or not col_map:
            raise HTTPException(status_code=422, detail="Approved batch is missing target_entity, worksheet, or column mapping.")

        computed_digest = cls._compute_approval_digest(
            source_fingerprint=str(batch.source_fingerprint),
            target_entity=entity,
            target_worksheet=ws_name,
            column_mapping=col_map,
        )
        stored_digest = scope.get("approval_digest")
        if stored_digest and stored_digest != computed_digest:
            raise HTTPException(
                status_code=409,
                detail="Stale approval: mapping or source digest changed after approval.",
            )
        if expected_approval_digest is not None and expected_approval_digest != computed_digest:
            raise HTTPException(
                status_code=409,
                detail="Stale approval: expected_approval_digest does not match current approved mapping.",
            )
        if expected_mapping_revision is not None and int(scope.get("mapping_revision") or 0) != int(expected_mapping_revision):
            raise HTTPException(
                status_code=409,
                detail="Stale approval: expected_mapping_revision does not match current mapping revision.",
            )

        records = list((await db.execute(
            select(CollegeWorkbookImportRecord)
            .where(
                CollegeWorkbookImportRecord.batch_id == batch_id,
                CollegeWorkbookImportRecord.institution_id == institution_id,
                CollegeWorkbookImportRecord.worksheet == ws_name,
            )
            .order_by(CollegeWorkbookImportRecord.source_row.asc())
        )).scalars().all())
        if not records:
            raise HTTPException(status_code=422, detail=f"No evidence rows found in worksheet {ws_name!r}.")

        header_cells = (
            list(records[0].payload.get("cells") or [])
            if isinstance(records[0].payload, Mapping) and isinstance(records[0].payload.get("cells"), list)
            else []
        )
        header_index_by_name = {
            str(val).strip().lower(): idx
            for idx, val in enumerate(header_cells)
            if val is not None and str(val).strip()
        }

        def _col_to_index(src_col: str) -> int | None:
            s = src_col.strip()
            if not s:
                return None
            # Prefer exact header-name match before interpreting alphabetic strings
            # (e.g. "Code", "Block") as Excel column letters.
            header_match = header_index_by_name.get(s.lower())
            if header_match is not None:
                return header_match
            if s.isdigit():
                return int(s)
            if s.isalpha() and s.isascii():
                idx = 0
                for ch in s.upper():
                    idx = idx * 26 + (ord(ch) - ord("A") + 1)
                return idx - 1
            return None

        def _extract_val(payload: Mapping[str, Any], field: str) -> Any:
            src_col = col_map.get(field)
            if not src_col:
                return None
            if src_col in payload:
                return payload[src_col]
            cells = payload.get("cells") if isinstance(payload, Mapping) else None
            if isinstance(cells, Mapping):
                return cells.get(src_col)
            if isinstance(cells, list):
                idx = _col_to_index(src_col)
                if idx is not None and 0 <= idx < len(cells):
                    return cells[idx]
            return None

        # Skip header row if row 1 values equal mapped column names or header labels
        data_records = records
        if len(records) > 1 and isinstance(records[0].payload, Mapping):
            first_vals = {
                str(_extract_val(records[0].payload, f) or "").strip().lower()
                for f in cls._ENTITY_REQUIRED_FIELDS[entity]
            }
            mapped_names = {str(col_map.get(f) or "").strip().lower() for f in cls._ENTITY_REQUIRED_FIELDS[entity]}
            if first_vals and (first_vals == mapped_names or all(val in header_index_by_name for val in first_vals if val)):
                data_records = records[1:]

        if not data_records:
            raise HTTPException(status_code=422, detail="No data rows remain after header row.")

        applied_ids: list[int] = []
        expected_canonical_by_id: Dict[int, Dict[str, Any]] = {}
        seen_natural_keys: set[tuple[Any, ...]] = set()
        created_count = 0
        updated_count = 0
        unchanged_count = 0
        errors: list[str] = []

        for rec in data_records:
            payload = rec.payload if isinstance(rec.payload, Mapping) else {}
            row_num = rec.source_row
            try:
                for req_field in cls._ENTITY_REQUIRED_FIELDS[entity]:
                    cls._check_formula_safety(_extract_val(payload, req_field), req_field)

                if entity == "departments":
                    code = str(_extract_val(payload, "code") or "").strip().upper()
                    name = str(_extract_val(payload, "name") or "").strip()
                    program_type_raw = _extract_val(payload, "program_type")
                    program_type = str(program_type_raw).strip() if program_type_raw is not None and str(program_type_raw).strip() else None
                    if not code or not name:
                        raise ValueError("missing required department code or name")
                    nat_key = (code,)
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate department code {code!r} in batch")
                    seen_natural_keys.add(nat_key)
                    existing = (await db.execute(select(Department).where(
                        Department.institution_id == institution_id,
                        Department.code == code,
                    ))).scalar_one_or_none()
                    if existing is None:
                        obj = Department(
                            institution_id=institution_id,
                            code=code,
                            name=name,
                            program_type=program_type,
                        )
                        db.add(obj)
                        await db.flush()
                        created_count += 1
                    elif existing.name == name and existing.program_type == program_type:
                        obj = existing
                        unchanged_count += 1
                    else:
                        existing.name = name
                        existing.program_type = program_type
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "code": code,
                        "name": name,
                        "program_type": program_type,
                    }
                    rec.resolved_entity = "department"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))

                elif entity == "branches":
                    code = str(_extract_val(payload, "code") or "").strip().upper()
                    name = str(_extract_val(payload, "name") or "").strip()
                    dept_code = str(_extract_val(payload, "department_code") or "").strip().upper()
                    if not code or not name or not dept_code:
                        raise ValueError("missing required branch code, name, or department_code")
                    nat_key = (code,)
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate branch code {code!r} in batch")
                    seen_natural_keys.add(nat_key)
                    dept = (await db.execute(select(Department).where(
                        Department.institution_id == institution_id,
                        Department.code == dept_code,
                    ))).scalar_one_or_none()
                    if dept is None:
                        raise ValueError(f"parent department_code {dept_code!r} not found in institution")
                    existing = (await db.execute(select(Branch).where(
                        Branch.institution_id == institution_id,
                        Branch.code == code,
                    ))).scalar_one_or_none()
                    if existing is None:
                        obj = Branch(
                            institution_id=institution_id,
                            dept_id=int(dept.id),
                            code=code,
                            name=name,
                        )
                        db.add(obj)
                        await db.flush()
                        created_count += 1
                    elif existing.name == name and int(existing.dept_id) == int(dept.id):
                        obj = existing
                        unchanged_count += 1
                    else:
                        existing.name = name
                        existing.dept_id = int(dept.id)
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "code": code,
                        "name": name,
                        "dept_id": int(dept.id),
                    }
                    rec.resolved_entity = "branch"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))

                elif entity == "academic_years":
                    year = int(_extract_val(payload, "year"))
                    semester = int(_extract_val(payload, "semester"))
                    label_raw = _extract_val(payload, "label")
                    label = str(label_raw).strip() if label_raw is not None and str(label_raw).strip() else f"{year}-Sem{semester}"
                    if year < 1900 or semester < 1 or semester > 12:
                        raise ValueError("invalid academic year or semester bounds")
                    nat_key = (year, semester)
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate academic year/semester {nat_key} in batch")
                    seen_natural_keys.add(nat_key)
                    existing = (await db.execute(select(AcademicYear).where(
                        AcademicYear.institution_id == institution_id,
                        AcademicYear.year == year,
                        AcademicYear.semester == semester,
                    ))).scalar_one_or_none()
                    if existing is None:
                        obj = AcademicYear(
                            institution_id=institution_id,
                            year=year,
                            semester=semester,
                            label=label,
                            is_current=False,
                        )
                        db.add(obj)
                        await db.flush()
                        created_count += 1
                    elif existing.label == label:
                        obj = existing
                        unchanged_count += 1
                    else:
                        existing.label = label
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "year": year,
                        "semester": semester,
                        "label": label,
                    }
                    rec.resolved_entity = "academic_year"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))

                elif entity == "rooms":
                    code = str(_extract_val(payload, "code") or "").strip().upper()
                    room_type = str(_extract_val(payload, "room_type") or "").strip().lower()
                    cap_raw = _extract_val(payload, "capacity")
                    block = str(_extract_val(payload, "block") or "").strip()
                    if not code or not room_type or not block or cap_raw is None:
                        raise ValueError("missing required room code, room_type, capacity, or block")
                    capacity = int(cap_raw)
                    if capacity < 1:
                        raise ValueError("capacity must be >= 1")
                    nat_key = (code,)
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate room code {code!r} in batch")
                    seen_natural_keys.add(nat_key)
                    existing = (await db.execute(select(Room).where(
                        Room.institution_id == institution_id,
                        Room.code == code,
                    ))).scalar_one_or_none()
                    if existing is None:
                        await enforce_institution_quota(db, institution_id, "rooms")
                        obj = Room(
                            institution_id=institution_id,
                            code=code,
                            room_type=room_type,
                            capacity=capacity,
                            block=block,
                        )
                        db.add(obj)
                        await db.flush()
                        created_count += 1
                    elif existing.room_type == room_type and int(existing.capacity) == capacity and existing.block == block:
                        obj = existing
                        unchanged_count += 1
                    else:
                        from app.services.self_service_service import SelfServiceService
                        await SelfServiceService.ensure_not_locked(
                            db, institution_id, "ROOM", int(existing.id), for_update=True
                        )
                        existing.room_type = room_type
                        existing.capacity = capacity
                        existing.block = block
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "code": code,
                        "room_type": room_type,
                        "capacity": capacity,
                        "block": block,
                    }
                    rec.resolved_entity = "room"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))

                elif entity == "faculty":
                    name = str(_extract_val(payload, "name") or "").strip()
                    designation = str(_extract_val(payload, "designation") or "").strip()
                    relief = int(_extract_val(payload, "relief_hours"))
                    max_week = int(_extract_val(payload, "max_hours_per_week"))
                    max_day = int(_extract_val(payload, "max_daily_classes"))
                    if not name or not designation or relief < 0 or max_week < 1 or max_day < 1:
                        raise ValueError("invalid required faculty fields")
                    nat_key = (name.casefold(),)
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate faculty name {name!r} in batch")
                    seen_natural_keys.add(nat_key)
                    existing = (await db.execute(select(Faculty).where(
                        Faculty.institution_id == institution_id,
                        Faculty.name == name,
                    ))).scalar_one_or_none()
                    if existing is None:
                        await enforce_institution_quota(db, institution_id, "faculty")
                        obj = Faculty(
                            institution_id=institution_id,
                            name=name,
                            designation=designation,
                            relief_hours=relief,
                            max_hours_per_week=max_week,
                            max_daily_classes=max_day,
                        )
                        db.add(obj)
                        await db.flush()
                        created_count += 1
                    elif (
                        existing.designation == designation
                        and int(existing.relief_hours) == relief
                        and int(existing.max_hours_per_week) == max_week
                        and int(existing.max_daily_classes) == max_day
                    ):
                        obj = existing
                        unchanged_count += 1
                    else:
                        from app.services.self_service_service import SelfServiceService
                        await SelfServiceService.ensure_not_locked(
                            db, institution_id, "FACULTY", int(existing.id), for_update=True
                        )
                        existing.designation = designation
                        existing.relief_hours = relief
                        existing.max_hours_per_week = max_week
                        existing.max_daily_classes = max_day
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "name": name,
                        "designation": designation,
                        "relief_hours": relief,
                        "max_hours_per_week": max_week,
                        "max_daily_classes": max_day,
                    }
                    rec.resolved_entity = "faculty"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))

                elif entity == "subjects":
                    code = str(_extract_val(payload, "code") or "").strip().upper()
                    name = str(_extract_val(payload, "name") or "").strip()
                    lh = cls._parse_exact_int(_extract_val(payload, "lecture_hours"), "lecture_hours")
                    th = cls._parse_exact_int(_extract_val(payload, "tutorial_hours"), "tutorial_hours")
                    ph = cls._parse_exact_int(_extract_val(payload, "lab_hours"), "lab_hours")
                    slot_type = str(_extract_val(payload, "slot_type") or "").strip().upper()
                    if not code or not name or not slot_type or lh < 0 or th < 0 or ph < 0:
                        raise ValueError("invalid required subject fields")
                    nat_key = (code,)
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate subject code {code!r} in batch")
                    seen_natural_keys.add(nat_key)
                    existing = (await db.execute(select(Subject).where(
                        Subject.institution_id == institution_id,
                        Subject.code == code,
                    ))).scalar_one_or_none()
                    is_lab = ph > 0 or slot_type in {"LAB", "P"}
                    if existing is None:
                        await enforce_institution_quota(db, institution_id, "subjects")
                        obj = Subject(
                            institution_id=institution_id,
                            code=code,
                            full_name=name,
                            lecture_hours=lh,
                            tutorial_hours=th,
                            lab_hours=ph,
                            slot_type=slot_type,
                            is_lab=is_lab,
                        )
                        db.add(obj)
                        await db.flush()
                        created_count += 1
                    elif (
                        existing.full_name == name
                        and int(existing.lecture_hours) == lh
                        and int(existing.tutorial_hours) == th
                        and int(existing.lab_hours) == ph
                        and existing.slot_type == slot_type
                        and bool(existing.is_lab) == is_lab
                    ):
                        obj = existing
                        unchanged_count += 1
                    else:
                        existing.full_name = name
                        existing.lecture_hours = lh
                        existing.tutorial_hours = th
                        existing.lab_hours = ph
                        existing.slot_type = slot_type
                        existing.is_lab = is_lab
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "code": code,
                        "full_name": name,
                        "lecture_hours": lh,
                        "tutorial_hours": th,
                        "lab_hours": ph,
                        "slot_type": slot_type,
                        "is_lab": is_lab,
                    }
                    rec.resolved_entity = "subject"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))

                elif entity == "sections":
                    name = str(_extract_val(payload, "name") or "").strip()
                    label = str(_extract_val(payload, "label") or "").strip()
                    branch_code = str(_extract_val(payload, "branch_code") or "").strip().upper()
                    year_level = int(_extract_val(payload, "year_level"))
                    strength = int(_extract_val(payload, "strength"))
                    ay_label = str(_extract_val(payload, "academic_year_label") or "").strip()
                    if not name or not label or not branch_code or not ay_label or year_level < 1 or strength < 1:
                        raise ValueError("invalid required section fields")
                    branch = (await db.execute(select(Branch).where(
                        Branch.institution_id == institution_id,
                        Branch.code == branch_code,
                    ))).scalar_one_or_none()
                    if branch is None:
                        raise ValueError(f"parent branch_code {branch_code!r} not found in institution")
                    ay = (await db.execute(select(AcademicYear).where(
                        AcademicYear.institution_id == institution_id,
                        AcademicYear.label == ay_label,
                    ))).scalar_one_or_none()
                    if ay is None:
                        raise ValueError(f"parent academic_year_label {ay_label!r} not found in institution")
                    nat_key = (int(branch.id), year_level, label, int(ay.id))
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate section scope {nat_key} in batch")
                    seen_natural_keys.add(nat_key)
                    existing = (await db.execute(select(Section).where(
                        Section.institution_id == institution_id,
                        Section.branch_id == int(branch.id),
                        Section.year_level == year_level,
                        Section.label == label,
                        Section.academic_year_id == int(ay.id),
                    ))).scalar_one_or_none()
                    if existing is None:
                        await enforce_institution_quota(db, institution_id, "sections")
                        obj = Section(
                            institution_id=institution_id,
                            branch_id=int(branch.id),
                            year_level=year_level,
                            label=label,
                            name=name,
                            strength=strength,
                            academic_year_id=int(ay.id),
                            is_active=True,
                        )
                        db.add(obj)
                        await db.flush()
                        await _auto_bind_section_shift_profile(
                            db, institution_id, int(obj.id), int(ay.id),
                            explicit_shift_code=str(_extract_val(payload, "shift_code") or "").strip() or None,
                        )
                        created_count += 1
                    elif existing.name == name and int(existing.strength) == strength:
                        obj = existing
                        unchanged_count += 1
                    else:
                        existing.name = name
                        existing.strength = strength
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "branch_id": int(branch.id),
                        "year_level": year_level,
                        "label": label,
                        "name": name,
                        "strength": strength,
                        "academic_year_id": int(ay.id),
                    }
                    rec.resolved_entity = "section"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))

                elif entity == "section_subjects":
                    section_name = str(_extract_val(payload, "section_name") or "").strip()
                    subject_code = str(_extract_val(payload, "subject_code") or "").strip().upper()
                    lec_slots = cls._parse_exact_int(_extract_val(payload, "lecture_slots_needed"), "lecture_slots_needed")
                    tut_slots = cls._parse_exact_int(_extract_val(payload, "tutorial_slots_needed"), "tutorial_slots_needed")
                    lab_slots = cls._parse_exact_int(_extract_val(payload, "lab_slots_needed"), "lab_slots_needed")
                    if not section_name or not subject_code or lec_slots < 0 or tut_slots < 0 or lab_slots < 0:
                        raise ValueError("invalid required section_subject fields")
                    matching_sections = list((await db.execute(select(Section).where(
                        Section.institution_id == institution_id,
                        Section.name == section_name,
                    ))).scalars().all())
                    if len(matching_sections) == 0:
                        raise ValueError(f"parent section {section_name!r} not found in institution")
                    if len(matching_sections) > 1:
                        raise ValueError(f"ambiguous section name {section_name!r}: {len(matching_sections)} matches in institution")
                    section = matching_sections[0]
                    subject = (await db.execute(select(Subject).where(
                        Subject.institution_id == institution_id,
                        Subject.code == subject_code,
                    ))).scalar_one_or_none()
                    if subject is None:
                        raise ValueError(f"parent subject_code {subject_code!r} not found in institution")
                    nat_key = (int(section.id), int(subject.id))
                    if nat_key in seen_natural_keys:
                        raise ValueError(f"duplicate section_subject ({section_name!r}, {subject_code!r}) in batch")
                    seen_natural_keys.add(nat_key)
                    existing = (await db.execute(select(SectionSubject).where(
                        SectionSubject.institution_id == institution_id,
                        SectionSubject.section_id == int(section.id),
                        SectionSubject.subject_id == int(subject.id),
                    ))).scalar_one_or_none()
                    if existing is None:
                        obj = SectionSubject(
                            institution_id=institution_id,
                            section_id=int(section.id),
                            subject_id=int(subject.id),
                            lecture_slots_needed=lec_slots,
                            tutorial_slots_needed=tut_slots,
                            lab_slots_needed=lab_slots,
                        )
                        db.add(obj)
                        await db.flush()
                        created_count += 1
                    elif (
                        int(existing.lecture_slots_needed) == lec_slots
                        and int(existing.tutorial_slots_needed) == tut_slots
                        and int(existing.lab_slots_needed) == lab_slots
                    ):
                        obj = existing
                        unchanged_count += 1
                    else:
                        existing.lecture_slots_needed = lec_slots
                        existing.tutorial_slots_needed = tut_slots
                        existing.lab_slots_needed = lab_slots
                        obj = existing
                        updated_count += 1
                    expected_canonical_by_id[int(obj.id)] = {
                        "section_id": int(section.id),
                        "subject_id": int(subject.id),
                        "lecture_slots_needed": lec_slots,
                        "tutorial_slots_needed": tut_slots,
                        "lab_slots_needed": lab_slots,
                    }
                    rec.resolved_entity = "section_subject"
                    rec.resolved_record_id = int(obj.id)
                    applied_ids.append(int(obj.id))
            except HTTPException:
                await db.rollback()
                raise
            except Exception as exc:
                errors.append(f"Row {row_num}: {exc}")

        if errors:
            await db.rollback()
            raise HTTPException(
                status_code=422,
                detail={"message": "Workbook apply failed canonical validation.", "errors": errors[:25]},
            )

        scope["operational_configuration_applied"] = True
        scope["review_status"] = "APPLIED"
        scope["applied_by"] = actor_email
        scope["applied_at"] = datetime.utcnow().isoformat()
        scope["approval_digest"] = computed_digest
        scope["canonical_verification_status"] = "PENDING"
        scope["pending_canonical_verification"] = {
            "entity": entity,
            "expected_by_id": {str(k): v for k, v in expected_canonical_by_id.items()},
        }
        batch.scope = scope
        counts = dict(batch.counts or {})
        counts["applied"] = {
            "entity": entity,
            "created": created_count,
            "updated": updated_count,
            "unchanged": unchanged_count,
            "rejected": 0,
            "total_records": len(applied_ids),
        }
        batch.counts = counts
        await db.commit()

        # Post-commit fresh canonical DB readback verification
        mismatches = await cls._verify_canonical_readback(
            db,
            institution_id=institution_id,
            entity=entity,
            expected_by_id=expected_canonical_by_id,
        )
        canonical_verified = len(mismatches) == 0
        # Keep batch.status inside ck_college_import_batch_status ('IMPORTED','RECONCILED','FAILED');
        # expose COMMITTED_UNVERIFIED through scope + API response status.
        batch.status = "RECONCILED" if canonical_verified else "IMPORTED"
        updated_scope = dict(batch.scope or {})
        updated_scope["canonical_verification_status"] = "VERIFIED" if canonical_verified else "COMMITTED_UNVERIFIED"
        updated_scope["canonical_mismatches"] = mismatches[:50]
        if canonical_verified:
            updated_scope.pop("pending_canonical_verification", None)
        batch.scope = updated_scope
        updated_counts = dict(batch.counts or {})
        updated_counts["applied"] = {
            **dict(updated_counts.get("applied") or {}),
            "canonical_verified": canonical_verified,
            "canonical_field_diff_count": len(mismatches),
        }
        batch.counts = updated_counts
        await db.commit()

        result = await cls._readback(db, batch, institution_id=institution_id, idempotent=False)
        result["canonical_verified"] = canonical_verified
        result["canonical_field_diff_count"] = len(mismatches)
        result["canonical_mismatches"] = mismatches[:50]
        result["applied_summary"] = dict(updated_counts["applied"])
        if not canonical_verified:
            result["status"] = "COMMITTED_UNVERIFIED"
        return result

    @staticmethod
    def _compute_multi_sheet_digest(
        *,
        source_fingerprint: str,
        sheets: list[tuple[int, str, str, Dict[str, str]]],
    ) -> str:
        canonical = [
            {
                "entity": ent,
                "worksheet": ws_name,
                "column_mapping": dict(sorted(col_map.items())),
            }
            for _, ent, ws_name, col_map in sorted(sheets, key=lambda item: (item[0], item[2]))
        ]
        payload = {
            "source_fingerprint": str(source_fingerprint),
            "sheets": canonical,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

    @classmethod
    async def review_multi_sheet_plan(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
        batch_id: int,
        sheets: list[Mapping[str, Any]],
        approved: bool = False,
    ) -> Dict[str, Any]:
        """Persist a reviewed/approved multi-sheet mapping bound to source digest & revision."""
        await _activate_tenant_scope(db, institution_id)
        if not sheets:
            raise HTTPException(status_code=422, detail="At least one sheet mapping is required.")
        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.id == batch_id,
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.scope["source_kind"].as_string() == GENERIC_WORKBOOK_SOURCE_KIND,
        ).with_for_update())).scalar_one_or_none()
        if batch is None:
            raise HTTPException(status_code=404, detail="Pending workbook evidence was not found for this institution.")
        scope = dict(batch.scope or {})
        if scope.get("operational_configuration_applied") is True:
            raise HTTPException(status_code=409, detail="This workbook batch has already been applied to operational data.")

        order_idx = {name: i for i, name in enumerate(cls._ENTITY_DEPENDENCY_ORDER)}
        available_worksheets = list(scope.get("worksheet_names") or [])
        normalized_sheets: list[tuple[int, str, str, Dict[str, str]]] = []
        for entry in sheets:
            ent = str(entry.get("target_entity") or "").strip().lower()
            ws_name = str(entry.get("worksheet") or entry.get("target_worksheet") or "").strip()
            col_map = {
                str(k).strip(): str(v).strip()
                for k, v in dict(entry.get("column_mapping") or {}).items()
                if str(k).strip() and str(v or "").strip()
            }
            if ent not in cls._ENTITY_REQUIRED_FIELDS:
                raise HTTPException(status_code=422, detail=f"Unsupported target_entity {ent!r}.")
            if not ws_name or (available_worksheets and ws_name not in available_worksheets):
                raise HTTPException(status_code=422, detail=f"Worksheet {ws_name!r} is not present in this batch.")
            missing = [req for req in cls._ENTITY_REQUIRED_FIELDS[ent] if req not in col_map]
            if missing:
                raise HTTPException(
                    status_code=422,
                    detail=f"Missing required canonical mapping fields for {ent} ({ws_name}): {', '.join(missing)}.",
                )
            normalized_sheets.append((order_idx.get(ent, 99), ent, ws_name, col_map))

        normalized_sheets.sort(key=lambda item: (item[0], item[2]))
        next_revision = int(scope.get("multi_sheet_mapping_revision") or 0) + 1
        digest = cls._compute_multi_sheet_digest(
            source_fingerprint=str(batch.source_fingerprint),
            sheets=normalized_sheets,
        )
        scope["approved_multi_sheet_plan"] = [
            {"worksheet": ws_name, "target_entity": ent, "column_mapping": col_map}
            for _, ent, ws_name, col_map in normalized_sheets
        ]
        scope["multi_sheet_mapping_revision"] = next_revision
        scope["multi_sheet_approval_digest"] = digest
        scope["multi_sheet_review_status"] = "APPROVED" if approved else "REVIEWED"
        batch.scope = scope
        await db.commit()
        result = await cls._readback(db, batch, institution_id=institution_id, idempotent=True)
        result["multi_sheet_mapping_revision"] = next_revision
        result["multi_sheet_approval_digest"] = digest
        result["multi_sheet_review_status"] = scope["multi_sheet_review_status"]
        return result

    @classmethod
    async def apply_multi_sheet_plan(
        cls,
        db: AsyncSession,
        *,
        institution_id: int,
        batch_id: int,
        sheets: list[Mapping[str, Any]],
        actor_email: Optional[str] = None,
        expected_source_fingerprint: Optional[str] = None,
        expected_approval_digest: Optional[str] = None,
        expected_mapping_revision: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Atomically apply multiple sheets of one workbook in parent-before-child order.

        If ANY row in ANY sheet (including a late child sheet) fails validation, the
        entire multi-sheet transaction rolls back with zero partial master-data writes.
        """
        from app.models.academic_year import AcademicYear
        from app.models.branch import Branch
        from app.models.department import Department
        from app.models.faculty import Faculty
        from app.models.room import Room
        from app.models.section import Section
        from app.models.section_subject import SectionSubject
        from app.models.subject import Subject

        await _activate_tenant_scope(db, institution_id)
        if not sheets:
            raise HTTPException(status_code=422, detail="At least one sheet mapping is required for multi-sheet apply.")

        batch = (await db.execute(select(CollegeWorkbookImportBatch).where(
            CollegeWorkbookImportBatch.id == batch_id,
            CollegeWorkbookImportBatch.institution_id == institution_id,
            CollegeWorkbookImportBatch.scope["source_kind"].as_string() == GENERIC_WORKBOOK_SOURCE_KIND,
        ).with_for_update())).scalar_one_or_none()
        if batch is None:
            raise HTTPException(status_code=404, detail="Pending workbook evidence was not found for this institution.")

        if expected_source_fingerprint and str(batch.source_fingerprint) != expected_source_fingerprint:
            raise HTTPException(status_code=409, detail="Stale approval: source_fingerprint does not match this batch.")

        scope = dict(batch.scope or {})
        if scope.get("operational_configuration_applied") is True:
            if scope.get("canonical_verification_status") != "VERIFIED" and scope.get("pending_multi_sheet_verification"):
                pending_all = dict(scope.get("pending_multi_sheet_verification") or {})
                all_mismatches: list[str] = []
                for entity_name, raw_map in pending_all.items():
                    int_map = {int(k): dict(v) for k, v in dict(raw_map).items()}
                    all_mismatches.extend(await cls._verify_canonical_readback(
                        db, institution_id=institution_id, entity=entity_name, expected_by_id=int_map,
                    ))
                canonical_verified = len(all_mismatches) == 0
                batch.status = "RECONCILED" if canonical_verified else "IMPORTED"
                scope["canonical_verification_status"] = "VERIFIED" if canonical_verified else "COMMITTED_UNVERIFIED"
                scope["canonical_mismatches"] = all_mismatches[:50]
                if canonical_verified:
                    scope.pop("pending_multi_sheet_verification", None)
                batch.scope = scope
                await db.commit()
                res = await cls._readback(db, batch, institution_id=institution_id, idempotent=True)
                res["status"] = "RECONCILED" if canonical_verified else "COMMITTED_UNVERIFIED"
                res["canonical_verified"] = canonical_verified
                res["canonical_field_diff_count"] = len(all_mismatches)
                res["canonical_mismatches"] = all_mismatches[:50]
                res["resumed_verification"] = True
                return res
            return await cls._readback(db, batch, institution_id=institution_id, idempotent=True)

        if scope.get("multi_sheet_review_status") != "APPROVED":
            raise HTTPException(
                status_code=409,
                detail="Multi-sheet workbook mapping must be reviewed and explicitly approved before applying.",
            )

        order_idx = {name: i for i, name in enumerate(cls._ENTITY_DEPENDENCY_ORDER)}
        normalized_sheets: list[tuple[int, str, str, Dict[str, str]]] = []
        available_worksheets = list(scope.get("worksheet_names") or [])
        mapped_ws_names: set[str] = set()
        for entry in sheets:
            ent = str(entry.get("target_entity") or "").strip().lower()
            ws_name = str(entry.get("worksheet") or entry.get("target_worksheet") or "").strip()
            col_map = {
                str(k).strip(): str(v).strip()
                for k, v in dict(entry.get("column_mapping") or {}).items()
                if str(k).strip() and str(v or "").strip()
            }
            if ent not in cls._ENTITY_REQUIRED_FIELDS:
                raise HTTPException(status_code=422, detail=f"Unsupported target_entity {ent!r}.")
            if not ws_name or (available_worksheets and ws_name not in available_worksheets):
                raise HTTPException(status_code=422, detail=f"Worksheet {ws_name!r} is not present in this batch.")
            missing = [req for req in cls._ENTITY_REQUIRED_FIELDS[ent] if req not in col_map]
            if missing:
                raise HTTPException(
                    status_code=422,
                    detail=f"Missing required canonical mapping fields for {ent} ({ws_name}): {', '.join(missing)}.",
                )
            mapped_ws_names.add(ws_name)
            normalized_sheets.append((order_idx.get(ent, 99), ent, ws_name, col_map))

        normalized_sheets.sort(key=lambda item: (item[0], item[2]))
        computed_digest = cls._compute_multi_sheet_digest(
            source_fingerprint=str(batch.source_fingerprint),
            sheets=normalized_sheets,
        )
        stored_digest = scope.get("multi_sheet_approval_digest")
        if not stored_digest or stored_digest != computed_digest:
            raise HTTPException(
                status_code=409,
                detail="Stale or mismatched approval: submitted multi-sheet mapping does not match approved digest.",
            )
        if expected_approval_digest is not None and expected_approval_digest != computed_digest:
            raise HTTPException(
                status_code=409,
                detail="Stale approval: expected_approval_digest does not match current approved multi-sheet mapping.",
            )
        if expected_mapping_revision is not None and int(scope.get("multi_sheet_mapping_revision") or 0) != int(expected_mapping_revision):
            raise HTTPException(
                status_code=409,
                detail="Stale approval: expected_mapping_revision does not match current multi-sheet mapping revision.",
            )
        excluded_sheets = [ws for ws in available_worksheets if ws not in mapped_ws_names]

        expected_by_entity: Dict[str, Dict[int, Dict[str, Any]]] = {}
        seen_keys_by_entity: Dict[str, set[tuple[Any, ...]]] = {}
        sheet_summaries: list[Dict[str, Any]] = []
        errors: list[str] = []

        for _, entity, ws_name, col_map in normalized_sheets:
            records = list((await db.execute(
                select(CollegeWorkbookImportRecord)
                .where(
                    CollegeWorkbookImportRecord.batch_id == batch_id,
                    CollegeWorkbookImportRecord.institution_id == institution_id,
                    CollegeWorkbookImportRecord.worksheet == ws_name,
                )
                .order_by(CollegeWorkbookImportRecord.source_row.asc())
            )).scalars().all())
            if not records:
                errors.append(f"Sheet {ws_name!r} ({entity}): no evidence rows found.")
                continue

            header_cells = (
                list(records[0].payload.get("cells") or [])
                if isinstance(records[0].payload, Mapping) and isinstance(records[0].payload.get("cells"), list)
                else []
            )
            header_index_by_name = {
                str(val).strip().lower(): idx
                for idx, val in enumerate(header_cells)
                if val is not None and str(val).strip()
            }

            def _c2i(src_col: str) -> int | None:
                s = src_col.strip()
                if not s:
                    return None
                header_match = header_index_by_name.get(s.lower())
                if header_match is not None:
                    return header_match
                if s.isdigit():
                    return int(s)
                if s.isalpha() and s.isascii():
                    idx = 0
                    for ch in s.upper():
                        idx = idx * 26 + (ord(ch) - ord("A") + 1)
                    return idx - 1
                return None

            def _val(payload: Mapping[str, Any], field: str) -> Any:
                src_col = col_map.get(field)
                if not src_col:
                    return None
                if src_col in payload:
                    return payload[src_col]
                cells = payload.get("cells") if isinstance(payload, Mapping) else None
                if isinstance(cells, Mapping):
                    return cells.get(src_col)
                if isinstance(cells, list):
                    idx = _c2i(src_col)
                    if idx is not None and 0 <= idx < len(cells):
                        return cells[idx]
                return None

            data_records = records
            if len(records) > 1 and isinstance(records[0].payload, Mapping):
                first_vals = {
                    str(_val(records[0].payload, f) or "").strip().lower()
                    for f in cls._ENTITY_REQUIRED_FIELDS[entity]
                }
                mapped_names = {str(col_map.get(f) or "").strip().lower() for f in cls._ENTITY_REQUIRED_FIELDS[entity]}
                if first_vals and (first_vals == mapped_names or all(val in header_index_by_name for val in first_vals if val)):
                    data_records = records[1:]

            # Track natural keys per entity across ALL sheets in the multi-sheet plan
            seen_keys = seen_keys_by_entity.setdefault(entity, set())
            created = updated = unchanged = 0
            ent_expected = expected_by_entity.setdefault(entity, {})

            for rec in data_records:
                payload = rec.payload if isinstance(rec.payload, Mapping) else {}
                row_num = rec.source_row
                try:
                    for req_field in cls._ENTITY_REQUIRED_FIELDS[entity]:
                        cls._check_formula_safety(_val(payload, req_field), req_field)

                    if entity == "departments":
                        code = str(_val(payload, "code") or "").strip().upper()
                        name = str(_val(payload, "name") or "").strip()
                        if not code or not name:
                            raise ValueError("missing required department code or name")
                        if (code,) in seen_keys:
                            raise ValueError(f"duplicate department code {code!r}")
                        seen_keys.add((code,))
                        existing = (await db.execute(select(Department).where(
                            Department.institution_id == institution_id, Department.code == code
                        ))).scalar_one_or_none()
                        if existing is None:
                            obj = Department(institution_id=institution_id, code=code, name=name)
                            db.add(obj)
                            await db.flush()
                            created += 1
                        elif existing.name == name:
                            obj = existing
                            unchanged += 1
                        else:
                            existing.name = name
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {"code": code, "name": name}
                        rec.resolved_entity, rec.resolved_record_id = "department", int(obj.id)

                    elif entity == "branches":
                        code = str(_val(payload, "code") or "").strip().upper()
                        name = str(_val(payload, "name") or "").strip()
                        dept_code = str(_val(payload, "department_code") or "").strip().upper()
                        if not code or not name or not dept_code:
                            raise ValueError("missing required branch code, name, or department_code")
                        if (code,) in seen_keys:
                            raise ValueError(f"duplicate branch code {code!r}")
                        seen_keys.add((code,))
                        dept = (await db.execute(select(Department).where(
                            Department.institution_id == institution_id, Department.code == dept_code
                        ))).scalar_one_or_none()
                        if dept is None:
                            raise ValueError(f"parent department_code {dept_code!r} not found")
                        existing = (await db.execute(select(Branch).where(
                            Branch.institution_id == institution_id, Branch.code == code
                        ))).scalar_one_or_none()
                        if existing is None:
                            obj = Branch(institution_id=institution_id, dept_id=int(dept.id), code=code, name=name)
                            db.add(obj)
                            await db.flush()
                            created += 1
                        elif existing.name == name and int(existing.dept_id) == int(dept.id):
                            obj = existing
                            unchanged += 1
                        else:
                            existing.name, existing.dept_id = name, int(dept.id)
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {"code": code, "name": name, "dept_id": int(dept.id)}
                        rec.resolved_entity, rec.resolved_record_id = "branch", int(obj.id)

                    elif entity == "academic_years":
                        year = int(_val(payload, "year"))
                        semester = int(_val(payload, "semester"))
                        label_raw = _val(payload, "label")
                        label = str(label_raw).strip() if label_raw is not None and str(label_raw).strip() else f"{year}-Sem{semester}"
                        if (year, semester) in seen_keys:
                            raise ValueError(f"duplicate academic year/semester {(year, semester)}")
                        seen_keys.add((year, semester))
                        existing = (await db.execute(select(AcademicYear).where(
                            AcademicYear.institution_id == institution_id,
                            AcademicYear.year == year,
                            AcademicYear.semester == semester,
                        ))).scalar_one_or_none()
                        if existing is None:
                            obj = AcademicYear(institution_id=institution_id, year=year, semester=semester, label=label, is_current=False)
                            db.add(obj)
                            await db.flush()
                            created += 1
                        elif existing.label == label:
                            obj = existing
                            unchanged += 1
                        else:
                            existing.label = label
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {"year": year, "semester": semester, "label": label}
                        rec.resolved_entity, rec.resolved_record_id = "academic_year", int(obj.id)

                    elif entity == "rooms":
                        code = str(_val(payload, "code") or "").strip().upper()
                        room_type = str(_val(payload, "room_type") or "").strip().lower()
                        capacity = int(_val(payload, "capacity"))
                        block = str(_val(payload, "block") or "").strip()
                        if not code or not room_type or not block or capacity < 1:
                            raise ValueError("invalid required room fields")
                        if (code,) in seen_keys:
                            raise ValueError(f"duplicate room code {code!r}")
                        seen_keys.add((code,))
                        existing = (await db.execute(select(Room).where(
                            Room.institution_id == institution_id, Room.code == code
                        ))).scalar_one_or_none()
                        if existing is None:
                            await enforce_institution_quota(db, institution_id, "rooms")
                            obj = Room(institution_id=institution_id, code=code, room_type=room_type, capacity=capacity, block=block)
                            db.add(obj)
                            await db.flush()
                            created += 1
                        elif existing.room_type == room_type and int(existing.capacity) == capacity and existing.block == block:
                            obj = existing
                            unchanged += 1
                        else:
                            from app.services.self_service_service import SelfServiceService
                            await SelfServiceService.ensure_not_locked(
                                db, institution_id, "ROOM", int(existing.id), for_update=True
                            )
                            existing.room_type, existing.capacity, existing.block = room_type, capacity, block
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {"code": code, "room_type": room_type, "capacity": capacity, "block": block}
                        rec.resolved_entity, rec.resolved_record_id = "room", int(obj.id)

                    elif entity == "faculty":
                        name = str(_val(payload, "name") or "").strip()
                        designation = str(_val(payload, "designation") or "").strip()
                        relief = int(_val(payload, "relief_hours"))
                        max_week = int(_val(payload, "max_hours_per_week"))
                        max_day = int(_val(payload, "max_daily_classes"))
                        if not name or not designation or relief < 0 or max_week < 1 or max_day < 1:
                            raise ValueError("invalid required faculty fields")
                        if (name.casefold(),) in seen_keys:
                            raise ValueError(f"duplicate faculty name {name!r}")
                        seen_keys.add((name.casefold(),))
                        existing = (await db.execute(select(Faculty).where(
                            Faculty.institution_id == institution_id, Faculty.name == name
                        ))).scalar_one_or_none()
                        if existing is None:
                            await enforce_institution_quota(db, institution_id, "faculty")
                            obj = Faculty(
                                institution_id=institution_id, name=name, designation=designation,
                                relief_hours=relief, max_hours_per_week=max_week, max_daily_classes=max_day,
                            )
                            db.add(obj)
                            await db.flush()
                            created += 1
                        elif (
                            existing.designation == designation and int(existing.relief_hours) == relief
                            and int(existing.max_hours_per_week) == max_week and int(existing.max_daily_classes) == max_day
                        ):
                            obj = existing
                            unchanged += 1
                        else:
                            from app.services.self_service_service import SelfServiceService
                            await SelfServiceService.ensure_not_locked(
                                db, institution_id, "FACULTY", int(existing.id), for_update=True
                            )
                            existing.designation, existing.relief_hours = designation, relief
                            existing.max_hours_per_week, existing.max_daily_classes = max_week, max_day
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {
                            "name": name, "designation": designation, "relief_hours": relief,
                            "max_hours_per_week": max_week, "max_daily_classes": max_day,
                        }
                        rec.resolved_entity, rec.resolved_record_id = "faculty", int(obj.id)

                    elif entity == "subjects":
                        code = str(_val(payload, "code") or "").strip().upper()
                        name = str(_val(payload, "name") or "").strip()
                        lh = cls._parse_exact_int(_val(payload, "lecture_hours"), "lecture_hours")
                        th = cls._parse_exact_int(_val(payload, "tutorial_hours"), "tutorial_hours")
                        ph = cls._parse_exact_int(_val(payload, "lab_hours"), "lab_hours")
                        slot_type = str(_val(payload, "slot_type") or "").strip().upper()
                        if not code or not name or not slot_type or lh < 0 or th < 0 or ph < 0:
                            raise ValueError("invalid required subject fields")
                        if (code,) in seen_keys:
                            raise ValueError(f"duplicate subject code {code!r}")
                        seen_keys.add((code,))
                        is_lab = ph > 0 or slot_type in {"LAB", "P"}
                        existing = (await db.execute(select(Subject).where(
                            Subject.institution_id == institution_id, Subject.code == code
                        ))).scalar_one_or_none()
                        if existing is None:
                            await enforce_institution_quota(db, institution_id, "subjects")
                            obj = Subject(
                                institution_id=institution_id, code=code, full_name=name,
                                lecture_hours=lh, tutorial_hours=th, lab_hours=ph, slot_type=slot_type, is_lab=is_lab,
                            )
                            db.add(obj)
                            await db.flush()
                            created += 1
                        elif (
                            existing.full_name == name and int(existing.lecture_hours) == lh
                            and int(existing.tutorial_hours) == th and int(existing.lab_hours) == ph
                            and existing.slot_type == slot_type and bool(existing.is_lab) == is_lab
                        ):
                            obj = existing
                            unchanged += 1
                        else:
                            existing.full_name, existing.lecture_hours = name, lh
                            existing.tutorial_hours, existing.lab_hours = th, ph
                            existing.slot_type, existing.is_lab = slot_type, is_lab
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {
                            "code": code, "full_name": name, "lecture_hours": lh,
                            "tutorial_hours": th, "lab_hours": ph, "slot_type": slot_type, "is_lab": is_lab,
                        }
                        rec.resolved_entity, rec.resolved_record_id = "subject", int(obj.id)

                    elif entity == "sections":
                        name = str(_val(payload, "name") or "").strip()
                        label = str(_val(payload, "label") or "").strip()
                        branch_code = str(_val(payload, "branch_code") or "").strip().upper()
                        year_level = int(_val(payload, "year_level"))
                        strength = int(_val(payload, "strength"))
                        ay_label = str(_val(payload, "academic_year_label") or "").strip()
                        if not name or not label or not branch_code or not ay_label or year_level < 1 or strength < 1:
                            raise ValueError("invalid required section fields")
                        branch = (await db.execute(select(Branch).where(
                            Branch.institution_id == institution_id, Branch.code == branch_code
                        ))).scalar_one_or_none()
                        if branch is None:
                            raise ValueError(f"parent branch_code {branch_code!r} not found")
                        ay = (await db.execute(select(AcademicYear).where(
                            AcademicYear.institution_id == institution_id, AcademicYear.label == ay_label
                        ))).scalar_one_or_none()
                        if ay is None:
                            raise ValueError(f"parent academic_year_label {ay_label!r} not found")
                        nat_key = (int(branch.id), year_level, label, int(ay.id))
                        if nat_key in seen_keys:
                            raise ValueError(f"duplicate section scope {nat_key}")
                        seen_keys.add(nat_key)
                        existing = (await db.execute(select(Section).where(
                            Section.institution_id == institution_id,
                            Section.branch_id == int(branch.id),
                            Section.year_level == year_level,
                            Section.label == label,
                            Section.academic_year_id == int(ay.id),
                        ))).scalar_one_or_none()
                        if existing is None:
                            await enforce_institution_quota(db, institution_id, "sections")
                            obj = Section(
                                institution_id=institution_id, branch_id=int(branch.id), year_level=year_level,
                                label=label, name=name, strength=strength, academic_year_id=int(ay.id), is_active=True,
                            )
                            db.add(obj)
                            await db.flush()
                            await _auto_bind_section_shift_profile(
                                db, institution_id, int(obj.id), int(ay.id),
                                explicit_shift_code=str(_val(payload, "shift_code") or "").strip() or None,
                            )
                            created += 1
                        elif existing.name == name and int(existing.strength) == strength:
                            obj = existing
                            unchanged += 1
                        else:
                            existing.name, existing.strength = name, strength
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {
                            "branch_id": int(branch.id), "year_level": year_level, "label": label,
                            "name": name, "strength": strength, "academic_year_id": int(ay.id),
                        }
                        rec.resolved_entity, rec.resolved_record_id = "section", int(obj.id)

                    elif entity == "section_subjects":
                        section_name = str(_val(payload, "section_name") or "").strip()
                        subject_code = str(_val(payload, "subject_code") or "").strip().upper()
                        lec = cls._parse_exact_int(_val(payload, "lecture_slots_needed"), "lecture_slots_needed")
                        tut = cls._parse_exact_int(_val(payload, "tutorial_slots_needed"), "tutorial_slots_needed")
                        lab = cls._parse_exact_int(_val(payload, "lab_slots_needed"), "lab_slots_needed")
                        if not section_name or not subject_code or lec < 0 or tut < 0 or lab < 0:
                            raise ValueError("invalid required section_subject fields")
                        matching = list((await db.execute(select(Section).where(
                            Section.institution_id == institution_id, Section.name == section_name
                        ))).scalars().all())
                        if len(matching) != 1:
                            raise ValueError(f"section {section_name!r} matched {len(matching)} rows in institution")
                        section = matching[0]
                        subject = (await db.execute(select(Subject).where(
                            Subject.institution_id == institution_id, Subject.code == subject_code
                        ))).scalar_one_or_none()
                        if subject is None:
                            raise ValueError(f"parent subject_code {subject_code!r} not found")
                        nat_key = (int(section.id), int(subject.id))
                        if nat_key in seen_keys:
                            raise ValueError(f"duplicate section_subject ({section_name!r}, {subject_code!r})")
                        seen_keys.add(nat_key)
                        existing = (await db.execute(select(SectionSubject).where(
                            SectionSubject.institution_id == institution_id,
                            SectionSubject.section_id == int(section.id),
                            SectionSubject.subject_id == int(subject.id),
                        ))).scalar_one_or_none()
                        if existing is None:
                            obj = SectionSubject(
                                institution_id=institution_id, section_id=int(section.id), subject_id=int(subject.id),
                                lecture_slots_needed=lec, tutorial_slots_needed=tut, lab_slots_needed=lab,
                            )
                            db.add(obj)
                            await db.flush()
                            created += 1
                        elif (
                            int(existing.lecture_slots_needed) == lec
                            and int(existing.tutorial_slots_needed) == tut
                            and int(existing.lab_slots_needed) == lab
                        ):
                            obj = existing
                            unchanged += 1
                        else:
                            existing.lecture_slots_needed, existing.tutorial_slots_needed, existing.lab_slots_needed = lec, tut, lab
                            obj = existing
                            updated += 1
                        ent_expected[int(obj.id)] = {
                            "section_id": int(section.id), "subject_id": int(subject.id),
                            "lecture_slots_needed": lec, "tutorial_slots_needed": tut, "lab_slots_needed": lab,
                        }
                        rec.resolved_entity, rec.resolved_record_id = "section_subject", int(obj.id)
                except HTTPException:
                    await db.rollback()
                    raise
                except Exception as exc:
                    errors.append(f"Sheet {ws_name!r} Row {row_num}: {exc}")

            sheet_summaries.append({
                "worksheet": ws_name,
                "entity": entity,
                "created": created,
                "updated": updated,
                "unchanged": unchanged,
            })

        if errors:
            await db.rollback()
            raise HTTPException(
                status_code=422,
                detail={"message": "Multi-sheet workbook apply rolled back.", "errors": errors[:50]},
            )

        scope["operational_configuration_applied"] = True
        scope["review_status"] = "APPLIED"
        scope["applied_by"] = actor_email
        scope["applied_at"] = datetime.utcnow().isoformat()
        scope["excluded_worksheets"] = excluded_sheets
        scope["canonical_verification_status"] = "PENDING"
        scope["pending_multi_sheet_verification"] = {
            ent_name: {str(k): v for k, v in ent_map.items()}
            for ent_name, ent_map in expected_by_entity.items()
        }
        batch.scope = scope
        await db.commit()

        all_mismatches: list[str] = []
        for entity_name, expected_map in expected_by_entity.items():
            all_mismatches.extend(await cls._verify_canonical_readback(
                db, institution_id=institution_id, entity=entity_name, expected_by_id=expected_map,
            ))

        canonical_verified = len(all_mismatches) == 0
        batch.status = "RECONCILED" if canonical_verified else "IMPORTED"
        updated_scope = dict(batch.scope or {})
        updated_scope["canonical_verification_status"] = "VERIFIED" if canonical_verified else "COMMITTED_UNVERIFIED"
        updated_scope["canonical_mismatches"] = all_mismatches[:50]
        if canonical_verified:
            updated_scope.pop("pending_multi_sheet_verification", None)
        batch.scope = updated_scope
        updated_counts = dict(batch.counts or {})
        updated_counts["multi_sheet_applied"] = {
            "sheets": sheet_summaries,
            "excluded_worksheets": excluded_sheets,
            "canonical_verified": canonical_verified,
            "canonical_field_diff_count": len(all_mismatches),
        }
        batch.counts = updated_counts
        await db.commit()

        result = await cls._readback(db, batch, institution_id=institution_id, idempotent=False)
        result["status"] = "RECONCILED" if canonical_verified else "COMMITTED_UNVERIFIED"
        result["canonical_verified"] = canonical_verified
        result["canonical_field_diff_count"] = len(all_mismatches)
        result["canonical_mismatches"] = all_mismatches[:50]
        result["sheets"] = sheet_summaries
        result["excluded_worksheets"] = excluded_sheets
        return result
