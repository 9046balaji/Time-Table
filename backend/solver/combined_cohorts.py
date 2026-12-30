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
import re
from typing import List, Dict, Any, Optional, Set, Tuple

logger = logging.getLogger(__name__)

from solver.seed_loader import (
    load_combined_cohort_directives_seed,
    load_section_anchor_rooms_seed,
)

# Dynamically loaded default fallback registries
OFFICIAL_COMBINED_COHORT_DIRECTIVES: List[Dict[str, Any]] = load_combined_cohort_directives_seed()
SECTION_ANCHOR_ROOMS: Dict[str, str] = load_section_anchor_rooms_seed()

_DEFAULT_SECTION_ANCHOR_ROOMS: Dict[str, str] = SECTION_ANCHOR_ROOMS
_DEFAULT_COMBINED_COHORTS: List[Dict[str, Any]] = OFFICIAL_COMBINED_COHORT_DIRECTIVES

# Legacy VFSTR subject synonyms are strictly opt-in (ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES=true)
# so unrelated institutions reusing codes such as 22CS201 or 22ST203 never inherit them.
LEGACY_VFSTR_SUBJECT_SYNONYMS: Dict[str, Set[str]] = {
    "MATHIV": {"PROBABILITYANDSTATISTICS", "22ST203", "PS", "MATHIV", "MATHSIV", "MATHEMATICSIV"},
    "PROBABILITYANDSTATISTICS": {"PROBABILITYANDSTATISTICS", "22ST203", "PS", "MATHIV", "MATHSIV", "MATHEMATICSIV"},
    "22ST203": {"PROBABILITYANDSTATISTICS", "22ST203", "PS", "MATHIV", "MATHSIV", "MATHEMATICSIV"},
    "PS": {"PROBABILITYANDSTATISTICS", "22ST203", "PS", "MATHIV", "MATHSIV", "MATHEMATICSIV"},
    "DATASTRUCTURESUSINGPYTHON": {"DATASTRUCTURESUSINGPYTHON", "22TP202", "DS", "PYTHONDS"},
    "22TP202": {"DATASTRUCTURESUSINGPYTHON", "22TP202", "DS", "PYTHONDS"},
    "DATABASEMANAGEMENTSYSTEMS": {"DATABASEMANAGEMENTSYSTEMS", "22CS201", "DBMS"},
    "22CS201": {"DATABASEMANAGEMENTSYSTEMS", "22CS201", "DBMS"},
    "OBJECTORIENTEDPROGRAMMINGTHROUGHJAVA": {"OBJECTORIENTEDPROGRAMMINGTHROUGHJAVA", "22CS203", "JAVA", "OOPS"},
    "22CS203": {"OBJECTORIENTEDPROGRAMMINGTHROUGHJAVA", "22CS203", "JAVA", "OOPS"},
}
SUBJECT_SYNONYMS: Dict[str, Set[str]] = {}


