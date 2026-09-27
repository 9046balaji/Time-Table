"""
Timetable State Diff Engine.

Computes the minimal O(N) slot-level diff between a previous and updated timetable,
producing a list of `SlotChange` records suitable for targeted notification dispatch.

Architecture Reference: Targeted_Notification_Agent §2 — "State-Diff Engine: O(N) Differential Diffing"

Key Design Decision:
  Slot identity: (section, day, period) — the triple that uniquely identifies a class session.
  A change is detected when ANY of {room, faculty, subject} changes at a given identity key.
"""

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


@dataclass
class SlotChange:
    """Represents a single changed classroom assignment."""
    change_type: str          # "MOVED", "CANCELLED", "ADDED", "MODIFIED"
    section: str
    day: str
    period: int
    subject_code: str
    subject_name: str
    old_room: Optional[str]
    new_room: Optional[str]
    old_faculty: Optional[str]
    new_faculty: Optional[str]
    old_time_slot: Optional[str]
    new_time_slot: Optional[str]
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_room_change(self) -> bool:
        return self.old_room != self.new_room

    @property
    def is_faculty_change(self) -> bool:
        return self.old_faculty != self.new_faculty

    @property
    def human_summary(self) -> str:
        if self.change_type == "CANCELLED":
            return (
                f"{self.subject_name} ({self.section}) on {self.day} P{self.period} "
                f"has been CANCELLED. Room {self.old_room} is now free."
            )
        if self.change_type == "MOVED":
            parts = []
            if self.is_room_change:
                parts.append(f"Room: {self.old_room} → {self.new_room}")
            if self.is_faculty_change:
                parts.append(f"Faculty: {self.old_faculty} → {self.new_faculty}")
            if self.old_time_slot and self.old_time_slot != self.new_time_slot:
                parts.append(f"Time: {self.old_time_slot} → {self.new_time_slot}")
            return (
                f"{self.subject_name} ({self.section}) {self.day} P{self.period}: "
                + ", ".join(parts)
            )
        if self.change_type == "ADDED":
            return (
                f"New class scheduled: {self.subject_name} ({self.section}) "
                f"on {self.day} P{self.period} in Room {self.new_room}."
            )
        return (
            f"{self.subject_name} ({self.section}) {self.day} P{self.period} updated."
        )


class TimetableStateDiffEngine:
    """
    O(N) differential diffing engine for timetable change detection.

    Algorithm:
      1. Build slot-identity dictionaries from before and after entry lists.
         Key = (section.upper(), day.upper(), period_int) — canonical form.
      2. Compute symmetric difference to find added/removed/modified entries.
      3. Emit typed SlotChange events for each detected difference.

    Time complexity: O(N) where N = max(|before|, |after|).
    Space complexity: O(N) for the two index dicts.
    """

    @staticmethod
    def _normalize_faculty(fac: Any) -> str:
        """Normalize faculty field to a canonical comma-separated name string."""
        if isinstance(fac, list):
            return ", ".join(str(f).strip() for f in fac if str(f).strip())
        return str(fac or "").strip()

    @staticmethod
    def _entry_to_key(e: Dict[str, Any]) -> Tuple[str, str, int]:
        """Canonical slot identity: (section, day, period)."""
        section = str(e.get("section") or e.get("sectionName") or "").strip().upper()
        day = str(e.get("day") or "").strip().upper()[:3]
        try:
            period = int(e.get("period") or 0)
        except (TypeError, ValueError):
            period = 0
        return (section, day, period)

    @staticmethod
    def _entry_to_snapshot(e: Dict[str, Any]) -> Dict[str, Any]:
        """Reduce a full timetable entry to the mutable fields we diff on."""
        return {
            "room": str(e.get("room") or e.get("roomCode") or "").strip().upper(),
            "faculty": TimetableStateDiffEngine._normalize_faculty(
                e.get("faculty") or e.get("facultyNames") or ""
            ),
            "subject_code": str(e.get("subject") or e.get("subjectCode") or "").strip().upper(),
            "subject_name": str(e.get("subjectName") or e.get("subject") or "").strip(),
            "time_slot": f"{e.get('day', '')} P{e.get('period', '')}",
        }

    @classmethod
    def compute_diff(
        cls,
        before_entries: List[Dict[str, Any]],
        after_entries: List[Dict[str, Any]],
    ) -> List[SlotChange]:
        """
        Compute the minimal set of SlotChange events between two timetable snapshots.

        Args:
            before_entries: The previous timetable (list of entry dicts).
            after_entries:  The updated timetable (list of entry dicts).

        Returns:
            List[SlotChange] in chronological (day, period) order.
        """
        # Build O(N) index dictionaries
        before_map: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
        after_map: Dict[Tuple[str, str, int], Dict[str, Any]] = {}

        for e in before_entries:
            k = cls._entry_to_key(e)
            if all(k):  # Skip degenerate keys with empty fields
                before_map[k] = cls._entry_to_snapshot(e)

        for e in after_entries:
            k = cls._entry_to_key(e)
            if all(k):
                after_map[k] = cls._entry_to_snapshot(e)

        changes: List[SlotChange] = []
        all_keys = set(before_map) | set(after_map)

        for key in all_keys:
            section, day, period = key
            b = before_map.get(key)
            a = after_map.get(key)

            if b is None and a is not None:
                # Slot was ADDED
                changes.append(SlotChange(
                    change_type="ADDED",
                    section=section, day=day, period=period,
                    subject_code=a["subject_code"], subject_name=a["subject_name"],
                    old_room=None, new_room=a["room"],
                    old_faculty=None, new_faculty=a["faculty"],
                    old_time_slot=None, new_time_slot=a["time_slot"],
                ))
            elif a is None and b is not None:
                # Slot was CANCELLED
                changes.append(SlotChange(
                    change_type="CANCELLED",
                    section=section, day=day, period=period,
                    subject_code=b["subject_code"], subject_name=b["subject_name"],
                    old_room=b["room"], new_room=None,
                    old_faculty=b["faculty"], new_faculty=None,
                    old_time_slot=b["time_slot"], new_time_slot=None,
                ))
            elif a is not None and b is not None and a != b:
                # Slot was MOVED / MODIFIED
                change_type = "MOVED" if (b["room"] != a["room"] or b["faculty"] != a["faculty"]) else "MODIFIED"
                changes.append(SlotChange(
                    change_type=change_type,
                    section=section, day=day, period=period,
                    subject_code=a["subject_code"], subject_name=a["subject_name"],
                    old_room=b["room"], new_room=a["room"],
                    old_faculty=b["faculty"], new_faculty=a["faculty"],
                    old_time_slot=b["time_slot"], new_time_slot=a["time_slot"],
                ))

        # Sort chronologically: day order, then period
        day_order = {"MON": 0, "TUE": 1, "WED": 2, "THU": 3, "FRI": 4, "SAT": 5}
        changes.sort(key=lambda c: (day_order.get(c.day[:3], 9), c.period))

        logger.info(
            "TimetableStateDiffEngine: %d changes detected (added=%d, cancelled=%d, moved=%d).",
            len(changes),
            sum(1 for c in changes if c.change_type == "ADDED"),
            sum(1 for c in changes if c.change_type == "CANCELLED"),
            sum(1 for c in changes if c.change_type == "MOVED"),
        )
        return changes
