import re
import os
import json
import math
from typing import List, Dict, Any, Tuple, Set, Optional
from functools import lru_cache

from solver.seed_loader import (
    load_json_seed,
    load_physical_venues_seed,
    load_leadership_faculty_seed,
    load_lab_only_faculty_seed,
    load_curriculum_policies_seed,
    load_master_subject_catalog_seed,
)

_ENABLE_LEGACY_ROOM_SEEDS = os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true"
_ENABLE_LEGACY_SUBJECT_SEEDS = os.getenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false").strip().lower() == "true"

_PHYSICAL_VENUES_SEED = load_physical_venues_seed() if _ENABLE_LEGACY_ROOM_SEEDS else {}

_DYNAMIC_ROOM_ALIASES: Dict[str, str] = {}
_DEFAULT_CLASSROOM_SET: Set[str] = set()
_DEFAULT_LAB_SET: Set[str] = set()
_DEFAULT_DEDICATED_LAB_SET: Set[str] = set()
_DYNAMIC_RESERVED_ROOMS: Set[str] = set()

_DYNAMIC_U_BLOCK_ROOMS: Set[str] = set()
_DYNAMIC_H_BLOCK_ROOMS: Set[str] = set()
_DYNAMIC_A_BLOCK_ROOMS: Set[str] = set()

for _vk, _vdata in _PHYSICAL_VENUES_SEED.items():
    _code = str(_vdata.get("code") or _vk).strip()
    _mods = set(_vdata.get("allowed_modalities", []))
    _rtype = str(_vdata.get("room_type", "")).lower()

    if "L" in _mods or "classroom" in _rtype or _code.isdigit():
        _DEFAULT_CLASSROOM_SET.add(_code)
    if "P" in _mods or "lab" in _rtype or "project" in _rtype:
        _DEFAULT_LAB_SET.add(_code)
    if ("P" in _mods and "L" not in _mods) or "virtual" in _rtype:
        _DEFAULT_DEDICATED_LAB_SET.add(_code)
    if _vdata.get("is_reserved") or _vdata.get("is_available") is False:
        _DYNAMIC_RESERVED_ROOMS.add(_code)
        _DYNAMIC_RESERVED_ROOMS.add(_code.upper())
        for _a in _vdata.get("aliases", []):
            _DYNAMIC_RESERVED_ROOMS.add(_a.strip())
            _DYNAMIC_RESERVED_ROOMS.add(_a.strip().upper())

    _DYNAMIC_ROOM_ALIASES[_code.upper()] = _code
    for _a in _vdata.get("aliases", []):
        _DYNAMIC_ROOM_ALIASES[_a.upper().strip()] = _code

    _blk_raw = str(_vdata.get("block") or _vdata.get("building") or "NB").upper()
    if "H-BLOCK" in _blk_raw or "DIVISIONAL" in _blk_raw or _code.startswith("21"):
        _DYNAMIC_H_BLOCK_ROOMS.add(_code)
        for _a in _vdata.get("aliases", []):
            _DYNAMIC_H_BLOCK_ROOMS.add(_a.strip())
    elif "A-BLOCK" in _blk_raw or "/AL/IL" in _code:
        _DYNAMIC_A_BLOCK_ROOMS.add(_code)
        for _a in _vdata.get("aliases", []):
            _DYNAMIC_A_BLOCK_ROOMS.add(_a.strip())
    else:
        _DYNAMIC_U_BLOCK_ROOMS.add(_code)
        for _a in _vdata.get("aliases", []):
            _DYNAMIC_U_BLOCK_ROOMS.add(_a.strip())

_LEADERSHIP_SEED = load_leadership_faculty_seed() if _ENABLE_LEGACY_ROOM_SEEDS else []
_DYNAMIC_LEADERSHIP_NAMES: Set[str] = set()
for _lead in _LEADERSHIP_SEED:
    _lead_name = _lead.get("name", "").strip().upper()
    if _lead_name:
        _DYNAMIC_LEADERSHIP_NAMES.add(_lead_name)
    for _a in _lead.get("aliases", []):
        _DYNAMIC_LEADERSHIP_NAMES.add(_a.strip().upper())

_LAB_ONLY_SEED = load_lab_only_faculty_seed() if _ENABLE_LEGACY_ROOM_SEEDS else []
_DYNAMIC_LAB_ONLY_NAMES: Set[str] = set()
for _fac in _LAB_ONLY_SEED:
    _fn = _fac.get("name", "").strip().upper()
    if _fn:
        _DYNAMIC_LAB_ONLY_NAMES.add(_fn)
    for _a in _fac.get("aliases", []):
        _DYNAMIC_LAB_ONLY_NAMES.add(_a.strip().upper())

_POLICIES_SEED = load_curriculum_policies_seed() if _ENABLE_LEGACY_SUBJECT_SEEDS else {}
_DYNAMIC_3RD_YEAR_LIB_EXCEPTIONS = set(_POLICIES_SEED.get("third_year_library_whitelist", []))

_SUBJECT_CATALOG_SEED = load_master_subject_catalog_seed() if _ENABLE_LEGACY_SUBJECT_SEEDS else []
_DYNAMIC_GPU_PRIORITY_SUBJECTS: Set[str] = set()
_DYNAMIC_LAB_SUBJECTS: Set[str] = {
    "LAB", "PRACTICAL", "WORKSHOP", "PROJECT", "SEMINAR", "INTERNSHIP",
}
if _ENABLE_LEGACY_SUBJECT_SEEDS:
    _DYNAMIC_LAB_SUBJECTS.update({
        "DAA(P)", "OS(P)", "DBMS(P)", "CN(P)", "AI(P)", "ML(P)", "WT(P)",
        "PYTHON(P)", "JAVA(P)", "CPP(P)", "C(P)", "DSA(P)", "FED(P)", "CLOUD(P)",
    })

for _s in _SUBJECT_CATALOG_SEED:
    _code = _s.get("code", "").strip().upper()
    if _s.get("gpu_required"):
        _DYNAMIC_GPU_PRIORITY_SUBJECTS.add(_code)
        for _a in _s.get("title_aliases", []):
            _DYNAMIC_GPU_PRIORITY_SUBJECTS.add(_a.strip().upper())
    if _s.get("is_lab") or _s.get("practical_hours", 0) > 0 or _s.get("has_lab"):
        _DYNAMIC_LAB_SUBJECTS.add(_code)
        for _a in _s.get("title_aliases", []):
            _DYNAMIC_LAB_SUBJECTS.add(_a.strip().upper())


