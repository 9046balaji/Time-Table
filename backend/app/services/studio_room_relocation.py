from collections import Counter

DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT")


def relocate_rooms(entries, rooms, sections, target, options):
    scope = options.get("scope", "FULL_WEEK")
    policy = options.get("policy", "MINIMAL_MOVES")
    day = options.get("day", "MON")
    period = int(options.get("period", 1))
    if scope not in {"IMMEDIATE", "TODAY", "REST_OF_WEEK", "FULL_WEEK"} or day not in DAYS or period not in range(1, 9):
        raise ValueError("Choose a valid disruption day, period and scope")
    if policy not in {"BLOCK_LOCALITY", "CAPACITY_MATCH", "MINIMAL_MOVES"}:
        raise ValueError("Unknown relocation policy")

    def periods(entry):
        return [(entry["day"], p) for p in range(int(entry["period"]), int(entry["period"]) + int(entry.get("span_periods") or 1))]

    def affected(entry):
        if (entry.get("room") or entry.get("roomCode")) != target:
            return False
        cells = periods(entry)
        if scope == "FULL_WEEK":
            return True
        if scope == "IMMEDIATE":
            return (day, period) in cells
        if scope == "TODAY":
            return any(d == day and p >= period for d, p in cells)
        return any(d in DAYS and (DAYS.index(d), p) >= (DAYS.index(day), period) for d, p in cells)

    room_info = {r["code"]: r for r in rooms}
    original_room = room_info.get(target)
    if not original_room:
        raise ValueError("The disrupted room does not exist")
    occupied = Counter((d, p, e.get("room") or e.get("roomCode")) for e in entries for d, p in periods(e))
    strengths = {s["name"]: int(s["student_count"]) for s in sections}
    repaired = []
    moved = 0
    for entry in entries:
        if not affected(entry):
            repaired.append(entry)
            continue
        cells = periods(entry)
        strength = int(options.get("new_student_count") or strengths.get(entry["section"], 0))
        if strength < 1:
            raise ValueError(f"Student strength missing for {entry['section']}")
        kind = original_room["room_type"]
        options_for_slot = []
        for room in rooms:
            code = room["code"]
            if code == target or not room.get("is_available", True) or "virtual" in room["room_type"]:
                continue
            if int(room["capacity"]) < strength or any(occupied[d, p, code] for d, p in cells):
                continue
            if original_room.get("gpu_capable") and not room.get("gpu_capable"):
                continue
            if kind in {"computer_lab", "gpu_lab"} and room["room_type"] not in {"computer_lab", "gpu_lab"}:
                continue
            if kind not in {"computer_lab", "gpu_lab"} and room["room_type"] != kind:
                continue
            same_block = room.get("building_block") == original_room.get("building_block")
            if policy == "BLOCK_LOCALITY" and not same_block:
                continue
            options_for_slot.append((room, same_block))
        if not options_for_slot:
            raise ValueError(f"No suitable free room for {entry['section']} on {entry['day']} P{entry['period']} under the selected policy.")
        room, _ = min(options_for_slot, key=lambda pair: (
            int(pair[0]["capacity"]) - strength if policy == "CAPACITY_MATCH" else not pair[1],
            pair[0]["code"]))
        code = room["code"]
        for d, p in cells:
            occupied[d, p, code] += 1
        repaired.append({**entry, "room": code, "roomCode": code, "repair_stage": "SCOPED_ROOM_RELOCATION"})
        moved += 1
    if not moved:
        raise ValueError("The room has no assignments in the selected disruption window")
    return {"status": "FEASIBLE", "entries": repaired, "moved_count": moved}
