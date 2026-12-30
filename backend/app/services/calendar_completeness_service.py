"""Read-only audit of configured calendars, section shift bindings, and snapshots.

Calendar rows do not carry an approved year/shift working-day or period-count
manifest. The audit therefore reports scoped coverage as unverified instead of
inferring that institution-wide defaults apply to every year and shift.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import time as datetime_time
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.campus import CalendarShift, SectionProfile
from app.models.institution import Institution
from app.models.institution_config import InstitutionPeriodConfig
from app.models.section import Section
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableVersion
from app.models.timetable_backup import TimetableVersionBackup
from app.services.wizard_generation_provenance import verify_period_config_snapshot
from app.core.calendar_limits import MAX_CALENDAR_PERIODS


_DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


class CalendarCompletenessService:
    """Inspect calendar rows without mutating data or inventing scope policy."""

    @staticmethod
    def _time_to_minutes(value: Any) -> Optional[int]:
        if isinstance(value, datetime_time):
            hour, minute, second = value.hour, value.minute, value.second
        else:
            text = str(value or "").strip()
            try:
                pieces = text.split(":")
                if len(pieces) < 2:
                    return None
                hour, minute = int(pieces[0]), int(pieces[1])
                second = int(pieces[2]) if len(pieces) > 2 else 0
            except (TypeError, ValueError, OverflowError):
                return None
        if not (0 <= hour < 24 and 0 <= minute < 60 and 0 <= second < 60):
            return None
        return hour * 60 + minute

    @staticmethod
    def _scope_expectations(shift: Any) -> Tuple[str, Optional[List[str]], Optional[Dict[str, List[int]]]]:
        if shift is None:
            return "NOT_CONFIGURED", None, None
        raw_days = getattr(shift, "expected_working_days", None)
        raw_periods = getattr(shift, "expected_periods_by_day", None)
        if raw_days is None and raw_periods is None:
            return "NOT_CONFIGURED", None, None
        if not isinstance(raw_days, list) or not isinstance(raw_periods, dict) or not raw_days:
            return "INVALID", None, None

        days = [str(day).strip().upper() for day in raw_days]
        if any(not day or day not in _DAYS for day in days) or len(set(days)) != len(days):
            return "INVALID", None, None
        if set(raw_periods) != set(days):
            return "INVALID", None, None

        periods_by_day: Dict[str, List[int]] = {}
        for day in days:
            periods = raw_periods.get(day)
            if (
                not isinstance(periods, list)
                or not periods
                or any(type(period) is not int or period < 1 or period > MAX_CALENDAR_PERIODS for period in periods)
                or len(set(periods)) != len(periods)
            ):
                return "INVALID", None, None
            periods_by_day[day] = sorted(periods)
        return "VALID", days, periods_by_day

    @classmethod
    def _audit_calendar_rows(
        cls,
        *,
        rows: List[InstitutionPeriodConfig],
        expected_days: Optional[List[str]],
        expected_periods_per_day: Optional[int],
        expected_periods_by_day: Optional[Dict[str, List[int]]] = None,
    ) -> Dict[str, Any]:
        teaching = [row for row in rows if not bool(row.is_blocked)]
        blocked = [row for row in rows if bool(row.is_blocked)]
        covered_days = sorted(
            {str(row.day or "").strip().upper()[:3] for row in teaching if row.day},
            key=lambda day: _DAYS.index(day) if day in _DAYS else len(_DAYS),
        )
        observed_days = set(covered_days)
        missing_days = [day for day in expected_days or [] if day not in observed_days]

        invalid_rows: List[Dict[str, Any]] = []
        intervals_by_day: Dict[str, List[Tuple[int, int, str, int]]] = defaultdict(list)
        for row in rows:
            day = str(row.day or "").strip().upper()[:3]
            label = str(row.slot_label or f"P{row.period}").strip()
            start = cls._time_to_minutes(row.start_time)
            end = cls._time_to_minutes(row.end_time)
            reasons: List[str] = []
            if day not in _DAYS:
                reasons.append("invalid_day")
            if start is None or end is None:
                reasons.append("invalid_clock")
            elif end <= start:
                reasons.append("non_positive_interval")
            if row.is_blocked:
                if int(row.period or 0) > 0:
                    reasons.append("blocked_interval_has_teaching_period")
                if not str(row.slot_label or "").strip():
                    reasons.append("blocked_interval_missing_label")
            elif int(row.period or 0) <= 0:
                reasons.append("teaching_row_has_non_positive_period")
            if start is not None and end is not None and end > start:
                duration = getattr(row, "duration_minutes", None)
                if duration is not None and int(duration) != end - start:
                    reasons.append("duration_mismatch")
            if reasons:
                invalid_rows.append({"day": day, "label": label, "reasons": reasons})
            if day in _DAYS and start is not None and end is not None and end > start:
                intervals_by_day[day].append((start, end, label, int(row.id or 0)))

        # Track all still-active intervals so an outer interval is compared
        # against every nested interval, not only its immediate neighbor.
        overlaps: List[Dict[str, Any]] = []
        for day, intervals in intervals_by_day.items():
            active: List[Tuple[int, int, str, int]] = []
            for current in sorted(intervals, key=lambda item: (item[0], item[1], item[3])):
                start, end, label, _row_id = current
                active = [prior for prior in active if prior[1] > start]
                for prior in active:
                    overlaps.append({"day": day, "first": prior[2], "second": label})
                active.append(current)

        period_gaps: List[Dict[str, Any]] = []
        period_expectations = expected_periods_by_day
        if period_expectations is None and expected_periods_per_day is not None and expected_periods_per_day > 0:
            period_expectations = {
                day: list(range(1, expected_periods_per_day + 1))
                for day in expected_days or []
            }
        if period_expectations is not None:
            for day, configured_periods in period_expectations.items():
                expected_periods = set(configured_periods)
                actual = {
                    int(row.period)
                    for row in teaching
                    if str(row.day or "").strip().upper()[:3] == day
                    and row.period is not None
                    and int(row.period) > 0
                }
                missing_periods = sorted(expected_periods - actual)
                extra_periods = sorted(actual - expected_periods)
                if missing_periods or extra_periods:
                    period_gaps.append({
                        "day": day,
                        "missing_periods": missing_periods,
                        "extra_periods": extra_periods,
                    })

        coverage_status = "UNKNOWN" if expected_days is None else (
            "PARTIAL" if missing_days else "COVERED_EXPECTED_DAYS"
        )
        period_coverage_status = "UNKNOWN" if period_expectations is None else (
            "PARTIAL" if period_gaps else "COVERED_EXPECTED_PERIODS"
        )
        if not teaching:
            status = "EMPTY"
        elif invalid_rows:
            status = "INVALID_ROWS"
        elif overlaps:
            status = "CLOCK_OVERLAP"
        elif coverage_status == "PARTIAL" or period_coverage_status == "PARTIAL":
            status = "PARTIAL_EXPECTED_COVERAGE"
        elif coverage_status == "UNKNOWN" or period_coverage_status == "UNKNOWN":
            status = "COVERAGE_UNVERIFIED"
        else:
            status = "VERIFIED_EXPECTED_COVERAGE"

        return {
            "status": status,
            "coverage_status": coverage_status,
            "period_coverage_status": period_coverage_status,
            "covered_days": covered_days,
            "expected_days": expected_days,
            "missing_days": missing_days,
            "expected_periods_per_day": expected_periods_per_day,
            "expected_periods_by_day": period_expectations,
            "period_gaps": period_gaps,
            "teaching_periods_count": len(teaching),
            "blocked_intervals_count": len(blocked),
            "invalid_rows": invalid_rows[:100],
            "invalid_row_count": len(invalid_rows),
            "overlapping_clocks": overlaps[:100],
            "overlap_count": len(overlaps),
        }

    @classmethod
    async def audit_institution_calendars(
        cls,
        db: AsyncSession,
        institution_id: int,
    ) -> Dict[str, Any]:
        institution = (
            await db.execute(select(Institution).where(Institution.id == institution_id))
        ).scalar_one_or_none()
        raw_days = getattr(institution, "working_days", None) if institution else None
        normalized_days = [str(day).strip().upper()[:3] for day in raw_days or [] if str(day).strip()]
        institution_days_are_valid = bool(normalized_days) and all(day in _DAYS for day in normalized_days)
        global_expected_days = list(dict.fromkeys(normalized_days)) if institution_days_are_valid else None
        global_expected_periods = getattr(institution, "daily_periods", None) if institution else None
        if not isinstance(global_expected_periods, int) or global_expected_periods <= 0:
            global_expected_periods = None

        period_rows = list((await db.execute(
            select(InstitutionPeriodConfig).where(
                InstitutionPeriodConfig.institution_id == institution_id
            )
        )).scalars().all())
        grouped: Dict[Tuple[Optional[int], str], List[InstitutionPeriodConfig]] = defaultdict(list)
        for row in period_rows:
            shift = str(row.shift_id or "REGULAR").strip().upper()
            year_id = int(row.academic_year_id) if row.academic_year_id is not None else None
            grouped[(year_id, shift)].append(row)

        shifts = list((await db.execute(
            select(CalendarShift).where(CalendarShift.institution_id == institution_id)
        )).scalars().all())
        for shift in shifts:
            code = str(shift.code or "").strip().upper()
            if code:
                grouped.setdefault((shift.academic_year_id, code), [])
        shift_by_scope = {
            (shift.academic_year_id, str(shift.code or "").strip().upper()): shift
            for shift in shifts
        }

        calendars: List[Dict[str, Any]] = []
        audit_by_scope: Dict[Tuple[Optional[int], str], Dict[str, Any]] = {}
        for (year_id, shift), rows in sorted(
            grouped.items(), key=lambda item: ((item[0][0] or 0), item[0][1])
        ):
            scope_shift = shift_by_scope.get((year_id, shift))
            manifest_status, expected_days, expected_periods_by_day = cls._scope_expectations(scope_shift)
            expected_periods = None
            expected_days_source = (
                "calendar_shift_manifest" if manifest_status == "VALID"
                else "invalid_manifest" if manifest_status == "INVALID"
                else "not_configured_for_scope"
            )
            if manifest_status == "NOT_CONFIGURED" and year_id is None and shift == "REGULAR":
                # Institution defaults remain an explicit global REGULAR fallback only.
                expected_days = global_expected_days
                expected_periods = global_expected_periods
                expected_days_source = "institution_defaults" if expected_days is not None else "UNAVAILABLE"
            report = cls._audit_calendar_rows(
                rows=rows,
                expected_days=expected_days,
                expected_periods_per_day=expected_periods,
                expected_periods_by_day=expected_periods_by_day,
            )
            if manifest_status == "INVALID":
                report["status"] = "INVALID_EXPECTATION_MANIFEST"

            def interval_sort_key(row: InstitutionPeriodConfig) -> Tuple[int, int, int]:
                day = str(row.day or "").strip().upper()[:3]
                start = cls._time_to_minutes(row.start_time)
                return (
                    _DAYS.index(day) if day in _DAYS else len(_DAYS),
                    start if start is not None else -1,
                    int(row.period or 0),
                )

            item = {
                "academic_year_id": year_id,
                "shift_id": shift,
                "expected_days_source": expected_days_source,
                "expectation_manifest_status": manifest_status,
                "intervals": [
                    {
                        "day": str(row.day or "").strip().upper()[:3],
                        "period": row.period,
                        "slot_label": row.slot_label,
                        "start_time": str(row.start_time)[:5],
                        "end_time": str(row.end_time)[:5],
                        "duration_minutes": row.duration_minutes,
                        "is_blocked": bool(row.is_blocked),
                    }
                    for row in sorted(rows, key=interval_sort_key)[:240]
                ],
                "intervals_truncated": len(rows) > 240,
                **report,
            }
            calendars.append(item)
            audit_by_scope[(year_id, shift)] = item

        profiles = list((await db.execute(
            select(SectionProfile).where(SectionProfile.institution_id == institution_id)
        )).scalars().all())
        profile_by_section = {profile.section_id: profile for profile in profiles}
        active_sections = list((await db.execute(
            select(Section).where(
                Section.institution_id == institution_id,
                Section.is_active.is_(True),
            )
        )).scalars().all())
        legacy_slots = list((await db.execute(
            select(TimeSlot).where(TimeSlot.institution_id == institution_id)
        )).scalars().all())
        legacy_by_scope: Dict[Tuple[Optional[int], str], int] = defaultdict(int)
        for slot in legacy_slots:
            code = str(slot.shift_code or "REGULAR").strip().upper()
            slot_year_id = int(slot.academic_year_id) if slot.academic_year_id is not None else None
            legacy_by_scope[(slot_year_id, code)] += 1

        unprofiled_sections: List[Dict[str, Any]] = []
        section_calendar_bindings: List[Dict[str, Any]] = []
        for section in active_sections:
            profile = profile_by_section.get(section.id)
            shift_code = str(profile.shift_code or "").strip().upper() if profile is not None else ""
            year_id = int(section.academic_year_id) if section.academic_year_id is not None else None
            if profile is None:
                unprofiled_sections.append({
                    "section_id": section.id,
                    "section_name": section.name,
                    "academic_year_id": year_id,
                })

            shift = (shift_by_scope.get((year_id, shift_code)) or shift_by_scope.get((None, shift_code))) if shift_code else None
            if profile is None or not shift_code:
                shift_status = "SHIFT_PROFILE_MISSING"
            elif shift is None:
                shift_status = "SHIFT_NOT_REGISTERED"
            elif not shift.is_active:
                shift_status = "SHIFT_INACTIVE"
            else:
                shift_status = "SHIFT_ACTIVE"

            if (year_id, shift_code) in audit_by_scope and audit_by_scope[(year_id, shift_code)]["status"] != "EMPTY":
                calendar_scope = "ACADEMIC_YEAR"
                calendar_status = audit_by_scope[(year_id, shift_code)]["status"]
            elif (None, shift_code) in audit_by_scope and audit_by_scope[(None, shift_code)]["status"] != "EMPTY":
                calendar_scope = "INSTITUTION_DEFAULT"
                calendar_status = audit_by_scope[(None, shift_code)]["status"]
            else:
                calendar_scope = None
                calendar_status = "NO_PERIOD_CONFIG"

            if calendar_scope is not None:
                availability = "CONFIGURED_CALENDAR"
            elif legacy_by_scope.get((year_id, shift_code), 0) > 0 or (
                shift_code == "REGULAR" and legacy_by_scope.get((None, "REGULAR"), 0) > 0
            ):
                availability = "LEGACY_TIMESLOT_FALLBACK"
            else:
                availability = "NO_CALENDAR_SOURCE"
            section_calendar_bindings.append({
                "section_id": section.id,
                "section_name": section.name,
                "academic_year_id": year_id,
                "shift_code": shift_code,
                "profile_status": "EXPLICIT" if profile is not None else "DEFAULT_REGULAR",
                "shift_status": shift_status,
                "calendar_scope": calendar_scope,
                "calendar_status": calendar_status,
                "calendar_availability": availability,
            })

        versions = list((await db.execute(
            select(TimetableVersion).where(TimetableVersion.institution_id == institution_id)
        )).scalars().all())
        backups = list((await db.execute(
            select(TimetableVersionBackup).where(TimetableVersionBackup.institution_id == institution_id)
        )).scalars().all())

        def snapshot_status(snapshot: Any, *, year_id: Any) -> str:
            if snapshot is None:
                return "MISSING"
            if not verify_period_config_snapshot(snapshot):
                return "INVALID_DIGEST_OR_SCHEMA"
            if not isinstance(snapshot, dict):
                return "INVALID_BINDING"
            if type(snapshot.get("institution_id")) is not int or snapshot.get("institution_id") != institution_id:
                return "INVALID_BINDING"
            snap_year = snapshot.get("academic_year_id")
            if snap_year is not None and (type(snap_year) is not int or snap_year != year_id):
                return "INVALID_BINDING"
            if snap_year is None:
                return "INVALID_BINDING"
            return "VERIFIED_DIGEST_AND_BINDING"

        version_statuses = [snapshot_status(v.period_config_snapshot, year_id=v.academic_year_id) for v in versions]
        backup_statuses = [snapshot_status(b.period_config_snapshot, year_id=b.academic_year_id) for b in backups]
        def status_counts(values: List[str]) -> Dict[str, int]:
            keys = ("VERIFIED_DIGEST_AND_BINDING", "MISSING", "INVALID_DIGEST_OR_SCHEMA", "INVALID_BINDING")
            return {key: values.count(key) for key in keys}

        valid_current_snapshots = status_counts(version_statuses)["VERIFIED_DIGEST_AND_BINDING"]
        missing_current_snapshots = [
            {"version_id": version.id, "version_label": version.version_label, "source": version.source}
            for version, status in zip(versions, version_statuses)
            if status == "MISSING"
        ]

        return {
            "institution_id": institution_id,
            "expected_working_days": global_expected_days,
            "expected_working_days_source": "institution.working_days" if global_expected_days is not None else "UNAVAILABLE",
            "calendar_completeness_note": "Year/shift coverage is verified only against an explicit valid scope manifest; legacy scopes without one remain coverage-unverified.",
            "calendars": calendars,
            "section_shift_audit": {
                "active_sections_count": len(active_sections),
                "explicitly_profiled_count": len(active_sections) - len(unprofiled_sections),
                "defaulting_to_regular_count": len(unprofiled_sections),
                "unprofiled_sections": unprofiled_sections[:50],
                "calendar_bindings": section_calendar_bindings[:200],
                "calendar_bindings_truncated": len(section_calendar_bindings) > 200,
            },
            "historical_snapshot_audit": {
                # Keep the first audit API's aggregate fields for compatibility.
                "total_versions": len(versions),
                "versions_with_period_snapshot": valid_current_snapshots,
                "versions_missing_period_snapshot_count": len(missing_current_snapshots),
                "versions_missing_period_snapshot": missing_current_snapshots[:50],
                "current_versions": {"total": len(versions), **status_counts(version_statuses)},
                "archived_versions": {"total": len(backups), **status_counts(backup_statuses)},
                "current_version_ids_missing_snapshot": [v.id for v, status in zip(versions, version_statuses) if status == "MISSING"][:100],
                "backup_ids_missing_snapshot": [b.id for b, status in zip(backups, backup_statuses) if status == "MISSING"][:100],
            },
        }
