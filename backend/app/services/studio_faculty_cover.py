from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from app.services.substitute_dispatcher import SubstituteDispatcher, faculty_identity_key
from app.services.studio_room_relocation import DAYS


async def preview_faculty_cover(
    db, entries, faculty, absent, options, version_id, *, shift_code=None, section=None,
):
    if type(version_id) is not int or version_id < 1:
        raise ValueError("Faculty cover preview requires an explicit timetable version")
    tenant_id = (getattr(db, "info", {}) or {}).get("institution_id")
    if type(tenant_id) is not int or tenant_id < 1:
        from app.core.tenant_context import current_institution_id
        tenant_id = current_institution_id()
    if type(tenant_id) is not int or tenant_id < 1:
        raise ValueError("Faculty cover preview requires an authenticated institution")
    if options.get("strategy", "AUTO_SUBSTITUTE") != "AUTO_SUBSTITUTE":
        raise ValueError("This preview supports qualified substitutes. Cohort merging and time changes require a reviewed timetable edit.")
    scope = options.get("scope", "FULL_WEEK")
    if scope not in {"IMMEDIATE", "TODAY", "REST_OF_WEEK", "FULL_WEEK"}:
        raise ValueError("Unknown absence scope")
    from sqlalchemy import select
    from app.models.institution import Institution
    tz_row = (await db.execute(
        select(Institution.timezone).where(Institution.id == tenant_id)
    )).scalar_one_or_none()
    inst_tz = str(tz_row or "UTC").strip() or "UTC"
    try:
        tzinfo = ZoneInfo(inst_tz)
    except Exception:
        tzinfo = ZoneInfo("UTC")
    now = datetime.now(tzinfo)
    day_index = now.weekday()
    now_minutes = now.hour * 60 + now.minute
    from app.services.version_calendar_scope import resolve_all_version_calendar_slots
    calendar_slots = await resolve_all_version_calendar_slots(
        db, institution_id=tenant_id, version_id=version_id,
    )
    slot_by_id = {int(slot.id): slot for slot in calendar_slots}
    slots_by_coordinate = {
        (
            str(getattr(slot, "shift_code", None) or "").strip().upper(),
            str(slot.day).strip().upper()[:3],
            int(slot.period),
        ): slot
        for slot in calendar_slots if slot.period is not None
    }
    requested_shift = str(shift_code or options.get("shift_code") or "").strip().upper() or None
    requested_section = str(section or options.get("section") or "").strip().casefold() or None
    absent_key = faculty_identity_key(absent)

    def names(entry):
        values = entry.get("facultyNames") or entry.get("faculty") or []
        return values if isinstance(values, list) else [s.strip() for s in values.split(",") if s.strip()]

    def entry_shift(entry):
        raw = entry.get("shift_code") or entry.get("shift_id")
        slot = None
        if entry.get("time_slot_id") is not None:
            try:
                slot = slot_by_id.get(int(entry["time_slot_id"]))
            except (TypeError, ValueError):
                raise ValueError("Faculty-cover entry has an invalid saved time-slot ID")
        saved = str(getattr(slot, "shift_code", None) or "").strip().upper() or None if slot else None
        explicit = str(raw or "").strip().upper() or None
        if explicit and saved and explicit != saved:
            raise ValueError("Faculty-cover shift does not match the saved timetable entry")
        shift = saved or explicit or requested_shift
        if shift is None:
            raise ValueError("Faculty-cover entry needs a saved shift or explicit shift_code")
        return shift

    def entry_interval(entry):
        shift = entry_shift(entry)
        day = str(entry.get("day") or "").strip().upper()[:3]
        start_period = int(entry.get("period") or 0)
        span = max(1, int(entry.get("span_periods") or 1))
        matching = [
            slots_by_coordinate.get((shift, day, period))
            for period in range(start_period, start_period + span)
        ]
        if start_period < 1 or any(slot is None for slot in matching):
            raise ValueError("Faculty-cover entry span cannot be resolved in its saved shift calendar")
        start_slot = min(slot.start_time for slot in matching if slot is not None)
        end_slot = max(slot.end_time for slot in matching if slot is not None)
        return (
            shift,
            start_slot.hour * 60 + start_slot.minute,
            end_slot.hour * 60 + end_slot.minute,
        )

    matches = [
        e for e in entries
        if str(e.get("day") or "").strip().upper()[:3] in DAYS
        and any(faculty_identity_key(f) == absent_key for f in names(e))
        and (requested_section is None or str(e.get("section") or "").strip().casefold() == requested_section)
        and (requested_shift is None or entry_shift(e) == requested_shift)
    ]
    if scope == "TODAY":
        matches = [e for e in matches if DAYS.index(str(e["day"]).strip().upper()[:3]) == day_index]
    elif scope == "REST_OF_WEEK":
        matches = [
            e for e in matches
            if DAYS.index(str(e["day"]).strip().upper()[:3]) > day_index
            or (DAYS.index(str(e["day"]).strip().upper()[:3]) == day_index
                and entry_interval(e)[1] >= now_minutes)
        ]
    elif scope == "IMMEDIATE" and matches:
        def minutes_until(entry):
            entry_day = DAYS.index(str(entry["day"]).strip().upper()[:3])
            start_minute = entry_interval(entry)[1]
            delta = ((entry_day - day_index) % 7) * 1440 + start_minute - now_minutes
            return delta if delta >= 0 else delta + 7 * 1440
        first = min(matches, key=minutes_until)
        matches = [e for e in matches if minutes_until(e) == minutes_until(first)]
    if not matches:
        raise ValueError("No teaching assignments match the selected absence scope")
    by_name = {faculty_identity_key(f["name"]): f for f in faculty}
    busy, workload, daily, changes = [], Counter(), Counter(), {}

    def chronological_key(entry):
        return DAYS.index(str(entry["day"]).strip().upper()[:3]), entry_interval(entry)[1]

    for entry in sorted(matches, key=chronological_key):
        selected_entry_shift = entry_shift(entry)
        response = await SubstituteDispatcher.find_candidate_substitutes(
            db, absent, entry["day"], int(entry["period"]),
            entry.get("subjectCode") or entry["subject"], version_id,
            shift_code=selected_entry_shift, section=entry.get("section"))
        span = int(entry.get("span_periods") or 1)
        day = entry["day"]
        _entry_shift, starts_at, ends_at = entry_interval(entry)
        available = []
        for cand in response["candidates"] + response.get("related_fallback_candidates", []):
            fid = cand["id"]
            member = by_name.get(faculty_identity_key(cand["name"]), {})
            daily_limit = member.get("max_daily_classes") or 5
            if (cand["current_weekly_hours"] + workload[fid] + span <= cand["max_weekly_hours"]
                    and cand["daily_hours_at_target_day"] + daily[fid, day] + span <= daily_limit
                    and all(not (
                        busy_id == fid and busy_day == day
                        and max(starts_at, busy_start) < min(ends_at, busy_end)
                    ) for busy_id, busy_day, busy_start, busy_end in busy)):
                available.append(cand)
        if not available:
            raise ValueError(f"No qualified substitute for {entry['section']} {day} P{entry['period']}. Review coverage before applying.")
        chosen = available[0]
        fid = chosen["id"]
        busy.append((fid, day, starts_at, ends_at))
        workload[fid] += span
        daily[fid, day] += span
        new_names = [chosen["name"] if faculty_identity_key(f) == absent_key else f for f in names(entry)]
        new_ids = [by_name[faculty_identity_key(f)]["id"] for f in new_names if faculty_identity_key(f) in by_name]
        if len(new_ids) != len(new_names):
            raise ValueError("A co-instructor could not be matched to the faculty directory")
        changes[entry["id"]] = {**entry, "faculty": new_names, "facultyNames": new_names,
                                "facultyName": new_names[0], "faculty_ids": new_ids,
                                "repair_stage": "QUALIFIED_FACULTY_COVER"}
    return {"status": "FEASIBLE", "entries": [changes.get(e["id"], e) for e in entries], "moved_count": len(changes)}
