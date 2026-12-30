import io
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel, ConfigDict, Field
from app.core.database import get_db
from app.services.export_service import ExportService
from app.core.auth import get_current_user, require_roles
from app.api.route_utils import api_route_by_method

router = APIRouter()


class CalendarPublicationApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_ref: str = Field(min_length=1, max_length=128)
    provenance: str = Field(min_length=1, max_length=2000)


from app.schemas.calendar_exception import OccurrenceMutationDecision, OccurrenceMutationProposal


def _canonical_calendar_http_error(exc: ValueError) -> HTTPException:
    return HTTPException(status_code=409, detail=str(exc))


async def resolve_export_version_id(
    version_id: Optional[int] = Query(default=None, gt=0),
    db: AsyncSession = Depends(get_db),
) -> int:
    """Resolve an omitted export version only when the tenant has one active-year publication."""
    if version_id is not None:
        return version_id

    from app.core.tenant_context import current_institution_id
    from app.models.academic_year import AcademicYear
    from app.models.timetable import TimetableVersion

    institution_id = current_institution_id()
    session_institution_id = getattr(db, "info", {}).get("institution_id")
    if session_institution_id is not None and (
        type(session_institution_id) is not int or session_institution_id < 1
    ):
        raise HTTPException(status_code=401, detail="Database institution scope is invalid for timetable exports.")
    if institution_id is None:
        institution_id = session_institution_id
    elif session_institution_id is not None and session_institution_id != institution_id:
        raise HTTPException(status_code=403, detail="Export database scope does not match authenticated institution.")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution scope is required for timetable exports.")

    stmt = (
        select(TimetableVersion.id)
        .join(
            AcademicYear,
            (AcademicYear.id == TimetableVersion.academic_year_id)
            & (AcademicYear.institution_id == TimetableVersion.institution_id),
        )
        .where(
            TimetableVersion.institution_id == institution_id,
            TimetableVersion.is_current.is_(True),
            AcademicYear.institution_id == institution_id,
            AcademicYear.is_current.is_(True),
        )
        .order_by(TimetableVersion.id.desc())
        .limit(2)
    )
    current_ids = list((await db.execute(stmt)).scalars().all())
    if len(current_ids) != 1:
        if not current_ids:
            detail = "No active published timetable version is available; provide version_id explicitly."
        else:
            detail = "Multiple active timetable versions are available; provide version_id explicitly."
        raise HTTPException(status_code=409, detail=detail)
    return int(current_ids[0])


@router.get("/excel/cohorts")
async def list_cohort_groups(
    version_id: int = Depends(resolve_export_version_id),
    db: AsyncSession = Depends(get_db),
):
    """List tenant-owned cohorts for the selected timetable version's academic period."""
    return await ExportService.list_cohort_groups(db, version_id=version_id)


def _safe_filename_part(val: Any) -> str:
    """Sanitize path/query values before interpolating into Content-Disposition headers."""
    import re
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(val or ""))


async def _resolve_export_brand_prefix(db: AsyncSession, version_id: int) -> str:
    """Resolve a safe institution prefix from the selected version's tenant record."""
    try:
        from app.core.tenant_context import current_institution_id
        from app.models.institution import Institution
        from app.models.timetable import TimetableVersion

        tenant_id = (getattr(db, "info", None) or {}).get("institution_id") or current_institution_id()
        stmt = (
            select(Institution.short_name, Institution.name)
            .join(TimetableVersion, TimetableVersion.institution_id == Institution.id)
            .where(TimetableVersion.id == version_id)
        )
        if tenant_id is not None:
            stmt = stmt.where(TimetableVersion.institution_id == tenant_id)
        row = (await db.execute(stmt.limit(1))).first()
        if row:
            raw = (row[0] or row[1] or "").strip()
            sanitized = _safe_filename_part(raw.replace(" ", "_")).strip("_")
            if sanitized:
                return sanitized[:32]
    except Exception:
        pass
    return "Timetable"


@api_route_by_method(router, "/excel/cohort/{cohort_key}", methods=("GET", "POST", "HEAD"))
async def export_cohort_excel_timetable(cohort_key: str, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_cohort_excel_export(db, cohort_key=cohort_key, version_id=version_id)
    safe_cohort = _safe_filename_part(cohort_key)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Cohort_{safe_cohort}_Timetable.xlsx"}
    )