def _subject_synonyms_for(clean_key: str, *, allow_legacy_aliases: Optional[bool] = None) -> Set[str]:
    if not clean_key:
        return set()
    use_legacy = (
        bool(allow_legacy_aliases)
        if allow_legacy_aliases is not None
        else (os.getenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false").strip().lower() == "true")
    )
    if use_legacy:
        return LEGACY_VFSTR_SUBJECT_SYNONYMS.get(clean_key, {clean_key})
    return SUBJECT_SYNONYMS.get(clean_key, {clean_key})


def _clean_alnum(val: Any) -> str:
    if not val:
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(val).upper())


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
      - subject_ids: directive subject code and title only
      - room_id: designated_room (canonicalized)
    """
    try:
        from solver.constraints import ConstraintRules
    except ImportError:
        from backend.solver.constraints import ConstraintRules
    groups = []
    directives = get_official_combined_cohort_directives()
    for d in directives:
        if d.get("section_ids"):
            sec_ids = list(d["section_ids"])
        elif d.get("primary_section"):
            sec_ids = [d["primary_section"]] + list(d.get("secondary_sections", []))
        else:
            continue
        raw_room = d.get("designated_room")
        canon_room = ConstraintRules.canonical_room_code(raw_room) if raw_room else None
        sub_code = d.get("subject_code", "")
        sub_name = d.get("subject_name", "")

        gid = d.get("id") or ""
        all_sub_ids = [sub_code]
        if sub_name:
            all_sub_ids.append(sub_name)

        groups.append({
            "group_id": gid,
            "section_ids": sec_ids,
            "subject_ids": all_sub_ids,
            "room_id": canon_room,
            "capacity_needed": d.get("room_capacity_needed", 72),
        })
    return groups


def is_authorized_combined_cohort(
    section_a: str,
    section_b: str,
    subject_a: str = "",
    subject_b: str = "",
    room: Optional[str] = None
) -> bool:
    """
    Checks if section_a and section_b form an officially authorized combined cohort
    for the given subject(s) and optional room.

    Returns True ONLY if both sections belong to the same official combined cohort group,
    and their course subjects match the group's designated subject directive.
    """
    if not section_a or not section_b:
        return False

    try:
        from solver.constraints import ConstraintRules
    except ImportError:
        from backend.solver.constraints import ConstraintRules

    norm_a = _clean_alnum(section_a)
    norm_b = _clean_alnum(section_b)
    if norm_a == norm_b:
        return True  # Same section is not a cross-section collision

    canon_room = ConstraintRules.canonical_room_code(room) if room else None
    if canon_room in ConstraintRules.IGNORED_ROOM_CODES or (canon_room and "VIRTUAL" in canon_room.upper()):
        return True  # Virtual spaces (e.g. VIRTUAL_LIBRARY) are not physical rooms

    clean_a = _clean_alnum(
        ConstraintRules.normalize_string(subject_a)
        .replace("(P)", "")
        .replace("(T)", "")
        .replace("(L)", "")
        .strip()
    )
    clean_b = _clean_alnum(
        ConstraintRules.normalize_string(subject_b)
        .replace("(P)", "")
        .replace("(T)", "")
        .replace("(L)", "")
        .strip()
    )

    # Expand clean_a and clean_b using explicit opt-in synonyms only.
    syns_a = _subject_synonyms_for(clean_a)
    syns_b = _subject_synonyms_for(clean_b)
    if not clean_a or not clean_b:
        return False  # Membership alone cannot authorize an unknown course.

    groups = get_official_combined_groups()
    for g in groups:
        g_secs = {_clean_alnum(s) for s in g.get("section_ids", [])}
        if norm_a in g_secs and norm_b in g_secs:
            # A named physical room can only be exempted at the directive's
            # designated room. Membership/course parity alone is insufficient.
            group_room = ConstraintRules.canonical_room_code(g.get("room_id")) if g.get("room_id") else None
            if canon_room and (not group_room or canon_room != group_room):
                continue
            g_subs = {
                _clean_alnum(
                    ConstraintRules.normalize_string(s)
                    .replace("(P)", "")
                    .replace("(T)", "")
                    .replace("(L)", "")
                    .strip()
                )
                for s in g.get("subject_ids", [])
            }
            sub_matches = True
            if clean_a:
                matched_a = bool(syns_a & g_subs)
                if not matched_a:
                    sub_matches = False
            if clean_b:
                matched_b = bool(syns_b & g_subs)
                if not matched_b:
                    sub_matches = False

            if sub_matches:
                return True
    return False


from functools import lru_cache

_RE_ANCHOR_SEP = re.compile(r"[\s_-]+")


@lru_cache(maxsize=4096)
def _anchor_norm(s: str) -> str:
    return _RE_ANCHOR_SEP.sub("-", s.strip().upper()).strip("-")


_SECTION_ANCHOR_ROOMS_NORM: Dict[str, str] = {
    _anchor_norm(k): v for k, v in SECTION_ANCHOR_ROOMS.items()
} if "SECTION_ANCHOR_ROOMS" in globals() else {}


def get_section_anchor_room(section_name: str) -> Optional[str]:
    """
    Returns the designated primary anchor classroom for a section.
    Checks dynamic PostgreSQL Section records first, then standard aliases.
    """
    if not section_name:
        return None
    sec_norm = section_name.strip().upper()

    try:
        from solver.constraints import ConstraintRules
    except ImportError:
        from backend.solver.constraints import ConstraintRules

    # 1. Query dynamic PostgreSQL context (only iterate if non-empty)
    cleaned = None
    try:
        from app.services.constraint_context_service import ConstraintContextService
        anchors = ConstraintContextService.get_section_anchor_rooms()
        if anchors:
            if sec_norm in anchors:
                return ConstraintRules.canonical_room_code(anchors[sec_norm])
            cleaned = _anchor_norm(sec_norm)
            for k, v in anchors.items():
                if _anchor_norm(k) == cleaned:
                    return ConstraintRules.canonical_room_code(v)
    except Exception:
        pass

    # 2. Fallback to default catalog using O(1) normalized dict lookup
    if not SECTION_ANCHOR_ROOMS:
        return None
    if sec_norm in SECTION_ANCHOR_ROOMS:
        return ConstraintRules.canonical_room_code(SECTION_ANCHOR_ROOMS[sec_norm])
    if cleaned is None:
        cleaned = _anchor_norm(sec_norm)
    matched = _SECTION_ANCHOR_ROOMS_NORM.get(cleaned)
    if matched is not None:
        return ConstraintRules.canonical_room_code(matched)
    for k, v in SECTION_ANCHOR_ROOMS.items():
        if _anchor_norm(k) == cleaned:
            return ConstraintRules.canonical_room_code(v)
    return None
