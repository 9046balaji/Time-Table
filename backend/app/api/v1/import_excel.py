import asyncio
import hashlib
import os
import io
import json
import logging
import re
import tempfile
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Query, status, Depends, Body
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Dict, Any, Optional
from app.core.config import settings
from app.core.auth import require_roles
from app.core.database import get_db
from app.core.workbook_security import WorkbookSecurityError, validate_xlsx_bytes
from app.services.college_workbook_import_service import CollegeWorkbookImportService
from app.services.generic_workbook_evidence_service import GenericWorkbookEvidenceService
from app.services.institution_service import _activate_tenant_scope
from backend.parser.college_approval_mapping_report import extract_approval_mapping_package
from backend.parser.excel_parser import ExcelTimetableParser
from backend.solver.conflict_checker import ConflictChecker, faculty_identity_key

router = APIRouter()
logger = logging.getLogger(__name__)


def _authenticated_institution_id(actor: Dict[str, Any]) -> int:
    institution_id = actor.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authenticated institution scope is unavailable.")
    return institution_id


class CSE4ApprovalReviewDecisionRequest(BaseModel):
    decision: str
    approved_values: Dict[str, Any] = Field(default_factory=dict)
    reason: str
    revision: bool = False

MAX_FILE_SIZE_BYTES = 15 * 1024 * 1024  # 15 MB limit


def sanitize_filename(filename: str) -> str:
    """Sanitize uploaded filenames to prevent path traversal attacks."""
    clean_name = re.sub(r"[^\w\.-]", "_", filename)
    return clean_name[:100]


async def _read_upload_content(file: UploadFile, max_bytes: int) -> bytes:
    """Read at most one byte over the limit so oversized uploads cannot exhaust memory."""
    return await file.read(max_bytes + 1)


def _validated_excel_extension(filename: str) -> str:
    extension = os.path.splitext(filename)[1].lower()
    if extension == ".xls":
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Legacy .xls workbooks are not supported. Save the workbook as .xlsx and upload it again.",
        )
    if extension != ".xlsx":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Security Error: Only .xlsx workbook files are supported.",
        )
    return extension


def _validate_excel_container_header(content: bytes) -> None:
    """Delegate workbook archive validation to the centralized security validator."""
    try:
        validate_xlsx_bytes(content)
    except WorkbookSecurityError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("", response_model=Dict[str, Any])