@api_route_by_method(router, "/pdf/cohort/{cohort_key}", methods=("GET", "POST", "HEAD"))
async def export_cohort_pdf_timetable(cohort_key: str, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_cohort_pdf(db, cohort_key=cohort_key, version_id=version_id)
    safe_cohort = _safe_filename_part(cohort_key)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Cohort_{safe_cohort}_Timetables.pdf"}
    )


@api_route_by_method(router, "/excel/year/{year_level}", methods=("GET", "POST", "HEAD"))
async def export_year_excel_timetable(year_level: str, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_year_excel(db, year_level=year_level, version_id=version_id)
    safe_year = _safe_filename_part(year_level)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Year_{safe_year}_Timetable.xlsx"}
    )


@api_route_by_method(router, "/pdf/year/{year_level}", methods=("GET", "POST", "HEAD"))
async def export_year_pdf_timetable(year_level: str, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_year_pdf(db, year_level=year_level, version_id=version_id)
    safe_year = _safe_filename_part(year_level)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Year_{safe_year}_Timetables.pdf"}
    )


@api_route_by_method(router, "/excel/section/{section_identifier}", methods=("GET", "POST", "HEAD"))
async def export_single_section_excel(
    section_identifier: str,
    version_id: int = Depends(resolve_export_version_id),
    db: AsyncSession = Depends(get_db)
):
    content = await ExportService.generate_single_section_excel(db, section_id=section_identifier, version_id=version_id)
    safe_sec = _safe_filename_part(section_identifier)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Section_{safe_sec}_Timetable.xlsx"}
    )


