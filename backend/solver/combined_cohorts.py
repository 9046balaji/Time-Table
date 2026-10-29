"""
backend/solver/combined_cohorts.py
Database-Driven Cross-Section Combined Class Directives & Section Anchor Venues.

Source: VFSTR_Timetable_Master_Pattern_Report.md (Section 4.4 & Section 5.3).
Empirical ground truth maintained in PostgreSQL `combined_cohorts` and `sections` tables,
with seed fallback in `data/seed/combined_cohort_directives.json` and `data/seed/section_anchor_rooms.json`.
"""

import os
import json
import logging
from typing import List, Dict, Any, Optional, Set, Tuple

logger = logging.getLogger(__name__)

# Search paths for fallback JSON data
_SEED_PATHS = [
    "data/seed",
    "/app/data/seed",
    "../data/seed",
    os.path.join(os.path.dirname(__file__), "../../data/seed"),
]

def _load_json_seed(filename: str) -> Any:
    for base in _SEED_PATHS:
        p = os.path.join(base, filename)
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Failed to read {p}: {e}")
    return []

# Dynamically loaded default fallback registries
OFFICIAL_COMBINED_COHORT_DIRECTIVES: List[Dict[str, Any]] = _load_json_seed("combined_cohort_directives.json") or []
SECTION_ANCHOR_ROOMS: Dict[str, str] = _load_json_seed("section_anchor_rooms.json") or {}

_DEFAULT_SECTION_ANCHOR_ROOMS: Dict[str, str] = SECTION_ANCHOR_ROOMS
_DEFAULT_COMBINED_COHORTS: List[Dict[str, Any]] = OFFICIAL_COMBINED_COHORT_DIRECTIVES


def get_official_combined_cohort_directives() -> List[Dict[str, Any]]:
    """
    Fetches combined cohort directives dynamically from PostgreSQL context,
    falling back to data/seed/combined_cohort_directives.json.
    """
    try:
        from app.services.constraint_context_service import ConstraintContextService
        cohorts = ConstraintContextService.get_combined_cohorts()
        if cohorts:
            return cohorts
    except Exception:
        pass
    return OFFICIAL_COMBINED_COHORT_DIRECTIVES


def get_official_combined_groups() -> List[Dict[str, Any]]:
    """
    Transforms the official combined cohort directives into solver-ready combined_groups.
    Each group specifies:
      - section_ids: [primary_sec, secondary_sec_1, ...]
      - subject_ids: [sub_code, ...]
      - room_id: designated_room (canonicalized)
    """
    from solver.constraints import ConstraintRules
    groups = []
    directives = get_official_combined_cohort_directives()
    for d in directives:
        sec_ids = [d["primary_section"]] + list(d.get("secondary_sections", []))
        raw_room = d.get("designated_room")
        canon_room = ConstraintRules.canonical_room_code(raw_room) if raw_room else None
        sub_code = d.get("subject_code", "")
        sub_name = d.get("subject_name", "")
        groups.append({
            "group_id": d["id"],
            "section_ids": sec_ids,
            "subject_ids": [sub_code, sub_name] if sub_name else [sub_code],
            "room_id": canon_room,
            "capacity_needed": d.get("room_capacity_needed", 72),
        })
    return groups


def get_section_anchor_room(section_name: str) -> Optional[str]:
    """
    Returns the designated primary anchor classroom for a section.
    Checks dynamic PostgreSQL Section records first, then standard aliases.
    """
    if not section_name:
        return None
    sec_norm = section_name.strip().upper()

    from solver.constraints import ConstraintRules

    # 1. Query dynamic PostgreSQL context
    try:
        from app.services.constraint_context_service import ConstraintContextService
        anchors = ConstraintContextService.get_section_anchor_rooms()
        if sec_norm in anchors:
            return ConstraintRules.canonical_room_code(anchors[sec_norm])
        cleaned = sec_norm.replace(" ", "").replace("_", "-")
        for k, v in anchors.items():
            if k.replace(" ", "").replace("_", "-") == cleaned:
                return ConstraintRules.canonical_room_code(v)
    except Exception:
        pass

    # 2. Fallback to default catalog
    if sec_norm in SECTION_ANCHOR_ROOMS:
        return ConstraintRules.canonical_room_code(SECTION_ANCHOR_ROOMS[sec_norm])

    # Try tokenized match (e.g. "II AIML - A" -> "II AIML-A")
    cleaned = sec_norm.replace(" ", "").replace("_", "-")
    for k, v in SECTION_ANCHOR_ROOMS.items():
        if k.replace(" ", "").replace("_", "-") == cleaned:
            return ConstraintRules.canonical_room_code(v)
    return None
