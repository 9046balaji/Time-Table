"""
VFSTR ACSE Course Typologies, Pedagogical Modalities & 39 Physical Venues Registry.

Source Document: VFSTR_Timetable_Complete_Micro_Patterns_And_Venue_Audit.md
- Section 1: Course Modalities (L, P, T, LIB) & 5 Typologies (Comprehensive, Applied, Theoretical, Professional, Experiential)
- Section 2: Normal Classrooms vs Lab Classrooms, 1h Tutorial vs 2h Lab Decoupling
- Section 8: Physical Venue Classification Matrix (39 Physical Venues)

Empirical ground truth is database-driven via PostgreSQL `rooms` and `subjects` tables,
with master seed fallbacks in `data/seed/physical_venues.json` and `data/seed/master_subject_catalog.json`.
"""

import os
import json
import logging
import re
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple, Any

logger = logging.getLogger(__name__)


class CourseModality(str, Enum):
    """The 4 Primary Pedagogical Modalities (Section 1)."""
    THEORY = "L"           # 1h isolated lecture (67.5% of slots)
    LAB_PRACTICAL = "P"    # 2h or 3h continuous laboratory practical (21.4% of slots)
    TUTORIAL = "T"         # Strictly 1h single period problem session (8.4% of slots)
    LIBRARY = "LIB"        # 1h mid-day cognitive breather / study hour (2.8% of slots)


class CourseTypology(str, Enum):
    """The 5 Course Typologies & Structural Classifications (Section 1.1)."""
    CORE_COMPREHENSIVE = "CORE_COMPREHENSIVE"         # 2-2-2-2-4 (e.g. DS, DBMS, OOP) -> 6 contact hrs/wk
    STANDARD_APPLIED = "STANDARD_APPLIED"             # 3-0-2-4 (e.g. DL, CN, CV, Text Mining) -> 5 contact hrs/wk
    PURE_THEORETICAL = "PURE_THEORETICAL"             # 2-2-0-2-3 or 2-2-0-3 (e.g. DMS, MFCS, KRR) -> 4 contact hrs/wk
    PROFESSIONAL_ANALYTICAL = "PROFESSIONAL_ANALYTICAL" # 1-2-0-2 (e.g. QALR) -> 3 contact hrs/wk
    EXPERIENTIAL_MICRO = "EXPERIENTIAL_MICRO"         # 0-2-0-0-1 or 0-0-2-1 (e.g. IIC, IDP, Environmental) -> 2 contact hrs/wk


class VenueType(str, Enum):
    """Venue Classification Types (Section 8)."""
    LAB = "Lab"                         # Standard 70-75 seat computer lab
    GPU_LAB = "GPU"                     # High-power NVIDIA GPU cluster (AFTF-12..14)
    PROJECT_LAB = "Project"             # Capstone & specialized project lab (AFF-09..10)
    CLASSROOM = "Classroom"             # Standard 60-72 seat theory classroom
    SMALL_CLASSROOM = "Small_Classroom" # 32-36 seat specialized/elective room
    VIRTUAL = "Virtual"                 # Virtual venues (e.g. departmental library)


class VenueSpec:
    """Metadata specification for each physical venue."""
    def __init__(
        self,
        code: str,
        block: str,
        floor: int,
        capacity: int,
        venue_type: VenueType,
        compatible_modalities: Set[str],
        description: str,
    ):
        self.code = code
        self.block = block
        self.floor = floor
        self.capacity = capacity
        self.venue_type = venue_type
        self.compatible_modalities = compatible_modalities
        self.description = description

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "block": self.block,
            "floor": self.floor,
            "capacity": self.capacity,
            "venue_type": self.venue_type.value,
            "compatible_modalities": list(self.compatible_modalities),
            "description": self.description,
        }


try:
    from solver.seed_loader import (
        load_physical_venues_seed,
        load_master_subject_catalog_seed,
    )
except ImportError:
    from backend.solver.seed_loader import (
        load_physical_venues_seed,
        load_master_subject_catalog_seed,
    )

_RAW_VENUES = (
    load_physical_venues_seed()
    if os.getenv("ENABLE_LEGACY_VFSTR_ROOM_ALIASES", "false").strip().lower() == "true"
    else {}
)

# Populate the dynamic registry
PHYSICAL_VENUES_39: Dict[str, VenueSpec] = {}
_SHORT_CODE_ALIASES: Dict[str, str] = {}

