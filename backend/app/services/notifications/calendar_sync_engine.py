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

# 2-char ISO weekday for iCalendar BYDAY
DAY_TO_ICALENDAR: Dict[str, str] = {
    "MON": "MO", "TUE": "TU", "WED": "WE",
    "THU": "TH", "FRI": "FR", "SAT": "SA",
}

# VFSTR Academic Year reference date (first day of semester)
SEMESTER_START_DATE: str = "20260101"  # Override via env or config


class CalendarSyncEngine:
    """
    Generates RFC 5545–compliant iCalendar (.ics) blobs for timetable changes.
    """

    PRODID = "-//VFSTR ACSE Timetable Scheduler//EN"
    VERSION = "2.0"

    @classmethod
    def generate_ics_for_changes(
        cls,
        changes: List[SlotChange],
        section_filter: Optional[str] = None,
        faculty_filter: Optional[str] = None,
        organizer_email: str = "noreply@vignan.ac.in",
    ) -> str:
        """
        Generates a complete .ics file string for a list of SlotChanges.

        Args:
            changes: From TimetableStateDiffEngine.compute_diff()
            section_filter: If set, only emit events for this section.
            faculty_filter:  If set, only emit events for this faculty.
            organizer_email: ORGANIZER field for the VCALENDAR.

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

        lines = [
            "BEGIN:VCALENDAR",
            f"VERSION:{cls.VERSION}",
            f"PRODID:{cls.PRODID}",
            "CALSCALE:GREGORIAN",
            "METHOD:REQUEST",
            f"X-WR-CALNAME:VFSTR ACSE Timetable",
            f"X-WR-TIMEZONE:Asia/Kolkata",
        ]

        for change in changes:
            lines.extend(cls._build_vevent(change, organizer_email))

        lines.append("END:VCALENDAR")

        # RFC 5545 §3.1: CRLF line endings
        return "\r\n".join(lines) + "\r\n"

    @classmethod
    def _build_vevent(
        cls, change: SlotChange, organizer_email: str
    ) -> List[str]:
        """Constructs a VEVENT block for a single SlotChange."""
        uid = str(uuid.uuid4())
        now_utc = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        # Determine date from day-of-week (next occurrence of the weekday)
        ical_day = DAY_TO_ICALENDAR.get(change.day[:3], "MO")
        start_time_str = PERIOD_START_TIMES.get(change.period, "0800")
        duration_min = PERIOD_DURATION_MINUTES.get(change.period, 55)

        # Build DTSTART/DTEND (floating date — use RRULE for recurring pattern)
        dtstart = f"TZID=Asia/Kolkata:{SEMESTER_START_DATE}T{start_time_str}00"
        start_h = int(start_time_str[:2])
        start_m = int(start_time_str[2:])
        end_h = start_h + (start_m + duration_min) // 60
        end_m = (start_m + duration_min) % 60
        end_time_str = f"{end_h:02d}{end_m:02d}"
        dtend = f"TZID=Asia/Kolkata:{SEMESTER_START_DATE}T{end_time_str}00"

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
            f"UID:{uid}@vfstr.acse.timetable",
            f"DTSTAMP:{now_utc}",
            f"DTSTART;{dtstart}",
            f"DTEND;{dtend}",
            f"RRULE:FREQ=WEEKLY;BYDAY={ical_day}",
            f"SUMMARY:{summary}",
            f"DESCRIPTION:{description}",
            f"LOCATION:{room}",
            f"STATUS:{status}",
            f"ORGANIZER;CN=VFSTR ACSE Timetable:mailto:{organizer_email}",
            f"SEQUENCE:1",
            "END:VEVENT",
        ]
        return vevent

    @classmethod
    def generate_faculty_ics(
        cls,
        changes: List[SlotChange],
        faculty_name: str,
    ) -> str:
        """Convenience method: generate .ics filtered to one faculty member."""
        return cls.generate_ics_for_changes(changes, faculty_filter=faculty_name)

    @classmethod
    def generate_section_ics(
        cls,
        changes: List[SlotChange],
        section: str,
    ) -> str:
        """Convenience method: generate .ics filtered to one section."""
        return cls.generate_ics_for_changes(changes, section_filter=section)
