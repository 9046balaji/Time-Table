from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from datetime import datetime, timedelta, timezone

from app.core.database import get_db
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.faculty import Faculty
from app.models.section import Section
from app.models.time_slot import TimeSlot
from app.models.room import Room
from app.models.subject import Subject
from app.models.timetable_entry_faculty import TimetableEntryFaculty

router = APIRouter()

DAYS_MAP: Dict[str, int] = {
    "MON": 0, "MONDAY": 0,
    "TUE": 1, "TUESDAY": 1,
    "WED": 2, "WEDNESDAY": 2,
    "THU": 3, "THURSDAY": 3,
    "FRI": 4, "FRIDAY": 4,
    "SAT": 5, "SATURDAY": 5,
    "SUN": 6, "SUNDAY": 6
}

PERIOD_END_TIMES = {
    1: (9, 5), 2: (9, 55), 3: (11, 0), 4: (11, 50),
    5: (12, 40), 6: (14, 30), 7: (15, 20), 8: (16, 5),
}


def _entry_datetimes(entry: TimetableEntry, target_date: datetime) -> tuple[str, str]:
    """Return exact institutional start/end timestamps, including multi-period spans."""
    slot = entry.time_slot
    start_dt = datetime.combine(target_date.date(), slot.start_time)
    start_period = int(slot.period or 1)
    end_period = min(8, start_period + max(int(entry.span_periods or 1), 1) - 1)
    end_hour, end_minute = PERIOD_END_TIMES[end_period]
    end_dt = datetime(target_date.year, target_date.month, target_date.day, end_hour, end_minute)
    return start_dt.strftime("%Y%m%dT%H%M%S"), end_dt.strftime("%Y%m%dT%H%M%S")


def build_ics_content(title: str, events: List[Dict[str, str]]) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//VFSTR ACSE Timetable Scheduler//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{title}",
        "X-WR-TIMEZONE:Asia/Kolkata",
    ]

    now_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    for idx, ev in enumerate(events):
        lines.append("BEGIN:VEVENT")
        lines.append(f"UID:vfstr-tt-{idx}-{ev['start_dt']}@vignan.ac.in")
        lines.append(f"DTSTAMP:{now_str}")
        lines.append(f"DTSTART:{ev['start_dt']}")
        lines.append(f"DTEND:{ev['end_dt']}")
        lines.append(f"SUMMARY:{ev['summary']}")
        lines.append(f"LOCATION:{ev['location']}")
        lines.append(f"DESCRIPTION:{ev['description']}")
        lines.append("RRULE:FREQ=WEEKLY;UNTIL=20270101T235959Z")
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines)


@router.get("/faculty/{faculty_identifier}.ics", response_class=Response)
async def get_faculty_ical_feed(
    faculty_identifier: str,
    db: AsyncSession = Depends(get_db)
):
    """Generates an RFC 5545 iCalendar (.ics) feed for a faculty member by ID or Employee ID."""
    stmt = select(Faculty)
    if faculty_identifier.isdigit():
        stmt = stmt.where(Faculty.id == int(faculty_identifier))
    else:
        stmt = stmt.where(Faculty.employee_id == faculty_identifier)

    res = await db.execute(stmt)
    fac = res.scalar_one_or_none()

    if not fac:
        raise HTTPException(status_code=404, detail="Faculty member not found")
    fac_name = fac.name

    # Fetch active version
    v_stmt = select(TimetableVersion).where(TimetableVersion.is_current == True).order_by(TimetableVersion.id.desc()).limit(1)
    v_res = await db.execute(v_stmt)
    version = v_res.scalar_one_or_none()

    events: List[Dict[str, str]] = []
    base_monday = datetime(2026, 10, 5)

    if version:
        e_stmt = select(TimetableEntry).join(
            TimetableEntryFaculty,
            TimetableEntryFaculty.timetable_entry_id == TimetableEntry.id,
        ).options(
            selectinload(TimetableEntry.time_slot),
            selectinload(TimetableEntry.section),
            selectinload(TimetableEntry.subject),
            selectinload(TimetableEntry.room)
        ).where(
            TimetableEntry.timetable_version_id == version.id,
            TimetableEntryFaculty.faculty_id == fac.id,
        )
        
        e_res = await db.execute(e_stmt)
        entries = e_res.scalars().all()

        for entry in entries:
            day_code_str = entry.time_slot.day if entry.time_slot and entry.time_slot.day else "MON"
            day_offset = DAYS_MAP.get(str(day_code_str).upper(), 0)
            target_date = base_monday + timedelta(days=day_offset)

            dt_start, dt_end = _entry_datetimes(entry, target_date)

            subj_str = entry.subject.code if entry.subject and entry.subject.code else (entry.raw_subject_text or "Class")
            sec_str = entry.section.name if entry.section and entry.section.name else "Section"
            room_str = entry.room.code if entry.room and entry.room.code else (entry.raw_room_text or "Assigned Room")

            events.append({
                "start_dt": dt_start,
                "end_dt": dt_end,
                "summary": f"{subj_str} ({sec_str})",
                "location": room_str,
                "description": f"Subject: {subj_str}\\nSection: {sec_str}\\nInstructor: {fac_name}"
            })

    ics_data = build_ics_content(f"VFSTR Timetable - {fac_name}", events)
    return Response(content=ics_data, media_type="text/calendar", headers={
        "Content-Disposition": f"attachment; filename=vfstr_faculty_{faculty_identifier}.ics"
    })


@router.get("/section/{section_name}.ics", response_class=Response)
async def get_section_ical_feed(
    section_name: str,
    db: AsyncSession = Depends(get_db)
):
    """Generates an RFC 5545 iCalendar (.ics) feed for a student section (e.g. II CSBS, III CSE-A)."""
    v_stmt = select(TimetableVersion).where(TimetableVersion.is_current == True).order_by(TimetableVersion.id.desc()).limit(1)
    v_res = await db.execute(v_stmt)
    version = v_res.scalar_one_or_none()

    events: List[Dict[str, str]] = []
    base_monday = datetime(2026, 10, 5)

    if version:
        e_stmt = select(TimetableEntry).options(
            selectinload(TimetableEntry.time_slot),
            selectinload(TimetableEntry.section),
            selectinload(TimetableEntry.subject),
            selectinload(TimetableEntry.room)
        ).where(TimetableEntry.timetable_version_id == version.id)
        
        e_res = await db.execute(e_stmt)
        entries = e_res.scalars().all()

        for entry in entries:
            sec_name = entry.section.name if entry.section and entry.section.name else ""
            if sec_name.lower() != section_name.lower():
                continue

            day_code_str = entry.time_slot.day if entry.time_slot and entry.time_slot.day else "MON"
            day_offset = DAYS_MAP.get(str(day_code_str).upper(), 0)
            target_date = base_monday + timedelta(days=day_offset)

            dt_start, dt_end = _entry_datetimes(entry, target_date)

            subj_str = entry.subject.code if entry.subject and entry.subject.code else (entry.raw_subject_text or "Subject")
            room_str = entry.room.code if entry.room and entry.room.code else (entry.raw_room_text or "Room")

            events.append({
                "start_dt": dt_start,
                "end_dt": dt_end,
                "summary": f"{subj_str} - {room_str}",
                "location": room_str,
                "description": f"Subject: {subj_str}\\nSection: {section_name}"
            })

    ics_data = build_ics_content(f"VFSTR Timetable - Section {section_name}", events)
    return Response(content=ics_data, media_type="text/calendar", headers={
        "Content-Disposition": f"attachment; filename=vfstr_section_{section_name}.ics"
    })
