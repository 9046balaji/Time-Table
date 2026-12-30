"""Canonical occupancy indexing and dynamic-calendar coordinate helpers.

Replaces fixed 48-bit (MON-SAT x P1-P8) truncation with:
1. ``BitsetTimetable``: backward-compatible coordinate codec supporting all 7
   weekdays (MON-SUN) and extended period counts (P1..P16+) using Python
   arbitrary-precision integers, failing closed on invalid days/periods.
   Legacy MON-SAT x P1-P8 coordinates remain at bits 0..47.
2. ``FastScheduleRegistry``: canonical Python ``set`` occupancy index supporting
   shift-scoped coordinates AND real wall-clock temporal interval overlap checks
   (catching cross-shift overlaps such as MORNING P3 10:00-11:00 vs GENERAL P1
   10:30-11:30).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple


_DAY_ALIASES: Dict[str, str] = {
    "MON": "MON", "MONDAY": "MON",
    "TUE": "TUE", "TUESDAY": "TUE",
    "WED": "WED", "WEDNESDAY": "WED",
    "THU": "THU", "THURSDAY": "THU",
    "FRI": "FRI", "FRIDAY": "FRI",
    "SAT": "SAT", "SATURDAY": "SAT",
    "SUN": "SUN", "SUNDAY": "SUN",
}

_IGNORED_ROOMS: Set[str] = {"", "VIRTUAL_LIBRARY", "VIRTUAL", "ONLINE", "NONE"}


def _parse_day(day: Any) -> str:
    raw = str(day or "").strip().upper()
    canon = _DAY_ALIASES.get(raw) or _DAY_ALIASES.get(raw[:3])
    if canon is None:
        raise ValueError(f"Unsupported weekday for occupancy check: {day!r}")
    return canon


def _parse_clock_minutes(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        return value if 0 <= value <= 24 * 60 else None
    text = str(value).strip()
    if not text or ":" not in text:
        return None
    parts = text.split(":", 1)
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError:
        return None
    if not (0 <= hour <= 24 and 0 <= minute < 60):
        return None
    return hour * 60 + minute


def _intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


class BitsetTimetable:
    """Lossless bitmask codec supporting MON-SUN and arbitrary positive periods.

    Legacy coordinates preserve exact bit compatibility:
    - MON-SAT x P1-P8 -> bits 0..47 (MON P1 = 0, SAT P8 = 47)
    - SUN x P1-P8     -> bits 48..55
    - Any day x P9+   -> bits 56 + (period - 9) * 7 + day_idx (unbounded int)
    """

    DAYS: List[str] = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    ALL_DAYS: List[str] = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    DAY_TO_IDX: Dict[str, int] = {d: i for i, d in enumerate(ALL_DAYS)}
    PERIODS_PER_DAY = 8
    TOTAL_SLOTS = 48  # Legacy MON-SAT x P1-P8 base block
    BREAK_SLOT_MASK: int = 0

    @classmethod
    def slot_to_bit(cls, day: str, period: int) -> int:
        """Convert (day, period) to a unique bit index, failing closed on invalid input."""
        if isinstance(period, bool) or not isinstance(period, int) or period < 1:
            raise ValueError(f"Period must be a positive integer, got {period!r}")
        canon_day = _parse_day(day)
        d_idx = cls.DAY_TO_IDX[canon_day]
        if period <= cls.PERIODS_PER_DAY:
            return d_idx * cls.PERIODS_PER_DAY + (period - 1)
        return 56 + (period - cls.PERIODS_PER_DAY - 1) * len(cls.ALL_DAYS) + d_idx

    @classmethod
    def bit_to_slot(cls, bit: int) -> Tuple[str, int]:
        """Convert a unique bit index back to (day, period)."""
        if isinstance(bit, bool) or not isinstance(bit, int) or bit < 0:
            raise ValueError(f"Bit index must be a non-negative integer, got {bit!r}")
        if bit < 56:
            d_idx = bit // cls.PERIODS_PER_DAY
            p_idx = (bit % cls.PERIODS_PER_DAY) + 1
            return cls.ALL_DAYS[d_idx], p_idx
        offset = bit - 56
        tier = offset // len(cls.ALL_DAYS)
        d_idx = offset % len(cls.ALL_DAYS)
        return cls.ALL_DAYS[d_idx], cls.PERIODS_PER_DAY + 1 + tier

    @classmethod
    def create_mask(cls, slots: List[Tuple[str, int]]) -> int:
        mask = 0
        for day, period in slots:
            mask |= 1 << cls.slot_to_bit(day, period)
        return mask

    @classmethod
    def check_conflict(cls, mask_a: int, mask_b: int) -> bool:
        return (mask_a & mask_b) != 0

    @classmethod
    def get_overlapping_slots(cls, mask_a: int, mask_b: int) -> List[Tuple[str, int]]:
        overlap = mask_a & mask_b
        conflicts: List[Tuple[str, int]] = []
        while overlap:
            lsb = overlap & (-overlap)
            bit_index = lsb.bit_length() - 1
            conflicts.append(cls.bit_to_slot(bit_index))
            overlap &= ~lsb
        return conflicts

    @classmethod
    def count_slots(cls, mask: int) -> int:
        return mask.bit_count()

    @classmethod
    def day_mask(cls, day: str) -> int:
        canon_day = _parse_day(day)
        d_idx = cls.DAY_TO_IDX[canon_day]
        return ((1 << cls.PERIODS_PER_DAY) - 1) << (d_idx * cls.PERIODS_PER_DAY)

    @classmethod
    def count_slots_on_day(cls, mask: int, day: str) -> int:
        canon_day = _parse_day(day)
        count = 0
        tmp = mask
        while tmp:
            lsb = tmp & (-tmp)
            slot_day, _ = cls.bit_to_slot(lsb.bit_length() - 1)
            if slot_day == canon_day:
                count += 1
            tmp &= ~lsb
        return count


class FastScheduleRegistry:
    """Canonical Python-set + temporal-interval occupancy registry.

    Checks HC-01 (room), HC-02 (faculty), and HC-03 (section) exclusivity using:
    - Exact (shift, day, period) coordinates when wall-clock times are absent.
    - Actual overlapping [start_min, end_min) intervals on the same day when
      wall-clock times are supplied — catching cross-shift overlaps even when
      shift names and period numbers differ.
    """

    __slots__ = (
        "room_slots",
        "faculty_slots",
        "section_slots",
        "room_intervals",
        "faculty_intervals",
        "section_intervals",
    )

    def __init__(self) -> None:
        self.room_slots: Dict[str, Set[Tuple[str, str, int]]] = defaultdict(set)
        self.faculty_slots: Dict[str, Set[Tuple[str, str, int]]] = defaultdict(set)
        self.section_slots: Dict[str, Set[Tuple[str, str, int]]] = defaultdict(set)
        self.room_intervals: Dict[Tuple[str, str], List[Tuple[int, int, str, int]]] = defaultdict(list)
        self.faculty_intervals: Dict[Tuple[str, str], List[Tuple[int, int, str, int]]] = defaultdict(list)
        self.section_intervals: Dict[Tuple[str, str], List[Tuple[int, int, str, int]]] = defaultdict(list)

    def reset(self) -> None:
        self.room_slots.clear()
        self.faculty_slots.clear()
        self.section_slots.clear()
        self.room_intervals.clear()
        self.faculty_intervals.clear()
        self.section_intervals.clear()

    @staticmethod
    def _norm_room(room: str) -> str:
        r = str(room or "").strip().upper()
        return "" if r in _IGNORED_ROOMS else r

    @staticmethod
    def _norm_shift(shift: Optional[str]) -> str:
        return str(shift or "REGULAR").strip().upper() or "REGULAR"

    @staticmethod
    def _has_conflict(
        slot_map: Dict[str, Set[Tuple[str, str, int]]],
        interval_map: Dict[Tuple[str, str], List[Tuple[int, int, str, int]]],
        entity: str,
        coord: Tuple[str, str, int],
        day: str,
        interval: Optional[Tuple[int, int]],
    ) -> bool:
        if coord in slot_map.get(entity, ()):
            return True
        if interval is not None:
            s_min, e_min = interval
            for os_min, oe_min, _oshift, _oper in interval_map.get((entity, day), ()):
                if _intervals_overlap(s_min, e_min, os_min, oe_min):
                    return True
        return False

    def _resolve_interval(
        self,
        start_time: Optional[Any],
        end_time: Optional[Any],
    ) -> Optional[Tuple[int, int]]:
        if start_time is None and end_time is None:
            return None
        if start_time is None or end_time is None:
            raise ValueError(
                f"Both start_time and end_time must be provided together; got {start_time!r}..{end_time!r}"
            )
        s_min = _parse_clock_minutes(start_time)
        e_min = _parse_clock_minutes(end_time)
        if s_min is None or e_min is None or s_min >= e_min:
            raise ValueError(
                f"Invalid temporal interval {start_time!r}..{end_time!r}; expected valid HH:MM with start < end"
            )
        return (s_min, e_min)

    def can_assign(
        self,
        section: str,
        faculty: str,
        room: str,
        day: str,
        period: int,
        *,
        shift: Optional[str] = None,
        start_time: Optional[Any] = None,
        end_time: Optional[Any] = None,
        span_periods: int = 1,
    ) -> bool:
        canon_day = _parse_day(day)
        if isinstance(period, bool) or not isinstance(period, int) or period < 1:
            raise ValueError(f"Period must be a positive integer, got {period!r}")
        if isinstance(span_periods, bool) or not isinstance(span_periods, int) or span_periods < 1:
            raise ValueError(f"span_periods must be a positive integer, got {span_periods!r}")
        shift_norm = self._norm_shift(shift)
        interval = self._resolve_interval(start_time, end_time)
        r_norm = self._norm_room(room)
        f_norm = str(faculty or "").strip()
        s_norm = str(section or "").strip()

        for offset in range(span_periods):
            p = period + offset
            coord = (shift_norm, canon_day, p)
            # Only apply the full wall-clock interval on the first offset check (it already spans the session).
            iv = interval if offset == 0 else None
            if r_norm and self._has_conflict(self.room_slots, self.room_intervals, r_norm, coord, canon_day, iv):
                return False
            if f_norm and self._has_conflict(self.faculty_slots, self.faculty_intervals, f_norm, coord, canon_day, iv):
                return False
            if s_norm and self._has_conflict(self.section_slots, self.section_intervals, s_norm, coord, canon_day, iv):
                return False

        return True

    def add_assignment(
        self,
        section: str,
        faculty: str,
        room: str,
        day: str,
        period: int,
        *,
        shift: Optional[str] = None,
        start_time: Optional[Any] = None,
        end_time: Optional[Any] = None,
        span_periods: int = 1,
    ) -> bool:
        if not self.can_assign(
            section, faculty, room, day, period,
            shift=shift, start_time=start_time, end_time=end_time,
            span_periods=span_periods,
        ):
            return False
        canon_day = _parse_day(day)
        shift_norm = self._norm_shift(shift)
        interval = self._resolve_interval(start_time, end_time)
        r_norm = self._norm_room(room)
        f_norm = str(faculty or "").strip()
        s_norm = str(section or "").strip()

        for offset in range(span_periods):
            p = period + offset
            coord = (shift_norm, canon_day, p)
            if r_norm:
                self.room_slots[r_norm].add(coord)
                if interval is not None and offset == 0:
                    self.room_intervals[(r_norm, canon_day)].append((interval[0], interval[1], shift_norm, period))
            if f_norm:
                self.faculty_slots[f_norm].add(coord)
                if interval is not None and offset == 0:
                    self.faculty_intervals[(f_norm, canon_day)].append((interval[0], interval[1], shift_norm, period))
            if s_norm:
                self.section_slots[s_norm].add(coord)
                if interval is not None and offset == 0:
                    self.section_intervals[(s_norm, canon_day)].append((interval[0], interval[1], shift_norm, period))

        return True

    def remove_assignment(
        self,
        section: str,
        faculty: str,
        room: str,
        day: str,
        period: int,
        *,
        shift: Optional[str] = None,
        span_periods: int = 1,
    ) -> None:
        canon_day = _parse_day(day)
        shift_norm = self._norm_shift(shift)
        if isinstance(span_periods, bool) or not isinstance(span_periods, int) or span_periods < 1:
            raise ValueError(f"span_periods must be a positive integer, got {span_periods!r}")

        def _drop(slot_map, interval_map, entity: str) -> None:
            if not entity:
                return
            for offset in range(span_periods):
                slot_map.get(entity, set()).discard((shift_norm, canon_day, period + offset))
            key = (entity, canon_day)
            if key in interval_map:
                # Remove only the single matching interval record for (shift, start_period).
                kept = []
                removed = False
                for rec in interval_map[key]:
                    if not removed and rec[2] == shift_norm and rec[3] == period:
                        removed = True
                        continue
                    kept.append(rec)
                if kept:
                    interval_map[key] = kept
                else:
                    del interval_map[key]

        _drop(self.room_slots, self.room_intervals, self._norm_room(room))
        _drop(self.faculty_slots, self.faculty_intervals, str(faculty or "").strip())
        _drop(self.section_slots, self.section_intervals, str(section or "").strip())

    def get_section_daily_count(self, section: str, day: str) -> int:
        canon_day = _parse_day(day)
        return sum(1 for (_sh, d, _p) in self.section_slots.get(str(section or "").strip(), ()) if d == canon_day)

    def get_room_weekly_count(self, room: str) -> int:
        return len(self.room_slots.get(self._norm_room(room), ()))

    def get_conflicts_for_slot(
        self,
        day: str,
        period: int,
        *,
        shift: Optional[str] = None,
    ) -> Dict[str, List[str]]:
        canon_day = _parse_day(day)
        coord = (self._norm_shift(shift), canon_day, period)
        return {
            "rooms": [r for r, slots in self.room_slots.items() if coord in slots],
            "faculty": [f for f, slots in self.faculty_slots.items() if coord in slots],
            "sections": [s for s, slots in self.section_slots.items() if coord in slots],
        }
