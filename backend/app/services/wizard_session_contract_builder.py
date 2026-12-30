"""Production P04 SessionContractSnapshot builder & validator hook (NEW-48 / UE-08).

Builds a digest-bound ``SessionContractSnapshot`` from persisted DB rows
whenever the required authoritative calendar bounds exist
(``AcademicYear.start_date`` and ``end_date`` plus usable ``TimeSlot`` rows with
valid start/end times and timezone). **Never fabricates missing academic dates.**
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload


def _coerce_time(value: Any) -> Optional[time]:
    if value is None:
        return None
    if isinstance(value, time):
        return value
    text = str(value).strip()
    if ":" in text:
        parts = text.split(":")
        try:
            sec = int(parts[2]) if len(parts) > 2 else 0
            return time(int(parts[0]), int(parts[1]), sec)
        except ValueError:
            return None
    return None


def _first_matching_date(start: date, end: date, iso_weekday: int) -> date:
    """Return the first Gregorian date in [start, end] matching ISO weekday (1=Mon..7=Sun)."""
    offset = (iso_weekday - start.isoweekday()) % 7
    cand = start + timedelta(days=offset)
    return cand if cand <= end else start


async def build_and_validate_version_session_contract(
    *,
    db_session: Any,
    institution_id: int,
    academic_year_id: int,
    version_obj: Any,
    allow_virtual_without_venue: bool = False,
) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """Attempt to construct and independently validate a P04 SessionContractSnapshot.

    Returns ``(snapshot_dict_or_none, status_metadata)``.
    - If prerequisites are incomplete (e.g. nullable ``AcademicYear.start_date`` /
      ``end_date`` or missing faculty/room links), returns
      ``(None, {"status": "UNAVAILABLE_LEGACY", "reasons": [...]})`` without
      fabricating data.
    - If prerequisites exist and construction succeeds, runs
      ``validate_canonical_session_schedule(...)``; callers MUST fail closed on
      ``status == "VALIDATION_FAILED"``.
    """
    from app.models.academic_year import AcademicYear
    from app.models.institution import Institution
    from app.models.time_slot import TimeSlot
    from app.models.timetable import TimetableEntry
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from app.schemas.session_contract import (
        CalendarDefinition,
        CalendarPeriod,
        FacultyAssignment,
        SessionRecurrence,
        TeachingSession,
    )
    from app.services.canonical_session_schedule_validator import validate_canonical_session_schedule
    from app.services.session_compatibility_bridge import (
        LegacyEntityBindings,
        LegacyFacultyBinding,
        LegacyPeriodBinding,
        LegacySectionBinding,
        LegacySubjectBinding,
        LegacyVenueBinding,
        build_session_contract_snapshot,
    )

    reasons: List[str] = []
    ay = (
        await db_session.execute(
            select(AcademicYear).where(
                AcademicYear.id == academic_year_id,
                AcademicYear.institution_id == institution_id,
            )
        )
    ).scalar_one_or_none()
    if ay is None or ay.start_date is None or ay.end_date is None:
        reasons.append("AcademicYear.start_date and end_date are required for canonical recurrence bounds.")
        return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}

    inst = (
        await db_session.execute(select(Institution).where(Institution.id == institution_id))
    ).scalar_one_or_none()
    tz_name = str(getattr(inst, "timezone", None) or "UTC")
    try:
        tz_obj = ZoneInfo(tz_name)
    except Exception:
        reasons.append(f"Unknown institution timezone {tz_name!r}.")
        return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}

    ts_rows = list(
        (
            await db_session.execute(
                select(TimeSlot)
                .where(TimeSlot.institution_id == institution_id)
                .order_by(TimeSlot.id.asc())
            )
        ).scalars().all()
    )
    entries = list(
        (
            await db_session.execute(
                select(TimetableEntry)
                .options(
                    selectinload(TimetableEntry.section),
                    selectinload(TimetableEntry.subject),
                    selectinload(TimetableEntry.room),
                    selectinload(TimetableEntry.time_slot),
                    selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty),
                )
                .where(
                    TimetableEntry.timetable_version_id == version_obj.id,
                    TimetableEntry.institution_id == institution_id,
                )
            )
        ).scalars().all()
    )
    if not entries or not ts_rows:
        reasons.append("Persisted timetable entries or time slots are missing.")
        return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}

    used_ts_ids = {int(row.time_slot_id) for row in entries if getattr(row, "time_slot_id", None) is not None}
    # Prefer TimeSlots actually referenced by persisted entries when deduplicating
    # shared (day, period) coordinates across shifts or legacy duplicate rows.
    ordered_ts_rows = sorted(
        ts_rows,
        key=lambda ts: (0 if int(ts.id) in used_ts_ids else 1, int(ts.id)),
    )

    iso_map = {"MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6, "SUN": 7}
    period_defs: List[CalendarPeriod] = []
    period_bindings: List[LegacyPeriodBinding] = []
    weekday_iso: Dict[str, int] = {}
    weekday_keys: List[str] = []
    ts_to_pid: Dict[int, str] = {}
    pid_to_bounds: Dict[str, Tuple[str, time, time]] = {}
    seen_day_period: Dict[Tuple[str, int], Tuple[str, time, time]] = {}

    for ts in ordered_ts_rows:
        if getattr(ts, "is_blocked", False):
            continue
        d = str(ts.day or "").strip().upper()[:3]
        if d not in iso_map or ts.period is None or int(ts.period) < 1:
            continue
        pnum = int(ts.period)
        st = _coerce_time(ts.start_time)
        et = _coerce_time(ts.end_time)
        if st is None or et is None or st >= et:
            reasons.append(f"TimeSlot {ts.id} lacks valid start_time < end_time bounds.")
            return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}
        if (d, pnum) in seen_day_period:
            existing_pid, existing_st, existing_et = seen_day_period[(d, pnum)]
            # Identical wall-clock interval on the same (day, period) shares the canonical period.
            if (st, et) == (existing_st, existing_et):
                ts_to_pid[int(ts.id)] = existing_pid
            continue
        pid = f"{d}_P{pnum}"
        if d not in weekday_iso:
            weekday_iso[d] = iso_map[d]
            weekday_keys.append(d)
        seen_day_period[(d, pnum)] = (pid, st, et)
        ts_to_pid[int(ts.id)] = pid
        pid_to_bounds[pid] = (d, st, et)
        period_defs.append(
            CalendarPeriod(
                period_id=pid,
                weekday_key=d,
                order_index=pnum,
                label=str(getattr(ts, "slot_label", None) or f"P{pnum}"),
                starts_at=st,
                ends_at=et,
            )
        )
        period_bindings.append(
            LegacyPeriodBinding(
                period_id=pid,
                time_slot_id=int(ts.id),
                day=d,  # type: ignore[arg-type]
                period=pnum,
                starts_at=st,
                ends_at=et,
            )
        )

    if not period_defs:
        reasons.append("No usable teaching CalendarPeriod rows found.")
        return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}

    # Ensure every entry's time_slot_id maps cleanly; if entries reference an unmapped shift slot, fail honestly.
    cal_id = str(getattr(version_obj, "calendar_id", None) or f"inst_{institution_id}_ay_{academic_year_id}_v1")
    cal_ver = str(getattr(version_obj, "calendar_version", None) or 1)
    try:
        calendar = CalendarDefinition(
            calendar_id=cal_id,
            calendar_version=cal_ver,
            institution_id=int(institution_id),
            timezone=tz_name,
            valid_from=ay.start_date,
            valid_to=ay.end_date,
            weekday_keys=tuple(weekday_keys),
            weekday_iso_numbers=weekday_iso,
            periods=tuple(period_defs),
        )
    except Exception as exc:
        return None, {"status": "UNAVAILABLE_LEGACY", "reasons": [f"CalendarDefinition rejected: {exc}"]}

    sec_bindings: Dict[int, LegacySectionBinding] = {}
    sub_bindings: Dict[int, LegacySubjectBinding] = {}
    venue_bindings: Dict[int, LegacyVenueBinding] = {}
    venue_kinds: Dict[int, str] = {}
    fac_bindings: Dict[int, LegacyFacultyBinding] = {}
    entry_type_map: Dict[str, str] = {}
    sessions: List[TeachingSession] = []

    for row in entries:
        pid = ts_to_pid.get(int(row.time_slot_id))
        if pid is None or row.subject_id is None:
            reasons.append(
                f"Entry {row.id} lacks mapped period binding (time_slot_id={row.time_slot_id}, mapped={pid is not None}) "
                f"or subject_id (subject_id={row.subject_id})."
            )
            return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}
        d_key, st_t, et_t = pid_to_bounds[pid]
        sec_bindings[int(row.section_id)] = LegacySectionBinding(
            section_id=int(row.section_id),
            section_name=str(row.section.name if row.section else row.section_id),
            year_level=getattr(row.section, "year_level", None) if row.section else None,
        )
        sub_bindings[int(row.subject_id)] = LegacySubjectBinding(
            subject_id=int(row.subject_id),
            subject_code=str(row.subject.code if row.subject else (row.raw_subject_text or row.subject_id)),
            subject_name=str(
                (getattr(row.subject, "full_name", None) or getattr(row.subject, "name", None))
                if row.subject
                else (row.raw_subject_text or row.subject_id)
            ),
        )
        etype = str(row.entry_type or "L").strip().upper()
        entry_type_map[etype] = etype

        fa_items: List[FacultyAssignment] = []
        seen_fids: set[int] = set()
        for fa in (row.faculty_assignments or []):
            fid = int(fa.faculty_id)
            if fid in seen_fids:
                continue
            seen_fids.add(fid)
            fname = str(fa.faculty.name if fa.faculty else fid)
            fac_bindings[fid] = LegacyFacultyBinding(faculty_id=fid, faculty_name=fname)
            fa_items.append(FacultyAssignment(faculty_id=fid, role=str(getattr(fa, "role_type", None) or "LEAD").upper()))

        vid: Optional[int] = int(row.room_id) if row.room_id is not None else None
        if vid is not None:
            rcode = str(row.room.code if row.room else (row.raw_room_text or vid))
            venue_bindings[vid] = LegacyVenueBinding(venue_id=vid, room_code=rcode)
            venue_kinds[vid] = "VIRTUAL" if "VIRTUAL" in rcode.upper() else "PHYSICAL"
        elif not allow_virtual_without_venue:
            reasons.append(f"Entry {row.id} has no room_id for canonical TeachingSession.")
            return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}

        if vid is not None and not fa_items:
            reasons.append(f"Entry {row.id} has no linked faculty_assignments.")
            return None, {"status": "UNAVAILABLE_LEGACY", "reasons": reasons}

        ref_day = _first_matching_date(ay.start_date, ay.end_date, iso_map[d_key])
        starts_dt = datetime.combine(ref_day, st_t, tzinfo=tz_obj)
        ends_dt = datetime.combine(ref_day, et_t, tzinfo=tz_obj)
        comp_id = (
            f"ss_{row.source_section_subject_id}_{etype}"
            if getattr(row, "source_section_subject_id", None) is not None
            else f"sec_{row.section_id}_sub_{row.subject_id}_{etype}"
        )
        try:
            sessions.append(
                TeachingSession(
                    teaching_session_id=f"v{version_obj.id}_e{row.id}",
                    institution_id=int(institution_id),
                    academic_year_id=int(academic_year_id),
                    calendar_id=cal_id,
                    calendar_version=cal_ver,
                    policy_version=str(getattr(version_obj, "policy_version", None) or "legacy_unversioned"),
                    data_version=str(getattr(version_obj, "solver_run_id", None) or f"v{version_obj.id}"),
                    activity_kind="TEACHING" if vid is not None else "TEACHING_ROOM_PENDING",
                    activity_type=etype,
                    subject_id=int(row.subject_id),
                    component_id=comp_id,
                    participating_section_ids=(int(row.section_id),),
                    faculty=tuple(fa_items),
                    venue_id=vid,
                    weekday_key=d_key,
                    occupied_period_ids=(pid,),
                    starts_at=starts_dt,
                    ends_at=ends_dt,
                    recurrence=SessionRecurrence(
                        frequency="WEEKLY",
                        weekday_keys=(d_key,),
                        starts_on=ay.start_date,
                        ends_on=ay.end_date,
                    ),
                )
            )
        except Exception as exc:
            return None, {"status": "UNAVAILABLE_LEGACY", "reasons": [f"TeachingSession build error on entry {row.id}: {exc}"]}

    try:
        entity_bindings = LegacyEntityBindings(
            sections=tuple(sec_bindings.values()),
            subjects=tuple(sub_bindings.values()),
            venues=tuple(venue_bindings.values()),
            faculty=tuple(fac_bindings.values()),
            entry_type_by_activity=entry_type_map,
        )
        snapshot = build_session_contract_snapshot(
            calendar=calendar,
            sessions=tuple(sessions),
            period_bindings=tuple(period_bindings),
            entity_bindings=entity_bindings,
        )
        report = validate_canonical_session_schedule(
            snapshot,
            calendar=calendar,
            venue_kind_by_id=venue_kinds,  # type: ignore[arg-type]
        )
    except Exception as exc:
        return None, {"status": "UNAVAILABLE_LEGACY", "reasons": [f"Snapshot build error: {exc}"]}

    if report.status != "PASS":
        return snapshot.model_dump(mode="json"), {
            "status": "VALIDATION_FAILED",
            "sessions_evaluated": report.sessions_evaluated,
            "violations": [v.model_dump(mode="json") for v in report.violations[:20]],
        }
    return snapshot.model_dump(mode="json"), {
        "status": "VALIDATED",
        "calendar_id": cal_id,
        "calendar_version": int(cal_ver) if cal_ver.isdigit() else 1,
        "sessions_evaluated": report.sessions_evaluated,
        "content_sha256": snapshot.content_sha256,
    }
