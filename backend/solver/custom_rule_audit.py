"""Independent custom-rule evidence over candidate rows, never solver decisions."""
if __name__.startswith("backend."):
    from backend.solver.custom_rules import (
        AvoidSlot, BanDay, BanFacultySlot, BanSlot, FacultyAllowedSections,
        MaxDailyPeriods, MinimumRoomCapacity, PinSlot, PreferDay, PreferRoomCode,
        PreferSlot, RequireBuilding, RequireRoomCode, RequireRoomType, TimeWindow,
        max_daily_group_key, normalize_building_token, normalize_room_token,
        normalize_section_token, rule_matches_target,
    )
else:
    try:
        from solver.custom_rules import (
            AvoidSlot, BanDay, BanFacultySlot, BanSlot, FacultyAllowedSections,
            MaxDailyPeriods, MinimumRoomCapacity, PinSlot, PreferDay, PreferRoomCode,
            PreferSlot, RequireBuilding, RequireRoomCode, RequireRoomType, TimeWindow,
            max_daily_group_key, normalize_building_token, normalize_room_token,
            normalize_section_token, rule_matches_target,
        )
    except ImportError:
        from backend.solver.custom_rules import (
            AvoidSlot, BanDay, BanFacultySlot, BanSlot, FacultyAllowedSections,
            MaxDailyPeriods, MinimumRoomCapacity, PinSlot, PreferDay, PreferRoomCode,
            PreferSlot, RequireBuilding, RequireRoomCode, RequireRoomType, TimeWindow,
            max_daily_group_key, normalize_building_token, normalize_room_token,
            normalize_section_token, rule_matches_target,
        )


def _field(row, *names):
    for name in names:
        value = row.get(name) if isinstance(row, dict) else getattr(row, name, None)
        if value is not None:
            return value
    return None


