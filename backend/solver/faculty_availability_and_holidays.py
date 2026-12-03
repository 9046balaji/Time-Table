"""Phase 12 helpers: 4-state faculty availability, competency scoring, and ICS holiday EXDATE formatting."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

VALID_AVAILABILITY_STATES = frozenset({"AVAILABLE", "PREFERRED", "DISCOURAGED", "UNAVAILABLE"})
VALID_COMPETENCY_RATINGS = frozenset({1.0, 0.7, 0.0})


@dataclass(frozen=True)
class ParsedFacultyAvailability:
    unavailable_slots: Set[Tuple[str, int]]
    preferred_slots: Set[Tuple[str, int]]
    discouraged_slots: Set[Tuple[str, int]]


def parse_faculty_availability(
    raw: Any,
    *,
    max_period: int = 16,
) -> ParsedFacultyAvailability:
    """Parse either legacy allow-list ({"MON": [1,2]}) or 4-state availability dicts.

    Returns (unavailable_slots, preferred_slots, discouraged_slots) coordinates.
    """
    unavailable: Set[Tuple[str, int]] = set()
    preferred: Set[Tuple[str, int]] = set()
    discouraged: Set[Tuple[str, int]] = set()

    if not isinstance(raw, dict) or not raw:
        return ParsedFacultyAvailability(unavailable, preferred, discouraged)

    for raw_day, value in raw.items():
        day = str(raw_day or "").strip().upper()[:3]
        if day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}:
            continue
        if isinstance(value, list):
            # Legacy allow-list format: listed periods are allowed; unlisted 1..max_period are blocked.
            allowed = set()
            for item in value:
                try:
                    p = int(item)
                except (TypeError, ValueError):
                    continue
                if 1 <= p <= max_period:
                    allowed.add(p)
            for p in range(1, max_period + 1):
                if p not in allowed:
                    unavailable.add((day, p))
        elif isinstance(value, dict):
            for raw_p, raw_state in value.items():
                try:
                    p = int(raw_p)
                except (TypeError, ValueError):
                    continue
                if not (1 <= p <= max_period):
                    continue
                state = str(raw_state or "AVAILABLE").strip().upper()
                if state == "UNAVAILABLE":
                    unavailable.add((day, p))
                elif state == "PREFERRED":
                    preferred.add((day, p))
                elif state == "DISCOURAGED":
                    discouraged.add((day, p))

    return ParsedFacultyAvailability(unavailable, preferred, discouraged)


def score_faculty_competency(
    competency_rating: float,
    availability_state: str = "AVAILABLE",
) -> Optional[float]:
    """Score a candidate faculty assignment; returns None if ineligible (0.0 rating or UNAVAILABLE)."""
    rating = float(competency_rating)
    if rating <= 0.0:
        return None
    state = str(availability_state or "AVAILABLE").strip().upper()
    if state == "UNAVAILABLE":
        return None
    multiplier = {
        "PREFERRED": 1.25,
        "AVAILABLE": 1.0,
        "DISCOURAGED": 0.65,
    }.get(state, 1.0)
    return round(rating * multiplier, 4)


def format_ics_exdates(
    holiday_dates: Iterable[date],
    start_hhmm: str,
    tzid: str = "UTC",
) -> List[str]:
    """Format RFC 5545 EXDATE lines for recurring weekly VEVENT exclusions."""
    hh, mm = (start_hhmm.split(":", 1) + ["00"])[:2]
    hh_clean = f"{int(hh):02d}"
    mm_clean = f"{int(mm):02d}"
    lines: List[str] = []
    for d in sorted(set(holiday_dates)):
        stamp = f"{d.strftime('%Y%m%d')}T{hh_clean}{mm_clean}00"
        lines.append(f"EXDATE;TZID={tzid}:{stamp}")
    return lines