async def import_excel_timetable(file: UploadFile = File(...)):
    raw_filename = file.filename or "uploaded_timetable.xlsx"
    clean_filename = sanitize_filename(raw_filename)
    extension = _validated_excel_extension(clean_filename)

    content = await _read_upload_content(file, settings.MAX_UPLOAD_SIZE_BYTES)
    if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Payload Error: Uploaded file exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)}MB."
        )

    if len(content) < 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parse Error: Uploaded payload is empty or corrupted."
        )

    # A .xlsx workbook is an OOXML ZIP package. OLE2 magic identifies legacy
    # .xls files and must not pass merely because the filename ends in .xlsx.
    _validate_excel_container_header(content)

    temp_dir = os.path.join(os.getcwd(), "scratch")
    os.makedirs(temp_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(delete=False, dir=temp_dir, prefix="uploaded_", suffix=extension) as tmp_buf:
        tmp_buf.write(content)
        temp_filepath = tmp_buf.name

    try:
        def _parse_and_check(path: str):
            parser = ExcelTimetableParser()
            parsed = parser.parse_file(path)
            checker = ConflictChecker()
            det_report = checker.detect(parsed)
            matrix_full = checker.generate_constraint_satisfaction_matrix(
                parsed.raw_entries,
                context={"historical_cohort_inference": True},
            )
            matrix_json = {k: v for k, v in matrix_full.items() if k != "report"}
            return parsed, det_report, matrix_json

        parsed_res, report, constraint_matrix = await asyncio.to_thread(_parse_and_check, temp_filepath)

        details_json = [
            {
                "clash_type": d.clash_type,
                "type": d.clash_type,
                "day": d.day,
                "period": d.period,
                "key": d.key,
                "room": d.key if d.clash_type == "ROOM" else "",
                "faculty": d.key if d.clash_type == "FACULTY" else "",
                "section_a": d.section_a,
                "subject_a": d.subject_a,
                "section_b": d.section_b,
                "subject_b": d.subject_b,
                "message": d.message,
                "is_violation": d.is_violation
            }
            for d in report.details
        ]

        # Build Section Breakdown Report
        clash_sections = set()
        clash_rooms = set()
        clash_faculty = set()
        for d in report.details:
            clash_sections.add(d.section_a)
            clash_sections.add(d.section_b)
            if d.clash_type == "ROOM":
                clash_rooms.add(d.key)
            elif d.clash_type == "FACULTY":
                clash_faculty.add(d.key)

        sections_report = []
        for sec_name, slots in parsed_res.sections.items():
            rooms = sorted(list(set(s.room for s in slots if s.room)))
            faculty_members = sorted(list(set(f for s in slots for f in s.faculty_list if f)))
            subjects = sorted(list(set(s.subject_code for s in slots if s.subject_code and s.subject_code not in ["BREAK", "LUNCH"])))
            ct = slots[0].class_teacher if slots and hasattr(slots[0], "class_teacher") else ""

            l_count = sum(1 for s in slots if s.subject_type == "L")
            p_count = sum(1 for s in slots if s.subject_type in ["P", "T&P"])
            t_count = sum(1 for s in slots if s.subject_type == "T")
            other_count = max(0, len(slots) - l_count - p_count - t_count)

            sections_report.append({
                "name": sec_name,
                "total_slots": len(slots),
                "lecture_slots": l_count,
                "lab_slots": p_count,
                "tutorial_slots": t_count,
                "other_slots": other_count,
                "rooms": rooms,
                "faculty_count": len(faculty_members),
                "faculty_list": faculty_members,
                "subjects": subjects,
                "class_teacher": ct,
                "has_clash": sec_name in clash_sections,
            })
        sections_report.sort(key=lambda x: x["name"])

        # Build Faculty Workload Report
        faculty_map = {}
        for s in parsed_res.raw_entries:
            for f in s.faculty_list:
                if not f or f in ["LIBRARY", "BREAK", "LUNCH"] or not faculty_identity_key(f):
                    continue
                if f not in faculty_map:
                    faculty_map[f] = {
                        "name": f,
                        "total_hours": 0,
                        "sections": set(),
                        "subjects": set(),
                        "rooms": set(),
                    }
                faculty_map[f]["total_hours"] += 1
                faculty_map[f]["sections"].add(s.section)
                if s.subject_code and s.subject_code not in ["BREAK", "LUNCH"]:
                    faculty_map[f]["subjects"].add(s.subject_code)
                if s.room:
                    faculty_map[f]["rooms"].add(s.room)

        clash_faculty_norm = {k.strip().lower() for k in clash_faculty if k}
        faculty_report = [
            {
                "name": info["name"],
                "total_hours": info["total_hours"],
                "sections_count": len(info["sections"]),
                "sections": sorted(list(info["sections"])),
                "subjects": sorted(list(info["subjects"])),
                "rooms": sorted(list(info["rooms"])),
                "has_clash": info["name"].strip().lower() in clash_faculty_norm,
            }
            for info in faculty_map.values()
        ]
        faculty_report.sort(key=lambda x: x["name"])

        # Build Rooms Utilization Report
        rooms_map = {}
        for s in parsed_res.raw_entries:
            rm = s.room
            if not rm:
                continue
            if rm not in rooms_map:
                rooms_map[rm] = {
                    "code": rm,
                    "total_slots": 0,
                    "sections": set(),
                    "subjects": set(),
                }
            rooms_map[rm]["total_slots"] += 1
            rooms_map[rm]["sections"].add(s.section)
            if s.subject_code and s.subject_code not in ["BREAK", "LUNCH"]:
                rooms_map[rm]["subjects"].add(s.subject_code)

        observed_calendar_coords = {
            (str(s.day).strip().upper(), int(s.period))
            for s in parsed_res.raw_entries
            if getattr(s, "day", None) and getattr(s, "period", None) is not None and s.subject_code not in ["BREAK", "LUNCH"]
        }
        preview_weekly_capacity = len(observed_calendar_coords)
        rooms_report = [
            {
                "code": rm_info["code"],
                "total_slots": rm_info["total_slots"],
                "sections_count": len(rm_info["sections"]),
                "sections": sorted(list(rm_info["sections"])),
                "subjects": sorted(list(rm_info["subjects"])),
                "occupancy_rate": min(100, round((rm_info["total_slots"] / preview_weekly_capacity) * 100)) if preview_weekly_capacity > 0 else None,
                "has_clash": rm_info["code"] in clash_rooms,
            }
            for rm_info in rooms_map.values()
        ]
        rooms_report.sort(key=lambda x: x["code"])

        # Build Subjects Distribution Report
        subjects_map = {}
        for s in parsed_res.raw_entries:
            code = s.subject_code
            if not code or code in ["BREAK", "LUNCH"]:
                continue
            if code not in subjects_map:
                subjects_map[code] = {
                    "code": code,
                    "type": s.subject_type,
                    "total_slots": 0,
                    "sections": set(),
                    "faculty": set(),
                }
            subjects_map[code]["total_slots"] += 1
            subjects_map[code]["sections"].add(s.section)
            for f in s.faculty_list:
                if f:
                    subjects_map[code]["faculty"].add(f)

        subjects_report = [
            {
                "code": info["code"],
                "type": info["type"],
                "total_slots": info["total_slots"],
                "sections_count": len(info["sections"]),
                "sections": sorted(list(info["sections"])),
                "faculty_count": len(info["faculty"]),
                "faculty": sorted(list(info["faculty"])),
            }
            for info in subjects_map.values()
        ]
        subjects_report.sort(key=lambda x: x["code"])

        # Source-only reports may include faculty and room legends as candidates.
        # Keep these distinct from assigned faculty/rooms used by clash checks.
        faculty_candidate_occurrences = {}
        room_candidate_occurrences = {}
        for slot in parsed_res.raw_entries:
            occurrence_id = slot.teaching_session_id or f"{slot.section}:{slot.day}:{slot.period}:{slot.subject_code}"
            for candidate in slot.faculty_candidates:
                if not candidate:
                    continue
                item = faculty_candidate_occurrences.setdefault(candidate, {"occurrences": set(), "sections": set(), "subjects": set()})
                item["occurrences"].add(occurrence_id)
                item["sections"].add(slot.section)
                if slot.subject_code:
                    item["subjects"].add(slot.subject_code)
            if slot.room_candidate:
                item = room_candidate_occurrences.setdefault(slot.room_candidate, {"occurrences": set(), "sections": set()})
                item["occurrences"].add(occurrence_id)
                item["sections"].add(slot.section)

        faculty_candidates_report = [
            {
                "name": name,
                "candidate_only": True,
                "occurrence_count": len(item["occurrences"]),
                "sections": sorted(item["sections"]),
                "subjects": sorted(item["subjects"]),
            }
            for name, item in sorted(faculty_candidate_occurrences.items())
        ]
        room_candidates_report = [
            {
                "code": code,
                "candidate_only": True,
                "occurrence_count": len(item["occurrences"]),
                "sections": sorted(item["sections"]),
            }
            for code, item in sorted(room_candidate_occurrences.items())
        ]

        calendar_evidence = parsed_res.calendar_evidence or {}
        calendar_warnings = [
            "Break and lunch headers are not imported as year/shift period-calendar configuration. "
            "Review the source evidence and save approved calendars separately before timetable generation."
        ]
        for warning in calendar_evidence.get("warnings", []):
            if warning not in calendar_warnings:
                calendar_warnings.append(warning)

        return {
            "filename": clean_filename,
            "source_fingerprint": hashlib.sha256(content).hexdigest(),
            "total_sections": parsed_res.total_sections,
            "total_slots": parsed_res.total_slots,
            "total_faculty": len(faculty_report),
            "total_rooms": len(rooms_report),
            "total_subjects": len(subjects_report),
            "faculty_mappings": len(parsed_res.faculty_mappings),
            "import_fidelity": {
                "status": parsed_res.import_fidelity_status,
                "roundtrip_metadata_present": parsed_res.roundtrip_metadata_present,
                "warnings": list(parsed_res.import_fidelity_warnings),
            },
            "calendar_configuration": {
                "status": "NOT_IMPORTED",
                "preview_only": True,
                "scope_status": calendar_evidence.get("scope_status", "UNRESOLVED"),
                "source_format": calendar_evidence.get("source_format"),
                "academic_year_id": calendar_evidence.get("academic_year_id"),
                "term": calendar_evidence.get("term"),
                "shift_code": calendar_evidence.get("shift_code"),
                "proposed_shift_code": calendar_evidence.get("proposed_shift_code"),
                "profiles": calendar_evidence.get("profiles", []),
                "diagnostics": calendar_evidence.get("diagnostics", []),
                "warnings": calendar_warnings,
                "source_data_status": calendar_evidence.get("source_data_status"),
            },
            "hard_violations": report.total_hard_violations,
            "room_clashes": report.room_clashes,
            # room_clashes counts every overlap; only physical ones are violations.
            "physical_room_clashes": report.physical_room_clashes,
            "joint_section_slots": report.joint_section_slots,
            "faculty_clashes": report.faculty_clashes,
            "status": "VALID" if report.total_hard_violations == 0 else "NEEDS_FIX",
            "clash_details": details_json,
            "constraint_matrix": constraint_matrix,
            "sections_report": sections_report,
            "faculty_report": faculty_report,
            "faculty_candidates_report": faculty_candidates_report,
            "rooms_report": rooms_report,
            "room_candidates_report": room_candidates_report,
            "subjects_report": subjects_report,
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Excel Parsing Failed: Structural error detected in sheet layouts. ({str(e)})"
        )
    finally:
        if os.path.exists(temp_filepath):
            try:
                os.remove(temp_filepath)
            except Exception:
                pass


@router.post("/evidence/commit", response_model=Dict[str, Any])
async def commit_generic_workbook_evidence(
    file: UploadFile = File(...),
    expected_sha256: str = Form(..., min_length=64, max_length=64),
    proposed_column_mapping: str = Form("{}", max_length=5000),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    """Store raw workbook rows as pending evidence for the authenticated tenant.

    This generic path never applies mapped values to operational master data.
    """
    filename = sanitize_filename(file.filename or "institution_workbook.xlsx")
    _validated_excel_extension(filename)
    content = await _read_upload_content(file, settings.MAX_UPLOAD_SIZE_BYTES)
    if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded workbook exceeds the configured size limit.",
        )
    if len(content) < 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded workbook is empty or corrupted.")
    _validate_excel_container_header(content)
    fingerprint = hashlib.sha256(content).hexdigest()
    if expected_sha256.strip().lower() != fingerprint:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The workbook changed after preview. Preview the current file again before committing.",
        )
    try:
        mapping = json.loads(proposed_column_mapping)
    except (TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Proposed column mapping must be valid JSON.") from exc
    if not isinstance(mapping, dict):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Proposed column mapping must be a JSON object.")

    institution_id = _authenticated_institution_id(actor)
    prior_tenant = db.info.get("institution_id")
    try:
        return await GenericWorkbookEvidenceService.persist(
            db,
            institution_id=institution_id,
            workbook_bytes=content,
            filename=filename,
            fingerprint=fingerprint,
            proposed_column_mapping=mapping,
        )
    except HTTPException:
        await db.rollback()
        raise
    except (ValueError, KeyError) as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        await db.rollback()
        original = getattr(exc, "orig", None)
        diagnostic = getattr(original, "diag", None)
        logger.error(
            "Generic workbook evidence import failed (error_type=%s, sqlstate=%s, constraint=%s)",
            type(exc).__name__,
            getattr(original, "sqlstate", None),
            getattr(diagnostic, "constraint_name", None),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Workbook evidence could not be confirmed; check the institution's latest pending import batch before retrying.",
        ) from exc
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.get("/evidence/latest", response_model=Dict[str, Any] | None)
async def get_latest_generic_workbook_evidence(
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any] | None:
    institution_id = _authenticated_institution_id(actor)
    prior_tenant = db.info.get("institution_id")
    try:
        return await GenericWorkbookEvidenceService.get_latest(db, institution_id=institution_id)
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.get("/evidence/batches/{batch_id}", response_model=Dict[str, Any])
async def get_generic_workbook_evidence_batch(
    batch_id: int,
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    institution_id = _authenticated_institution_id(actor)
    prior_tenant = db.info.get("institution_id")
    try:
        return await GenericWorkbookEvidenceService.get_by_id(
            db,
            institution_id=institution_id,
            batch_id=batch_id,
        )
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.patch("/evidence/batches/{batch_id}/mapping", response_model=Dict[str, Any])
async def review_generic_workbook_mapping(
    batch_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    institution_id = _authenticated_institution_id(actor)
    prior_tenant = db.info.get("institution_id")
    try:
        return await GenericWorkbookEvidenceService.review_mapping(
            db,
            institution_id=institution_id,
            batch_id=batch_id,
            target_entity=str(payload.get("target_entity") or ""),
            target_worksheet=str(payload.get("target_worksheet") or ""),
            column_mapping=dict(payload.get("column_mapping") or {}),
            approved=bool(payload.get("approved", False)),
        )
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.post("/evidence/batches/{batch_id}/apply", response_model=Dict[str, Any])
async def apply_generic_workbook_evidence_batch(
    batch_id: int,
    payload: Optional[Dict[str, Any]] = Body(default=None),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    institution_id = _authenticated_institution_id(actor)
    body = dict(payload or {})
    raw_digest = body.get("expected_approval_digest")
    raw_rev = body.get("expected_mapping_revision")
    expected_digest = str(raw_digest).strip() if raw_digest is not None and str(raw_digest).strip() else None
    if not expected_digest:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expected_approval_digest is required for multi-sheet apply.",
        )
    if raw_rev is None or str(raw_rev).strip() == "":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expected_mapping_revision is required for multi-sheet apply.",
        )
    try:
        expected_rev = int(raw_rev)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expected_mapping_revision must be an integer.",
        )
    prior_tenant = db.info.get("institution_id")
    try:
        return await GenericWorkbookEvidenceService.apply_batch(
            db,
            institution_id=institution_id,
            batch_id=batch_id,
            actor_email=str(actor.get("email") or actor.get("sub") or ""),
            expected_approval_digest=expected_digest,
            expected_mapping_revision=expected_rev,
        )
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.patch("/evidence/batches/{batch_id}/multi-sheet-mapping", response_model=Dict[str, Any])
async def review_generic_workbook_multi_sheet_mapping(
    batch_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    institution_id = _authenticated_institution_id(actor)
    prior_tenant = db.info.get("institution_id")
    try:
        return await GenericWorkbookEvidenceService.review_multi_sheet_plan(
            db,
            institution_id=institution_id,
            batch_id=batch_id,
            sheets=list(payload.get("sheets") or []),
            approved=bool(payload.get("approved", False)),
        )
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.post("/evidence/batches/{batch_id}/apply-multi-sheet", response_model=Dict[str, Any])
async def apply_generic_workbook_multi_sheet(
    batch_id: int,
    payload: Dict[str, Any] = Body(...),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
) -> Dict[str, Any]:
    institution_id = _authenticated_institution_id(actor)
    sheets = list(payload.get("sheets") or [])
    expected_fp = payload.get("expected_source_fingerprint")
    raw_digest = payload.get("expected_approval_digest")
    raw_rev = payload.get("expected_mapping_revision")
    expected_digest = str(raw_digest).strip() if raw_digest is not None and str(raw_digest).strip() else None
    if not expected_digest:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expected_approval_digest is required for multi-sheet apply.",
        )
    if raw_rev is None or str(raw_rev).strip() == "":
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expected_mapping_revision is required for multi-sheet apply.",
        )
    try:
        expected_rev = int(raw_rev)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="expected_mapping_revision must be an integer.",
        )
    prior_tenant = db.info.get("institution_id")
    try:
        return await GenericWorkbookEvidenceService.apply_multi_sheet_plan(
            db,
            institution_id=institution_id,
            batch_id=batch_id,
            sheets=sheets,
            actor_email=str(actor.get("email") or actor.get("sub") or ""),
            expected_source_fingerprint=str(expected_fp).strip() if expected_fp else None,
            expected_approval_digest=expected_digest,
            expected_mapping_revision=expected_rev,
        )
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.post("/approval-mappings/preview", response_model=Dict[str, Any])
async def preview_cse4_approval_mappings(
    file: UploadFile = File(...),
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Validate a source-based CSE4 mappings workbook without writing data."""
    filename = sanitize_filename(file.filename or "cse4_approval_mappings.xlsx")
    extension = _validated_excel_extension(filename)
    content = await _read_upload_content(file, settings.MAX_UPLOAD_SIZE_BYTES)
    if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded workbook exceeds the configured size limit.",
        )
    if len(content) < 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded workbook is empty or corrupted.")
    _validate_excel_container_header(content)
    try:
        package = extract_approval_mapping_package(content)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if package.diagnostics:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Approval mappings workbook validation failed: " + " ".join(package.diagnostics),
        )
    return {
        "filename": filename,
        "source_fingerprint": hashlib.sha256(content).hexdigest(),
        "source_counts": package.source_counts,
        "total_source_records": len(package.records),
        "proposal_summary": package.summary,
        "write_performed": False,
    }


@router.post("/approval-mappings/commit", response_model=Dict[str, Any])
async def commit_cse4_approval_mappings(
    file: UploadFile = File(...),
    expected_sha256: str = Form(..., min_length=64, max_length=64),
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Persist this report as pending evidence without applying its proposals."""
    filename = sanitize_filename(file.filename or "cse4_approval_mappings.xlsx")
    extension = _validated_excel_extension(filename)
    content = await _read_upload_content(file, settings.MAX_UPLOAD_SIZE_BYTES)
    if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded workbook exceeds the configured size limit.",
        )
    if len(content) < 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded workbook is empty or corrupted.")
    _validate_excel_container_header(content)
    fingerprint = hashlib.sha256(content).hexdigest()
    if expected_sha256.strip().lower() != fingerprint:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The workbook changed after preview. Preview the current file again before committing.",
        )

    prior_tenant = db.info.get("institution_id")
    try:
        result = await CollegeWorkbookImportService.persist_cse4_approval_mappings(
            db,
            workbook_bytes=content,
            filename=filename,
        )
        return result
    except HTTPException:
        await db.rollback()
        raise
    except (ValueError, KeyError) as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        await db.rollback()
        original = getattr(exc, "orig", None)
        diagnostic = getattr(original, "diag", None)
        logger.error(
            "CSE4 approval mappings import rolled back (error_type=%s, sqlstate=%s, constraint=%s)",
            type(exc).__name__,
            getattr(original, "sqlstate", None),
            getattr(diagnostic, "constraint_name", None),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="CSE4 approval mappings import failed and was rolled back.",
        ) from exc
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.get("/approval-mappings/latest", response_model=Dict[str, Any] | None)
async def get_latest_cse4_approval_mappings_batch(
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any] | None:
    """Read the latest fixed-scope College B approval batch without changing it."""
    prior_tenant = db.info.get("institution_id")
    try:
        return await CollegeWorkbookImportService.get_latest_cse4_approval_mappings_batch(db)
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.get("/approval-mappings/batches/{batch_id}/records", response_model=Dict[str, Any])
async def list_cse4_approval_review_records(
    batch_id: int,
    worksheet: str | None = Query(default=None, max_length=60),
    decision_status: str | None = Query(default=None, max_length=24),
    offset: int = Query(default=0, ge=0, le=100_000),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """List source rows for review without exposing another tenant's batch."""
    prior_tenant = db.info.get("institution_id")
    try:
        return await CollegeWorkbookImportService.list_cse4_approval_review_records(
            db,
            batch_id,
            worksheet=worksheet,
            decision_status=decision_status,
            offset=offset,
            limit=limit,
        )
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.patch("/approval-mappings/batches/{batch_id}/records/{record_id}", response_model=Dict[str, Any])
async def save_cse4_approval_review_decision(
    batch_id: int,
    record_id: int,
    request: CSE4ApprovalReviewDecisionRequest = Body(...),
    db: AsyncSession = Depends(get_db),
    actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Record a reviewer decision as evidence only; never update operational rows."""
    reviewer = str(actor.get("sub") or "").strip()
    if not reviewer:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Reviewer identity is unavailable.")
    prior_tenant = db.info.get("institution_id")
    try:
        return await CollegeWorkbookImportService.save_cse4_approval_review_decision(
            db,
            batch_id,
            record_id,
            decision=request.decision,
            approved_values=request.approved_values,
            reason=request.reason,
            reviewer=reviewer,
            revision=request.revision,
        )
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant


@router.post("/commit", response_model=Dict[str, Any])
async def commit_college_source_report(
    file: UploadFile = File(...),
    institution_name: str = Form("College B"),
    institution_short_name: str = Form("COLB"),
    academic_year: int = Form(2026),
    semester: int = Form(1),
    department_code: str = Form("CSE"),
    branch_code: str = Form("CSE"),
    year_level: int = Form(4),
    section_strength: int = Form(60),
    room_capacity: int = Form(60),
    employee_id_prefix: str = Form("COLB-FAC"),
    expected_sha256: str = Form(..., min_length=64, max_length=64),
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Import the reviewed College B source-only report as a tenant-scoped draft."""
    clean_filename = sanitize_filename(file.filename or "college_source_report.xlsx")
    extension = _validated_excel_extension(clean_filename)
    content = await _read_upload_content(file, settings.MAX_UPLOAD_SIZE_BYTES)
    if len(content) > settings.MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Uploaded workbook exceeds the configured size limit.",
        )
    if len(content) < 100:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded workbook is empty or corrupted.")
    _validate_excel_container_header(content)
    fingerprint = hashlib.sha256(content).hexdigest()
    if not expected_sha256.strip().lower() == fingerprint:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The workbook changed after preview. Preview the current file again before committing.",
        )

    temp_dir = os.path.join(os.getcwd(), "scratch")
    os.makedirs(temp_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(delete=False, dir=temp_dir, prefix="college_import_", suffix=extension) as temp_file:
        temp_file.write(content)
        temp_path = temp_file.name

    prior_tenant = db.info.get("institution_id")
    try:
        def _parse_source(path: str):
            parsed = ExcelTimetableParser().parse_file(path)
            return parsed

        parsed = await asyncio.to_thread(_parse_source, temp_path)
        calendar_evidence = parsed.calendar_evidence or {}
        if calendar_evidence.get("source_format") != "CSE_FOURTH_YEAR_SOURCE_ONLY_SETUP_REPORT":
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="This commit endpoint accepts only the reviewed CSE fourth-year source-only setup report.",
            )
        if parsed.total_sections != 19 or len(parsed.raw_entries) != 540:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The source workbook does not match the reviewed 19-section, 540-position report signature.",
            )
        return await CollegeWorkbookImportService.persist_college_b_report(
            db,
            workbook_bytes=content,
            filename=clean_filename,
            institution_name=institution_name,
            institution_short_name=institution_short_name,
            academic_year=academic_year,
            semester=semester,
            department_code=department_code,
            branch_code=branch_code,
            year_level=year_level,
            section_strength=section_strength,
            room_capacity=room_capacity,
            employee_id_prefix=employee_id_prefix,
        )
    except HTTPException:
        await db.rollback()
        raise
    except (ValueError, KeyError) as exc:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except Exception as exc:
        await db.rollback()
        # Keep source rows, SQL parameters, and driver messages out of logs and
        # API responses while retaining enough metadata to diagnose failures.
        original = getattr(exc, "orig", None)
        diagnostic = getattr(original, "diag", None)
        logger.error(
            "College source report import rolled back (error_type=%s, sqlstate=%s, constraint=%s)",
            type(exc).__name__,
            getattr(original, "sqlstate", None),
            getattr(diagnostic, "constraint_name", None),
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="College source report import failed and was rolled back.",
        ) from exc
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


@router.get("/batches/{batch_id}", response_model=Dict[str, Any])
async def get_college_import_batch(
    batch_id: int,
    institution_id: int = Query(..., gt=0),
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["SUPER_ADMIN"])),
) -> Dict[str, Any]:
    """Read back source evidence reconciliation for an authorized tenant."""
    prior_tenant = db.info.get("institution_id")
    try:
        await _activate_tenant_scope(db, institution_id)
        return await CollegeWorkbookImportService.get_batch_readback(
            db,
            batch_id,
            institution_id=institution_id,
            idempotent=False,
        )
    finally:
        if prior_tenant is None:
            db.info.pop("institution_id", None)
        else:
            db.info["institution_id"] = prior_tenant