def _integer(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _normalize_faculty_value(row) -> str:
    raw = _field(row, "faculty", "facultyNames", "faculty_list", "faculty_name", "facultyName")
    if isinstance(raw, (list, tuple, set)):
        return ", ".join(str(item).strip() for item in raw if str(item).strip())
    if raw is None:
        return ""
    return str(raw).strip()


def _infer_year_from_section(section_name: str):
    cleaned = section_name.strip().upper().replace("-", " ").replace("_", " ")
    tokens = cleaned.split()
    if "IV" in tokens or cleaned.startswith("IV") or cleaned.startswith("4"):
        return 4
    if "III" in tokens or cleaned.startswith("III") or cleaned.startswith("3"):
        return 3
    if "II" in tokens or cleaned.startswith("II") or cleaned.startswith("2"):
        return 2
    if "I" in tokens or cleaned.startswith("I ") or cleaned.startswith("1"):
        return 1
    return None


def evaluate_custom_rules(slots, compiled_rules):
    """Evaluate all declared supported rules, retaining missing-data witnesses."""
    evidence = []
    for compiled in compiled_rules:
        rule, evaluated, failures, unknown, penalty = compiled.rule, 0, [], [], 0
        rule_kind = getattr(rule, "kind", None)
        pin_target_matches = 0
        pin_satisfied = False
        daily_counts = {}
        daily_last_witness = {}
        is_pin = isinstance(rule, PinSlot) or rule_kind == "pin_slot"
        ignore_room_on_match = is_pin or isinstance(
            rule, (RequireRoomCode, PreferRoomCode, RequireBuilding, FacultyAllowedSections)
        ) or rule_kind in ("require_room_code", "prefer_room_code", "require_building", "faculty_allowed_sections")
        for index, row in enumerate(slots):
            sec_val = str(_field(row, "section", "sectionName", "section_id") or "")
            room_val = str(_field(row, "room", "roomCode", "room_id") or "")
            sub_val = str(_field(row, "subject_code", "subjectCode", "subject") or "")
            stype_val = str(_field(row, "subject_type", "entry_type", "type", "subjectType") or "")
            bld_val = str(_field(row, "building", "room_building") or "")
            fac_val = _normalize_faculty_value(row)
            yr_val = _integer(_field(row, "year_level", "year"))
            if yr_val is None and sec_val:
                yr_val = _infer_year_from_section(sec_val)
            witness = {"entry_index": index, "section": sec_val, "room": room_val}
            if not rule_matches_target(
                rule,
                section=sec_val,
                year_level=yr_val,
                subject_code=sub_val,
                subject_type=stype_val,
                faculty_name=fac_val,
                room_code=room_val,
                building=bld_val,
                match_room=not ignore_room_on_match,
            ):
                continue
            if isinstance(rule, MinimumRoomCapacity) or rule_kind == "minimum_room_capacity":
                capacity = _integer(_field(row, "room_capacity", "capacity"))
                if capacity is None or capacity < 0:
                    unknown.append({**witness, "reason": "Missing or invalid actual room capacity"})
                    continue
                evaluated += 1
                if capacity < rule.minimum_capacity:
                    failures.append({**witness, "capacity": capacity, "minimum_capacity": rule.minimum_capacity})
            elif isinstance(rule, RequireRoomType) or rule_kind == "require_room_type":
                rtype = str(_field(row, "room_type", "roomType") or "").strip().lower()
                if not rtype:
                    unknown.append({**witness, "reason": "Missing room_type for RequireRoomType"})
                    continue
                evaluated += 1
                if str(rule.room_type).strip().lower() not in rtype:
                    failures.append({**witness, "room_type": rtype, "required_room_type": rule.room_type})
            elif isinstance(rule, (RequireRoomCode, PreferRoomCode)) or rule_kind in ("require_room_code", "prefer_room_code"):
                canon_room = normalize_room_token(room_val)
                if not canon_room:
                    unknown.append({**witness, "reason": f"Missing room code for {rule_kind}"})
                    continue
                evaluated += 1
                allowed_norm = {normalize_room_token(r) for r in rule.allowed_rooms if normalize_room_token(r)}
                if canon_room not in allowed_norm:
                    failures.append({**witness, "room": room_val, "allowed_rooms": rule.allowed_rooms})
                    if isinstance(rule, PreferRoomCode) or rule_kind == "prefer_room_code":
                        penalty += compiled.weight
            elif isinstance(rule, RequireBuilding) or rule_kind == "require_building":
                canon_bld = normalize_building_token(bld_val, room_code=room_val)
                if not canon_bld:
                    unknown.append({**witness, "reason": "Missing building for RequireBuilding"})
                    continue
                evaluated += 1
                allowed_blds = {normalize_building_token(b) for b in rule.allowed_buildings if normalize_building_token(b)}
                if canon_bld not in allowed_blds:
                    failures.append({**witness, "building": canon_bld, "allowed_buildings": rule.allowed_buildings})
            elif isinstance(rule, FacultyAllowedSections) or rule_kind == "faculty_allowed_sections":
                canon_sec = normalize_section_token(sec_val)
                if not canon_sec:
                    unknown.append({**witness, "reason": "Missing section for FacultyAllowedSections"})
                    continue
                evaluated += 1
                allowed_secs = {normalize_section_token(s) for s in rule.allowed_sections if normalize_section_token(s)}
                if canon_sec not in allowed_secs:
                    failures.append({**witness, "faculty": fac_val, "allowed_sections": rule.allowed_sections})
            elif isinstance(rule, BanDay) or rule_kind == "ban_day":
                day = str(_field(row, "day") or "").strip().upper()
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"}:
                    unknown.append({**witness, "reason": "Missing/invalid supported day for BanDay"})
                    continue
                evaluated += 1
                if day == rule.day:
                    failures.append({**witness, "day": day})
            elif isinstance(rule, PreferDay) or rule_kind == "prefer_day":
                day = str(_field(row, "day") or "").strip().upper()
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"}:
                    unknown.append({**witness, "reason": "Missing/invalid supported day for PreferDay"})
                    continue
                evaluated += 1
                if day not in rule.allowed_days:
                    failures.append({**witness, "day": day, "allowed_days": rule.allowed_days})
                    penalty += compiled.weight
            elif isinstance(rule, TimeWindow) or rule_kind == "time_window":
                day = str(_field(row, "day") or "").strip().upper()
                period = _integer(_field(row, "period"))
                raw_span = _field(row, "span_periods")
                span = 1 if raw_span is None else _integer(raw_span)
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or period is None or span is None or not (1 <= period <= 8 and 1 <= span <= 8 and period + span - 1 <= 8):
                    unknown.append({**witness, "reason": "Missing/invalid day or period for TimeWindow"})
                    continue
                for occupied in range(period, period + span):
                    evaluated += 1
                    day_bad = bool(rule.allowed_days) and day not in rule.allowed_days
                    period_bad = bool(rule.allowed_periods) and occupied not in rule.allowed_periods
                    if day_bad or period_bad:
                        failures.append({**witness, "day": day, "period": occupied})
            elif isinstance(rule, MaxDailyPeriods) or rule_kind == "max_daily_periods":
                day = str(_field(row, "day") or "").strip().upper()
                period = _integer(_field(row, "period"))
                raw_span = _field(row, "span_periods")
                span = 1 if raw_span is None else _integer(raw_span)
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or period is None or span is None or not (1 <= period <= 8 and 1 <= span <= 8 and period + span - 1 <= 8):
                    unknown.append({**witness, "reason": "Missing/invalid day or span for MaxDailyPeriods"})
                    continue
                if rule.day and day != rule.day:
                    continue
                evaluated += 1
                g_key = max_daily_group_key(
                    rule, section=sec_val, subject_code=sub_val, faculty_name=fac_val, room_code=room_val, day=day,
                )
                daily_counts[g_key] = daily_counts.get(g_key, 0) + span
                daily_last_witness[g_key] = {**witness, "day": day}
            elif is_pin:
                day = str(_field(row, "day") or "").strip().upper()
                period = _integer(_field(row, "period"))
                raw_span = _field(row, "span_periods")
                span = 1 if raw_span is None else _integer(raw_span)
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or period is None or span is None or not (1 <= period <= 8 and 1 <= span <= 8 and period + span - 1 <= 8):
                    unknown.append({**witness, "reason": "Missing/invalid supported day, period or occupied span for PinSlot"})
                    continue
                pin_target_matches += 1
                evaluated += 1
                occupied_periods = range(period, period + span)
                room_ok = (not getattr(rule, "room_code", None)) or (
                    normalize_room_token(room_val) == normalize_room_token(rule.room_code)
                )
                if day == rule.day and rule.period in occupied_periods and room_ok:
                    pin_satisfied = True
            else:
                day = str(_field(row, "day") or "").strip().upper()
                period = _integer(_field(row, "period"))
                raw_span = _field(row, "span_periods")
                span = 1 if raw_span is None else _integer(raw_span)
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or period is None or span is None or not (1 <= period <= 8 and 1 <= span <= 8 and period + span - 1 <= 8):
                    unknown.append({**witness, "reason": "Missing/invalid supported day, period or occupied span"})
                    continue
                is_ban = isinstance(rule, (BanSlot, BanFacultySlot, AvoidSlot)) or rule_kind in ("ban_slot", "ban_faculty_slot", "avoid_slot")
                is_prefer = isinstance(rule, PreferSlot) or rule_kind == "prefer_slot"
                is_soft_avoid = isinstance(rule, AvoidSlot) or rule_kind == "avoid_slot"
                for occupied in range(period, period + span):
                    evaluated += 1
                    hit = (day, occupied) == (rule.day, rule.period)
                    if (is_ban and hit) or (is_prefer and not hit):
                        failures.append({**witness, "day": day, "period": occupied})
                        if is_prefer or is_soft_avoid:
                            penalty += compiled.weight
        if isinstance(rule, MaxDailyPeriods) or rule_kind == "max_daily_periods":
            for g_key, count_val in daily_counts.items():
                if count_val > rule.max_periods:
                    excess = count_val - rule.max_periods
                    w_info = daily_last_witness[g_key]
                    failures.append({**w_info, "daily_periods": count_val, "max_periods": rule.max_periods})
                    if compiled.category == "SOFT":
                        penalty += excess * compiled.weight
        if is_pin and pin_target_matches > 0 and not pin_satisfied:
            failures.append({
                "entry_index": None,
                "section": getattr(rule, "section", None) or "",
                "subject_code": getattr(rule, "subject_code", None) or "",
                "room": getattr(rule, "room_code", None) or "",
                "day": rule.day,
                "period": rule.period,
                "reason": f"Pinned slot {rule.day} P{rule.period} was not occupied by matching target",
            })
        status = "FAIL" if failures else ("NOT_EVALUATED" if unknown or not slots else "PASS")
        evidence.append({"code": f"CUSTOM_RULE:{compiled.code}", "source_code": compiled.code,
            "name": f"Custom {rule.kind}", "category": compiled.category, "status": status,
            "violations_count": len(failures), "evaluated_items_count": evaluated,
            "unevaluated_items_count": len(unknown), "configuration_hash": compiled.configuration_hash,
            "compiler_version": compiled.compiler_version, "weighted_preference_penalty": penalty,
            "evidence": f"Independently evaluated {evaluated} candidate resource/period items; {len(failures)} violations; {len(unknown)} missing-data items.",
            "details": failures, "unevaluated_details": unknown})
    return evidence