for _k, _data in _RAW_VENUES.items():
    _v_type_str = _data.get("venue_type", "Classroom")
    _vtype = VenueType.CLASSROOM
    for _vt in VenueType:
        if _vt.value.lower() == _v_type_str.lower() or _vt.name.lower() == _v_type_str.lower():
            _vtype = _vt
            break

    _fl_raw = str(_data.get("floor", 6)).upper()
    try:
        _floor_int = 3 if "AFTF" in _fl_raw else (1 if "AFF" in _fl_raw else int(re.sub(r"[^0-9]", "", _fl_raw) or 6))
    except Exception:
        _floor_int = 6

    _spec = VenueSpec(
        code=_data["code"],
        block=_data.get("building", _data.get("block", "NB")),
        floor=_floor_int,
        capacity=int(_data.get("capacity", 60)),
        venue_type=_vtype,
        compatible_modalities=set(_data.get("allowed_modalities", ["L", "T"])),
        description=_data.get("description", ""),
    )
    # Register by canonical code and aliases
    PHYSICAL_VENUES_39[_data["code"].upper()] = _spec
    for _alias in _data.get("aliases", []):
        _alias_u = _alias.upper().strip()
        PHYSICAL_VENUES_39[_alias_u] = _spec
        _SHORT_CODE_ALIASES[_alias_u] = _data["code"].upper()


def get_venue_spec(room_code: str) -> Optional[VenueSpec]:
    """Retrieves the VenueSpec for a room code or short code, honoring DB room overrides."""
    if not room_code:
        return None
    code_upper = room_code.upper().strip()

    try:
        from solver.constraints import ConstraintRules
    except ImportError:
        from backend.solver.constraints import ConstraintRules

    canon = code_upper
    try:
        canon = ConstraintRules.canonical_room_code(code_upper) or code_upper
    except Exception:
        pass

    spec = (
        PHYSICAL_VENUES_39.get(code_upper)
        or PHYSICAL_VENUES_39.get(_SHORT_CODE_ALIASES.get(code_upper, ""))
        or PHYSICAL_VENUES_39.get(canon)
        or PHYSICAL_VENUES_39.get(_SHORT_CODE_ALIASES.get(canon, ""))
    )

    try:
        from app.services.constraint_context_service import ConstraintContextService
        gpu_rooms = ConstraintContextService.get_canonical_gpu_lab_rooms()
        lab_rooms = ConstraintContextService.get_canonical_lab_rooms()
        cls_rooms = ConstraintContextService.get_canonical_classroom_rooms()
        blocks = ConstraintContextService.get_room_to_block()
        floors = ConstraintContextService.get_room_to_floor()

        in_db_gpu = canon in gpu_rooms or code_upper in gpu_rooms
        in_db_lab = canon in lab_rooms or code_upper in lab_rooms
        in_db_cls = canon in cls_rooms or code_upper in cls_rooms

        if in_db_gpu or in_db_lab or in_db_cls:
            if in_db_gpu:
                vtype = VenueType.GPU_LAB
                mods = {"P", "L", "T"}
            elif in_db_lab:
                vtype = spec.venue_type if (spec and spec.venue_type in (VenueType.PROJECT_LAB, VenueType.GPU_LAB)) else VenueType.LAB
                mods = {"P", "L", "T"}
            else:
                vtype = spec.venue_type if (spec and spec.venue_type == VenueType.SMALL_CLASSROOM) else VenueType.CLASSROOM
                mods = {"L", "T"}
            blk = blocks.get(canon) or blocks.get(code_upper) or (spec.block if spec else "NB")
            flr = floors.get(canon) or floors.get(code_upper) or (spec.floor if spec else 6)
            cap = spec.capacity if spec else 60
            desc = spec.description if spec else f"DB Venue {canon}"
            return VenueSpec(
                code=spec.code if spec else canon,
                block=str(blk),
                floor=int(flr),
                capacity=int(cap),
                venue_type=vtype,
                compatible_modalities=mods,
                description=desc,
            )
    except Exception:
        pass

    return spec


def is_venue_compatible_with_modality(
    room_code: str, modality: str, is_programming: bool = False
) -> bool:
    """
    Checks venue compatibility according to Section 2 (Tutorial Decoupling) and Section 8.
    - Theory ('L'): Allowed in Classroom and Small Classroom.
    - Practical ('P'): Allowed in Lab, GPU Lab, and Project Lab.
    - Tutorial ('T'):
        - Math Tutorial: Regular Classrooms only.
        - Programming Tutorial: Allowed in Computer Labs and Classrooms.
    - Library ('LIB'): Virtual / Departmental Library (no physical lecture venue conflict).
    """
    m = modality.upper().strip()
    if m in ("LIB", "LIBRARY", "SL_EL", "SL/EL"):
        return True

    spec = get_venue_spec(room_code)
    if not spec:
        r_upper = room_code.upper().strip()
        if m in ("P", "LAB", "PRACTICAL"):
            return (
                bool(re.search(r"(?:^|[^A-Z0-9])LAB(?:$|[^A-Z0-9])", r_upper))
                or r_upper.startswith(("AFTF", "AFF"))
            )
        return True

    if m in ("P", "LAB", "PRACTICAL"):
        return spec.venue_type in (VenueType.LAB, VenueType.GPU_LAB, VenueType.PROJECT_LAB)

    if m in ("T", "TUTORIAL"):
        if is_programming:
            return True
        else:
            return spec.venue_type in (VenueType.CLASSROOM, VenueType.SMALL_CLASSROOM)

    if m in ("L", "LECTURE", "THEORY"):
        return spec.venue_type in (VenueType.CLASSROOM, VenueType.SMALL_CLASSROOM)

    return True


