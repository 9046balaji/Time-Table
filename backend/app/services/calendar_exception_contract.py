"""Pure RFC 5545 single-occurrence exception construction.

The caller must build ``RecurringMaster`` from a verified canonical calendar
snapshot and obtain its sequence from durable, authorized calendar state.  This
module deliberately has no database, HTTP, provider, or integration behavior.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class RecurringMaster:
    """Verified identity and recurrence shape of a recurring master VEVENT."""

    uid: str
    timezone_name: str
    sequence: int
    local_start_time: time
    weekdays_iso: tuple[int, ...]
    starts_on: date
    ends_on: date


@dataclass(frozen=True)
class SingleOccurrenceChange:
    """Original recurrence identity plus the replacement occurrence details."""

    recurrence_id: datetime
    original_occurrence_start: datetime
    replacement_start: datetime
    replacement_end: datetime
    dtstamp: datetime
    summary: str
    room: str
    faculty: str


def _require_aware(value: datetime, field: str) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be a timezone-aware datetime")


def _local(value: datetime, zone: ZoneInfo, field: str) -> datetime:
    _require_aware(value, field)
    localized = value.astimezone(zone)
    # Reject nonexistent local wall times (for example, a time skipped at a DST
    # transition) instead of silently emitting an impossible recurrence value.
    round_trip = localized.astimezone(timezone.utc).astimezone(zone)
    if round_trip.replace(fold=localized.fold) != localized:
        raise ValueError(f"{field} is not a valid local time in the master timezone")
    return localized


def _escape(value: str) -> str:
    # iCalendar TEXT encodes CRLF, CR, and LF as the two characters "\\n";
    # doing this before escaping other TEXT metacharacters prevents either
    # newline form from creating a physical content line or injected property.
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    return (
        normalized.replace("\\", "\\\\")
        .replace(";", r"\;")
        .replace(",", r"\,")
        .replace("\n", r"\n")
    )


def fold_content_line(line: str, limit: int = 75) -> str:
    """Fold one RFC 5545 content line without splitting a UTF-8 code point."""

    if limit < 2:
        raise ValueError("content line fold limit must be at least 2 octets")
    physical: list[str] = []
    current = ""
    current_limit = limit
    for char in line:
        if len((current + char).encode("utf-8")) > current_limit:
            if not current:
                raise ValueError("one UTF-8 character exceeds the content line fold limit")
            physical.append(current)
            current = " "
            current_limit = limit
            if len((current + char).encode("utf-8")) > current_limit:
                raise ValueError("one UTF-8 character exceeds the content line fold limit")
        current += char
    physical.append(current)
    return "\r\n".join(physical)


def build_single_occurrence_exception(
    master: RecurringMaster,
    change: SingleOccurrenceChange,
) -> str:
    """Return a REQUEST calendar containing one recurrence exception.

    ``RECURRENCE-ID`` is always the original local occurrence start.  A changed
    DTSTART can therefore move the event while still identifying exactly one
    instance of the master series, as required by RFC 5545 §3.8.4.4.
    """

    if not isinstance(master, RecurringMaster):
        raise TypeError("master must be a RecurringMaster")
    if not isinstance(change, SingleOccurrenceChange):
        raise TypeError("change must be a SingleOccurrenceChange")
    if not isinstance(master.uid, str) or not master.uid.strip() or any(c in master.uid for c in "\r\n"):
        raise ValueError("master UID must be a non-empty single-line value")
    if type(master.sequence) is not int or master.sequence < 0:
        raise ValueError("master sequence must be a non-negative integer")
    if not master.weekdays_iso or any(type(day) is not int or day < 1 or day > 7 for day in master.weekdays_iso):
        raise ValueError("master weekdays_iso must contain ISO weekday numbers from 1 through 7")
    if master.starts_on > master.ends_on:
        raise ValueError("master recurrence start must not be after its end")
    try:
        zone = ZoneInfo(master.timezone_name)
    except (TypeError, ZoneInfoNotFoundError) as exc:
        raise ValueError("master timezone_name must be a valid IANA timezone") from exc

    original = _local(change.original_occurrence_start, zone, "original_occurrence_start")
    recurrence_id = _local(change.recurrence_id, zone, "recurrence_id")
    if recurrence_id != original:
        raise ValueError("recurrence_id must match the original occurrence start in the master timezone")
    if original.date() < master.starts_on or original.date() > master.ends_on:
        raise ValueError("original occurrence is outside the master's recurrence date range")
    if original.isoweekday() not in master.weekdays_iso:
        raise ValueError("original occurrence weekday is not part of the master's recurrence")
    if original.timetz().replace(tzinfo=None) != master.local_start_time:
        raise ValueError("original occurrence time does not match the master's local DTSTART time")

    replacement_start = _local(change.replacement_start, zone, "replacement_start")
    replacement_end = _local(change.replacement_end, zone, "replacement_end")
    if replacement_end <= replacement_start:
        raise ValueError("replacement_end must be after replacement_start")
    dtstamp = change.dtstamp
    _require_aware(dtstamp, "dtstamp")
    dtstamp_utc = dtstamp.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    recurrence_value = original.strftime("%Y%m%dT%H%M%S")
    start_value = replacement_start.strftime("%Y%m%dT%H%M%S")
    end_value = replacement_end.strftime("%Y%m%dT%H%M%S")

    lines = (
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Timetable Platform//Timetable Scheduler//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:REQUEST",
        "BEGIN:VEVENT",
        f"UID:{master.uid}",
        f"SEQUENCE:{master.sequence + 1}",
        f"RECURRENCE-ID;TZID={master.timezone_name}:{recurrence_value}",
        f"DTSTAMP:{dtstamp_utc}",
        f"DTSTART;TZID={master.timezone_name}:{start_value}",
        f"DTEND;TZID={master.timezone_name}:{end_value}",
        f"SUMMARY:{_escape(change.summary)}",
        f"LOCATION:{_escape(change.room)}",
        f"DESCRIPTION:Instructor: {_escape(change.faculty)}",
        "STATUS:CONFIRMED",
        "END:VEVENT",
        "END:VCALENDAR",
    )
    return "\r\n".join(fold_content_line(line) for line in lines) + "\r\n"
