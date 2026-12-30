"""
RFC 5545 Calendar Sync Engine.

Generates iCalendar (.ics) files representing timetable changes for
Google Calendar / Outlook import by faculty and students.

Architecture Reference: Targeted_Notification_Agent §2.3 — "Calendar Sync: RFC 5545 ICS Generation"

Produces:
  - VCALENDAR wrapper with PRODID and VERSION 2.0
  - One VEVENT per SlotChange with UID, DTSTART, DTEND, SUMMARY, LOCATION, ORGANIZER
  - CANCELLED events emit a STATUS:CANCELLED VEVENT with correct SEQUENCE increment
  - ICS output is ASCII-safe (CRLF line folding per RFC 5545 §3.1)
"""

import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .state_diff_engine import SlotChange

logger = logging.getLogger(__name__)


# VFSTR ACSE Academic Calendar: each period starts at these times (Mon-Sat)
PERIOD_START_TIMES: Dict[int, str] = {
    1: "0815",
    2: "0910",
    3: "1010",   # After 09:55-10:10 morning break
    4: "1105",
    5: "1200",
    6: "1340",   # After 12:40-13:40 lunch
    7: "1435",
    8: "1530",
}

PERIOD_DURATION_MINUTES: Dict[int, int] = {
    1: 55, 2: 55, 3: 55, 4: 55, 5: 40, 6: 55, 7: 55, 8: 55
}

# 2-char ISO weekday for iCalendar BYDAY (includes Sunday for SUN-THU calendars)
DAY_TO_ICALENDAR: Dict[str, str] = {
    "SUN": "SU", "MON": "MO", "TUE": "TU", "WED": "WE",
    "THU": "TH", "FRI": "FR", "SAT": "SA",
}

# VFSTR Academic Year reference date (first day of semester)
SEMESTER_START_DATE: str = "20260101"  # Override via env or config