# ---------------------------------------------------------------------------
# Section 1.1: Course Typology Classifier & Footprint Validator
# ---------------------------------------------------------------------------
def classify_course_typology(
    lecture_hours: int,
    tutorial_hours: int,
    practical_hours: int,
    self_learning_hours: int = 0,
) -> Tuple[CourseTypology, int]:
    """
    Classifies a course into one of the 5 institutional typologies based on (L, T, P, SL) footprint.
    Returns (CourseTypology, total_contact_hours).
    """
    total_contact = lecture_hours + tutorial_hours + practical_hours

    if lecture_hours == 2 and tutorial_hours == 2 and practical_hours >= 2:
        return CourseTypology.CORE_COMPREHENSIVE, total_contact
    elif lecture_hours >= 3 and tutorial_hours == 0 and practical_hours >= 2:
        return CourseTypology.STANDARD_APPLIED, total_contact
    elif lecture_hours == 2 and tutorial_hours == 2 and practical_hours == 0:
        return CourseTypology.PURE_THEORETICAL, total_contact
    elif lecture_hours == 1 and tutorial_hours == 2 and practical_hours == 0:
        return CourseTypology.PROFESSIONAL_ANALYTICAL, total_contact
    elif total_contact <= 2 and (tutorial_hours == 2 or practical_hours == 2):
        return CourseTypology.EXPERIENTIAL_MICRO, total_contact
    else:
        # Generic heuristic classification
        if practical_hours >= 2 and tutorial_hours >= 1:
            return CourseTypology.CORE_COMPREHENSIVE, total_contact
        elif practical_hours >= 2:
            return CourseTypology.STANDARD_APPLIED, total_contact
        elif tutorial_hours >= 1 and practical_hours == 0:
            return CourseTypology.PURE_THEORETICAL, total_contact
        else:
            return CourseTypology.STANDARD_APPLIED, total_contact


# Cache master catalog subjects by code and aliases only when legacy aliases are opted in
_MASTER_CATALOG_DATA = (
    load_master_subject_catalog_seed()
    if os.getenv("ENABLE_LEGACY_VFSTR_SUBJECT_ALIASES", "false").strip().lower() == "true"
    else []
)
_CATALOG_BY_CODE: Dict[str, Dict[str, Any]] = {}
_CATALOG_BY_ALIAS: Dict[str, Dict[str, Any]] = {}

for _entry in _MASTER_CATALOG_DATA:
    if isinstance(_entry, dict) and "code" in _entry:
        _c_code = _entry["code"].upper().strip()
        _CATALOG_BY_CODE[_c_code] = _entry
        for _alias in _entry.get("title_aliases", []):
            _CATALOG_BY_ALIAS[_alias.upper().strip()] = _entry


def infer_typology_from_code(subject_code: str) -> CourseTypology:
    """
    Infers institutional typology from official curriculum catalog or database,
    evaluating (L, T, P) contact footprint.
    """
    if not subject_code:
        return CourseTypology.STANDARD_APPLIED
    sc = subject_code.upper().strip()

    # 1. Look up course in master curriculum catalog
    course = _CATALOG_BY_CODE.get(sc) or _CATALOG_BY_ALIAS.get(sc)
    if course:
        l = course.get("lecture_hours", 3)
        t = course.get("tutorial_hours", 0)
        p = course.get("lab_hours", 0)
        sl = course.get("self_learning_hours", 0)
        typology, _ = classify_course_typology(l, t, p, sl)
        return typology

    # 2. Heuristic fallback based on tokenized/anchored curriculum prefixes & categories
    clean_sc = re.sub(r"\s*[\(\[](?:L|T|P|L&T|P&T|T&P)[\)\]]", "", sc).strip()
    tokens = set(re.findall(r"[A-Z0-9]+", clean_sc))
    if (
        tokens & {"IIC", "IDP", "AGENTIC", "ENVIRONMENTAL", "PROJECT"}
        or clean_sc.startswith(("22TP1", "22TP2", "22SA"))
    ):
        return CourseTypology.EXPERIENTIAL_MICRO
    elif (
        tokens & {"QALR", "APTITUDE", "REASONING"}
        or clean_sc.startswith("22EN")
    ):
        return CourseTypology.PROFESSIONAL_ANALYTICAL
    elif tokens & {"DMS", "DISCRETE", "MFCS", "KRR", "MATHEMATICAL"}:
        return CourseTypology.PURE_THEORETICAL
    elif (
        tokens & {"DS", "DBMS", "DATABASE", "OOP", "OOPS"}
        or "DATA STRUCTURES" in clean_sc
    ):
        return CourseTypology.CORE_COMPREHENSIVE
    else:
        return CourseTypology.STANDARD_APPLIED
