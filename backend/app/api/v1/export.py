import io
from typing import Optional, Dict, Any
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.services.export_service import ExportService

from fastapi import APIRouter, Depends, Query

router = APIRouter()


@router.get("/excel/cohorts")
async def list_cohort_groups():
    from parser.excel_exporter import COHORT_GROUPS
    return [
        {"key": k, "label": v["label"], "sections_count": len(v["sections"]), "sections": v["sections"]}
        for k, v in COHORT_GROUPS.items()
    ]


@router.api_route("/excel/cohort/{cohort_key}", methods=["GET", "POST", "HEAD"])
async def export_cohort_excel_timetable(cohort_key: str, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_cohort_excel_export(db, cohort_key=cohort_key, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Cohort_{cohort_key}_Timetable.xlsx"}
    )


@router.api_route("/pdf/cohort/{cohort_key}", methods=["GET", "POST", "HEAD"])
async def export_cohort_pdf_timetable(cohort_key: str, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_cohort_pdf(db, cohort_key=cohort_key, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Cohort_{cohort_key}_Timetables.pdf"}
    )


@router.api_route("/excel/year/{year_level}", methods=["GET", "POST", "HEAD"])
async def export_year_excel_timetable(year_level: str, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_year_excel(db, year_level=year_level, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Year_{year_level}_Timetable.xlsx"}
    )


@router.api_route("/pdf/year/{year_level}", methods=["GET", "POST", "HEAD"])
async def export_year_pdf_timetable(year_level: str, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_year_pdf(db, year_level=year_level, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Year_{year_level}_Timetables.pdf"}
    )


@router.api_route("/excel/section/{section_identifier}", methods=["GET", "POST", "HEAD"])
async def export_single_section_excel(
    section_identifier: str,
    version_id: int = Query(5),
    db: AsyncSession = Depends(get_db)
):
    content = await ExportService.generate_single_section_excel(db, section_id=section_identifier, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Section_{section_identifier}_Timetable.xlsx"}
    )


@router.api_route("/excel/faculty", methods=["GET", "POST", "HEAD"])
async def export_all_faculty_excel(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_all_faculty_excel(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_All_Faculty_Schedules.xlsx"}
    )


@router.api_route("/excel/faculty/{faculty_id}", methods=["GET", "POST", "HEAD"])
async def export_single_faculty_excel(faculty_id: int, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_single_faculty_excel(db, faculty_id=faculty_id, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Faculty_{faculty_id}_Schedule.xlsx"}
    )


@router.api_route("/pdf/rooms", methods=["GET", "POST", "HEAD"])
async def export_all_rooms_pdf(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_all_rooms_pdf(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_All_Rooms_Schedules.pdf"}
    )


@router.api_route("/pdf/room/{room_code}", methods=["GET", "POST", "HEAD"])
async def export_single_room_pdf(room_code: str, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_single_room_pdf(db, room_code=room_code, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Room_{room_code}_Schedule.pdf"}
    )


@router.api_route("/excel/rooms", methods=["GET", "POST", "HEAD"])
async def export_all_rooms_excel(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_all_rooms_excel(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_All_Rooms_Occupancy.xlsx"}
    )


@router.api_route("/excel/room/{room_code}", methods=["GET", "POST", "HEAD"])
async def export_single_room_excel(room_code: str, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_single_room_excel(db, room_code=room_code, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Room_{room_code}_Schedule.xlsx"}
    )


@router.api_route("/excel/minors-honors", methods=["GET", "POST", "HEAD"])
async def export_minors_honors_excel(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_minors_honors_excel_export(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Minors_Honors_Master.xlsx"}
    )


@router.api_route("/excel", methods=["GET", "POST", "HEAD"])
@router.api_route("/excel/version/{version_id}", methods=["GET", "POST", "HEAD"])
async def export_excel_timetable(version_id: int = 5, db: AsyncSession = Depends(get_db)):
    content = await ExportService.generate_excel_export(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=ACSE_V{version_id}_Timetable.xlsx"}
    )


@router.api_route("/pdf", methods=["GET", "POST", "HEAD"])
@router.api_route("/pdf/sections", methods=["GET", "POST", "HEAD"])
@router.api_route("/pdf/department", methods=["GET", "POST", "HEAD"])
async def export_sections_pdf(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    pdf_bytes = await ExportService.generate_section_pdfs(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Section_Timetables.pdf"}
    )


@router.api_route("/pdf/section/{section_identifier}", methods=["GET", "POST", "HEAD"])
async def export_single_section_pdf(
    section_identifier: str,
    version_id: int = Query(5),
    db: AsyncSession = Depends(get_db)
):
    pdf_bytes = await ExportService.generate_single_section_pdf(db, section_id=section_identifier, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Section_{section_identifier}_Timetable.pdf"}
    )


@router.api_route("/zip/sections", methods=["GET", "POST", "HEAD"])
async def export_sections_zip(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    import zipfile
    pdf_bytes = await ExportService.generate_section_pdfs(db, version_id=version_id)
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"VFSTR_V{version_id}_All_Sections_Timetable.pdf", pdf_bytes)
    zip_buffer.seek(0)
    return StreamingResponse(
        zip_buffer,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Sections_Bundle.zip"}
    )


@router.api_route("/pdf/faculty", methods=["GET", "POST", "HEAD"])
async def export_faculty_pdf(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    pdf_bytes = await ExportService.generate_faculty_pdfs(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Faculty_Weekly_Schedules.pdf"}
    )


@router.api_route("/pdf/faculty/{faculty_id}", methods=["GET", "POST", "HEAD"])
async def export_single_faculty_pdf(faculty_id: int, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    pdf_bytes = await ExportService.generate_single_faculty_pdf(db, faculty_id=faculty_id, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Faculty_{faculty_id}_Schedule.pdf"}
    )


@router.post("/sync-master")
async def sync_master_timetable_to_smartclass():
    return await ExportService.sync_smartclass_nodes()


@router.get("/json")
async def export_json_timetable(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    """Export complete raw JSON structure of timetable entries for API integrations."""
    from app.services.timetable_service import TimetableService
    return await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")


@router.get("/room-utilization")
async def export_room_utilization_report(version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    """Generate room utilization matrix across all 35 rooms and 48 slots/week."""
    content = await ExportService.generate_room_utilization_excel(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_V{version_id}_Room_Utilization_Report.xlsx"}
    )


@router.get("/ical/faculty/{faculty_id}")
async def export_faculty_ical(faculty_id: int, version_id: int = Query(5), db: AsyncSession = Depends(get_db)):
    """Generate iCal (.ics) calendar file for faculty member schedule sync."""
    ics_text = await ExportService.generate_ical_export(db, faculty_id=faculty_id, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Faculty_{faculty_id}_Schedule.ics"}
    )


@router.get("/ical/section/{section_identifier}")
async def export_section_ical(
    section_identifier: str,
    version_id: int = Query(5),
    db: AsyncSession = Depends(get_db)
):
    """Generate dynamic iCal (.ics) calendar subscription feed for an academic section."""
    from app.services.calendar_sync_service import CalendarSyncService
    ics_text = await CalendarSyncService.generate_section_ical(db, section_identifier=section_identifier, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Section_{section_identifier}_Timetable.ics"}
    )


@router.get("/ical/cohort/{cohort_key}")
async def export_cohort_ical(
    cohort_key: str,
    version_id: int = Query(5),
    db: AsyncSession = Depends(get_db)
):
    """Generate dynamic iCal (.ics) calendar subscription feed for a year cohort (e.g. YEAR_2, YEAR_3, YEAR_4)."""
    from app.services.calendar_sync_service import CalendarSyncService
    ics_text = await CalendarSyncService.generate_cohort_ical(db, cohort_key=cohort_key, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Cohort_{cohort_key}_Master.ics"}
    )


@router.get("/ical/master")
async def export_master_ical(
    version_id: int = Query(5),
    db: AsyncSession = Depends(get_db)
):
    """Generate full department master iCal (.ics) calendar subscription feed."""
    from app.services.calendar_sync_service import CalendarSyncService
    ics_text = await CalendarSyncService.generate_master_ical(db, version_id=version_id)
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=VFSTR_ACSE_Master_V{version_id}.ics"}
    )


@router.get("/ical/entry/{entry_id}/exception")
async def export_entry_exception_ical(
    entry_id: int,
    occurrence_date: str = Query("2026-09-28"),
    new_faculty: Optional[str] = Query(None),
    new_room: Optional[str] = Query(None),
    sequence: int = Query(2),
    reason: str = Query("Emergency Substitution"),
    db: AsyncSession = Depends(get_db)
):
    """Generate RFC 5545 / RFC 5546 single-day exception .ics with RECURRENCE-ID and monotonic SEQUENCE."""
    from app.services.calendar_sync_service import CalendarSyncService
    ics_text = await CalendarSyncService.generate_entry_exception_ical(
        db=db,
        entry_id=entry_id,
        occurrence_date=occurrence_date,
        new_faculty=new_faculty,
        new_room=new_room,
        sequence=sequence,
        reason=reason
    )
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=Exception_Entry_{entry_id}_{occurrence_date}.ics"}
    )


@router.post("/ical/exception")
async def export_custom_exception_ical(
    payload: Dict[str, Any]
):
    """Generate arbitrary RFC 5545 / RFC 5546 delta exception .ics from structured JSON payload."""
    from app.services.calendar_sync_service import CalendarSyncService
    ics_text = CalendarSyncService.generate_exception_ical(
        event_uid=str(payload.get("event_uid", "slot_sample@timetable.vfstr.ac.in")),
        occurrence_date=str(payload.get("occurrence_date", "2026-09-28")),
        period=int(payload.get("period", 3)),
        subject=str(payload.get("subject", "Class Slot")),
        section=str(payload.get("section", "Section")),
        new_faculty=payload.get("new_faculty"),
        new_room=payload.get("new_room"),
        sequence=int(payload.get("sequence", 2)),
        reason=str(payload.get("reason", "Rescheduled Class")),
        summary_prefix=str(payload.get("summary_prefix", "[RESCHEDULED] "))
    )
    return StreamingResponse(
        io.BytesIO(ics_text.encode("utf-8")),
        media_type="text/calendar",
        headers={"Content-Disposition": "attachment; filename=Rescheduled_Occurrence.ics"}
    )

