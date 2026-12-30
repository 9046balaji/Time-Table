import time
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, select
from app.services.calendar_exception_contract import (
    RecurringMaster, SingleOccurrenceChange, build_single_occurrence_exception,
    fold_content_line,
)

from app.models.section import Section
from app.services.timetable_service import TimetableService


class CanonicalCalendarUnavailable(ValueError):
    """Raised when no verified canonical snapshot can support a timetable ICS export."""


class CalendarEntryUnavailable(ValueError):
    """Raised when an exception export cannot resolve an entry in the current tenant."""


class CalendarExceptionContractUnavailable(ValueError):
    """Raised when an entry has no verified recurring master event to modify."""


class CalendarSyncService:
    """
    RFC 5545 compliant iCalendar (.ics) Generator Service.
    Enables dynamic calendar subscriptions for Sections, Cohorts, and Departments
    with native synchronization support for Google Calendar, Apple Calendar, and Microsoft Outlook.
    """

    PERIOD_TIMES = {
        1: ("081500", "090500"),
        2: ("090500", "095500"),
        3: ("101000", "110000"),
        4: ("110000", "115000"),
        5: ("115000", "124000"),
        6: ("134000", "143000"),
        7: ("143000", "152000"),
        8: ("152000", "160500"),
    }

    @staticmethod
    def _ics_escape(value: Any) -> str:
        normalized = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
        return normalized.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    @staticmethod
    def _require_verified_snapshot(timetable_result: Dict[str, Any]) -> Dict[str, Any]:
        snapshot = timetable_result.get("session_contract_snapshot")
        if timetable_result.get("session_contract_status") != "VERIFIED" or snapshot is None:
            raise CanonicalCalendarUnavailable(
                "Calendar export requires a verified canonical session snapshot with explicit validity and recurrence."
            )
        return snapshot

    @classmethod
    def _build_session_contract_ical(
        cls,
        cal_name: str,
        snapshot_data: Dict[str, Any],
        allowed_session_ids: Optional[set[str]] = None,
        sequence_by_session_id: Optional[Dict[str, int]] = None,
    ) -> str:
        """Export an explicitly versioned canonical sidecar using its actual times.

        This path never falls back to `PERIOD_TIMES`; unsupported/malformed
        snapshots fail closed in the P04 bridge validator.
        """
        from datetime import datetime, time, timedelta, timezone
        from zoneinfo import ZoneInfo
        from app.services.session_compatibility_bridge import snapshot_for_ics, verify_snapshot_digest, SessionContractSnapshot
        from app.schemas.session_contract import validate_session_against_calendar

        snapshot = SessionContractSnapshot.model_validate(snapshot_data)
        verify_snapshot_digest(snapshot)
        zone = ZoneInfo(snapshot.calendar.timezone)
        for session in snapshot.sessions:
            validate_session_against_calendar(snapshot.calendar, session)
        events = snapshot_for_ics(snapshot)
        allowed = allowed_session_ids
        if allowed is not None:
            events = [event for event in events if event["teaching_session_id"] in allowed]
        # The P04 bridge cannot yet revalidate protected-event policy authority
        # at export. Keep only teaching sessions in generated calendars.
        events = [event for event in events if event["activity_kind"] == "TEACHING"]
        day_codes = {1: "MO", 2: "TU", 3: "WE", 4: "TH", 5: "FR", 6: "SA", 7: "SU"}
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        lines = [
            "BEGIN:VCALENDAR", "VERSION:2.0",
            "PRODID:-//Timetable Platform//Canonical Timetable Sessions 1.0//EN",
            "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
            f"X-WR-CALNAME:{cls._ics_escape(cal_name)}",
            f"X-WR-TIMEZONE:{snapshot.calendar.timezone}",
        ]
        session_by_id = {session.teaching_session_id: session for session in snapshot.sessions}
        for event in events:
            session = session_by_id[event["teaching_session_id"]]
            if event["recurrence_frequency"] == "ONCE":
                occurrence_date = session.recurrence.starts_on
            else:
                first_day_delta = (
                    event["weekday_iso_number"] - session.recurrence.starts_on.isoweekday()
                ) % 7
                occurrence_date = session.recurrence.starts_on + timedelta(days=first_day_delta)
                if occurrence_date > session.recurrence.ends_on:
                    raise ValueError("canonical weekly recurrence has no occurrence within its date bounds")
            date_str = occurrence_date.strftime("%Y%m%d")
            start_time = event["starts_at_local"].replace(":", "")
            end_time = event["ends_at_local"].replace(":", "")
            lines.extend([
                "BEGIN:VEVENT",
                f"UID:{cls._ics_escape(event['uid'])}",
                f"SEQUENCE:{(sequence_by_session_id or {}).get(event['teaching_session_id'], 0)}",
                f"DTSTAMP:{stamp}",
                f"DTSTART;TZID={snapshot.calendar.timezone}:{date_str}T{start_time}",
                f"DTEND;TZID={snapshot.calendar.timezone}:{date_str}T{end_time}",
            ])
            if event["recurrence_frequency"] == "WEEKLY":
                byday = ",".join(day_codes[number] for number in event["recurrence_weekday_iso_numbers"])
                until_local = datetime.combine(session.recurrence.ends_on, time(23, 59, 59), tzinfo=zone)
                until_utc = until_local.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                lines.append(f"RRULE:FREQ=WEEKLY;BYDAY={byday};UNTIL={until_utc}")
            section_label = ", ".join(event["sections"])
            summary = event["subject"] or event["activity_type"]
            lines.extend([
                f"SUMMARY:{cls._ics_escape(summary)} ({cls._ics_escape(section_label)})",
                f"LOCATION:{cls._ics_escape(event['room'] or 'TBD')}",
                f"DESCRIPTION:{cls._ics_escape('Activity: ' + event['activity_kind'] + '; Type: ' + event['activity_type'] + '; Faculty: ' + ', '.join(event['faculty']))}",
                "STATUS:CONFIRMED", "END:VEVENT",
            ])
        lines.append("END:VCALENDAR")
        return "\r\n".join(fold_content_line(line) for line in lines) + "\r\n"

    @staticmethod
    async def _published_series_sequences(db: AsyncSession, version_id: int) -> Dict[str, int]:
        institution_id = getattr(db, "info", {}).get("institution_id")
        if type(institution_id) is not int or institution_id < 1:
            return {}
        from app.models.calendar_exception import CalendarEventSeries
        result = await db.execute(select(
            CalendarEventSeries.teaching_session_id, CalendarEventSeries.sequence,
        ).where(
            CalendarEventSeries.institution_id == institution_id,
            CalendarEventSeries.version_id == version_id,
            CalendarEventSeries.publication_status == "PUBLISHED",
            CalendarEventSeries.approval_status == "APPROVED",
        ))
        return {str(session_id): int(sequence) for session_id, sequence in result.all()}

    @staticmethod
    async def generate_section_ical(
        db: AsyncSession,
        section_identifier: str,
        version_id: int
    ) -> str:
        """Generates dynamic .ics calendar stream for a single academic section."""
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        all_entries = tt_res.get("entries", [])

        # Filter by section ID or name
        target_norm = section_identifier.upper().replace("-", " ").strip()
        section_entries = [
            e for e in all_entries
            if target_norm in str(e.get("section", "")).upper().replace("-", " ") or str(e.get("section_id")) == section_identifier
        ]

        cal_name = f"{section_identifier} Timetable"
        snapshot = CalendarSyncService._require_verified_snapshot(tt_res)
        from app.services.session_compatibility_bridge import SessionContractSnapshot
        typed = SessionContractSnapshot.model_validate(snapshot)
        target = section_identifier.upper().replace("-", "").replace(" ", "")
        allowed = {
            session.teaching_session_id for session in typed.sessions
            if not session.participating_section_ids
            or any(
                binding.section_name.upper().replace("-", "").replace(" ", "") == target
                or str(binding.section_id) == section_identifier
                for section_id in session.participating_section_ids
                for binding in typed.entity_bindings.sections
                if binding.section_id == section_id
            )
        }
        sequences = await CalendarSyncService._published_series_sequences(db, version_id)
        return CalendarSyncService._build_session_contract_ical(cal_name, snapshot, allowed, sequences)

    @staticmethod
    async def generate_cohort_ical(
        db: AsyncSession,
        cohort_key: str,
        version_id: int
    ) -> str:
        """Generates dynamic .ics calendar for an entire academic year cohort (e.g. 'YEAR_2', 'YEAR_3', 'YEAR_4')."""
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        from app.services.export_service import ExportService
        canonical_key = ExportService._parse_cohort_group_key(cohort_key)
        if canonical_key is not None:
            group = await ExportService._resolve_cohort_export_group(db, cohort_key, version_id)
            selected_section_ids = {int(section_id) for section_id in group["section_ids"]}
            label = group["label"]
            year_level = int(group["year_level"])
        else:
            import re
            legacy_match = re.fullmatch(r"YEAR_([1-9][0-9]*)", str(cohort_key or "").strip().upper())
            if legacy_match is None:
                raise ValueError("Unknown cohort key. Reload tenant cohorts for the selected timetable version.")
            year_level = int(legacy_match.group(1))
            selected_section_ids = set()
            label = f"Year {year_level} Cohort"

        snapshot = CalendarSyncService._require_verified_snapshot(tt_res)
        from app.services.session_compatibility_bridge import SessionContractSnapshot
        typed = SessionContractSnapshot.model_validate(snapshot)
        bindings_by_id = {int(binding.section_id): binding for binding in typed.entity_bindings.sections}
        if selected_section_ids:
            missing_bindings = sorted(selected_section_ids - set(bindings_by_id))
            if missing_bindings:
                raise ValueError(f"canonical cohort export is unavailable: section bindings are missing for IDs {missing_bindings}")
        elif any(binding.year_level is None for binding in typed.entity_bindings.sections):
            raise ValueError("canonical year cohort export is unavailable: one or more section bindings lack explicit year_level")
        allowed = {
            session.teaching_session_id for session in typed.sessions
            if (
                any(int(section_id) in selected_section_ids for section_id in session.participating_section_ids)
                if selected_section_ids
                else any(
                    bindings_by_id.get(int(section_id)) is not None
                    and bindings_by_id[int(section_id)].year_level == year_level
                    for section_id in session.participating_section_ids
                )
            )
        }
        if not allowed:
            raise ValueError("No published timetable sessions match the selected cohort.")
        sequences = await CalendarSyncService._published_series_sequences(db, version_id)
        return CalendarSyncService._build_session_contract_ical(f"{label} Timetable", snapshot, allowed, sequences)

    @staticmethod
    async def generate_master_ical(
        db: AsyncSession,
        version_id: int
    ) -> str:
        """Generates full department master .ics calendar stream."""
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        snapshot = CalendarSyncService._require_verified_snapshot(tt_res)
        sequences = await CalendarSyncService._published_series_sequences(db, version_id)
        return CalendarSyncService._build_session_contract_ical(
            f"Master Timetable V{version_id}", snapshot, sequence_by_session_id=sequences
        )

    @classmethod
    def generate_exception_ical(
        cls,
        event_uid: str,
        occurrence_date: str,
        period: int = 3,
        subject: str = "Class Slot",
        section: str = "Section",
        new_faculty: Optional[str] = None,
        new_room: Optional[str] = None,
        sequence: int = 2,
        reason: str = "Emergency Faculty Substitution",
        summary_prefix: str = "[RESCHEDULED] ",
        timezone_name: str = "UTC",
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
    ) -> str:
        """
        RFC 5545 & RFC 5546 (iTIP) Exception Synchronization.
        Generates a delta exception VEVENT with:
        - Exact matching master UID
        - RECURRENCE-ID;TZID=<timezone_name> indicating the exact occurrence modified
        - Monotonically incremented SEQUENCE (e.g. 2)
        - METHOD:REQUEST for calendar client delta updates without clobbering recurring series.
        """
        from datetime import date, time as dt_time
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            parsed_date = date.fromisoformat(occurrence_date)
        except (TypeError, ValueError) as exc:
            raise ValueError("occurrence_date must be a valid ISO date (YYYY-MM-DD)") from exc
        if type(period) is not int or period < 1:
            raise ValueError("period must be a positive integer")
        if (start_time is None or end_time is None) and period not in cls.PERIOD_TIMES:
            raise ValueError("start_time and end_time are required for periods outside default schedule")
        if type(sequence) is not int or sequence < 0:
            raise ValueError("sequence must be a non-negative integer")
        if not isinstance(event_uid, str) or not event_uid.strip() or any(ch in event_uid for ch in "\r\n"):
            raise ValueError("event_uid must be a non-empty single-line value")

        if start_time is None or end_time is None:
            times = cls.PERIOD_TIMES[period]
        else:
            try:
                start = dt_time.fromisoformat(start_time)
                end = dt_time.fromisoformat(end_time)
                if start >= end:
                    raise ValueError("end_time must be after start_time")
                times = (start.strftime("%H%M%S"), end.strftime("%H%M%S"))
            except ValueError as exc:
                raise ValueError("start_time and end_time must be valid local times with end after start") from exc
        try:
            ZoneInfo(timezone_name)
        except (TypeError, ZoneInfoNotFoundError) as exc:
            raise ValueError("timezone_name must be a valid IANA timezone") from exc
        date_clean = parsed_date.strftime("%Y%m%d")
        dtstart = f"{date_clean}T{times[0]}"
        dtend = f"{date_clean}T{times[1]}"
        recurrence_id = f"{date_clean}T{times[0]}"
        now_str = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

        summary = cls._ics_escape(f"{summary_prefix}{subject} ({section})")
        desc = (
            f"Notice: {cls._ics_escape(reason)}\\n"
            f"Subject: {cls._ics_escape(subject)}\\n"
            f"Section: {cls._ics_escape(section)}\\n"
            f"Room: {cls._ics_escape(new_room or 'Relocated')}\\n"
            f"Instructor: {cls._ics_escape(new_faculty or 'Substitute Assigned')}"
        )

        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Timetable Platform//Timetable Scheduler V2.1//EN",
            "CALSCALE:GREGORIAN",
            "METHOD:REQUEST",
            "X-WR-CALNAME:Timetable Update",
            f"X-WR-TIMEZONE:{timezone_name}",
            "BEGIN:VEVENT",
            f"UID:{event_uid}",
            f"SEQUENCE:{sequence}",
            f"RECURRENCE-ID;TZID={timezone_name}:{recurrence_id}",
            f"DTSTAMP:{now_str}",
            f"DTSTART;TZID={timezone_name}:{dtstart}",
            f"DTEND;TZID={timezone_name}:{dtend}",
            f"SUMMARY:{summary}",
            f"LOCATION:{cls._ics_escape(new_room or 'TBD')}",
            f"DESCRIPTION:{desc}",
            "STATUS:CONFIRMED",
            "END:VEVENT",
            "END:VCALENDAR"
        ]
        return "\r\n".join(fold_content_line(line) for line in lines) + "\r\n"

    @classmethod
    async def generate_entry_exception_ical(
        cls,
        db: AsyncSession,
        entry_id: int,
        occurrence_date: str,
        new_faculty: Optional[str] = None,
        new_room: Optional[str] = None,
        sequence: int = 2,
        reason: str = "Emergency Faculty Substitution"
    ) -> str:
        """Reject exception export until the approved mutation is durable.

        A canonical recurring session establishes the event identity, but it does
        not authorize a substitution/relocation. The ``sequence`` argument is
        caller-controlled and is not a monotonic event revision. There is not
        yet a persisted tenant/version-scoped approval record or sequence
        allocator to supply those values, so this service must fail closed too
        (not only its HTTP route).
        """
        raise CalendarExceptionContractUnavailable(
            "Entry exception export requires a persisted approved timetable mutation "
            "and its tenant/version-scoped monotonic calendar sequence."
        )

    @classmethod
    async def create_approved_occurrence_exception(
        cls, db: AsyncSession, mutation_id: int, expected_series_id: Optional[int] = None,
    ) -> str:
        """Atomically create/replay an ICS exception from approved tenant data.

        No caller-supplied identity, date, sequence, or replacement data is
        accepted. The series row lock is the sequence allocator; the approved
        occurrence mutation and immutable payload are committed together.
        This method only writes the local outbox and never contacts a provider.
        """
        import hashlib
        from datetime import datetime, time, timezone
        from app.models.calendar_exception import (
            CalendarEventSeries, CalendarOccurrenceMutation, CalendarExceptionOutbox,
        )

        institution_id = db.info.get("institution_id")
        if not institution_id:
            raise CalendarExceptionContractUnavailable("A verified tenant context is required.")
        mutation = (await db.execute(
            select(CalendarOccurrenceMutation).where(
                CalendarOccurrenceMutation.id == mutation_id,
                CalendarOccurrenceMutation.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if mutation is None:
            raise CalendarExceptionContractUnavailable("Approved occurrence mutation was not found in this tenant.")
        if mutation.status != "APPROVED" or not mutation.approval_ref or not mutation.approved_at:
            raise CalendarExceptionContractUnavailable("Occurrence mutation has no persisted approval evidence.")
        if expected_series_id is not None:
            binding = (await db.execute(select(CalendarOccurrenceMutation.series_id).where(
                CalendarOccurrenceMutation.id == mutation.id,
                CalendarOccurrenceMutation.institution_id == institution_id,
            ))).scalar_one_or_none()
            if binding != expected_series_id:
                raise CalendarExceptionContractUnavailable("Occurrence mutation does not belong to the requested canonical series.")
        series = (await db.execute(
            select(CalendarEventSeries).where(
                CalendarEventSeries.id == mutation.series_id,
                CalendarEventSeries.institution_id == institution_id,
            ).with_for_update()
        )).scalar_one_or_none()
        if series is None:
            raise CalendarExceptionContractUnavailable("Published recurring master was not found in this tenant.")
        from app.services.calendar_sequence_lock import lock_calendar_uid_sequence
        await lock_calendar_uid_sequence(db, int(institution_id), str(series.uid))
        # Sequence is shared by a stable UID across version-scoped series rows.
        # Re-read the tenant-wide high-water mark after acquiring the same lock
        # used by version publication, so a concurrent version cannot allocate
        # the same iCalendar SEQUENCE value.
        current_sequence = await db.scalar(select(func.max(CalendarEventSeries.sequence)).where(
            CalendarEventSeries.institution_id == institution_id,
            CalendarEventSeries.uid == series.uid,
        ))
        current_sequence = int(current_sequence or 0)
        # Re-read and lock the decision after taking the series lock. The
        # approval workflow uses the same lock order, so sequence allocation
        # cannot race a proposal decision.
        mutation = (await db.execute(
            select(CalendarOccurrenceMutation).where(
                CalendarOccurrenceMutation.id == mutation_id,
                CalendarOccurrenceMutation.institution_id == institution_id,
            ).with_for_update()
        )).scalar_one_or_none()
        if mutation is None:
            raise CalendarExceptionContractUnavailable("Approved occurrence mutation was not found in this tenant.")
        # A concurrent replay may have committed while this request waited for
        # the series lock. Re-read before allocating another sequence number.
        if str(series.publication_status) != "PUBLISHED" or str(series.approval_status) != "APPROVED":
            raise CalendarExceptionContractUnavailable("Recurring master is not both published and approved.")
        if str(series.recurrence_frequency) != "WEEKLY":
            raise CalendarExceptionContractUnavailable("Occurrence exceptions currently support only approved weekly series.")
        if not series.uid or not series.approval_ref or not series.published_at or not series.approved_at:
            raise CalendarExceptionContractUnavailable("Recurring master lacks stable UID, publication, or approval evidence.")

        from app.models.timetable import TimetableVersion
        version_is_published = (await db.execute(select(TimetableVersion.is_current).where(
            TimetableVersion.id == series.version_id,
            TimetableVersion.institution_id == institution_id,
        ))).scalar_one_or_none()
        if version_is_published is not True:
            raise CalendarExceptionContractUnavailable("Calendar master version is no longer the tenant's published version.")
        from app.services.calendar_mutation_service import (
            CalendarMutationUnavailable, _current_approved_series,
            _validate_occurrence, persisted_proposal_digest, persisted_decision_digest,
        )
        from app.schemas.calendar_exception import OccurrenceMutationProposal
        try:
            await _current_approved_series(db, series)
            proposal = OccurrenceMutationProposal(
                occurrence_start=mutation.occurrence_start,
                replacement_start=mutation.replacement_start,
                replacement_end=mutation.replacement_end,
                summary=mutation.summary, room=mutation.room,
                faculty=mutation.faculty, reason=mutation.proposal_reason,
            )
            _validate_occurrence(series, proposal)
        except (CalendarMutationUnavailable, ValueError, TypeError) as exc:
            raise CalendarExceptionContractUnavailable(f"Approved occurrence is no longer valid: {exc}") from exc
        if persisted_proposal_digest(mutation) != mutation.proposal_sha256:
            raise CalendarExceptionContractUnavailable("Approved occurrence proposal digest does not match its persisted fields.")
        if persisted_decision_digest(mutation) != mutation.decision_sha256:
            raise CalendarExceptionContractUnavailable("Approved occurrence decision digest does not match its persisted evidence.")

        existing = (await db.execute(
            select(CalendarExceptionOutbox).where(
                CalendarExceptionOutbox.institution_id == institution_id,
                CalendarExceptionOutbox.mutation_id == mutation.id,
            )
        )).scalar_one_or_none()
        if existing is not None:
            existing_payload = str(getattr(existing, "ical_payload", ""))
            await db.rollback()
            return existing_payload

        try:
            weekdays = tuple(int(value) for value in series.weekdays_iso.split(","))
            local_start = time.fromisoformat(series.local_start_time)
            original_start = mutation.occurrence_start
            if original_start.tzinfo is None:
                raise ValueError("occurrence_start must be timezone-aware")
            replacement_start = mutation.replacement_start
            replacement_end = mutation.replacement_end
            if replacement_start.tzinfo is None or replacement_end.tzinfo is None:
                raise ValueError("replacement bounds must be timezone-aware")
            master = RecurringMaster(
                uid=series.uid, timezone_name=series.timezone_name, sequence=current_sequence,
                local_start_time=local_start, weekdays_iso=weekdays,
                starts_on=series.starts_on, ends_on=series.ends_on,
            )
            change = SingleOccurrenceChange(
                recurrence_id=original_start, original_occurrence_start=original_start,
                replacement_start=replacement_start, replacement_end=replacement_end,
                dtstamp=datetime.now(timezone.utc), summary=mutation.summary,
                room=mutation.room, faculty=mutation.faculty,
            )
            payload = build_single_occurrence_exception(master, change)
        except (ValueError, TypeError) as exc:
            raise CalendarExceptionContractUnavailable(f"Approved occurrence data is not a supported recurrence exception: {exc}") from exc

        next_sequence = current_sequence + 1
        # Ensure the constructed payload uses the allocated sequence.
        if f"SEQUENCE:{next_sequence}\r\n" not in payload:
            raise CalendarExceptionContractUnavailable("Calendar sequence allocation did not match the serialized payload.")
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        outbox = CalendarExceptionOutbox(
            institution_id=institution_id, mutation_id=mutation.id, sequence=next_sequence,
            idempotency_key=mutation.idempotency_key, ical_payload=payload,
            payload_digest=digest, status="PENDING", attempts=0,
        )
        target_series: Any = series
        target_series.sequence = next_sequence
        db.add(outbox)
        await db.flush()
        await db.commit()
        return payload

    @staticmethod
    async def mark_exception_outbox_retry(db: AsyncSession, outbox_id: int, error: str, retry_at: datetime) -> bool:
        """Record a local retryable delivery attempt; no provider is invoked here."""
        from app.models.calendar_exception import CalendarExceptionOutbox
        institution_id = db.info.get("institution_id")
        if not institution_id:
            return False
        row = (await db.execute(select(CalendarExceptionOutbox).where(
            CalendarExceptionOutbox.id == outbox_id,
            CalendarExceptionOutbox.institution_id == institution_id,
        ).with_for_update())).scalar_one_or_none()
        if row is None or row.status in {"COMPLETED", "DEAD"}:
            return False
        row.status = "RETRY"
        row.attempts += 1
        row.last_error = error[:4000]
        row.next_attempt_at = retry_at
        await db.commit()
        return True
