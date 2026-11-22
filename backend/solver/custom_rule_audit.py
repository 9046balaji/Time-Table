"""Independent custom-rule evidence over candidate rows, never solver decisions."""
from backend.solver.custom_rules import BanSlot, MinimumRoomCapacity, PreferSlot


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


def evaluate_custom_rules(slots, compiled_rules):
    """Evaluate all declared supported rules, retaining missing-data witnesses."""
    evidence = []
    for compiled in compiled_rules:
        rule, evaluated, failures, unknown, penalty = compiled.rule, 0, [], [], 0
        for index, row in enumerate(slots):
            witness = {"entry_index": index, "section": str(_field(row, "section", "sectionName", "section_id") or ""),
                       "room": str(_field(row, "room", "roomCode", "room_id") or "")}
            if isinstance(rule, MinimumRoomCapacity):
                capacity = _integer(_field(row, "room_capacity", "capacity"))
                if capacity is None or capacity < 0:
                    unknown.append({**witness, "reason": "Missing or invalid actual room capacity"})
                    continue
                evaluated += 1
                if capacity < rule.minimum_capacity:
                    failures.append({**witness, "capacity": capacity, "minimum_capacity": rule.minimum_capacity})
            else:
                day = str(_field(row, "day") or "").strip().upper()
                period = _integer(_field(row, "period"))
                raw_span = _field(row, "span_periods")
                span = 1 if raw_span is None else _integer(raw_span)
                if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or period is None or span is None or not (1 <= period <= 8 and 1 <= span <= 8 and period + span - 1 <= 8):
                    unknown.append({**witness, "reason": "Missing/invalid supported day, period or occupied span"})
                    continue
                for occupied in range(period, period + span):
                    evaluated += 1
                    hit = (day, occupied) == (rule.day, rule.period)
                    if (isinstance(rule, BanSlot) and hit) or (isinstance(rule, PreferSlot) and not hit):
                        failures.append({**witness, "day": day, "period": occupied})
                        if isinstance(rule, PreferSlot):
                            penalty += compiled.weight
        status = "FAIL" if failures else ("NOT_EVALUATED" if unknown or not slots else "PASS")
        evidence.append({"code": f"CUSTOM_RULE:{compiled.code}", "source_code": compiled.code,
            "name": f"Custom {rule.kind}", "category": compiled.category, "status": status,
            "violations_count": len(failures), "evaluated_items_count": evaluated,
            "unevaluated_items_count": len(unknown), "configuration_hash": compiled.configuration_hash,
            "compiler_version": compiled.compiler_version, "weighted_preference_penalty": penalty,
            "evidence": f"Independently evaluated {evaluated} candidate resource/period items; {len(failures)} violations; {len(unknown)} missing-data items.",
            "details": failures, "unevaluated_details": unknown})
    return evidence
