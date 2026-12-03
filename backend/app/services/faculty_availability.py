"""Shared interpretation of legacy allow-lists and state-based faculty policy."""

from __future__ import annotations

from typing import Any, Mapping

FACULTY_AVAILABILITY_STATES = {"AVAILABLE", "PREFERRED", "DISCOURAGED", "UNAVAILABLE"}


def _calendar_policy(
    policy: Mapping[str, Any] | None,
    academic_year_id: int | str | None,
    shift_code: str | None,
) -> Mapping[str, Any]:
    value = policy or {}
    if value.get("schema_version") != 2:
        return value
    global_policy = value.get("global")
    global_policy = global_policy if isinstance(global_policy, Mapping) else {}
    scoped = value.get("scoped")
    if academic_year_id is None or not shift_code or not isinstance(scoped, Mapping):
        return global_policy
    key = f"{academic_year_id}:{str(shift_code).strip().upper()}"
    selected = scoped.get(key)
    return selected if isinstance(selected, Mapping) else global_policy


def faculty_slot_state(
    policy: Mapping[str, Any] | None,
    day: str,
    period: int,
    academic_year_id: int | str | None = None,
    shift_code: str | None = None,
) -> str:
    calendar = _calendar_policy(policy, academic_year_id, shift_code)
    day_policy = calendar.get(day)
    if isinstance(day_policy, (list, tuple, set)):
        return "AVAILABLE" if period in day_policy else "UNAVAILABLE"
    if isinstance(day_policy, dict):
        return str(day_policy.get(str(period), day_policy.get(period, "AVAILABLE"))).strip().upper()
    return "AVAILABLE"


def faculty_slots_available(
    policy: Mapping[str, Any] | None,
    day: str,
    periods,
    academic_year_id: int | str | None = None,
    shift_code: str | None = None,
) -> bool:
    return all(
        faculty_slot_state(policy, day, int(period), academic_year_id, shift_code) != "UNAVAILABLE"
        for period in periods
    )
