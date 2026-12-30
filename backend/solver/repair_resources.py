"""Shared, side-effect free resource checks for scheduling candidates."""
from backend.solver.constraints import ConstraintRules


def lab_block_deficit(rows, rooms, calendar, context, practical_types, faculty_keys):
    """Upper bound compatible lab block supply before locks or staff limits.

    Each disjoint duration-k segment needs a separate room at one of the
    interval cover points. Include retained blocks even across a clock gap.
    """
    persisted = context.get("period_rows") or {}
    if not persisted or not calendar:
        return None
    groups = {}
    for row in rows:
        kind = str(row.get("entry_type") or "").upper()
        if kind not in practical_types or kind not in {"P", "LAB", "PRACTICAL"}:
            continue
        if (str(row.get("id")) not in persisted or not row.get("subject_id")
                or not row.get("section_id") or row.get("span_periods", 1) != 1):
            continue
        day = str(row.get("day")).upper()[:3]
        p = row.get("period")
        if type(p) is not int or (day, p) not in calendar:
            return None
        key = row["section_id"], row["subject_id"], day, shift_key(row), tuple(sorted(faculty_keys(row)))
        groups.setdefault(key, []).append(p)
    runs = []
    for (_, _, day, _, _), periods in groups.items():
        previous = None
        for p in sorted(periods):
            if previous is None or p != previous + 1:
                runs.append((day, []))
            runs[-1][1].append(p)
            previous = p
    outages = set(context.get("unavailable_rooms", ()))
    supply = sum(str(r.get("room_type") or r.get("type") or "").strip().lower()
                 in ConstraintRules.LAB_ROOM_TYPES for r in rooms
                 if r.get("is_available", True) and r.get("code") not in outages)
    for duration in sorted({len(ps) for _, ps in runs if len(ps) > 1}):
        required = sum(len(ps) // duration for _, ps in runs)
        starts = {(day, p) for day, ps in runs for p in ps[:len(ps)-duration+1]
                  if len(ps) >= duration}
        for day, p in calendar:
            if all((day, q+1) in calendar and calendar[day,q].get("end_time")
                   == calendar[day,q+1].get("start_time") for q in range(p,p+duration-1)):
                starts.add((day,p))
        cover = {}
        for day,p in sorted(starts):
            points = cover.setdefault(day, [])
            if not points or points[-1] < p:
                points.append(p+duration-1)
        capacity = supply * sum(map(len, cover.values()))
        if required > capacity:
            return dict(room_types=sorted(ConstraintRules.LAB_ROOM_TYPES), duration=duration,
                        required_blocks=required, available_rooms=supply, cover=cover,
                        maximum_blocks=capacity, deficit=required-capacity)
    return None


def matched_demand_ledger(expected, actual):
    """Build matrix evidence only after exact component equality."""
    if not expected or expected != actual:
        raise ValueError("Demand has not been reconciled")
    total = sum(expected.values())
    return dict(total_unscheduled_periods=0, overall_completion_rate=100.0,
                total_normalized_demand=total, total_assigned_periods=total,
                total_required_periods=total, total_scheduled_periods=total,
                total_excess_periods=0, total_unmapped_periods=0,
                total_duplicate_periods=0, is_complete=True)


def accessibility_pair(row, room, context=None):
    """Resolve (requires_accessible, is_accessible) for repair & acceptance checks.

    Returns (False, None) when neither section/subject/row requires accessibility.
    Fails closed (is_accessible=False) when required and room flag is missing/unknown.
    """
    ctx = context or {}
    row = row or {}
    room = room or {}
    sec_profiles = ctx.get("section_profiles") or {}
    sub_profiles = ctx.get("subject_profiles") or {}
    room_profiles = ctx.get("room_profiles") or {}

    sec_id = row.get("section_id")
    sub_id = row.get("subject_id")
    s_prof = sec_profiles.get(sec_id) or sec_profiles.get(str(sec_id)) or {}
    sub_prof = sub_profiles.get(sub_id) or sub_profiles.get(str(sub_id)) or {}
    sec_row = next(
        (s for s in (ctx.get("sections") or ()) if str(s.get("id")) == str(sec_id)),
        {},
    )
    requires = bool(
        row.get("requires_ada_accessible")
        or row.get("requires_accessible")
        or row.get("requires_accessibility")
        or s_prof.get("requires_ada_accessible")
        or s_prof.get("requires_accessible")
        or s_prof.get("requires_accessibility")
        or sec_row.get("requires_ada_accessible")
        or sec_row.get("requires_accessible")
        or sec_row.get("requires_accessibility")
        or sub_prof.get("requires_ada_accessible")
        or sub_prof.get("requires_accessible")
        or sub_prof.get("requires_accessibility")
    )
    if not requires:
        return False, None
    rid = room.get("id")
    r_prof = room_profiles.get(rid) or room_profiles.get(str(rid)) or {}
    if "is_ada_accessible" in r_prof:
        return True, bool(r_prof["is_ada_accessible"])
    if "is_ada_accessible" in room:
        return True, bool(room["is_ada_accessible"])
    if "accessible" in room:
        return True, bool(room["accessible"])
    return True, False


def physical_venue_allowed(
    component,
    kind,
    code,
    subject_code="",
    *,
    capacity=None,
    enrollment=None,
    requires_accessible=False,
    is_accessible=None,
):
    kind = str(kind or "").strip().lower()
    component = str(component or "").upper()
    if not kind:
        return False
    if requires_accessible and is_accessible is not True:
        return False
    if enrollment is not None:
        try:
            if int(enrollment) <= 0 or int(capacity) < int(enrollment):
                return False
        except (ValueError, TypeError):
            return False
    if component != "IDP" and (component in {"P", "LAB", "PRACTICAL"}
                               or ConstraintRules.is_lab_subject(subject_code, component)):
        if kind not in ConstraintRules.LAB_ROOM_TYPES:
            return False
    elif component in {"L", "LECTURE", "THEORY", "MINORS", "OE", "COUNSELLING"}:
        if kind not in ConstraintRules.CLASSROOM_TYPES:
            return False
    return ConstraintRules.is_room_compatible(component, kind, code, subject_code)


def room_neighbors(rows, affected, context, limit=400):
    """One same-day/period/modality hop. Never split a frozen block or truncate."""
    kinds = {r["code"]: str(r.get("room_type") or "").lower()
             for r in context.get("rooms", ()) if r.get("code")}
    locked = {str(x) for x in context.get("locked_entry_ids", ())}
    def cell(row):
        return row.get("day"), row.get("period"), kinds.get(row.get("room"))
    def block(row):
        return tuple(row.get(k) for k in ("section_id", "subject_id", "day", "room", "entry_type"))
    roots = {cell(r) for r in rows if str(r.get("id")) in affected and cell(r)[2]}
    blocked = {block(r) for r in rows if str(r.get("id")) in locked}
    extra = set()
    labs = set()
    for r in rows:
        if cell(r) not in roots or str(r.get("id")) in locked:
            continue
        if r.get("entry_type") in ("P", "PRACTICAL", "LAB"):
            if block(r) not in blocked:
                labs.add(block(r))
        else:
            extra.add(str(r["id"]))
    extra.update(str(r["id"]) for r in rows if block(r) in labs)
    expanded = affected | (extra - locked)
    return expanded if len(expanded) <= limit else affected


def shift_key(row):
    return str(row.get("slot_shift_code") or row.get("shift_id") or row.get("shift_code") or "").strip().upper()