class ConstraintRules:
    """
    Centralized validation rules and constraint helper logic for VFSTR Timetable Scheduler.
    Implements validation logic for Hard Constraints (HC-01 to HC-13) and Soft Constraints (SC-01 to SC-10).
    """

    LAB_ROOM_TYPES: Set[str] = {"computer_lab", "gpu_lab", "lab", "project_lab"}
    CLASSROOM_TYPES: Set[str] = {"classroom", "seminar_hall", "lecture_hall"}
    GPU_LAB_TYPES: Set[str] = {"gpu_lab"}

    LAB_SUBJECTS: Set[str] = _DYNAMIC_LAB_SUBJECTS

    # Dynamic classroom and laboratory venue registries
    _DEFAULT_CLASSROOM_ROOMS: Set[str] = _DEFAULT_CLASSROOM_SET
    CLASSROOM_ROOMS: Set[str] = _DEFAULT_CLASSROOM_ROOMS
    NBLOCK_NUMBERED_ROOMS: Set[str] = _DEFAULT_CLASSROOM_ROOMS

    _DEFAULT_LAB_ROOMS: Set[str] = _DEFAULT_LAB_SET
    LAB_ROOMS: Set[str] = _DEFAULT_LAB_ROOMS
    PRACTICAL_ELIGIBLE_ROOMS: Set[str] = _DEFAULT_LAB_SET

    DEDICATED_LAB_ONLY_ROOMS: Set[str] = _DEFAULT_DEDICATED_LAB_SET

    # Never pre-populate global reserved rooms from VFSTR's seed file; each institution
    # supplies its own reserved rooms dynamically via DB/policy or reserved_rooms kwarg.
    RESERVED_ROOM_CODES: Set[str] = set()

    @classmethod
    def canonical_room_code(cls, room_code: Optional[str], *, allow_legacy_prefixes: Optional[bool] = None) -> str:
        """
        Authoritative Canonicalizer for all room references.

        Preserves exact normalized room identifiers (e.g., `NB219` stays `NB219`,
        distinct from `219`) unless either:
        - `allow_legacy_prefixes=True` is explicitly passed, OR
        - `ENABLE_LEGACY_VFSTR_ROOM_ALIASES=true` is enabled for a legacy institution, OR
        - an explicit DB/context room alias matches the identifier.
        """
        if room_code is None or room_code == "":
            return ""
        import os as _os
        norm = cls.normalize_string(room_code)
        use_legacy_prefixes = (
            allow_legacy_prefixes
            if allow_legacy_prefixes is not None
            else (_os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true")
        )
        if not use_legacy_prefixes:
            try:
                from app.services.constraint_context_service import ConstraintContextService
                db_aliases = ConstraintContextService.get_room_aliases()
                if db_aliases and norm in db_aliases:
                    return db_aliases[norm]
            except Exception:
                pass
            return norm

        clean = re.sub(r'^(NB|ROOM|HALL|LH)[-_ ]*', '', norm).strip()

        # Hyphen normalization for sub-rooms (514A -> 514-A) and wing codes (AFTF12 -> AFTF-12)
        sub_match = re.match(r'^(\d{3})([A-Z])$', clean)
        if sub_match:
            clean = f"{sub_match.group(1)}-{sub_match.group(2)}"
        else:
            wing_match = re.match(r'^([A-Z]{2,5})(\d+[A-Z]?)$', clean)
            if wing_match and wing_match.group(1) not in {"CS", "DS", "AI"}:
                clean = f"{wing_match.group(1)}-{wing_match.group(2)}"

        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_aliases = ConstraintContextService.get_room_aliases()
            if db_aliases:
                if clean in db_aliases:
                    return db_aliases[clean]
                if norm in db_aliases:
                    return db_aliases[norm]
        except Exception:
            pass

        # Authoritative alias lookup dynamically backed by physical_venues.json and DB
        if clean in _DYNAMIC_ROOM_ALIASES:
            return _DYNAMIC_ROOM_ALIASES[clean]
        if norm in _DYNAMIC_ROOM_ALIASES:
            return _DYNAMIC_ROOM_ALIASES[norm]
        return clean

    @classmethod
    def is_room_available(
        cls,
        room_code: Optional[str],
        *,
        reserved_rooms: Optional[Set[str]] = None,
    ) -> bool:
        """Check if room is available for scheduling against institution-scoped reservations."""
        if room_code is None or room_code == "":
            return True
        active_reserved = cls.RESERVED_ROOM_CODES if reserved_rooms is None else reserved_rooms
        norm = cls.normalize_string(room_code)
        canon = cls.canonical_room_code(room_code)
        raw = str(room_code).strip().upper()
        if (
            canon in active_reserved
            or norm in active_reserved
            or raw in active_reserved
            or room_code in active_reserved
        ):
            return False
        return True

    @classmethod
    def is_practical_eligible_room(cls, room_code: Optional[str]) -> bool:
        """Determines if a room can host practical/lab sessions based on empirical ground truth."""
        if not room_code:
            return False
        canon = cls.canonical_room_code(room_code)
        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_labs = ConstraintContextService.get_lab_rooms()
            if db_labs:
                return canon in db_labs or any(cls.canonical_room_code(r) == canon for r in db_labs)
        except Exception:
            pass
        if os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true":
            return canon in cls.DEDICATED_LAB_ONLY_ROOMS or any(k in room_code.upper() for k in ["AFTF", "AFF", "NBL", "LAB", "604", "605", "606", "611", "612", "615", "616", "617"])
        return "LAB" in room_code.upper()

    @classmethod
    def is_dedicated_lab_only_room(cls, room_code: Optional[str], room_type: Optional[str] = None) -> bool:
        """Dual-use rooms: All physical rooms can act as both labs and classrooms."""
        if not room_code:
            return False
        rtype = (room_type or "").lower().strip()
        if rtype in ("virtual_room", "external") or "VIRTUAL" in room_code.upper():
            return True
        return False

    @classmethod
    def is_saturday_period_8_blocked(cls, day: str, period: int) -> bool:
        """Compatibility shim: Saturday P8 is controlled by approved SAT_P8 policy."""
        return False

    @classmethod
    def get_classroom_rooms(cls) -> Set[str]:
        """Fetches classroom room codes from PostgreSQL context or fallback catalog."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_classrooms = ConstraintContextService.get_classroom_rooms()
            if db_classrooms:
                return db_classrooms
        except Exception:
            pass
        return cls._DEFAULT_CLASSROOM_ROOMS

    @classmethod
    def get_lab_rooms(cls) -> Set[str]:
        """Fetches lab room codes from PostgreSQL context or fallback catalog."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_labs = ConstraintContextService.get_lab_rooms()
            if db_labs:
                return db_labs
        except Exception:
            pass
        return cls._DEFAULT_LAB_ROOMS

    @classmethod
    def get_gpu_lab_rooms(cls) -> Set[str]:
        """Fetches GPU-capable lab room codes from PostgreSQL context or fallback catalog."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_gpu_labs = ConstraintContextService.get_gpu_lab_rooms()
            if db_gpu_labs:
                return db_gpu_labs
        except Exception:
            pass
        import os as _os
        if _os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true":
            return {
                "AFTF-12", "AFTF-13", "AFTF-14", "AFTF12", "AFTF13", "AFTF14",
                "AFTF-7E", "AFTF7E", "AFTF-07E", "AFF-09", "AFF09", "AFF-9", "AFF-10", "AFF10"
            }
        return set()

    @classmethod
    def get_constraint_weight(cls, code: str, default: int = 1000) -> int:
        """Fetches dynamic constraint weight from PostgreSQL context or fallback."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_constraint_weight(code, default)
        except Exception:
            return default

    @classmethod
    def is_self_directed_subject(cls, sub_type: Any, sub_code: Any, sub_name: Any = "") -> bool:
        """Only library and SL/SL-EL are exempt from ordinary class resources."""
        from solver.activity_classification import is_self_directed_activity

        return is_self_directed_activity(sub_type, sub_code)

    @classmethod
    def get_constraint_parameters(cls, constraint_code: str) -> Dict[str, Any]:
        """Fetches dynamic parameters for a constraint code from PostgreSQL context or empty dict."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_constraint_parameters(constraint_code)
        except Exception:
            return {}

    @classmethod
    def is_constraint_active(cls, code: str, default: bool = True) -> bool:
        """Checks if a constraint is active in the PostgreSQL database with fallback."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.is_constraint_active(code, default)
        except Exception:
            return default

    @classmethod
    def get_year_daily_caps(cls) -> Dict[str, int]:
        """Fetches dynamic year-level daily teaching caps from PostgreSQL or defaults."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_year_daily_caps()
        except Exception:
            return {"II": 6, "III": 8, "IV": 7}

    @classmethod
    def get_faculty_daily_cap(cls) -> int:
        """Fetches dynamic faculty daily teaching cap from PostgreSQL or default 5."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_faculty_daily_cap()
        except Exception:
            return 5

    @classmethod
    def get_faculty_fatigue_threshold(cls) -> int:
        """Fetches dynamic faculty daily fatigue threshold from PostgreSQL or default 4."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_faculty_fatigue_threshold()
        except Exception:
            return 4

    @classmethod
    def get_minors_honors_config(cls) -> Dict[str, Any]:
        """Fetches allowed Minors/Honors slots from PostgreSQL or defaults."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_minors_honors_config()
        except Exception:
            return {"days": ["WED", "THU"], "periods": [7, 8]}

    @classmethod
    def get_slel_config(cls) -> Dict[str, Any]:
        """Fetches 4th year SL/EL slot boundaries from PostgreSQL or defaults."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_slel_config()
        except Exception:
            return {"periods": [1, 2], "sat_periods": [6, 7, 8]}

    @classmethod
    def get_ghost_booking_config(cls) -> Dict[str, Any]:
        """Fetches ghost booking telemetry thresholds from PostgreSQL or defaults."""
        try:
            from app.services.constraint_context_service import ConstraintContextService
            return ConstraintContextService.get_ghost_booking_config()
        except Exception:
            return {"headcount_threshold": 5, "elapsed_minutes_threshold": 10.0, "confidence_gate": 0.92}

    # Special slots that cannot have normal subject classes
    BLOCKED_SLOT_TIMES: Set[str] = {
        "09:55-10:10", "12:40-13:40", "09:55-10:10 AM", "12:40-01:40 PM"
    }
    
    # Room codes to ignore during room clash detection (non-physical / global / virtual slots)
    IGNORED_ROOM_CODES: Set[str] = {
        "", "NONE", "LIBRARY", "BREAK", "LUNCH", "SL/EL", "MINORS/HONORS",
        "MINOR/HONOR", "MINORS", "HONORS", "N/A", "NA", "-", "ONLINE",
        "VIRTUAL_LIBRARY", "VIRTUAL_ROOM", "VIRTUAL"
    }


    # Faculty names to ignore in faculty conflict audits (unassigned / generic / virtual placeholders)
    IGNORED_FACULTY_NAMES: Set[str] = {
        "", "NONE", "N/A", "NA", "-", "TBD", "UNASSIGNED", "TBA", "FACULTY"
    }

    # Faculty workload limits (hours per week) based on rank and designation
    # Ground Truth Baseline: Rule W1 from Timetable_Rules_Complete_v2.xlsx & New_Findings_Report.xlsx
    FACULTY_RANK_RANGES: Dict[str, Tuple[int, int]] = {
        "Dean": (4, 6),
        "Associate Dean": (4, 6),
        "Head of Department": (8, 10),
        "HOD": (8, 10),
        "Associate Professor Academic Lead": (12, 14),
        "Academic Lead": (12, 14),
        "Professor": (12, 14),
        "Associate Professor": (12, 14),
        "CAP": (12, 14),
        "Assistant Professor Senior": (14, 18),
        "Senior Assistant Professor": (14, 18),
        "Assistant Professor": (16, 18),
        "Contract Faculty": (16, 18),
        "Teaching Associate": (16, 18),
        "ERA": (6, 8),
        "Programmer / TA": (18, 20),
        "Teaching Assistant": (0, 20),
        "Default": (14, 16),
    }

    FACULTY_RANK_MAX_HOURS: Dict[str, int] = {
        "Dean": 6,
        "Associate Dean": 6,
        "Head of Department": 10,
        "HOD": 10,
        "Associate Professor Academic Lead": 14,
        "Academic Lead": 14,
        "Professor": 14,
        "Associate Professor": 14,
        "CAP": 14,
        "Assistant Professor Senior": 18,
        "Senior Assistant Professor": 18,
        "Assistant Professor": 18,
        "Contract Faculty": 18,
        "Teaching Associate": 18,
        "ERA": 8,
        "Programmer / TA": 20,
        "Programmer": 20,
        "Teaching Assistant": 20,
        "TA": 20,
        "Default": 16,
    }

    BREAK_GUARD_PAIRS: Set[Tuple[int, int]] = {(2, 3), (5, 6)}
    VALID_LAB_START_PERIODS: Set[int] = {1, 3, 4, 6, 7}

    @staticmethod
    @lru_cache(maxsize=2048)
    def normalize_string(val: Optional[Any]) -> str:
        """Fast memoized string normalization for high-frequency constraint checks."""
        if val is None or val == "":
            return ""
        return str(val).strip().upper()

    @classmethod
    def is_lab_subject(cls, subject_code: Optional[str], subject_type: str = "L") -> bool:
        """HC-06 / HC-08: Determine if a subject requires lab infrastructure or consecutive allocation."""
        st_upper = (subject_type or "L").strip().upper()
        if not subject_code:
            return st_upper in ("P", "LAB", "PRACTICAL")

        if st_upper in ("P", "LAB", "PRACTICAL"):
            return True

        code_upper = cls.normalize_string(subject_code)
        has_explicit_lab_marker = (
            "(P)" in code_upper
            or "(P&T)" in code_upper
            or "(T&P)" in code_upper
            or bool(re.search(r"(?:^|[^A-Z0-9])LAB(?:$|[^A-Z0-9])|_LAB\b|\bLAB_", code_upper))
        )
        if has_explicit_lab_marker:
            return True
        if st_upper in ("L", "THEORY", "LECTURE", "T", "TUTORIAL"):
            return False
        return code_upper in cls.LAB_SUBJECTS

    @classmethod
    def is_tutorial_subject(cls, subject_code: Optional[str], subject_type: str = "L") -> bool:
        """Check if subject is a tutorial session."""
        if subject_type.upper() == "T":
            return True
        code_upper = cls.normalize_string(subject_code)
        return "(T)" in code_upper

    @classmethod
    def is_room_compatible(
        cls, subject_type: str, room_type: str, room_code: Optional[str] = None,
        subject_code: Optional[str] = None,
    ) -> bool:
        """HC-06 modality check; T may use a lab only for programming tutorials."""
        r_type = (room_type or "").lower().strip()
        s_type = (subject_type or "").upper().strip()
        code = cls.canonical_room_code(room_code)
        if r_type in {"virtual", "virtual_room", "online", "external"} or code in {
            "VIRTUAL", "VIRTUAL_LIBRARY", "AL/IL", "--",
        }:
            # Synthetic/virtual bookings are handled by their own domain rules.
            return True

        if r_type not in cls.LAB_ROOM_TYPES | cls.CLASSROOM_TYPES:
            # Infer only from an authoritative room registry; unknown physical
            # room types fail closed instead of being treated as classrooms.
            if code in {cls.canonical_room_code(value) for value in cls.get_lab_rooms()}:
                r_type = "computer_lab"
            elif code in {cls.canonical_room_code(value) for value in cls.get_classroom_rooms()}:
                r_type = "classroom"
            else:
                return False

        room_is_lab = r_type in cls.LAB_ROOM_TYPES
        room_is_classroom = r_type in cls.CLASSROOM_TYPES
        is_practical = s_type in ("P", "LAB", "PRACTICAL") or cls.is_lab_subject(subject_code, s_type)
        if is_practical:
            return room_is_lab
        if s_type in ("T", "TUTORIAL") or cls.is_tutorial_subject(subject_code, s_type):
            return room_is_classroom or (
                room_is_lab and bool(subject_code) and cls.is_programming_tutorial(subject_code)
            )
        if s_type in ("L", "THEORY", "LECTURE", "IDP", "OE", "MINORS", "HONORS", "M_H", "COUNSELLING", "CRT", "QALR", "IIC", "ADVISORY"):
            return room_is_classroom
        return False

    @classmethod
    def is_break_slot(cls, period: int, slot_label: str = "") -> bool:
        """HC-07: Break/Lunch Block Protection validation."""
        if not cls.is_constraint_active("HC-07", default=True):
            return False
        label_norm = cls.normalize_string(slot_label)
        if label_norm in ("BREAK", "LUNCH"):
            return True
        return False

    @classmethod
    def normalize_faculty_rank(cls, rank: Optional[str]) -> str:
        """Normalizes free-text or abbreviation faculty designations into canonical rank names."""
        if not rank:
            return "Default"
        r = rank.strip().upper()
        if any(k in r for k in ("DEAN", "ASSOCIATE DEAN", "ASSOC DEAN")):
            return "Associate Dean" if ("ASSOC" in r) else "Dean"
        if any(k in r for k in ("HOD", "HEAD OF THE DEPARTMENT", "HEAD OF DEPARTMENT")):
            return "Head of Department"
        if "ERA" in r:
            return "ERA"
        if "CAP" in r:
            return "CAP"
        if "ACADEMIC LEAD" in r or "LEAD" in r:
            return "Associate Professor Academic Lead"
        if any(k in r for k in ("PROGRAMMER", "PROG/TA", "PROG / TA")):
            return "Programmer / TA"
        if "TEACHING ASSOCIATE" in r:
            return "Teaching Associate"
        if "TEACHING ASSISTANT" in r or r == "TA":
            return "Teaching Assistant"
        if "CONTRACT" in r:
            return "Contract Faculty"
        if ("SENIOR" in r or "SR" in r) and ("ASST" in r or "ASSISTANT" in r or "PROF" in r):
            return "Assistant Professor Senior"
        if "ASSOC" in r:
            return "Associate Professor"
        if "ASST" in r or "ASSISTANT" in r:
            return "Assistant Professor"
        if "PROF" in r:
            return "Professor"
        return rank.strip()

    @classmethod
    def get_max_faculty_hours(cls, rank: Optional[str]) -> int:
        """HC-11 / Rule W1: Faculty Workload Limit by Rank and Designation."""
        if not rank:
            return cls.FACULTY_RANK_MAX_HOURS["Default"]
        canonical_rank = cls.normalize_faculty_rank(rank)
        return cls.FACULTY_RANK_MAX_HOURS.get(canonical_rank, cls.FACULTY_RANK_MAX_HOURS.get(rank.strip(), cls.FACULTY_RANK_MAX_HOURS["Default"]))

    @classmethod
    def get_faculty_workload_range(cls, rank: Optional[str]) -> Tuple[int, int]:
        """Rule W1: Returns (min_hours, max_hours) teaching workload expectation for rank."""
        if not rank:
            return cls.FACULTY_RANK_RANGES["Default"]
        canonical_rank = cls.normalize_faculty_rank(rank)
        return cls.FACULTY_RANK_RANGES.get(canonical_rank, cls.FACULTY_RANK_RANGES.get(rank.strip(), cls.FACULTY_RANK_RANGES["Default"]))

    @classmethod
    def parse_prescribed_workload(cls, val: Any) -> Dict[str, Any]:
        """
        Parses prescribed workload from Excel cells.
        Handles numeric, range string ('16-18', '8-10'), Excel date-corrupted strings ('2026-08-10' -> '8-10'),
        and non-numeric text comments ('Only CS Spl. courses').
        """
        if val is None or val == "":
            return {"min_hours": 0, "max_hours": 16, "is_numeric": False, "raw": "", "is_comment": False}
        
        if isinstance(val, (int, float)):
            v = round(val)
            return {"min_hours": v, "max_hours": v, "is_numeric": True, "raw": str(val), "is_comment": False}
        
        s = str(val).strip()
        
        # Check for Excel date corruption e.g. "2026-08-10" or "2026-10-08" or "2026-04-06"
        date_match = re.match(r'^(\d{4})-(\d{1,2})-(\d{1,2})', s)
        if date_match:
            p1, p2 = int(date_match.group(2)), int(date_match.group(3))
            lo, hi = min(p1, p2), max(p1, p2)
            if 2 <= lo <= 20 and 4 <= hi <= 26:
                return {"min_hours": lo, "max_hours": hi, "is_numeric": True, "raw": s, "is_comment": False, "date_repaired": True}

        # Check for standard range string e.g. "16-18", "8-10", "12-14", "16 - 18"
        range_match = re.match(r'^(\d{1,2})\s*[-–—]\s*(\d{1,2})$', s)
        if range_match:
            lo, hi = int(range_match.group(1)), int(range_match.group(2))
            return {"min_hours": min(lo, hi), "max_hours": max(lo, hi), "is_numeric": True, "raw": s, "is_comment": False}
        
        if s.isdigit():
            v = int(s)
            return {"min_hours": v, "max_hours": v, "is_numeric": True, "raw": s, "is_comment": False}
        
        return {"min_hours": 0, "max_hours": 20, "is_numeric": False, "raw": s, "is_comment": True}

    @classmethod
    def derive_break_guard_pairs(cls, time_slots: Optional[List[Dict[str, Any]]] = None) -> Set[Tuple[int, int]]:
        """Derive contiguous period pairs separated by breaks from tenant time_slots."""
        if not time_slots:
            return set(cls.BREAK_GUARD_PAIRS)
        from backend.solver.dynamic_constraint_compiler import TimeGridTopology
        return TimeGridTopology.from_time_slots(time_slots).break_guard_pairs

    @classmethod
    def derive_valid_lab_start_periods(
        cls, time_slots: Optional[List[Dict[str, Any]]] = None, span: int = 2
    ) -> Set[int]:
        """Derive valid continuous lab start periods dynamically from tenant time_slots."""
        if not time_slots:
            return set(cls.VALID_LAB_START_PERIODS)
        from backend.solver.dynamic_constraint_compiler import TimeGridTopology
        return TimeGridTopology.from_time_slots(time_slots).valid_lab_starts_union(span=span)

    @classmethod
    def is_valid_lab_pair(
        cls,
        p1: int,
        p2: int,
        day: str = "MON",
        time_slots: Optional[List[Dict[str, Any]]] = None,
    ) -> bool:
        """HC-08: Lab Consecutiveness & Break Guard validation."""
        if not cls.is_constraint_active("HC-08", default=True):
            return True
        if time_slots:
            from backend.solver.dynamic_constraint_compiler import TimeGridTopology
            return p2 == p1 + 1 and TimeGridTopology.from_time_slots(time_slots).is_valid_span(day, p1, span=2)
        if (p1, p2) in cls.BREAK_GUARD_PAIRS:
            return False
        return p1 in cls.VALID_LAB_START_PERIODS and p2 == p1 + 1

    @classmethod
    def check_faculty_daily_cap(cls, daily_classes_count: int, max_cap: Optional[int] = None) -> bool:
        """HC-09 / SC-02: Faculty Daily Teaching Cap (default 5 classes/day per teacher)."""
        if not cls.is_constraint_active("SC-02", default=True) and not cls.is_constraint_active("HC-09", default=True):
            return True
        effective_cap = max_cap if max_cap is not None else cls.get_faculty_daily_cap()
        return daily_classes_count <= effective_cap

    @staticmethod
    def check_continuous_teaching_limit(consecutive_periods_count: int, max_consecutive: int = 3) -> bool:
        """HC-10: Max Continuous Teaching Limit (max 3 consecutive periods)."""
        return consecutive_periods_count <= max_consecutive

    @classmethod
    def check_faculty_rank_workload_cap(cls, weekly_hours: int, rank: str = "Assistant Professor") -> bool:
        """HC-11: Faculty Rank Workload Cap Validation."""
        max_h = cls.get_max_faculty_hours(rank)
        return weekly_hours <= max_h

    @classmethod
    def check_minors_honors_slot_protection(
        cls,
        day: str,
        period: int,
        subject_code: Optional[str],
        section_name: Optional[str] = None,
        *,
        scope_mode: Optional[str] = None,
        section_has_minors: Optional[bool] = None,
    ) -> bool:
        """HC-09 slot check; optional enrollment scope is explicit and opt-in.

        The default preserves the legacy/global protection. In
        ``section_enrollment`` mode, Minors/Honors subjects remain restricted
        to the configured window, while ordinary subjects in sections with no
        Minors/Honors enrollment may use those periods.
        """
        if not cls.is_constraint_active("HC-09", default=True):
            return True

        cfg = cls.get_minors_honors_config()
        allowed_days = cfg.get("days", ["WED", "THU"])
        allowed_periods = cfg.get("periods", [7, 8])

        day_norm = cls.normalize_string(day)
        is_minors_slot = (day_norm in allowed_days or any(d in day_norm for d in allowed_days)) and (period in allowed_periods)
        
        code_norm = cls.normalize_string(subject_code)
        is_minors_code = (
            "MINOR" in code_norm
            or "HONOR" in code_norm
            or code_norm.startswith("22MH")
            or code_norm.startswith("MH")  # e.g. "MH201", "MH301"
            or bool(re.search(r"(?:^|[^A-Z0-9])(M_H)(?:$|[^A-Z0-9])", code_norm))
        )

        normalized_scope = (scope_mode or "global").strip().lower()
        if is_minors_slot and not is_minors_code:
            if normalized_scope == "section_enrollment" and section_has_minors is False:
                return True
            return False
        if is_minors_code and not is_minors_slot:
            return False
        return True

    @classmethod
    def is_oe_subject(cls, sub_code: Optional[str] = "", sub_type: Optional[str] = "", name: Optional[str] = "") -> bool:
        """Determines if a subject is an Open Elective (OE)."""
        c = cls.normalize_string(sub_code)
        t = cls.normalize_string(sub_type)
        n = cls.normalize_string(name)
        return (
            c == "OE"
            or c.startswith("OE-")
            or c.startswith("OE_")
            or c.startswith("OE(")
            or "OPEN ELECTIVE" in c
            or c.split() == ["OE"]
            or t == "OE"
            or "OPEN ELECTIVE" in t
            or n == "OE"
            or "OPEN ELECTIVE" in n
        )

    @classmethod
    def is_sl_subject(cls, sub_code: Optional[str] = "", sub_type: Optional[str] = "", name: Optional[str] = "") -> bool:
        """Determines if a subject is Self-Learning (SL / SL/EL / SELF-LEARNING).
        Note: Bare 'LEARNING' is strictly excluded to prevent false matches with 'MACHINE LEARNING' etc. (Fix F3)
        """
        from solver.legacy_compat import is_legacy_subject_aliases_enabled
        c = cls.normalize_string(sub_code)
        t = cls.normalize_string(sub_type)
        n = cls.normalize_string(name)
        legacy_sub = is_legacy_subject_aliases_enabled()
        return (
            c in ("SL", "SL/EL", "SL_EL", "SL-EL")
            or (legacy_sub and c.startswith("22SL"))
            or any(k in c for k in ("SL/EL", "SL_EL", "SELF-LEARNING", "SELF LEARNING"))
            or any(k in t for k in ("SL", "SL/EL", "SL_EL", "SELF_LEARNING", "SELF-LEARNING", "SELF LEARNING"))
            or any(k in n for k in ("SELF LEARNING", "SELF-LEARNING", "SL/EL", "SL_EL"))
        )

    @classmethod
    def is_library_subject(cls, sub_code: Optional[str] = "", sub_type: Optional[str] = "", name: Optional[str] = "") -> bool:
        """Determines if a subject is Library / Library Study Hours (HC-14 / SC-04)."""
        from solver.legacy_compat import is_legacy_subject_aliases_enabled
        c = cls.normalize_string(sub_code)
        t = cls.normalize_string(sub_type)
        n = cls.normalize_string(name)
        legacy_sub = is_legacy_subject_aliases_enabled()
        return (
            c in ("LIB", "LIBRARY")
            or "LIBRARY" in c
            or (legacy_sub and (c == "22LB001" or "22LB" in c))
            or any(k in t for k in ("LIB", "LIBRARY"))
            or "LIBRARY" in n
        )

    @classmethod
    def is_blank_morning_cohort(cls, section_name: Optional[str]) -> bool:
        """
        Rule G9 / Fix F2: Blank morning periods (P1-P2) extend to:
        - 4th-Year UG sections ('IV')
        - All PG sections (M.Tech, M.Sc, MCA)
        - All BS(DS) / B.Sc sections
        Uses tokenized matching to avoid false positives like 'CIVIL-IV' or 'DIV-A'.
        """
        if not section_name:
            return False
        sec = cls.normalize_string(section_name)
        tokens = set(re.sub(r"[-_/.,]", " ", sec).split())
        return (
            "IV" in tokens
            or any(pg in sec for pg in ("MTECH", "M.TECH", "MSC", "M.SC", "MCA", "BS(DS)", "BS-DS"))
            or ("BS" in tokens and "DS" in tokens)
        )

    @classmethod
    def is_named_blank_morning_exception(cls, section_name: Optional[str], day: str, period: int, subject_code: Optional[str] = "") -> bool:
        """
        Rule G8: IV DS Thursday Period 1 has a scheduled class (TSAF) as a confirmed empirical exception.
        """
        if not section_name:
            return False
        sec = cls.normalize_string(section_name)
        tokens = set(re.sub(r"[-_/.,]", " ", sec).split())
        d = cls.normalize_string(day)
        # IV DS Thursday Period 1 is a known scheduled class in ground truth (TSAF only)
        if ("IV" in tokens and "DS" in tokens) and d in ("THU", "THURSDAY") and period == 1:
            if subject_code and "TSAF" in cls.normalize_string(subject_code):
                return True
            return False
        return False

    @classmethod
    def check_oe_sl_not_first_period(
        cls, period: int, subject_code: Optional[str] = "", subject_type: Optional[str] = "", name: Optional[str] = "", is_4th_year: bool = False, section_name: Optional[str] = None, day: str = "MON"
    ) -> bool:
        """Rule: Open Elective (OE) classes must NOT come first (Period 1 banned).
        Library classes must NOT come first (Period 1 banned).
        Self-Learning (SL) classes must NOT come first for Years 1-3 and PG/BS (Period 1 banned).
        In 4th Year, SL/EL is explicitly designated for P1-P2 (HC-10) and is permitted.
        Named exception: IV DS Thursday P1 (TSAF), except where Year-4 HC-10 reserves the period for SL/EL."""
        if period == 1:
            is_senior = is_4th_year or (section_name and cls.is_blank_morning_cohort(section_name))
            if (not is_senior and section_name
                    and cls.is_named_blank_morning_exception(section_name, day, period, subject_code)):
                return True
            if cls.is_oe_subject(subject_code, subject_type, name):
                return False
            if cls.is_library_subject(subject_code, subject_type, name):
                return False
            if not is_4th_year and cls.is_sl_subject(subject_code, subject_type, name):
                return False
        return True

    @classmethod
    def check_4th_year_slel_slot_protection(
        cls, day: str, period: int, subject_code: Optional[str], is_4th_year: bool = False, section_name: Optional[str] = None
    ) -> bool:
        """HC-10: Year-4 SL/EL occupies P1-P2 on each of the six teaching days."""
        is_senior = is_4th_year or (section_name and cls.is_blank_morning_cohort(section_name))
        if not is_senior:
            return True
        if not cls.is_constraint_active("HC-10", default=True):
            return True

        code_norm = cls.normalize_string(subject_code)
        is_slel_code = (
            cls.is_sl_subject(subject_code)
            or code_norm in ("SL", "EL")
        )

        # The Year-4 contract is fixed to the first two periods of every day.
        # Keep the older split window only for other senior blank-morning cohorts.
        if is_4th_year:
            return period in (1, 2) if is_slel_code else period not in (1, 2)

        cfg = cls.get_slel_config()
        base_periods = cfg.get("periods", [1, 2])
        sat_periods = cfg.get("sat_periods", [6, 7, 8])

        if not is_slel_code:
            # HC-10: Regular subjects banned from P1-P2 in senior cohorts (unless explicitly whitelisted)
            if period in base_periods:
                return False
            return True

        day_norm = cls.normalize_string(day)
        is_allowed_period = (period in base_periods) or (
            day_norm in ("SAT", "SATURDAY") and period in sat_periods
        )
        if not is_allowed_period:
            return False
        return True

    @classmethod
    def check_wednesday_counselling_lock(
        cls, day: str, period: int, subject_code: Optional[str], section_has_counselling: bool = True
    ) -> bool:
        """
        HC-15 / Rule S11: Student Mentoring & Counselling slot.
        Counselling is soft and per-section optional (Rule S11).
        Sections without counselling (e.g. II DS-A, PG) are permitted to schedule regular classes.
        """
        if not cls.is_constraint_active("HC-15", default=True):
            return True
        if not section_has_counselling:
            return True
        day_norm = cls.normalize_string(day)
        if day_norm in ("WED", "WEDNESDAY") and period == 5:
            code_norm = cls.normalize_string(subject_code)
            allowed_keywords = ("COUNSEL", "MENTOR", "CRT", "IIC", "ADVISORY", "GUIDANCE", "SL", "LIB")
            if not any(k in code_norm for k in allowed_keywords):
                return False
        return True


    # Campus Building Block Partitioning (SC-09 Locality & Transit Minimization)
    U_BLOCK_ROOMS: Set[str] = _DYNAMIC_U_BLOCK_ROOMS
    H_BLOCK_ROOMS: Set[str] = _DYNAMIC_H_BLOCK_ROOMS
    A_BLOCK_ROOMS: Set[str] = _DYNAMIC_A_BLOCK_ROOMS

    GPU_PRIORITY_SUBJECTS: Set[str] = _DYNAMIC_GPU_PRIORITY_SUBJECTS

    @classmethod
    def get_room_block(cls, room_obj: Any) -> str:
        """Returns the campus building block for a given room code or room dict/model."""
        if not room_obj:
            return "UNKNOWN"
        
        if isinstance(room_obj, dict):
            blk = room_obj.get("block") or room_obj.get("building_block")
            if blk:
                return cls.normalize_string(str(blk))
            room_code = str(room_obj.get("code") or room_obj.get("id") or "")
        elif hasattr(room_obj, "block") and getattr(room_obj, "block"):
            return cls.normalize_string(str(getattr(room_obj, "block")))
        else:
            room_code = str(room_obj)

        r_norm = cls.normalize_string(room_code).replace(" ", "")
        
        # Check campus spatial matrix first
        try:
            from backend.solver.campus_spatial_matrix import get_campus_spatial_matrix
        except ImportError:
            try:
                from solver.campus_spatial_matrix import get_campus_spatial_matrix
            except ImportError:
                get_campus_spatial_matrix = None

        if get_campus_spatial_matrix:
            blk = get_campus_spatial_matrix().get_block(r_norm)
            if blk and blk not in ("UNKNOWN", "VIRTUAL"):
                return blk

        legacy_rooms = os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true"
        if legacy_rooms:
            if "AFTF" in r_norm or "AFF" in r_norm or r_norm.startswith("AF"):
                return "AF"
            if r_norm.startswith("NB") or (len(r_norm) >= 3 and r_norm[0] in "456"):
                return "NB"
            if r_norm in cls.H_BLOCK_ROOMS or "21" in r_norm:
                return "H-BLOCK"
            if r_norm in cls.A_BLOCK_ROOMS or "A-BLOCK" in r_norm:
                return "A-BLOCK"
            if r_norm in cls.U_BLOCK_ROOMS:
                return "U-BLOCK"
        return "UNKNOWN"

    @classmethod
    def calculate_block_transit_score(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Audits SC-07 / SC-09 & Micro-Patterns 9 & 10: Inter-block student and faculty transit.
        
        Decoupled Block Transit (Micro-Pattern 10 / Section 3.1):
        - P5→P6 transit across Lunch (12:40-13:40) has a 60-min buffer and is institutionally compliant.
        - Sprints across a 10-minute break (e.g., P1→P2, P3→P4, P4→P5, P6→P7, P7→P8) are flagged as true sprints.
        """
        slots_by_sec_day: Dict[Tuple[str, str], Dict[int, str]] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            day = str(s.get("day") or "")
            period = int(s.get("period") or 1)
            room = str(s.get("room") or s.get("roomCode") or "")
            if sec and day and room and room not in cls.IGNORED_ROOM_CODES:
                slots_by_sec_day.setdefault((sec, day), {})[period] = room

        cross_block_sprints = 0
        lunch_buffered_transits = 0
        total_transitions = 0
        details = []

        for (sec, day), period_rooms in slots_by_sec_day.items():
            sorted_periods = sorted(period_rooms.keys())
            for i in range(len(sorted_periods) - 1):
                p1 = sorted_periods[i]
                p2 = sorted_periods[i + 1]
                if p2 == p1 + 1:  # Consecutive periods
                    total_transitions += 1
                    b1 = cls.get_room_block(period_rooms[p1])
                    b2 = cls.get_room_block(period_rooms[p2])
                    if b1 != "UNKNOWN" and b2 != "UNKNOWN" and b1 != b2:
                        is_lunch_buffered = (p1 == 5 and p2 == 6)
                        if is_lunch_buffered:
                            lunch_buffered_transits += 1
                        else:
                            cross_block_sprints += 1
                        details.append({
                            "section": sec,
                            "day": day,
                            "from_period": p1,
                            "to_period": p2,
                            "from_room": period_rooms[p1],
                            "to_room": period_rooms[p2],
                            "from_block": b1,
                            "to_block": b2,
                            "is_lunch_buffered": is_lunch_buffered,
                        })

        transit_ratio = round((cross_block_sprints / max(total_transitions, 1)) * 100.0, 1)
        return {
            "total_consecutive_transitions": total_transitions,
            "cross_block_sprints": cross_block_sprints,
            "lunch_buffered_transits": lunch_buffered_transits,
            "cross_block_pct": transit_ratio,
            "is_optimal": cross_block_sprints <= 5,
            "details": details[:15]
        }

    @classmethod
    def calculate_zero_transit_zoning_ratio(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Micro-Pattern 9 (Section 3 & 7): 72.2% Zero-Transit Zoning.
        
        In 72.2% of all student section-days, cohorts stay contained entirely within
        their designated building block (NB or AF) for the entire day.
        """
        slots_by_sec_day: Dict[Tuple[str, str], Set[str]] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            day = str(s.get("day") or "")
            room = str(s.get("room") or s.get("roomCode") or "")
            if sec and day and room and room not in cls.IGNORED_ROOM_CODES:
                b = cls.get_room_block(room)
                if b in ("NB", "AF"):
                    slots_by_sec_day.setdefault((sec, day), set()).add(b)

        total_section_days = len(slots_by_sec_day)
        zero_transit_days = sum(1 for blocks in slots_by_sec_day.values() if len(blocks) <= 1)
        inter_block_days = total_section_days - zero_transit_days
        ratio = round((zero_transit_days / max(1, total_section_days)) * 100.0, 1)

        return {
            "total_section_days": total_section_days,
            "zero_transit_days": zero_transit_days,
            "inter_block_days": inter_block_days,
            "zero_transit_pct": ratio,
            "is_compliant": ratio >= 70.0,  # 72.2% baseline
        }


    @classmethod
    def _get_year_from_section(cls, sec: str) -> str:
        """G11 FIX: Robustly extract academic year from section name.
        
        Handles formats: 'II AIML-A', 'IV CS Section A', 'III DS', 'II IOT A', etc.
        """
        import re
        upper = sec.upper().strip()
        if "MSC" in upper or "MTECH" in upper:
            return "PG"
        if "BS(DS)" in upper or " BS" in upper or upper.startswith("BS"):
            return "BS"
        # Normalize separators so token split is clean
        normalized = re.sub(r'[\-_]+', ' ', upper)
        tokens = normalized.split()
        # First token check
        if tokens:
            first = tokens[0]
            if first == "IV":
                return "IV"
            if first == "III":
                return "III"
            if first == "II":
                return "II"
            if first == "I":
                return "I"
        # Fallback: substring prefix match
        if upper.startswith("IV"):
            return "IV"
        if upper.startswith("III"):
            return "III"
        if upper.startswith("II"):
            return "II"
        if upper.startswith("I"):
            return "I"
        return "UNKNOWN"

    @classmethod
    def validate_section_weekly_quotas(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Validates academic section teaching quotas (HC-12):
        - 2nd Year: exactly 36 teaching slots/week
        - 3rd Year: exactly 45 teaching slots/week
        - 4th Year: exactly 39 teaching slots/week
        
        G11 FIX: Year detection is now robust to section names like 'II AIML-A',
        'III DS-B', 'IV CSBS Section A', etc.
        """
        counts_by_sec: Dict[str, int] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            stype = str(s.get("type") or s.get("entry_type") or "L").upper()
            code = cls.normalize_string(str(s.get("subject") or s.get("subjectCode") or ""))
            if code not in ("LIBRARY", "BREAK", "LUNCH") and stype not in ("BREAK", "LUNCH", "LIBRARY"):
                counts_by_sec[sec] = counts_by_sec.get(sec, 0) + 1

        # Fix F5 / Conflict R3: 36, 45, 39 are AICTE contact hour credits, NOT raw timetable slot counts.
        # Empirical slot counts: II=32-50, III=25-80 (single-stream or multi-batch), IV=28-50, I=25-45, PG=6-35, BS=6-35
        YEAR_SLOT_RANGES = {
            "I": (25, 45),    # 1st year: 25-45 slots/week
            "II": (32, 50),   # 2nd year: 32-50 slots/week (empirical: 38-48)
            "III": (25, 80),  # 3rd year: 25-80 slots/week (empirical: 25-45 single-stream, 65-76 multi-batch)
            "IV": (25, 50),   # 4th year: 25-50 slots/week (empirical: 27-48)
            "PG": (6, 35),    # Postgraduate: 6-35 slots/week (M.Tech, M.Sc.)
            "BS": (6, 35),    # B.Sc. Data Science: 6-35 slots/week
        }
        deviations = {}
        for sec, count in counts_by_sec.items():
            year = cls._get_year_from_section(sec)
            expected_range = YEAR_SLOT_RANGES.get(year, (25, 60))
            if not (expected_range[0] <= count <= expected_range[1]):
                diff = count - expected_range[1] if count > expected_range[1] else count - expected_range[0]
                deviations[sec] = {
                    "actual": count,
                    "expected": f"{expected_range[0]}-{expected_range[1]}",
                    "expected_range": expected_range,
                    "diff": diff,
                }

        return {
            "total_sections_checked": len(counts_by_sec),
            "quota_compliant_count": len(counts_by_sec) - len(deviations),
            "deviation_count": len(deviations),
            "is_compliant": len(deviations) == 0,
            "deviations": deviations
        }

    @classmethod
    def validate_library_allocation(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Validates Library rules (SC-04):
        - 2nd Year: exactly 1 Library slot per week, ideally in P4 or P5.
        - 3rd & 4th Year: 0 Library slots.
        """
        lib_slots_by_sec: Dict[str, List[int]] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            code = cls.normalize_string(str(s.get("subject") or s.get("subjectCode") or ""))
            stype = str(s.get("type") or s.get("entry_type") or "").upper()
            if "LIBRARY" in code or stype == "LIBRARY":
                lib_slots_by_sec.setdefault(sec, []).append(int(s.get("period") or 1))

        # Whitelisted known 3rd-year sections with legitimate empirical library slots (Conflict R6)
        KNOWN_3RD_YEAR_LIB_EXCEPTIONS = _DYNAMIC_3RD_YEAR_LIB_EXCEPTIONS
        violations = []
        for sec, p_list in lib_slots_by_sec.items():
            year = cls._get_year_from_section(sec)
            sec_clean = sec.strip().upper()
            if year in ("III", "IV"):
                if not any(exc in sec_clean for exc in KNOWN_3RD_YEAR_LIB_EXCEPTIONS):
                    violations.append(f"{sec} has {len(p_list)} Library slot(s) (Expected: 0 for 3rd/4th Year)")
            elif year == "II":
                if len(p_list) != 1:
                    violations.append(f"{sec} has {len(p_list)} Library slot(s) (Expected: 1 for 2nd Year)")
                elif p_list[0] not in (3, 4, 5):
                    # Soft warning: preferably midday (P3, P4, P5 per report: 89.3% mid-day)
                    pass

        return {
            "total_sections_with_library": len(lib_slots_by_sec),
            "violation_count": len(violations),
            "is_valid": len(violations) == 0,
            "violations": violations
        }

    # Dedicated reserved booking windows for Central Library computer labs (Rule R-05 & R-06)
    LIBRARY_LAB_RESERVED_WINDOWS = {
        "LIB-LAB-1": {
            ("MON", 3), ("MON", 4), ("MON", 5),  # Reserved for 2AJ
            ("THU", 3), ("THU", 4), ("THU", 5),  # Reserved for 2AJ
            ("WED", 3), ("WED", 4), ("WED", 5),  # Reserved for 2AE
        },
        "LIB-LAB-2": {
            ("WED", 3), ("WED", 4),              # Reserved for 3 DS-B
        },
    }

    @classmethod
    def is_library_lab_slot_reserved(cls, room_code: str, day: str, period: int) -> bool:
        """
        Rule R-05 & R-06 / Gap Row 5:
        Library labs (LIB-LAB-1, LIB-LAB-2) have dedicated reserved windows for specific cohorts.
        Other sections cannot book these rooms during these windows.
        """
        r = cls.normalize_string(room_code)
        d = cls.normalize_string(day)
        p = period
        for lib_room, blocked_slots in cls.LIBRARY_LAB_RESERVED_WINDOWS.items():
            if lib_room.replace("-", "").replace(" ", "") in r.replace("-", "").replace(" ", ""):
                return (d, p) in blocked_slots
        return False

    @classmethod
    def is_lab_only_faculty(cls, faculty_name: Optional[str], faculty_cadre: Optional[str] = None, is_lab_only: bool = False) -> bool:
        """
        Rule F-15 / Action List 14:
        Detects lab-only faculty who have 0 Lecture assignments (L=0) and should never be placed in theory lectures.
        Includes Teaching Assistants, Programmers, and faculty flagged as lab-only.
        """
        if is_lab_only:
            return True
        if not faculty_name:
            return False
        fn = cls.normalize_string(faculty_name)
        cadre = cls.normalize_faculty_rank(faculty_cadre or "")
        if cadre in ("Teaching Assistant", "Programmer / TA"):
            return True
        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_lab_only = ConstraintContextService.get_lab_only_faculty()
            if db_lab_only and fn in db_lab_only:
                return True
        except Exception:
            pass
        return any(k in fn for k in _DYNAMIC_LAB_ONLY_NAMES)

    @classmethod
    def get_3rd_year_curriculum_requirements(
        cls,
        branch: str,
        *,
        policy_requirements: Optional[Dict[str, int]] = None,
    ) -> Dict[str, int]:
        """Return approved institutional curriculum activity requirements for the branch.

        Never fabricates VFSTR-specific IDP/CRT/QALR/OE/MINORS/SL period counts when
        no approved institutional policy dictionary is supplied.
        """
        if not policy_requirements:
            return {}
        return {str(k).strip().upper(): int(v) for k, v in policy_requirements.items()}

    @classmethod
    def calculate_shannon_entropy_dispersion(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Computes Shannon Entropy Schedule Dispersion Metric (Section 4.3).
        Measures temporal uniformity and prevents lecture 'bunching' across the 6-day cycle.
        
        For each student section s and subject c:
          p(s, c, d) = slots(s, c, d) / total_slots(s, c)
          H(s, c) = -sum_{d} p(s, c, d) * log2(p(s, c, d))
          H_max = log2(min(total_slots(s, c), 6))
          E(s, c) = H(s, c) / H_max if H_max > 0 else 1.0
        
        Equitability / Dispersion Index:
          E(s, c) == 1.0 indicates perfect day-to-day dispersion.
          E(s, c) < 0.60 indicates severe cramming (e.g. 3 lectures squeezed into 1 or 2 days).
        """
        counts: Dict[Tuple[str, str], Dict[str, int]] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "").strip()
            sub = cls.normalize_string(str(s.get("subject") or s.get("subjectCode") or ""))
            day = str(s.get("day") or s.get("dayOfWeek") or "").strip().upper()
            stype = str(s.get("type") or s.get("entry_type") or "L").upper()

            if not sec or not sub or not day:
                continue
            if sub in ("BREAK", "LUNCH") or stype in ("BREAK", "LUNCH"):
                continue

            pair = (sec, sub)
            if pair not in counts:
                counts[pair] = {}
            counts[pair][day] = counts[pair].get(day, 0) + 1

        subject_entropies = []
        crammed_subjects = []
        total_dispersion = 0.0

        for (sec, sub), day_dist in counts.items():
            total_slots = sum(day_dist.values())
            if total_slots <= 0:
                continue

            h = 0.0
            for day, cnt in day_dist.items():
                p = cnt / total_slots
                if p > 0:
                    h -= p * math.log2(p)

            effective_days = min(total_slots, 6)
            h_max = math.log2(effective_days) if effective_days > 1 else 0.0
            equitability = round(h / h_max, 3) if h_max > 0.0 else 1.0

            is_crammed = equitability < 0.60 and total_slots >= 3
            item = {
                "section": sec,
                "subject": sub,
                "total_slots": total_slots,
                "days_present": len(day_dist),
                "entropy": round(h, 3),
                "max_entropy": round(h_max, 3),
                "dispersion_index": equitability,
                "is_crammed": is_crammed,
                "day_distribution": day_dist
            }
            subject_entropies.append(item)
            total_dispersion += equitability
            if is_crammed:
                crammed_subjects.append(item)

        avg_dispersion = round(total_dispersion / max(1, len(subject_entropies)), 3)

        return {
            "total_evaluated_subjects": len(subject_entropies),
            "average_dispersion_index": avg_dispersion,
            "crammed_subject_count": len(crammed_subjects),
            "is_well_dispersed": len(crammed_subjects) == 0 and avg_dispersion >= 0.75,
            "crammed_subjects": crammed_subjects,
            "subject_entropies": subject_entropies[:50],
        }

    # Leadership role title keywords for HC-11 Morning Exclusion
    LEADERSHIP_ROLE_KEYWORDS: Tuple[str, ...] = (
        "DEAN", "HOD", "HEAD OF", "ACADEMIC LEAD", "SENIOR PROF",
        "SR. PROF", "SR PROF", "PROFESSOR I", "DIRECTOR", "PRINCIPAL",
        "CHANCELLOR", "VICE CHANCELLOR"
    )

    # Dynamic Leadership Faculty Names from leadership_faculty.json and DB
    LEADERSHIP_FACULTY_NAMES: Set[str] = _DYNAMIC_LEADERSHIP_NAMES
    _DEFAULT_LEADERSHIP_FACULTY_NAMES: Set[str] = LEADERSHIP_FACULTY_NAMES

    @classmethod
    def is_leadership_faculty(cls, faculty_name_or_role: Optional[str]) -> bool:
        """Determines if a faculty member belongs to the senior leadership cadre."""
        if not faculty_name_or_role:
            return False
        name_upper = cls.normalize_string(faculty_name_or_role)

        # 1. Check dynamic PostgreSQL leadership faculty context
        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_leaders = ConstraintContextService.get_leadership_faculty()
            if any(l in name_upper for l in db_leaders):
                return True
        except Exception:
            pass

        # 2. Check fallback names & keywords
        if any(leader in name_upper for leader in cls.LEADERSHIP_FACULTY_NAMES):
            return True
        return any(k in name_upper for k in cls.LEADERSHIP_ROLE_KEYWORDS)

    @classmethod
    def check_leadership_morning_exclusion(cls, faculty_name_or_role: Optional[str], period: int) -> bool:
        """HC-11: Leadership Morning Exclusion.
        
        Deans, HoDs, Academic Leads, and Senior Professors have 0.0% teaching
        in Period 1 and Period 2 (08:15–09:55 AM). Classes must start >= Period 3.
        """
        if period not in (1, 2) or not faculty_name_or_role:
            return True
        return not cls.is_leadership_faculty(faculty_name_or_role)

    @classmethod
    def audit_leadership_morning_exclusion(
        cls, slots: List[Dict[str, Any]], leadership_names: Optional[Set[str]] = None
    ) -> Dict[str, Any]:
        """
        HC-11 / Section 1: Executive & Administrative Leadership Morning Exclusion Audit.
        - Deans, HoDs, Academic Leads, Senior Professors have 0.0% teaching in P1-P2 (08:15–09:55 AM).
        - Their teaching slots strictly begin from Period 3 onwards (>= 10:10 AM).
        """
        target_leaders = leadership_names or cls.LEADERSHIP_FACULTY_NAMES
        leadership_slots = []
        violations = []

        for s in slots:
            fname = str(s.get("faculty") or s.get("facultyName") or "")
            if not fname or fname in cls.IGNORED_FACULTY_NAMES:
                continue
            is_leader = cls.is_leadership_faculty(fname) or any(l in fname.upper() for l in target_leaders)
            if is_leader:
                period = int(s.get("period") or 1)
                leadership_slots.append(s)
                if period in (1, 2):
                    violations.append({
                        "faculty": fname,
                        "day": s.get("day"),
                        "period": period,
                        "subject": s.get("subject_code") or s.get("subject"),
                        "section": s.get("section") or s.get("sectionName"),
                        "reason": f"Leadership faculty scheduled in morning Period {period} (HC-11 violation)",
                    })

        total_leadership_classes = len(leadership_slots)
        p1_p2_count = len(violations)
        compliance_pct = round(((total_leadership_classes - p1_p2_count) / max(1, total_leadership_classes)) * 100.0, 1)

        return {
            "total_leadership_slots": total_leadership_classes,
            "morning_p1_p2_slots": p1_p2_count,
            "violations_count": p1_p2_count,
            "compliance_pct": compliance_pct,
            "is_compliant": p1_p2_count == 0,
            "violations": violations[:15],
        }

    @classmethod
    def check_lab_start_period_invariant(
        cls,
        period: int,
        duration_slots: int = 2,
        max_lab_periods: int = 2,
    ) -> bool:
        """HC-08 Refinement: Laboratory Starting Period Invariant.

        By default (max_lab_periods=2), 2h labs start at P1, P3, P4, P6, P7
        and >2 continuous periods are prohibited. Institutions with an approved
        AcademicRegulation.default_lab_block_size > 2 pass max_lab_periods explicitly.
        """
        effective_max = max(1, int(max_lab_periods))
        if duration_slots > effective_max or duration_slots < 1:
            return False
        if effective_max <= 2:
            return period in (1, 3, 4, 6, 7)
        return period >= 1

    @classmethod
    def audit_lab_starting_periods(
        cls,
        slots: List[Dict[str, Any]],
        max_lab_periods: int = 2,
        *,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        allow_dynamic_calendar: bool = False,
    ) -> Dict[str, Any]:
        """
        HC-08 Refinement / Section 2: Laboratory Starting Period Invariant Audit.
        - Legacy mode (no explicit dynamic calendar): enforces historical 2h start slots and P2->P3 / P5->P6 break guards.
        - Dynamic/universal calendar mode (`time_slots` supplied or `allow_dynamic_calendar=True`):
          enforces the institution's approved `max_lab_periods` and actual wall-clock adjacency / blocked intervals
          from `time_slots` instead of hardcoded VFSTR break coordinates.
        - Multi-period labs must always be consecutive in the same physical venue without room switching.
        """
        day_alias_map = {
            "MON": "MON", "MONDAY": "MON",
            "TUE": "TUE", "TUESDAY": "TUE",
            "WED": "WED", "WEDNESDAY": "WED",
            "THU": "THU", "THURSDAY": "THU",
            "FRI": "FRI", "FRIDAY": "FRI",
            "SAT": "SAT", "SATURDAY": "SAT",
            "SUN": "SUN", "SUNDAY": "SUN",
        }
        use_dynamic_cal = bool(allow_dynamic_calendar or time_slots)
        slot_times_by_day_p: Dict[Tuple[str, int], Tuple[Optional[str], Optional[str], bool]] = {}
        if time_slots:
            for ts in time_slots:
                if not isinstance(ts, dict):
                    continue
                d_raw = cls.normalize_string(ts.get("day"))
                d_key = day_alias_map.get(d_raw, d_raw)
                p_raw = ts.get("period")
                if p_raw is None:
                    continue
                try:
                    p_int = int(p_raw)
                except (TypeError, ValueError):
                    continue
                slot_times_by_day_p[(d_key, p_int)] = (
                    str(ts.get("start_time")) if ts.get("start_time") is not None else None,
                    str(ts.get("end_time")) if ts.get("end_time") is not None else None,
                    bool(ts.get("is_blocked", False)),
                )
        lab_slots_by_session: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
        for s in slots:
            sub = str(s.get("subject_code") or s.get("subject") or "")
            stype = str(s.get("subject_type") or s.get("type") or "L")
            if not cls.is_lab_subject(sub, stype):
                continue
            sec = str(s.get("section") or s.get("sectionName") or "")
            day = str(s.get("day") or "")
            sec_key = cls.normalize_string(sec)
            day_key = day_alias_map.get(cls.normalize_string(day), cls.normalize_string(day))
            sub_key = cls.normalize_string(sub)
            lab_slots_by_session.setdefault((sec_key, day_key, sub_key), []).append(s)

        total_sessions = 0
        violating_blocks = 0
        violations = []
        break_lunch_crossings = 0

        for (sec_key, day_key, sub_key), session_slots in lab_slots_by_session.items():
            sec = str(session_slots[0].get("section") or session_slots[0].get("sectionName") or sec_key)
            day = str(session_slots[0].get("day") or day_key)
            sub = str(session_slots[0].get("subject_code") or session_slots[0].get("subject") or sub_key)
            period_to_slot: Dict[int, Dict[str, Any]] = {}
            for s in session_slots:
                p = int(s.get("period") or 1)
                period_to_slot[p] = s

            sorted_p = sorted(period_to_slot.keys())
            if not sorted_p:
                continue

            # Find contiguous blocks of lab periods
            current_block = [sorted_p[0]]
            blocks = []
            for i in range(1, len(sorted_p)):
                if sorted_p[i] == sorted_p[i - 1] + 1:
                    current_block.append(sorted_p[i])
                else:
                    blocks.append(current_block)
                    current_block = [sorted_p[i]]
            blocks.append(current_block)

            for blk in blocks:
                total_sessions += 1
                block_start_viol_count = len(violations)
                start_p = blk[0]
                duration = len(blk)
                block_slots = [period_to_slot[p] for p in blk]
                block_room_values = [
                    str(s.get("room") or s.get("roomCode") or "") for s in block_slots
                ]
                distinct_block_rooms = {
                    room for room in block_room_values
                    if room and room not in cls.IGNORED_ROOM_CODES and "VIRTUAL" not in room.upper()
                }
                block_room = block_room_values[0] if block_room_values else ""

                if len(distinct_block_rooms) > 1:
                    violations.append({
                        "section": sec,
                        "day": day,
                        "room": ", ".join(sorted(distinct_block_rooms)),
                        "subject": sub,
                        "start_period": start_p,
                        "duration": duration,
                        "reason": f"Lab session switches rooms during session ({', '.join(sorted(distinct_block_rooms))})",
                    })

                # The emitted period rows carry their actual session span. Older
                # source rows may expose only continuous_slots; allow a 1-period
                # remainder only when the weekly demand leaves that remainder.
                span_values: set[int] = set()
                source_span_values: set[int] = set()
                for slot in block_slots:
                    for field_name, target in (("span_periods", span_values), ("continuous_slots", source_span_values)):
                        try:
                            value = int(slot.get(field_name))
                        except (TypeError, ValueError):
                            continue
                        if value > 0:
                            target.add(value)
                declared_spans = span_values or source_span_values
                expected_span = next(iter(declared_spans)) if len(declared_spans) == 1 else None
                span_mismatch = len(declared_spans) > 1
                singleton_remainder = False
                if expected_span and duration == 1:
                    weekly_demands = set()
                    for slot in session_slots:
                        try:
                            demand = int(slot.get("total_slots_needed"))
                        except (TypeError, ValueError):
                            continue
                        if demand >= 0:
                            weekly_demands.add(demand)
                    if not weekly_demands:
                        sec_sub_total = sum(
                            len(s_slots) for (s_k, _, sub_k), s_slots in lab_slots_by_session.items()
                            if s_k == sec_key and sub_k == sub_key
                        )
                        if sec_sub_total > 0:
                            weekly_demands.add(sec_sub_total)
                    singleton_remainder = (
                        len(declared_spans) == 1
                        and len(weekly_demands) == 1
                        and next(iter(weekly_demands)) % expected_span == 1
                    )
                if span_mismatch or (
                    expected_span and expected_span > 1 and duration != expected_span and not singleton_remainder
                ):
                    observed_periods = [period for period in sorted_p]
                    expected_text = (
                        f"inconsistent declared session spans {sorted(declared_spans)}"
                        if span_mismatch else f"requires {expected_span} consecutive period(s)"
                    )
                    violations.append({
                        "section": sec,
                        "day": day,
                        "room": block_room,
                        "subject": sub,
                        "start_period": start_p,
                        "duration": duration,
                        "reason": f"Lab session of subject {sub} is split across non-consecutive periods {observed_periods}; {expected_text}",
                    })

                effective_max_lab = max(1, int(max_lab_periods))
                # Max periods limit enforcement (HC-08: default 2, institution-configurable via max_lab_periods)
                if duration > effective_max_lab:
                    violations.append({
                        "section": sec,
                        "day": day,
                        "room": block_room,
                        "subject": sub,
                        "start_period": start_p,
                        "duration": duration,
                        "reason": f"Lab session exceeds maximum limit of {effective_max_lab} periods (scheduled for {duration} continuous periods)",
                    })

                if use_dynamic_cal:
                    if slot_times_by_day_p:
                        d_norm = day_alias_map.get(cls.normalize_string(day), cls.normalize_string(day))
                        for idx in range(len(blk) - 1):
                            p1, p2 = blk[idx], blk[idx + 1]
                            t1 = slot_times_by_day_p.get((d_norm, p1))
                            t2 = slot_times_by_day_p.get((d_norm, p2))
                            if t1 and t2:
                                if t1[2] or t2[2]:
                                    break_lunch_crossings += 1
                                    violations.append({
                                        "section": sec, "day": day, "room": block_room,
                                        "subject": sub, "start_period": start_p, "duration": duration,
                                        "reason": f"Lab session crosses a blocked period between P{p1} and P{p2}",
                                    })
                                elif t1[1] and t2[0] and t1[1] != t2[0]:
                                    break_lunch_crossings += 1
                                    violations.append({
                                        "section": sec, "day": day, "room": block_room,
                                        "subject": sub, "start_period": start_p, "duration": duration,
                                        "reason": f"Lab session crosses a time break/gap ({t1[1]}-{t2[0]}) between P{p1} and P{p2}",
                                    })
                else:
                    # Check starting period rules (legacy VFSTR calendar)
                    is_valid_start = cls.check_lab_start_period_invariant(start_p, duration, max_lab_periods=effective_max_lab)
                    if not is_valid_start and duration <= effective_max_lab:
                        violations.append({
                            "section": sec,
                            "day": day,
                            "room": block_room,
                            "subject": sub,
                            "start_period": start_p,
                            "duration": duration,
                            "reason": f"Lab session of {duration}h starts at invalid Period {start_p}",
                        })

                    # Check break crossings (P2 to P3 crosses 09:55 morning break)
                    if 2 in blk and 3 in blk:
                        break_lunch_crossings += 1
                        violations.append({
                            "section": sec,
                            "day": day,
                            "room": block_room,
                            "subject": sub,
                            "start_period": start_p,
                            "duration": duration,
                            "reason": "Lab session crosses mandatory Morning Break (09:55-10:10)",
                        })

                    # Check lunch crossings (P5 to P6 crosses 12:40 lunch break)
                    if 5 in blk and 6 in blk:
                        break_lunch_crossings += 1
                        violations.append({
                            "section": sec,
                            "day": day,
                            "room": block_room,
                            "subject": sub,
                            "start_period": start_p,
                            "duration": duration,
                            "reason": "Lab session crosses mandatory Lunch Interval (12:40-13:40)",
                        })

                if len(violations) > block_start_viol_count:
                    violating_blocks += 1

        compliant_sessions = max(0, total_sessions - violating_blocks)
        compliance_pct = round((compliant_sessions / max(1, total_sessions)) * 100.0, 1) if total_sessions else 100.0

        return {
            "total_lab_sessions": total_sessions,
            "compliant_sessions": compliant_sessions,
            "violations_count": len(violations),
            "break_lunch_crossings": break_lunch_crossings,
            "compliance_pct": compliance_pct,
            "is_compliant": len(violations) == 0,
            "violations": violations[:15],
        }

    # ---------------------------------------------------------------------------
    # SC-06 & Section 4: Diurnal Pedagogical Shift Audit
    # ---------------------------------------------------------------------------
    @classmethod
    def audit_diurnal_pedagogical_shift(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        SC-06 & Section 4: Diurnal Pedagogical Shift Audit.
        - Morning Peak (P3-P5: 10:10-12:40): 75.3% Theory Lectures (Core Engineering).
        - Afternoon Active Learning (P6-P8: 13:40-16:05): 73.7% Active sessions
          (Labs, Tutorials, Placement/CRT Training, Minors/Honors), Theory <= 26.3%.
        - Foundational Morning (P1-P2: 08:15-09:55): 52.9% non-lecture sessions.
        """
        morning_slots = [s for s in slots if int(s.get("period") or 1) in (3, 4, 5)]
        afternoon_slots = [s for s in slots if int(s.get("period") or 1) in (6, 7, 8)]
        early_morning_slots = [s for s in slots if int(s.get("period") or 1) in (1, 2)]

        def is_theory_slot(s: Dict[str, Any]) -> bool:
            sub = str(s.get("subject_code") or s.get("subject") or "").upper()
            stype = str(s.get("subject_type") or s.get("type") or "L").upper()
            if cls.is_lab_subject(sub, stype):
                return False
            if any(k in sub for k in ("CRT", "PROJECT", "SL/EL", "SL_EL", "LIB", "MINOR", "HONOR", "TUT")):
                return False
            return stype in ("L", "THEORY", "LECTURE")

        morning_theory = sum(1 for s in morning_slots if is_theory_slot(s))
        morning_theory_pct = round((morning_theory / max(1, len(morning_slots))) * 100.0, 1)

        afternoon_theory = sum(1 for s in afternoon_slots if is_theory_slot(s))
        afternoon_active = len(afternoon_slots) - afternoon_theory
        afternoon_active_pct = round((afternoon_active / max(1, len(afternoon_slots))) * 100.0, 1)
        afternoon_theory_pct = round((afternoon_theory / max(1, len(afternoon_slots))) * 100.0, 1)

        early_theory = sum(1 for s in early_morning_slots if is_theory_slot(s))
        early_non_lecture = len(early_morning_slots) - early_theory
        early_non_lecture_pct = round((early_non_lecture / max(1, len(early_morning_slots))) * 100.0, 1)

        # Baseline alignment: Morning Theory >= 50% and Afternoon Active >= 50%
        is_compliant = morning_theory_pct >= 50.0 and afternoon_active_pct >= 50.0

        return {
            "morning_p3_p5_total": len(morning_slots),
            "morning_theory_slots": morning_theory,
            "morning_theory_pct": morning_theory_pct,
            "afternoon_p6_p8_total": len(afternoon_slots),
            "afternoon_active_slots": afternoon_active,
            "afternoon_active_pct": afternoon_active_pct,
            "afternoon_theory_pct": afternoon_theory_pct,
            "early_morning_p1_p2_total": len(early_morning_slots),
            "early_non_lecture_pct": early_non_lecture_pct,
            "is_compliant": is_compliant,
        }

    # ---------------------------------------------------------------------------
    # SC-09 & Section 5.1: Junior & Contract Faculty Morning Loading Pattern
    # ---------------------------------------------------------------------------
    JUNIOR_CADRE_KEYWORDS: Tuple[str, ...] = (
        "ASST", "ASSISTANT", "CONTRACT", "ASSOCIATE", "TEACHING ASSOCIATE", "TA"
    )

    @classmethod
    def audit_junior_faculty_morning_loading(
        cls, slots: List[Dict[str, Any]], faculty_cadre_map: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """
        SC-09 & Section 5.1: Junior & Contract Faculty Morning Loading Pattern.
        - Junior Assistant Professors, Contract Faculty, and TAs absorb > 70% of
          faculty-led Period 1 and Period 2 laboratory and tutorial teaching.
        - Senior leadership has 0.0% allocation in P1-P2.
        """
        p1_p2_faculty_slots = [
            s for s in slots
            if int(s.get("period") or 1) in (1, 2)
            and (s.get("faculty") or s.get("facultyName"))
            and (s.get("faculty") or s.get("facultyName")) not in cls.IGNORED_FACULTY_NAMES
        ]

        junior_count = 0
        senior_leader_count = 0

        for s in p1_p2_faculty_slots:
            fname = str(s.get("faculty") or s.get("facultyName") or "")
            cadre = (faculty_cadre_map or {}).get(fname, "")
            is_senior = cls.is_leadership_faculty(fname) or any(k in cadre.upper() for k in cls.LEADERSHIP_ROLE_KEYWORDS)
            if is_senior:
                senior_leader_count += 1
            else:
                # Regular Assistant Profs, Contract Faculty, TAs
                junior_count += 1

        total_morning_teaching = len(p1_p2_faculty_slots)
        junior_loading_pct = round((junior_count / max(1, total_morning_teaching)) * 100.0, 1)

        return {
            "p1_p2_faculty_teaching_slots": total_morning_teaching,
            "junior_faculty_slots": junior_count,
            "senior_leader_slots": senior_leader_count,
            "junior_loading_pct": junior_loading_pct,
            "is_compliant": junior_loading_pct >= 65.0 and senior_leader_count == 0,
        }

    @classmethod
    def check_subject_daily_frequency(cls, subject_count_on_day: int) -> bool:
        """SC-04: Student Subject Daily Frequency (98.9% Rule).
        
        At most 1 lecture of any subject per day per section.
        """
        return subject_count_on_day <= 1

    @classmethod
    def check_room_capacity_fit(cls, room_capacity: int, section_strength: int) -> bool:
        """HC-05: Venue Capacity Fit."""
        return room_capacity >= section_strength

    # ===========================================================================
    # VFSTR Master Pattern Additions (VFSTR_Timetable_Master_Pattern_Report.md)
    # ===========================================================================

    # 1.1 The 11 Normalized Faculty Cadres & Prescribed Limits (Section 1.1)
    FACULTY_CADRE_PRESCRIBED_LIMITS: Dict[str, Dict[str, Any]] = {
        "DEAN": {
            "min": 4, "max": 6, "absolute_max": 8,
            "description": "Dean / Top Leadership (Dean R&D)"
        },
        "ERA": {
            "min": 6, "max": 8, "absolute_max": 10,
            "description": "Special Cadre (ERA - Evaluator/Research)"
        },
        "HOD": {
            "min": 8, "max": 10, "absolute_max": 18,
            "description": "Head of Department (HoD - All Ranks)"
        },
        "ACADEMIC_LEAD": {
            "min": 12, "max": 14, "absolute_max": 16,
            "description": "Academic Lead / Special Cadre (CAP)"
        },
        "ASSOC_PROF": {
            "min": 12, "max": 14, "absolute_max": 16,
            "description": "Associate Professor (Regular/Lead)"
        },
        "ASST_PROF_SR_ADMIN": {
            "min": 14, "max": 16, "absolute_max": 18,
            "description": "Asst. Prof. Senior Level (Admin Duties)"
        },
        "ASST_PROF_SR": {
            "min": 16, "max": 18, "absolute_max": 20,
            "description": "Asst. Prof. Senior Level (Regular)"
        },
        "ASST_PROF": {
            "min": 16, "max": 18, "absolute_max": 24,
            "description": "Assistant Professor (Regular)"
        },
        "CONTRACT": {
            "min": 16, "max": 18, "absolute_max": 26,
            "description": "Asst. Prof. (Contract)"
        },
        "TEACHING_ASSOCIATE": {
            "min": 16, "max": 18, "absolute_max": 22,
            "description": "Teaching Associate"
        },
        "TA": {
            "min": 18, "max": 20, "absolute_max": 31,
            "description": "Programmer / Teaching Assistant / TA"
        },
    }

    # 1.2 Administrative Duty Workload Relief Formulation: W_prescribed = W_base - R_admin
    # Base workload W_base = 16 hours
    BASE_WORKLOAD_HOURS: int = 16

    ADMIN_RELIEF_CREDITS: Dict[str, int] = {
        "DEAN": 12,           # Prescribed: 4-6h
        "ADDITIONAL_DEAN": 12,
        "HOD": 8,             # Prescribed: 8-10h
        "ACADEMIC_LEAD": 4,   # Prescribed: 12-14h
        "PROGRAM_HEAD": 4,
        "DEPUTY_HOD": 2,      # Prescribed: 14-16h
        "BOS_MEMBER": 2,      # Board of Studies (BoR / BoE / BoA)
        "REGULAR": 0,         # Prescribed: 16-18h
    }

    FACULTY_CADRE_LIMITS: Dict[str, Dict[str, Any]] = FACULTY_CADRE_PRESCRIBED_LIMITS
    ADMINISTRATIVE_RELIEF_HOURS: Dict[str, int] = ADMIN_RELIEF_CREDITS

    @classmethod
    def calculate_prescribed_workload(
        cls,
        base_rank: Optional[str] = None,
        admin_role: Optional[str] = None,
        cadre: Optional[str] = None,
        relief_hours: int = 0,
    ) -> int:
        """
        Calculates the prescribed weekly teaching hours for a faculty member.
        Enforces W_prescribed = max(2, W_base - R_admin - relief_hours)
        where W_base is derived from cadre or base_rank (defaulting to BASE_WORKLOAD_HOURS = 16).
        """
        target_cadre = cadre or base_rank
        if target_cadre:
            _, p_max, _ = cls.get_cadre_workload_bounds(target_cadre, admin_role)
            prescribed = p_max
        else:
            prescribed = cls.BASE_WORKLOAD_HOURS
            if admin_role:
                role_norm = cls.normalize_string(admin_role)
                for k, relief in sorted(cls.ADMIN_RELIEF_CREDITS.items(), key=lambda x: len(x[0]), reverse=True):
                    if k in role_norm:
                        prescribed = max(4, cls.BASE_WORKLOAD_HOURS - relief)
                        break

        if relief_hours > 0:
            prescribed = max(2, prescribed - relief_hours)

        return prescribed

    @classmethod
    def normalize_cadre_key(cls, cadre_str: Optional[str]) -> str:
        """Normalizes an arbitrary cadre/title string into one of the 11 canonical keys."""
        if not cadre_str:
            return "ASST_PROF"
        c = cls.normalize_string(cadre_str)
        import re
        tokens = set(re.findall(r"[A-Za-z0-9_]+", c))
        if "DEAN" in tokens or "DEAN" in c:
            return "DEAN"
        if "ERA" in tokens or "EVALUATOR" in c:
            return "ERA"
        if "HOD" in tokens or "HEAD" in c:
            return "HOD"
        if "ACADEMIC LEAD" in c or "CAP" in tokens or "PROGRAM HEAD" in c:
            return "ACADEMIC_LEAD"
        if "TEACHING ASSOCIATE" in c or ("ASSOCIATE" in tokens and "TEACHING" in tokens):
            return "TEACHING_ASSOCIATE"
        if "TEACHING ASSISTANT" in c or "PROGRAMMER" in c or "TA" in tokens:
            return "TA"
        if "ASSOC" in c or "ASSOCIATE PROFESSOR" in c:
            return "ASSOC_PROF"
        if "CONTRACT" in c:
            return "CONTRACT"
        if "SR" in tokens or "SENIOR" in tokens:
            if "ADMIN" in c or "DUTIES" in c or "COORD" in c:
                return "ASST_PROF_SR_ADMIN"
            return "ASST_PROF_SR"
        if "ASST" in tokens or "ASSISTANT" in tokens or "PROFESSOR" in tokens:
            return "ASST_PROF"
        return "ASST_PROF"



    @classmethod
    def get_cadre_workload_bounds(
        cls, cadre: Optional[str], admin_role: Optional[str] = None
    ) -> Tuple[int, int, int]:
        """
        Returns (prescribed_min, prescribed_max, absolute_max) hours/week.
        If admin_role is provided, applies W_prescribed = W_base - R_admin.
        """
        cadre_key = cls.normalize_cadre_key(cadre)
        cadre_info = cls.FACULTY_CADRE_PRESCRIBED_LIMITS.get(
            cadre_key, cls.FACULTY_CADRE_PRESCRIBED_LIMITS["ASST_PROF"]
        )
        p_min = cadre_info["min"]
        p_max = cadre_info["max"]
        abs_max = cadre_info["absolute_max"]

        if admin_role:
            role_norm = cls.normalize_string(admin_role)
            # Sort by keyword length descending so DEPUTY_HOD matches before HOD, ADDITIONAL_DEAN before DEAN
            for k, relief in sorted(cls.ADMIN_RELIEF_CREDITS.items(), key=lambda x: len(x[0]), reverse=True):
                if k in role_norm:
                    calc_max = max(4, cls.BASE_WORKLOAD_HOURS - relief)
                    calc_min = max(2, calc_max - 2)
                    p_min, p_max = calc_min, calc_max
                    break

        return p_min, p_max, abs_max


    @classmethod
    def check_faculty_cadre_workload(
        cls,
        faculty_name_or_id: str,
        weekly_hours: int,
        cadre: Optional[str] = None,
        admin_role: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Audits SC-01: Faculty Workload Cap Balancing across 11 cadres."""
        p_min, p_max, abs_max = cls.get_cadre_workload_bounds(cadre, admin_role)
        is_within_prescribed = (p_min <= weekly_hours <= p_max)
        is_overloaded = weekly_hours > p_max
        is_severely_overloaded = weekly_hours > abs_max
        is_underloaded = weekly_hours < p_min

        return {
            "faculty": faculty_name_or_id,
            "weekly_hours": weekly_hours,
            "cadre": cadre or "ASST_PROF",
            "prescribed_min": p_min,
            "prescribed_max": p_max,
            "absolute_max": abs_max,
            "is_within_prescribed": is_within_prescribed,
            "is_overloaded": is_overloaded,
            "is_severely_overloaded": is_severely_overloaded,
            "is_underloaded": is_underloaded,
            "overload_hours": max(0, weekly_hours - p_max),
        }

    # 2.5 Lab Co-Teaching Ratio Check (<= 25:1)
    @classmethod
    def check_lab_instructor_ratio(
        cls, student_count: int, num_instructors: int, max_ratio: int = 25
    ) -> bool:
        """
        Section 2.5: In computer science practicals, single lab is 60-72 students.
        To ensure student-to-teacher ratio <= 25:1, 2 or 3 co-instructors are required.
        """
        if student_count <= 0 or num_instructors <= 0:
            return False
        return (student_count / num_instructors) <= max_ratio

    # 2.6 Faculty Course Preference Satisfaction (SC-02)
    @classmethod
    def calculate_faculty_preference_score(
        cls, assigned_subject: str, preferences_list: List[str]
    ) -> int:
        """
        Section 2.6 & SC-02: Rewards assigning courses matching Theory-1..5.
        - Top choice (Theory-1): 30 pts
        - Choice 2 (Theory-2): 25 pts
        - Choice 3 (Theory-3): 20 pts
        - Choice 4 (Theory-4): 15 pts
        - Choice 5 (Theory-5): 10 pts
        - Unranked: 0 pts
        """
        if not assigned_subject or not preferences_list:
            return 0
        sub_norm = cls.normalize_string(assigned_subject)
        for idx, pref in enumerate(preferences_list[:5]):
            p_norm = cls.normalize_string(pref)
            if p_norm and (p_norm in sub_norm or sub_norm in p_norm):
                return 30 - (idx * 5)
        return 0

    # 3.1 Faculty Daily Hours Cap (SC-03)
    @classmethod
    def check_faculty_daily_hours(cls, daily_hours: int, max_daily_hours: int = 4) -> bool:
        """
        Section 3.1 / SC-03: No faculty member is scheduled for more than
        3 to 4 contact hours in a single day.
        """
        return daily_hours <= max_daily_hours

    # 3.1 Consecutive Lecture Avoidance (SC-04)
    @classmethod
    def get_max_consecutive_teaching_streak(cls, periods: List[int]) -> int:
        """
        Calculates the maximum consecutive teaching hours for a faculty member on a day.
        Respects institutional schedule boundaries:
        - Early morning block: Periods 1-2 (08:15-09:55).
        - Morning Tea Break (09:55-10:10 between P2 and P3) is an official institutional recess
          and serves as a boundary so teaching across it does not count as an illegal 4+ hour stretch.
        - Late morning block: Periods 3-5 (10:10-12:40).
        - Lunch Break (12:40-13:40 between P5 and P6) IS a genuine 60-minute gap that resets the streak.
        - Afternoon block: Periods 6-8 (13:40-16:05).
        """
        if not periods:
            return 0
        p_set = set(periods)

        # Early morning block streak (Periods 1 and 2)
        early_morn_max = 0
        cur = 0
        for p in (1, 2):
            if p in p_set:
                cur += 1
                if cur > early_morn_max:
                    early_morn_max = cur
            else:
                cur = 0

        # Late morning block streak (Periods 3 through 5) - bounded by tea break (09:55-10:10)
        late_morn_max = 0
        cur = 0
        for p in (3, 4, 5):
            if p in p_set:
                cur += 1
                if cur > late_morn_max:
                    late_morn_max = cur
            else:
                cur = 0

        # Afternoon block streak (Periods 6 through 8) - bounded by lunch break (12:40-13:40)
        aft_max = 0
        cur = 0
        for p in (6, 7, 8):
            if p in p_set:
                cur += 1
                if cur > aft_max:
                    aft_max = cur
            else:
                cur = 0

        return max(early_morn_max, late_morn_max, aft_max)

    @classmethod
    def check_consecutive_teaching_hours(
        cls, periods: List[int], max_consecutive: int = 3
    ) -> bool:
        """
        Validates that a faculty member does not exceed the statutory max consecutive teaching hours (default 3).
        Morning tea break (09:55-10:10) and lunch break (12:40-13:40) act as boundaries.
        """
        return cls.get_max_consecutive_teaching_streak(periods) <= max_consecutive

    # 5.3 Section Home Room Anchoring (SC-05)
    @classmethod
    def calculate_anchor_room_compliance(
        cls, slots: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """
        Section 5.3 & SC-05: Audits section anchoring in designated home rooms
        for non-lab lectures.
        """
        try:
            from backend.solver.combined_cohorts import get_section_anchor_room
        except ImportError:
            try:
                from solver.combined_cohorts import get_section_anchor_room
            except ImportError:
                return {"is_compliant": True, "compliance_pct": 100.0, "details": []}

        theory_slots_by_sec: Dict[str, List[str]] = {}
        for s in slots:
            stype = str(s.get("type") or s.get("entry_type") or "L").upper()
            code = cls.normalize_string(str(s.get("subject") or s.get("subjectCode") or ""))
            if stype in ("P", "LAB") or code in cls.IGNORED_ROOM_CODES:
                continue
            sec = str(s.get("section") or s.get("sectionName") or "")
            room = str(s.get("room") or s.get("roomCode") or "")
            if sec and room:
                theory_slots_by_sec.setdefault(sec, []).append(room)

        total_theory = 0
        total_anchored = 0
        details = []

        for sec, rooms_list in theory_slots_by_sec.items():
            anchor = get_section_anchor_room(sec)
            if not anchor:
                continue
            sec_total = len(rooms_list)
            sec_anchored = sum(
                1 for r in rooms_list
                if cls.normalize_string(r) == cls.normalize_string(anchor)
                or (cls.canonical_room_code(r) and cls.canonical_room_code(r) == cls.canonical_room_code(anchor))
            )
            total_theory += sec_total
            total_anchored += sec_anchored
            pct = round((sec_anchored / max(1, sec_total)) * 100.0, 1)
            details.append({
                "section": sec,
                "anchor_room": anchor,
                "total_theory_slots": sec_total,
                "anchored_slots": sec_anchored,
                "anchored_pct": pct,
            })

        compliance_pct = round((total_anchored / max(1, total_theory)) * 100.0, 1) if total_theory else 100.0
        return {
            "total_theory_slots": total_theory,
            "total_anchored_slots": total_anchored,
            "overall_compliance_pct": compliance_pct,
            "is_compliant": compliance_pct >= 40.0,
            "details": details,
        }

    # 9.2 SC-10: Schedule Compactness & Micro-Pattern 8 (Period 2 Sandwich Gap)
    @classmethod
    def calculate_schedule_compactness(
        cls, slots_by_day: Dict[str, List[int]], allow_p2_sandwich_gap: bool = False
    ) -> Dict[str, Any]:
        """
        SC-10 & Micro-Pattern 8: Minimize idle gaps between morning lectures for student sections.
        
        Micro-Pattern 8 (Section 5.1 & 7):
        The 'Period 2 Sandwich Gap' (205 empty section-slots in ground truth) is an institutional
        breather between a single P1 lecture and morning break (09:55 AM). When allow_p2_sandwich_gap=True,
        an isolated Period 2 gap (between P1 and P3) is treated as a valid breather and excluded from
        penalized Swiss-cheese gaps.
        """
        total_idle_gaps = 0
        sandwich_gaps = 0
        gap_details = []

        for day, periods in slots_by_day.items():
            if not periods or len(periods) <= 1:
                continue
            sorted_p = sorted(set(periods))
            for i in range(len(sorted_p) - 1):
                p1 = sorted_p[i]
                p2 = sorted_p[i + 1]
                gap_size = p2 - p1 - 1
                if gap_size > 0:
                    is_p2_sandwich = (p1 == 1 and p2 == 3)
                    if is_p2_sandwich and allow_p2_sandwich_gap:
                        sandwich_gaps += 1
                    else:
                        total_idle_gaps += gap_size
                    gap_details.append({
                        "day": day,
                        "from_period": p1,
                        "to_period": p2,
                        "idle_periods_count": gap_size,
                        "is_p2_sandwich_breather": is_p2_sandwich,
                    })

        return {
            "total_idle_gaps": total_idle_gaps,
            "sandwich_gaps": sandwich_gaps,
            "is_compact": total_idle_gaps == 0,
            "gap_details": gap_details,
        }

    # ---------------------------------------------------------------------------
    # Micro-Pattern 3 & Section 3.2: 98.9% Subject Daily Limit (SC-04 Theory Day Spreading)
    # ---------------------------------------------------------------------------
    @classmethod
    def check_subject_daily_limit(
        cls, slots: List[Dict[str, Any]], allow_morning_lecture_afternoon_tutorial_pair: bool = False
    ) -> Dict[str, Any]:
        """
        Micro-Pattern 3 & Section 3.2: 98.9% Subject Daily Limit (SC-04 Theory Day Spreading).
        - A subject appears at most 1 time/day per section (No double L).
        - 1.1% Exception: A 1-hour theoretical lecture in the morning (P1-P5) plus an
          associated hands-on tutorial in the afternoon (P6-P8).
        """
        slots_by_sec_day_sub: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            day = str(s.get("day") or "")
            sub = str(s.get("subject_code") or s.get("subjectCode") or "")
            stype = str(s.get("subject_type") or s.get("subjectType") or "L").upper()
            # Only theory lectures and single-period tutorials are subject to the daily limit
            if sec and day and sub and stype in ("L", "T", "LECTURE", "THEORY", "TUTORIAL"):
                # Normalize base subject (strip trailing modality tags like (L), (T), (P) only)
                clean_sub = re.sub(
                    r"\s*[\(\[](?:L|T|P|L&T|P&T|T&P)[\)\]]|\s+-\s*(?:L|T|P)$",
                    "",
                    sub.strip(),
                    flags=re.IGNORECASE,
                ).strip().upper()
                slots_by_sec_day_sub.setdefault((sec, day, clean_sub), []).append(s)

        violations = []
        exception_pairs = 0
        for (sec, day, sub), s_list in slots_by_sec_day_sub.items():
            count = len(s_list)
            if count > 1:
                # Check for 1.1% exception: exactly 2 slots, one morning theory (P1-P5) and one afternoon tutorial (P6-P8)
                is_valid_exception = False
                if allow_morning_lecture_afternoon_tutorial_pair and count == 2:
                    p1 = int(s_list[0].get("period") or 1)
                    p2 = int(s_list[1].get("period") or 1)
                    t1 = str(s_list[0].get("subject_type") or s_list[0].get("type") or "L").upper()
                    t2 = str(s_list[1].get("subject_type") or s_list[1].get("type") or "L").upper()

                    is_pair_1 = (t1 in ("L", "THEORY", "LECTURE") and p1 <= 5) and (t2 in ("T", "TUTORIAL") and p2 >= 6)
                    is_pair_2 = (t2 in ("L", "THEORY", "LECTURE") and p2 <= 5) and (t1 in ("T", "TUTORIAL") and p1 >= 6)
                    if is_pair_1 or is_pair_2:
                        is_valid_exception = True
                        exception_pairs += 1

                if not is_valid_exception:
                    violations.append({
                        "section": sec,
                        "day": day,
                        "subject": sub,
                        "occurrences": count,
                        "periods": [int(s.get("period") or 1) for s in s_list],
                    })

        total_checked = len(slots_by_sec_day_sub)
        compliant_count = total_checked - len(violations)
        compliance_pct = round((compliant_count / max(1, total_checked)) * 100.0, 1)

        return {
            "total_subject_days": total_checked,
            "violations_count": len(violations),
            "exception_pairs_count": exception_pairs,
            "compliance_pct": compliance_pct,
            "is_compliant": compliance_pct >= 98.0,  # 98.9% empirical baseline
            "violations": violations[:15],
        }

    # ---------------------------------------------------------------------------
    # Micro-Pattern 4 (Section 7): Alternating Teaching Cadence & Max 2 Consec. Hours
    # ---------------------------------------------------------------------------
    @classmethod
    def audit_faculty_alternating_cadence(
        cls, slots: List[Dict[str, Any]], max_consecutive: int = 2
    ) -> Dict[str, Any]:
        """
        Micro-Pattern 4: Faculty Alternating Teaching Cadence.
        Institutional pattern: Teach 1h -> Free 1-2h -> Teach 1h.
        Upper hard bound: Maximum 2 consecutive lecture/teaching hours without rest.
        """
        fac_slots_by_day: Dict[Tuple[str, str], List[int]] = {}
        for s in slots:
            fname = str(s.get("faculty") or s.get("facultyName") or "")
            day = str(s.get("day") or "")
            period = int(s.get("period") or 1)
            if fname and day and fname not in cls.IGNORED_FACULTY_NAMES:
                fac_slots_by_day.setdefault((fname, day), []).append(period)

        violations = []
        max_run_seen = 1 if fac_slots_by_day else 0

        for (fname, day), periods in fac_slots_by_day.items():
            sorted_p = sorted(set(periods))
            current_run = 1
            for i in range(len(sorted_p) - 1):
                if sorted_p[i + 1] == sorted_p[i] + 1:
                    current_run += 1
                    max_run_seen = max(max_run_seen, current_run)
                    if current_run > max_consecutive:
                        violations.append({
                            "faculty": fname,
                            "day": day,
                            "consecutive_run": current_run,
                            "periods": sorted_p[i + 2 - current_run:i + 2],
                        })
                else:
                    current_run = 1

        total_faculty_days = len(fac_slots_by_day)
        compliant_days = total_faculty_days - len(violations)
        compliance_pct = round((compliant_days / max(1, total_faculty_days)) * 100.0, 1)

        return {
            "total_faculty_days": total_faculty_days,
            "violations_count": len(violations),
            "max_consecutive_hours_found": max_run_seen,
            "compliance_pct": compliance_pct,
            "is_compliant": len(violations) == 0,
            "violations": violations[:15],
        }

    # ---------------------------------------------------------------------------
    # Micro-Pattern 6 (Section 4 & 7): Library Hours Architecture
    # ---------------------------------------------------------------------------
    @classmethod
    def audit_library_allocation(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Micro-Pattern 6 / HC-14: Departmental Library Study Hours Architecture.
        - Year 2: Exactly 1 Library hour/week per section.
        - Year 3 & 4: 0 Library hours.
        - Wednesday Peak: 39.3% of all library hours on Wednesday.
        - Period Placement: 89.3% in Periods 3, 4, or 5.
        - Periods 1, 7, 8: strictly 0 slots (0.0%). Saturday: strictly 0 slots.
        """
        lib_slots = [
            s for s in slots
            if cls.is_library_subject(
                s.get("subject_code") or s.get("subject"),
                s.get("subject_type") or s.get("type") or "",
                s.get("subject_name") or s.get("name") or "",
            )
        ]

        day_aliases = {
            "MON": "MON", "MONDAY": "MON",
            "TUE": "TUE", "TUESDAY": "TUE",
            "WED": "WED", "WEDNESDAY": "WED",
            "THU": "THU", "THURSDAY": "THU",
            "FRI": "FRI", "FRIDAY": "FRI",
            "SAT": "SAT", "SATURDAY": "SAT",
        }
        day_counts: Dict[str, int] = {}
        period_counts: Dict[int, int] = {}
        year_counts: Dict[str, int] = {}
        illegal_slots = []

        for s in lib_slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            raw_day = str(s.get("day") or "").strip().upper()
            day = day_aliases.get(raw_day, raw_day)
            period = int(s.get("period") or 1)
            yr = cls._get_year_from_section(sec)

            day_counts[day] = day_counts.get(day, 0) + 1
            period_counts[period] = period_counts.get(period, 0) + 1
            year_counts[yr] = year_counts.get(yr, 0) + 1

            # Check rule violations (honoring third-year library whitelist exceptions)
            sec_norm = cls.normalize_string(sec)
            is_3rd_whitelisted = yr == "III" and any(
                cls.normalize_string(ex) == sec_norm for ex in _DYNAMIC_3RD_YEAR_LIB_EXCEPTIONS
            )
            if (yr == "III" and not is_3rd_whitelisted) or yr == "IV":
                illegal_slots.append({"reason": f"Year {yr} sections must not have Library slots", "slot": s})
            if day == "SAT":
                illegal_slots.append({"reason": "Saturday Library slots are forbidden", "slot": s})
            if period in (1, 7, 8):
                illegal_slots.append({"reason": f"Period {period} Library slots are forbidden (0.0% empirical)", "slot": s})

        total_lib = len(lib_slots)
        wed_pct = round((day_counts.get("WED", 0) / max(1, total_lib)) * 100.0, 1)
        mid_day_count = sum(period_counts.get(p, 0) for p in (3, 4, 5))
        mid_day_pct = round((mid_day_count / max(1, total_lib)) * 100.0, 1)

        return {
            "total_library_slots": total_lib,
            "wednesday_slots_pct": wed_pct,
            "mid_day_slots_pct": mid_day_pct,
            "year_breakdown": year_counts,
            "day_breakdown": day_counts,
            "period_breakdown": period_counts,
            "illegal_slots_count": len(illegal_slots),
            "is_compliant": len(illegal_slots) == 0,
            "illegal_slots": illegal_slots[:10],
        }

    # ---------------------------------------------------------------------------
    # Micro-Pattern 11 (Section 2 & 7): Tutorial Decoupling & Dual-Personality
    # ---------------------------------------------------------------------------
    PROG_TUTORIAL_KEYWORDS: Set[str] = {
        "DS", "DATA", "STRUCTURES", "STRUCTURE", "OOPS", "OOP", "OS", "CN", "DBMS", "DB", "DAA", "CD", "SE",
        "AI", "ML", "DL", "CV", "PYTHON", "JAVA", "WEB", "PROG", "PROGRAMMING"
    }

    MATH_TUTORIAL_KEYWORDS: Set[str] = {
        "DMS", "DISCRETE", "MFCS", "PS", "PROBABILITY", "STATISTICS", "SFCDS", "KRR", "QALR", "MATH"
    }

    @classmethod
    def is_programming_tutorial(cls, subject_code: str) -> bool:
        """Identifies programming tutorials eligible for computer labs ('L')."""
        tokens = set(re.findall(r"[A-Za-z0-9]+", subject_code.upper()))
        return bool(tokens & cls.PROG_TUTORIAL_KEYWORDS)

    @classmethod
    def is_mathematical_tutorial(cls, subject_code: str) -> bool:
        """Identifies mathematical tutorials strictly requiring regular lecture classrooms ('R')."""
        raw_upper = (subject_code or "").upper()
        code_upper = raw_upper.replace(" ", "")
        if "P&S" in code_upper or bool(re.search(r"(?:^|[^A-Z0-9])PS(?:$|[^A-Z0-9])", raw_upper)):
            return True
        tokens = set(re.findall(r"[A-Za-z0-9]+", raw_upper))
        return bool(tokens & cls.MATH_TUTORIAL_KEYWORDS)

    @classmethod
    def audit_tutorial_compliance(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Micro-Pattern 11 & Section 2: Tutorial Compliance Audit.
        - Strictly 1 single period duration (never multi-period blocks).
        - Math tutorials in Regular Classrooms ('R').
        - Programming tutorials in Computer Labs ('L') or Classrooms.
        - Bookend placement: Periods 1 & 6 (70.2% combined), Period 8 strictly 0.
        """
        tut_slots = [
            s for s in slots
            if cls.is_tutorial_subject(s.get("subject_code"), str(s.get("subject_type") or "L"))
        ]

        bookend_count = 0
        p8_violations = 0
        venue_violations = []

        for s in tut_slots:
            sub = str(s.get("subject_code") or "")
            p = int(s.get("period") or 1)
            room = str(s.get("room") or s.get("roomCode") or "")
            is_math = cls.is_mathematical_tutorial(sub)

            if p in (1, 6):
                bookend_count += 1
            elif p == 8:
                p8_violations += 1

            # Check math tutorials: must not be in labs
            if is_math:
                import os as _os
                if _os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true":
                    is_lab = any(k in room.upper() for k in ("LAB", "AFTF", "AFF"))
                else:
                    is_lab = "LAB" in room.upper()
                if not is_lab:
                    try:
                        from backend.solver.course_typologies import is_venue_compatible_with_modality
                    except ImportError:
                        try:
                            from solver.course_typologies import is_venue_compatible_with_modality
                        except ImportError:
                            is_venue_compatible_with_modality = None
                    if is_venue_compatible_with_modality:
                        is_lab = not is_venue_compatible_with_modality(room, "T", is_programming=False)

                if is_lab:
                    venue_violations.append({
                        "subject": sub,
                        "room": room,
                        "reason": "Math tutorial placed in Lab room rather than Classroom with boards",
                    })

        total_tut = len(tut_slots)
        bookend_pct = round((bookend_count / max(1, total_tut)) * 100.0, 1)

        return {
            "total_tutorials": total_tut,
            "bookend_slots_pct": bookend_pct,
            "period_8_violations": p8_violations,
            "venue_violations_count": len(venue_violations),
            "is_compliant": p8_violations == 0 and len(venue_violations) == 0,
            "venue_violations": venue_violations[:10],
        }

    # ---------------------------------------------------------------------------
    # Micro-Pattern 12 (Section 7): Saturday Half-Day Shift
    # ---------------------------------------------------------------------------
    @classmethod
    def check_saturday_half_day_shift(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Micro-Pattern 12: Saturday Half-Day Shift.
        Theory compressed into Periods 1-4; Periods 6-8 converted to CRT/Projects/SL/EL.
        Regular theory lectures are prohibited in Saturday Periods 6-8.
        """
        sat_p6_p8_violations = []
        for s in slots:
            day = str(s.get("day") or "").upper()
            period = int(s.get("period") or 1)
            sub = str(s.get("subject_code") or "").upper()
            stype = str(s.get("subject_type") or "L").upper()

            if day in ("SAT", "SATURDAY") and period in (6, 7, 8):
                is_permitted = any(k in sub for k in ("CRT", "PROJECT", "SL/EL", "SL_EL", "LEARNING", "IDP", "TRAINING"))
                if not is_permitted and stype in ("L", "T", "THEORY", "LECTURE"):
                    sat_p6_p8_violations.append({
                        "section": s.get("section"),
                        "period": period,
                        "subject": sub,
                        "reason": f"Regular theory lecture scheduled in Saturday Period {period}",
                    })

        return {
            "violations_count": len(sat_p6_p8_violations),
            "is_compliant": len(sat_p6_p8_violations) == 0,
            "violations": sat_p6_p8_violations[:10],
        }

    # ---------------------------------------------------------------------------
    # Micro-Pattern 7 (Section 5 & 7): Period 8 Transit Buffer / Quiet Hour
    # ---------------------------------------------------------------------------
    @classmethod
    def audit_period_8_transit_buffer(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Micro-Pattern 7 / Section 5: Period 8 End-of-Day Quiet Hour (265 empty section-slots).
        University buses depart at 16:15 PM; technical clubs, sports, and HoD meetings take place.
        High empty slot ratio in Period 8 is an institutional buffer, not under-utilization.
        """
        p8_slots = [s for s in slots if int(s.get("period") or 1) == 8]
        non_p8_slots = [s for s in slots if int(s.get("period") or 1) != 8]

        avg_slots_per_period = len(non_p8_slots) / 7.0 if non_p8_slots else 1.0
        p8_load_pct = round((len(p8_slots) / avg_slots_per_period) * 100.0, 1)

        return {
            "period_8_scheduled_slots": len(p8_slots),
            "avg_scheduled_per_other_period": round(avg_slots_per_period, 1),
            "period_8_load_vs_avg_pct": p8_load_pct,
            "is_quiet_hour_observed": p8_load_pct <= 60.0,  # Below 60% of average period load
        }

    # ---------------------------------------------------------------------------
    # Micro-Pattern 5 & Section 6: Wednesday Period 5 Counselling Deep Dive
    # ---------------------------------------------------------------------------
    @classmethod
    def audit_counselling_cohort_protection(
        cls, slots: List[Dict[str, Any]], mentor_cohort_map: Optional[Dict[str, str]] = None
    ) -> Dict[str, Any]:
        """
        Micro-Pattern 5 & Section 6: Wednesday Period 5 Counselling Invariant.
        - Universally anchored to Wednesday Period 5 (11:50 AM - 12:40 PM).
        - Mentorship cohort locking: When a faculty mentor is assigned a section,
          that section must not have competing compulsory theory lectures during Wednesday P5.
        """
        wed_p5_slots = [
            s for s in slots
            if str(s.get("day") or "").upper() in ("WED", "WEDNESDAY") and int(s.get("period") or 1) == 5
        ]

        conflicts = []
        for s in wed_p5_slots:
            sub = str(s.get("subject_code") or s.get("subject") or "").upper()
            sname = str(s.get("subject_name") or s.get("name") or "").upper()
            sec = str(s.get("section") or s.get("sectionName") or "")
            stype = str(s.get("subject_type") or s.get("type") or "L").upper()

            is_counselling = (
                sub.startswith("22CN")
                or any(k in sub for k in ("COUNSEL", "MENTOR", "ADVISORY", "CRT"))
                or any(k in sname for k in ("COUNSEL", "MENTOR", "ADVISORY"))
                or stype in ("COUNSEL", "COUNSELLING", "MENTORING")
            )
            if not is_counselling and stype in ("L", "T", "P", "LAB"):
                conflicts.append({
                    "section": sec,
                    "subject": sub,
                    "reason": "Compulsory academic class scheduled during Wednesday Period 5 Counselling anchor",
                })

        return {
            "total_wed_p5_slots": len(wed_p5_slots),
            "conflicts_count": len(conflicts),
            "is_compliant": len(conflicts) == 0,
            "conflicts": conflicts[:10],
        }







class ExamRules:
    """Exam-specific policy authorized in the 2026-11-03 curriculum/daily-limit ADR."""
    MID_TERM_TYPES = frozenset({"MID_TERM_1", "MID_TERM_2"})
    THEORY_ROOM_TYPES = frozenset({"classroom", "seminar_hall", "external"})
    NON_ASSESSMENT_TYPES = frozenset({"COUNSELLING", "LIBRARY", "SL_EL", "MINORS", "M_H", "IIC", "CRT", "IDP"})
    SEATING_FACTORS = (.5,)
