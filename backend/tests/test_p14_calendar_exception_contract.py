from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.services.calendar_exception_contract import (
    RecurringMaster,
    SingleOccurrenceChange,
    build_single_occurrence_exception,
)


@pytest.fixture
def new_york_exception():
    zone = ZoneInfo("America/New_York")
    original = datetime(2026, 11, 2, 9, 30, tzinfo=zone)
    master = RecurringMaster(
        uid="teaching-session-abc@timetable.vfstr.ac.in",
        timezone_name="America/New_York",
        sequence=4,
        local_start_time=time(9, 30),
        weekdays_iso=(1,),
        starts_on=date(2026, 9, 7),
        ends_on=date(2026, 11, 30),
    )
    change = SingleOccurrenceChange(
        recurrence_id=original,
        original_occurrence_start=original,
        replacement_start=original,
        replacement_end=original + timedelta(hours=1),
        dtstamp=datetime(2026, 10, 30, 12, 0, tzinfo=ZoneInfo("UTC")),
        summary="Database Systems (II CS-A)",
        room="NB-204",
        faculty="Faculty 501",
    )
    return master, change


def test_exception_preserves_master_identity_and_updates_one_occurrence(new_york_exception):
    master, change = new_york_exception

    ical = build_single_occurrence_exception(master, change)

    assert "UID:teaching-session-abc@timetable.vfstr.ac.in" in ical
    assert "SEQUENCE:5" in ical
    assert "RECURRENCE-ID;TZID=America/New_York:20261102T093000" in ical
    assert "DTSTART;TZID=America/New_York:20261102T093000" in ical
    assert "DTEND;TZID=America/New_York:20261102T103000" in ical
    assert "LOCATION:NB-204" in ical
    assert "DESCRIPTION:Instructor: Faculty 501" in ical
    assert ical.count("BEGIN:VEVENT") == 1


def test_exception_rejects_recurrence_id_for_different_occurrence(new_york_exception):
    master, change = new_york_exception
    mismatched = SingleOccurrenceChange(
        **{
            **change.__dict__,
            "recurrence_id": change.recurrence_id + timedelta(days=7),
        }
    )

    with pytest.raises(ValueError, match="recurrence_id must match"):
        build_single_occurrence_exception(master, mismatched)


def test_exception_rejects_occurrence_not_in_master_recurrence(new_york_exception):
    master, change = new_york_exception
    tuesday = datetime(2026, 11, 3, 9, 30, tzinfo=ZoneInfo("America/New_York"))
    invalid = SingleOccurrenceChange(
        **{
            **change.__dict__,
            "recurrence_id": tuesday,
            "original_occurrence_start": tuesday,
            "replacement_start": tuesday,
            "replacement_end": tuesday + timedelta(hours=1),
        }
    )

    with pytest.raises(ValueError, match="weekday is not part"):
        build_single_occurrence_exception(master, invalid)


def test_exception_requires_timezone_aware_original_occurrence(new_york_exception):
    master, change = new_york_exception
    naive = SingleOccurrenceChange(
        **{
            **change.__dict__,
            "original_occurrence_start": datetime(2026, 11, 2, 9, 30),
        }
    )

    with pytest.raises(ValueError, match="timezone-aware"):
        build_single_occurrence_exception(master, naive)


def test_exception_keeps_recurrence_id_at_original_time_when_rescheduled(new_york_exception):
    master, change = new_york_exception
    moved = change.replacement_start.replace(hour=11)
    rescheduled = SingleOccurrenceChange(
        **{
            **change.__dict__,
            "replacement_start": moved,
            "replacement_end": moved + timedelta(hours=1),
        }
    )

    ical = build_single_occurrence_exception(master, rescheduled)

    assert "RECURRENCE-ID;TZID=America/New_York:20261102T093000" in ical
    assert "DTSTART;TZID=America/New_York:20261102T113000" in ical


def _unfold_content_lines(ical: str) -> list[str]:
    unfolded: list[str] = []
    for physical_line in ical.split("\r\n"):
        if not physical_line:
            continue
        if physical_line.startswith((" ", "\t")):
            assert unfolded, "a folded continuation cannot precede its content line"
            unfolded[-1] += physical_line[1:]
        else:
            unfolded.append(physical_line)
    return unfolded


def _decode_text_value(value: str) -> str:
    decoded: list[str] = []
    index = 0
    escapes = {"n": "\n", "N": "\n", "\\": "\\", ",": ",", ";": ";"}
    while index < len(value):
        if value[index] == "\\" and index + 1 < len(value):
            index += 1
            decoded.append(escapes.get(value[index], value[index]))
        else:
            decoded.append(value[index])
        index += 1
    return "".join(decoded)


def test_long_non_ascii_text_is_folded_by_utf8_octets_and_round_trips(new_york_exception):
    master, change = new_york_exception
    summary = "课程表与实验室排课审核" * 12 + ", review; complete\\"
    change = SingleOccurrenceChange(**{**change.__dict__, "summary": summary})

    ical = build_single_occurrence_exception(master, change)
    physical_lines = ical.split("\r\n")

    assert all(len(line.encode("utf-8")) <= 75 for line in physical_lines if line)
    unfolded = _unfold_content_lines(ical)
    serialized_summary = next(line.removeprefix("SUMMARY:") for line in unfolded if line.startswith("SUMMARY:"))
    assert _decode_text_value(serialized_summary) == summary


def test_crlf_and_lf_in_text_are_escaped_without_property_injection(new_york_exception):
    master, change = new_york_exception
    injected = "Scheduled\r\nBEGIN" + chr(92) + "VEVENT\nUID:attacker@example.test\rLOCATION:NB-999"
    change = SingleOccurrenceChange(**{**change.__dict__, "summary": injected})

    ical = build_single_occurrence_exception(master, change)
    unfolded = _unfold_content_lines(ical)
    summary_line = next(line for line in unfolded if line.startswith("SUMMARY:"))

    assert "SUMMARY:Scheduled\\nBEGIN\\\\VEVENT\\nUID:attacker@example.test\\nLOCATION:NB-999" == summary_line
    assert sum(line == "BEGIN:VEVENT" for line in unfolded) == 1
    assert sum(line.startswith("UID:") for line in unfolded) == 1