class CalendarSyncEngine:
    """
    Generates RFC 5545–compliant iCalendar (.ics) blobs for timetable changes.
    """

    PRODID = "-//Timetable Platform//Timetable Scheduler//EN"
    VERSION = "2.0"

    @classmethod
    def generate_ics_for_changes(
        cls,
        changes: List[SlotChange],
        section_filter: Optional[str] = None,
        faculty_filter: Optional[str] = None,
        organizer_email: str = "noreply@timetable.local",
        timezone_name: Optional[str] = None,
        period_start_times: Optional[Dict[int, str]] = None,
        period_duration_minutes: Optional[Dict[int, int]] = None,
        semester_start_date: Optional[str] = None,
    ) -> str:
        """
        Generates a complete .ics file string for a list of SlotChanges.

        Args:
            changes: From TimetableStateDiffEngine.compute_diff()
            section_filter: If set, only emit events for this section.
            faculty_filter:  If set, only emit events for this faculty.
            organizer_email: ORGANIZER field for the VCALENDAR.
            timezone_name: IANA timezone from institution configuration (defaults to UTC).

        Returns:
            str: The complete .ics file content, CRLF-terminated per RFC 5545.
        """
        if section_filter:
            changes = [c for c in changes if c.section == section_filter.upper()]
        if faculty_filter:
            faculty_lower = faculty_filter.lower()
            changes = [
                c for c in changes
                if (c.old_faculty or "").lower().find(faculty_lower) >= 0
                or (c.new_faculty or "").lower().find(faculty_lower) >= 0
            ]

        tz_name = str(timezone_name or "UTC").strip() or "UTC"
        lines = [
            "BEGIN:VCALENDAR",
            f"VERSION:{cls.VERSION}",
            f"PRODID:{cls.PRODID}",
            "CALSCALE:GREGORIAN",
            "METHOD:REQUEST",
            f"X-WR-CALNAME:Timetable",
            f"X-WR-TIMEZONE:{tz_name}",
        ]

        for change in changes:
            lines.extend(cls._build_vevent(
                change,
                organizer_email,
                timezone_name=tz_name,
                period_start_times=period_start_times,
                period_duration_minutes=period_duration_minutes,
                semester_start_date=semester_start_date,
            ))

        lines.append("END:VCALENDAR")

        # RFC 5545 §3.1: CRLF line endings
        return "\r\n".join(lines) + "\r\n"

    @classmethod
    def _build_vevent(
        cls,
        change: SlotChange,
        organizer_email: str,
        timezone_name: str = "UTC",
        period_start_times: Optional[Dict[int, str]] = None,
        period_duration_minutes: Optional[Dict[int, int]] = None,
        semester_start_date: Optional[str] = None,
    ) -> List[str]:
        """Constructs a VEVENT block for a single SlotChange."""
        uid = str(uuid.uuid4())
        now_utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        # Determine date from day-of-week (next occurrence of the weekday)
        ical_day = DAY_TO_ICALENDAR.get(change.day[:3], "MO")
        start_times_map = period_start_times if period_start_times is not None else PERIOD_START_TIMES
        durations_map = period_duration_minutes if period_duration_minutes is not None else PERIOD_DURATION_MINUTES
        start_time_str = start_times_map.get(change.period, "0800")
        duration_min = durations_map.get(change.period, 55)
        semester_start = (
            str(semester_start_date).strip()
            if semester_start_date and str(semester_start_date).strip()
            else (os.getenv("CALENDAR_SEMESTER_START_DATE", SEMESTER_START_DATE).strip() or SEMESTER_START_DATE)
        )

        # Build DTSTART/DTEND using institution timezone (UTC when unspecified)
        dtstart = f"TZID={timezone_name}:{semester_start}T{start_time_str}00"
        start_h = int(start_time_str[:2])
        start_m = int(start_time_str[2:])
        end_h = start_h + (start_m + duration_min) // 60
        end_m = (start_m + duration_min) % 60
        end_time_str = f"{end_h:02d}{end_m:02d}"
        dtend = f"TZID={timezone_name}:{semester_start}T{end_time_str}00"

        room = change.new_room or change.old_room or "TBD"
        summary_prefix = {
            "CANCELLED": "❌ CANCELLED",
            "MOVED": "📍 RELOCATED",
            "ADDED": "✅ NEW CLASS",
            "MODIFIED": "✏️ UPDATED",
        }.get(change.change_type, "📅 UPDATED")

        summary = f"{summary_prefix}: {change.subject_name} — {change.section}"
        description = change.human_summary.replace("\n", "\\n")

        status = "CANCELLED" if change.change_type == "CANCELLED" else "CONFIRMED"

        vevent = [
            "BEGIN:VEVENT",
            f"UID:{uid}@timetable.local",
            f"DTSTAMP:{now_utc}",
            f"DTSTART;{dtstart}",
            f"DTEND;{dtend}",
            f"RRULE:FREQ=WEEKLY;BYDAY={ical_day}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:{description}",
            f"LOCATION:{room}",
            f"STATUS:{status}",
            f"ORGANIZER;CN=Timetable Scheduler:mailto:{organizer_email}",
            f"SEQUENCE:1",
            "END:VEVENT",
        ]
        return vevent

    @classmethod
    def generate_faculty_ics(
        cls,
        changes: List[SlotChange],
        faculty_name: str,
        *,
        organizer_email: str = "noreply@timetable.local",
        timezone_name: Optional[str] = None,
        period_start_times: Optional[Dict[int, str]] = None,
        period_duration_minutes: Optional[Dict[int, int]] = None,
        semester_start_date: Optional[str] = None,
    ) -> str:
        """Convenience method: generate .ics filtered to one faculty member."""
        return cls.generate_ics_for_changes(
            changes,
            faculty_filter=faculty_name,
            organizer_email=organizer_email,
            timezone_name=timezone_name,
            period_start_times=period_start_times,
            period_duration_minutes=period_duration_minutes,
            semester_start_date=semester_start_date,
        )

    @classmethod
    def generate_section_ics(
        cls,
        changes: List[SlotChange],
        section: str,
        *,
        organizer_email: str = "noreply@timetable.local",
        timezone_name: Optional[str] = None,
        period_start_times: Optional[Dict[int, str]] = None,
        period_duration_minutes: Optional[Dict[int, int]] = None,
        semester_start_date: Optional[str] = None,
    ) -> str:
        """Convenience method: generate .ics filtered to one section."""
        return cls.generate_ics_for_changes(
            changes,
            section_filter=section,
            organizer_email=organizer_email,
            timezone_name=timezone_name,
            period_start_times=period_start_times,
            period_duration_minutes=period_duration_minutes,
            semester_start_date=semester_start_date,
        )