@api_route_by_method(router, "/excel/faculty", methods=("GET", "POST", "HEAD"))
async def export_all_faculty_excel(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_all_faculty_excel(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_All_Faculty_Schedules.xlsx"}
    )


@api_route_by_method(router, "/excel/faculty/{faculty_id}", methods=("GET", "POST", "HEAD"))
async def export_single_faculty_excel(faculty_id: int, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_single_faculty_excel(db, faculty_id=faculty_id, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Faculty_{faculty_id}_Schedule.xlsx"}
    )


@api_route_by_method(router, "/pdf/rooms", methods=("GET", "POST", "HEAD"))
async def export_all_rooms_pdf(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_all_rooms_pdf(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_All_Rooms_Schedules.pdf"}
    )


@api_route_by_method(router, "/pdf/room/{room_code}", methods=("GET", "POST", "HEAD"))
async def export_single_room_pdf(room_code: str, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_single_room_pdf(db, room_code=room_code, version_id=version_id)
    safe_room = _safe_filename_part(room_code)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Room_{safe_room}_Schedule.pdf"}
    )


@api_route_by_method(router, "/excel/rooms", methods=("GET", "POST", "HEAD"))
async def export_all_rooms_excel(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_all_rooms_excel(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_All_Rooms_Occupancy.xlsx"}
    )


@api_route_by_method(router, "/excel/room/{room_code}", methods=("GET", "POST", "HEAD"))
async def export_single_room_excel(room_code: str, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_single_room_excel(db, room_code=room_code, version_id=version_id)
    safe_room = _safe_filename_part(room_code)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Room_{safe_room}_Schedule.xlsx"}
    )


@api_route_by_method(router, "/excel/minors-honors", methods=("GET", "POST", "HEAD"))
async def export_minors_honors_excel(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_minors_honors_excel_export(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Minors_Honors_Master.xlsx"}
    )


@api_route_by_method(router, "/excel", methods=("GET", "POST", "HEAD"))
async def export_excel_timetable(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_excel_export(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Timetable.xlsx"}
    )


@api_route_by_method(router, "/excel/version/{version_id}", methods=("GET", "POST", "HEAD"))
async def export_excel_timetable_version(version_id: int, db: AsyncSession = Depends(get_db)):
    return await export_excel_timetable(version_id=version_id, db=db)


@api_route_by_method(router, "/pdf", methods=("GET", "POST", "HEAD"))
@api_route_by_method(router, "/pdf/sections", methods=("GET", "POST", "HEAD"))
@api_route_by_method(router, "/pdf/department", methods=("GET", "POST", "HEAD"))
async def export_sections_pdf(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    pdf_bytes = await ExportService.generate_section_pdfs(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Section_Timetables.pdf"}
    )


@api_route_by_method(router, "/pdf/section/{section_identifier}", methods=("GET", "POST", "HEAD"))
async def export_single_section_pdf(
    section_identifier: str,
    version_id: int = Depends(resolve_export_version_id),
    db: AsyncSession = Depends(get_db)
):
    pdf_bytes = await ExportService.generate_single_section_pdf(db, section_id=section_identifier, version_id=version_id)
    safe_sec = _safe_filename_part(section_identifier)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Section_{safe_sec}_Timetable.pdf"}
    )


@api_route_by_method(router, "/zip/sections", methods=("GET", "POST", "HEAD"))
async def export_sections_zip(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    import zipfile
    pdf_bytes = await ExportService.generate_section_pdfs(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{prefix}_V{version_id}_All_Sections_Timetable.pdf", pdf_bytes)
    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Sections_Bundle.zip"}
    )


@api_route_by_method(router, "/pdf/faculty", methods=("GET", "POST", "HEAD"))
async def export_faculty_pdf(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    pdf_bytes = await ExportService.generate_faculty_pdfs(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Faculty_Weekly_Schedules.pdf"}
    )


@api_route_by_method(router, "/pdf/faculty/{faculty_id}", methods=("GET", "POST", "HEAD"))
async def export_single_faculty_pdf(faculty_id: int, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    if faculty_id < 1:
        raise HTTPException(status_code=422, detail="faculty_id must be a positive integer.")
    pdf_bytes = await ExportService.generate_single_faculty_pdf(db, faculty_id=faculty_id, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Faculty_{faculty_id}_Schedule.pdf"}
    )



@router.get("/json")
async def export_json_timetable(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    """Export complete raw JSON structure of timetable entries for API integrations."""
    from app.services.timetable_service import TimetableService
    return await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")


@router.get("/csv")
async def export_csv_timetable(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    """Export flat RFC-4180 CSV of all scheduled timetable entries for spreadsheets and BI tools."""
    import csv
    from app.services.timetable_service import TimetableService
    data = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
    if not isinstance(data, dict) or data.get("version_id") is None:
        raise HTTPException(
            status_code=404,
            detail=f"Timetable version {version_id} not found for this institution.",
        )
    entries = data.get("entries", [])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Day", "Period", "Section", "Subject Code", "Subject Name", "Type", "Room", "Faculty", "Session ID"])
    for e in entries:
        fac_val = e.get("faculty") or e.get("faculty_name") or ""
        if isinstance(fac_val, list):
            fac_val = "; ".join(str(x) for x in fac_val if x)
        writer.writerow([
            e.get("day", ""),
            e.get("period", ""),
            e.get("section") or e.get("sectionName") or "",
            e.get("subject_code") or e.get("subject") or "",
            e.get("subject_name") or e.get("subjectName") or "",
            e.get("subject_type") or e.get("type") or "",
            e.get("room") or e.get("room_code") or e.get("roomCode") or "",
            fac_val,
            e.get("session_id") or e.get("id") or "",
        ])
    prefix = (
        await _resolve_export_brand_prefix(db, version_id)
        if isinstance(data, dict) and data.get("version_id") is not None
        else "Timetable"
    )
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Master_Timetable.csv"},
    )


@router.get("/room-utilization")
async def export_room_utilization_report(version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    """Generate room utilization matrix across configured rooms and calendar slots."""
    content = await ExportService.generate_room_utilization_excel(db, version_id=version_id)
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={prefix}_V{version_id}_Room_Utilization_Report.xlsx"}
    )


@router.get("/ical/faculty/{faculty_id}")
async def export_faculty_ical(faculty_id: int, version_id: int = Depends(resolve_export_version_id), db: AsyncSession = Depends(get_db)):
    """Generate iCal (.ics) calendar file for faculty member schedule sync."""
    try:
        ics_text = await ExportService.generate_ical_export(db, faculty_id=faculty_id, version_id=version_id)
    except ValueError as exc:
        raise _canonical_calendar_http_error(exc) from exc
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Faculty_{faculty_id}_Schedule.ics"}
    )


@router.get("/ical/section/{section_identifier}")
async def export_section_ical(
    section_identifier: str,
    version_id: int = Depends(resolve_export_version_id),
    db: AsyncSession = Depends(get_db)
):
    """Generate dynamic iCal (.ics) calendar subscription feed for an academic section."""
    from app.services.calendar_sync_service import CalendarSyncService
    try:
        ics_text = await CalendarSyncService.generate_section_ical(db, section_identifier=section_identifier, version_id=version_id)
    except ValueError as exc:
        raise _canonical_calendar_http_error(exc) from exc
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Section_{section_identifier}_Timetable.ics"}
    )


@router.get("/ical/cohort/{cohort_key}")
async def export_cohort_ical(
    cohort_key: str,
    version_id: int = Depends(resolve_export_version_id),
    db: AsyncSession = Depends(get_db)
):
    """Generate dynamic iCal (.ics) calendar subscription feed for a year cohort (e.g. YEAR_2, YEAR_3, YEAR_4)."""
    from app.services.calendar_sync_service import CalendarSyncService
    try:
        ics_text = await CalendarSyncService.generate_cohort_ical(db, cohort_key=cohort_key, version_id=version_id)
    except ValueError as exc:
        raise _canonical_calendar_http_error(exc) from exc
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Cohort_{cohort_key}_Master.ics"}
    )


@router.get("/ical/master")
async def export_master_ical(
    version_id: int = Depends(resolve_export_version_id),
    db: AsyncSession = Depends(get_db)
):
    """Generate full department master iCal (.ics) calendar subscription feed."""
    from app.services.calendar_sync_service import CalendarSyncService
    try:
        ics_text = await CalendarSyncService.generate_master_ical(db, version_id=version_id)
    except ValueError as exc:
        raise _canonical_calendar_http_error(exc) from exc
    prefix = await _resolve_export_brand_prefix(db, version_id)
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename={prefix}_Master_V{version_id}.ics"}
    )


@router.post("/ical/versions/{version_id}/publish")
async def approve_and_publish_calendar_version(
    version_id: int,
    payload: CalendarPublicationApprovalRequest,
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
    _approver: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN"])),
):
    """Record authenticated approval and provision stable series from an active canonical version."""
    from app.services.calendar_publication_service import (
        CalendarPublicationUnavailable, approve_and_provision_calendar_series,
    )
    from app.services.calendar_mutation_service import resolve_calendar_actor, DECIDER_ROLES
    try:
        actor = await resolve_calendar_actor(db, user, DECIDER_ROLES)
        result = await approve_and_provision_calendar_series(
            db,
            version_id=version_id,
            approver_id=actor.id,
            approval_ref=payload.approval_ref,
            provenance=payload.provenance,
        )
    except CalendarPublicationUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return result


@router.post("/ical/series/{series_id}/mutations", status_code=201)
async def propose_calendar_occurrence_mutation(
    series_id: int,
    payload: OccurrenceMutationProposal,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
):
    """Submit one immutable, tenant-scoped occurrence-change proposal."""
    from app.services.calendar_mutation_service import (
        CalendarMutationUnavailable, submit_occurrence_mutation,
    )
    try:
        return await submit_occurrence_mutation(
            db, claims=user, series_id=series_id, payload=payload,
            idempotency_key=idempotency_key,
        )
    except CalendarMutationUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/ical/mutations/{mutation_id}/decision")
async def decide_calendar_occurrence_mutation(
    mutation_id: int,
    payload: OccurrenceMutationDecision,
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
    user: Dict[str, Any] = Depends(get_current_user),
):
    """Approve or reject a pending occurrence proposal as a separate actor."""
    from app.services.calendar_mutation_service import (
        CalendarMutationUnavailable, decide_occurrence_mutation,
    )
    try:
        return await decide_occurrence_mutation(
            db, claims=user, mutation_id=mutation_id, payload=payload,
            idempotency_key=idempotency_key,
        )
    except CalendarMutationUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/ical/series/{series_id}/exception")
async def export_series_exception_ical(
    series_id: int,
    mutation_id: int = Query(..., gt=0),
    db: AsyncSession = Depends(get_db),
):
    """Persist and export an occurrence change against one canonical teaching-session series."""
    from app.models.calendar_exception import CalendarOccurrenceMutation, CalendarEventSeries
    institution_id = db.info.get("institution_id")
    if not institution_id:
        raise HTTPException(status_code=409, detail="A verified tenant context is required.")
    result = await db.execute(
        select(CalendarOccurrenceMutation.id).join(
            CalendarEventSeries,
            (CalendarEventSeries.id == CalendarOccurrenceMutation.series_id)
            & (CalendarEventSeries.institution_id == CalendarOccurrenceMutation.institution_id),
        ).where(
            CalendarOccurrenceMutation.id == mutation_id,
            CalendarOccurrenceMutation.institution_id == institution_id,
            CalendarEventSeries.id == series_id,
        )
    )
    if result.scalar_one_or_none() is None:
        raise HTTPException(status_code=409, detail="Approved occurrence mutation does not match this tenant series.")
    from app.services.calendar_sync_service import CalendarExceptionContractUnavailable, CalendarSyncService
    try:
        ics_text = await CalendarSyncService.create_approved_occurrence_exception(
            db, mutation_id, expected_series_id=series_id,
        )
    except CalendarExceptionContractUnavailable as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Series_{series_id}_Occurrence_Exception.ics"},
    )


@api_route_by_method(router, "/ical/entry/{entry_id}/exception", methods=("GET", "POST"))
async def get_entry_exception_ical(entry_id: int):
    """Keep legacy entry-based URLs fail-closed; canonical series can bind multiple rows."""
    raise HTTPException(
        status_code=409,
        detail=(
            "Entry-based calendar exceptions are disabled because canonical teaching sessions may bind "
            "multiple legacy rows. Record the change as an approved timetable mutation, then use POST "
            "/api/v1/export/ical/series/{series_id}/exception."
        ),
    )


@router.post("/ical/exception")
async def export_custom_exception_ical(
    payload: Optional[Dict[str, Any]] = None,
):
    """Reject caller-invented exceptions; use the tenant-owned versioned entry route."""
    raise HTTPException(
        status_code=409,
        detail=(
            "Caller-supplied calendar exceptions are disabled because an arbitrary UID, date, "
            "or period cannot be verified against a tenant-owned published timetable. Use "
            "POST /api/v1/export/ical/series/{series_id}/exception after an approved canonical publication. "
            "Legacy GET /api/v1/export/ical/entry/{entry_id}/exception remains disabled."
        ),
    )


class ExportProfilePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = Field(default=None, max_length=255)
    section_ids: list[int] = Field(..., min_length=1)
    is_active: bool = True


def _serialize_export_profile(row: Any, authoritative_section_ids: Optional[list[int]] = None) -> Dict[str, Any]:
    sids = authoritative_section_ids if authoritative_section_ids is not None else [int(sid) for sid in (row.section_ids or [])]
    return {
        "id": int(row.id),
        "institution_id": int(row.institution_id),
        "code": row.code,
        "name": row.name,
        "description": row.description,
        "section_ids": [int(sid) for sid in sids],
        "membership_source": "export_profile_sections" if authoritative_section_ids is not None else "legacy_json_mirror",
        "is_active": bool(row.is_active),
    }


async def _load_authoritative_section_ids_map(db: AsyncSession, inst_id: int, profile_ids: list[int]) -> Dict[int, list[int]]:
    """Read authoritative membership from normalized export_profile_sections (NEW-54)."""
    from app.models.export_profile import ExportProfileSection

    if not profile_ids:
        return {}
    rows = (
        await db.execute(
            select(ExportProfileSection.export_profile_id, ExportProfileSection.section_id)
            .where(
                ExportProfileSection.institution_id == inst_id,
                ExportProfileSection.export_profile_id.in_(profile_ids),
            )
            .order_by(ExportProfileSection.export_profile_id.asc(), ExportProfileSection.id.asc())
        )
    ).all()
    mapping: Dict[int, list[int]] = {}
    for pid, sid in rows:
        mapping.setdefault(int(pid), []).append(int(sid))
    return mapping


async def _resolve_profile_inst_id(db: AsyncSession) -> int:
    from app.core.tenant_context import current_institution_id

    inst_id = current_institution_id() or getattr(db, "info", {}).get("institution_id")
    if type(inst_id) is not int or inst_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution scope is required.")
    return inst_id


async def _validate_profile_sections(db: AsyncSession, inst_id: int, section_ids: list[int]) -> list[int]:
    from app.models.section import Section

    invalid_ids = [sid for sid in section_ids if isinstance(sid, bool) or not isinstance(sid, int) or sid <= 0]
    if invalid_ids:
        raise HTTPException(
            status_code=422,
            detail=f"section_ids must contain strictly positive integers; got invalid entries: {invalid_ids}",
        )
    cleaned = list(dict.fromkeys(int(sid) for sid in section_ids))
    if not cleaned:
        raise HTTPException(status_code=422, detail="At least one valid section_id is required.")
    rows = (
        await db.execute(
            select(Section.id).where(
                Section.institution_id == inst_id,
                Section.id.in_(cleaned),
            )
        )
    ).scalars().all()
    found = {int(r) for r in rows}
    missing = [sid for sid in cleaned if sid not in found]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Sections not found in this institution: {missing}",
        )
    return cleaned


async def _sync_export_profile_sections(
    db: AsyncSession,
    *,
    inst_id: int,
    profile_id: int,
    section_ids: list[int],
) -> None:
    """Keep normalized export_profile_sections rows in parity with section_ids."""
    from sqlalchemy import delete
    from app.models.export_profile import ExportProfileSection

    await db.execute(
        delete(ExportProfileSection).where(
            ExportProfileSection.institution_id == inst_id,
            ExportProfileSection.export_profile_id == profile_id,
        )
    )
    for sid in section_ids:
        db.add(
            ExportProfileSection(
                institution_id=inst_id,
                export_profile_id=profile_id,
                section_id=sid,
            )
        )


@router.get("/profiles")
async def list_export_profiles(
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    from app.models.export_profile import ExportProfile

    inst_id = await _resolve_profile_inst_id(db)
    rows = (
        await db.execute(
            select(ExportProfile)
            .where(ExportProfile.institution_id == inst_id)
            .order_by(ExportProfile.code.asc())
        )
    ).scalars().all()
    auth_map = await _load_authoritative_section_ids_map(db, inst_id, [int(r.id) for r in rows])
    return [_serialize_export_profile(r, auth_map.get(int(r.id))) for r in rows]


@router.post("/profiles", status_code=201)
async def create_export_profile(
    payload: ExportProfilePayload,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR", "HOD"])
    ),
):
    from app.models.export_profile import ExportProfile

    inst_id = await _resolve_profile_inst_id(db)
    code_norm = payload.code.upper()
    dup = (
        await db.execute(
            select(ExportProfile.id).where(
                ExportProfile.institution_id == inst_id,
                ExportProfile.code == code_norm,
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=409, detail=f"Export profile code '{code_norm}' already exists.")
    sec_ids = await _validate_profile_sections(db, inst_id, payload.section_ids)
    row = ExportProfile(
        institution_id=inst_id,
        code=code_norm,
        name=payload.name,
        description=payload.description,
        section_ids=sec_ids,
        is_active=payload.is_active,
    )
    db.add(row)
    await db.flush()
    await _sync_export_profile_sections(db, inst_id=inst_id, profile_id=int(row.id), section_ids=sec_ids)
    await db.commit()
    await db.refresh(row)
    return _serialize_export_profile(row)


@router.put("/profiles/{profile_id}")
async def update_export_profile(
    profile_id: int,
    payload: ExportProfilePayload,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR", "HOD"])
    ),
):
    from app.models.export_profile import ExportProfile

    inst_id = await _resolve_profile_inst_id(db)
    row = (
        await db.execute(
            select(ExportProfile).where(
                ExportProfile.id == profile_id,
                ExportProfile.institution_id == inst_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Export profile not found.")
    code_norm = payload.code.upper()
    if code_norm != row.code:
        dup = (
            await db.execute(
                select(ExportProfile.id).where(
                    ExportProfile.institution_id == inst_id,
                    ExportProfile.code == code_norm,
                    ExportProfile.id != profile_id,
                )
            )
        ).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(status_code=409, detail=f"Export profile code '{code_norm}' already exists.")
    row.code = code_norm
    row.name = payload.name
    row.description = payload.description
    sec_ids = await _validate_profile_sections(db, inst_id, payload.section_ids)
    row.section_ids = sec_ids
    row.is_active = payload.is_active
    await _sync_export_profile_sections(db, inst_id=inst_id, profile_id=int(row.id), section_ids=sec_ids)
    await db.commit()
    await db.refresh(row)
    return _serialize_export_profile(row)


@router.delete("/profiles/{profile_id}", status_code=204)
async def delete_export_profile(
    profile_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(
        require_roles(["SUPER_ADMIN", "ADMIN", "INSTITUTION_ADMIN", "DEPT_COORDINATOR", "HOD"])
    ),
):
    from app.models.export_profile import ExportProfile

    inst_id = await _resolve_profile_inst_id(db)
    row = (
        await db.execute(
            select(ExportProfile).where(
                ExportProfile.id == profile_id,
                ExportProfile.institution_id == inst_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Export profile not found.")
    await db.delete(row)
    await db.commit()


