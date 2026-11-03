from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from app.models.time_slot import TimeSlot
from app.services.substitute_dispatcher import SubstituteDispatcher, faculty_identity_key
from app.services.studio_room_relocation import DAYS


async def preview_faculty_cover(db, entries, faculty, absent, options, version_id):
    if options.get("strategy", "AUTO_SUBSTITUTE") != "AUTO_SUBSTITUTE":
        raise ValueError("This preview supports qualified substitutes. Cohort merging and time changes require a reviewed timetable edit.")
    scope = options.get("scope", "FULL_WEEK")
    if scope not in {"IMMEDIATE", "TODAY", "REST_OF_WEEK", "FULL_WEEK"}:
        raise ValueError("Unknown absence scope")
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    day_index = now.weekday()
    slots = (await db.scalars(select(TimeSlot).where(TimeSlot.day == DAYS[day_index], TimeSlot.period.is_not(None)))).all() if day_index < len(DAYS) else []
    period = min((slot.period for slot in slots if slot.end_time >= now.time()), default=9)
    absent_key = faculty_identity_key(absent)

    def names(entry):
        values = entry.get("facultyNames") or entry.get("faculty") or []
        return values if isinstance(values, list) else [s.strip() for s in values.split(",") if s.strip()]

    def key(entry):
        return DAYS.index(entry["day"]), int(entry["period"])

    matches = [e for e in entries if e["day"] in DAYS and any(faculty_identity_key(f) == absent_key for f in names(e))]
    if scope == "TODAY":
        matches = [e for e in matches if key(e)[0] == day_index]
    elif scope == "REST_OF_WEEK":
        matches = [e for e in matches if key(e) >= (day_index, period)]
    elif scope == "IMMEDIATE" and matches:
        first = min(matches, key=lambda e: ((key(e)[0] * 8 + key(e)[1] - (day_index * 8 + period)) % 56))
        matches = [e for e in matches if key(e) == key(first)]
    if not matches:
        raise ValueError("No teaching assignments match the selected absence scope")
    by_name = {faculty_identity_key(f["name"]): f for f in faculty}
    busy, workload, daily, changes = set(), Counter(), Counter(), {}
    for entry in sorted(matches, key=key):
        response = await SubstituteDispatcher.find_candidate_substitutes(
            db, absent, entry["day"], int(entry["period"]),
            entry.get("subjectCode") or entry["subject"], version_id)
        span = int(entry.get("span_periods") or 1)
        periods = range(int(entry["period"]), int(entry["period"]) + span)
        day = entry["day"]
        available = []
        for cand in response["candidates"] + response.get("related_fallback_candidates", []):
            fid = cand["id"]
            member = by_name.get(faculty_identity_key(cand["name"]), {})
            daily_limit = member.get("max_daily_classes") or 5
            if (cand["current_weekly_hours"] + workload[fid] + span <= cand["max_weekly_hours"]
                    and cand["daily_hours_at_target_day"] + daily[fid, day] + span <= daily_limit
                    and all((fid, day, p) not in busy for p in periods)):
                available.append(cand)
        if not available:
            raise ValueError(f"No qualified substitute for {entry['section']} {day} P{entry['period']}. Review coverage before applying.")
        chosen = available[0]
        fid = chosen["id"]
        busy.update((fid, day, p) for p in periods)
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
