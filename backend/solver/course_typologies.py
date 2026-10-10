"""
VFSTR ACSE Course Typologies, Pedagogical Modalities & 39 Physical Venues Registry.

Source Document: VFSTR_Timetable_Complete_Micro_Patterns_And_Venue_Audit.md
- Section 1: Course Modalities (L, P, T, LIB) & 5 Typologies (Comprehensive, Applied, Theoretical, Professional, Experiential)
- Section 2: Normal Classrooms vs Lab Classrooms, 1h Tutorial vs 2h Lab Decoupling
- Section 8: Physical Venue Classification Matrix (39 Physical Venues)
"""

from enum import Enum
from typing import Dict, List, Optional, Set, Tuple, Any
import re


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


# ---------------------------------------------------------------------------
# Section 8: The 39 Physical Venues Registry
# ---------------------------------------------------------------------------
PHYSICAL_VENUES_39: Dict[str, VenueSpec] = {
    # --- 12 Computer Labs (New Block) ---
    "NB604": VenueSpec("NB604", "NB", 6, 72, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (OOP, DS, AI), Prog. Tut."),
    "NB605": VenueSpec("NB605", "NB", 6, 72, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (OOP, DS, DBMS), Prog. Tut."),
    "NB606": VenueSpec("NB606", "NB", 6, 72, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (AI, ML, CN), Prog. Tut."),
    "NB611": VenueSpec("NB611", "NB", 6, 75, VenueType.LAB, {"P", "T_PROG", "T"}, "2h Labs (Data Science, Cloud), Tut."),
    "NB612": VenueSpec("NB612", "NB", 6, 75, VenueType.LAB, {"P", "T_PROG", "T"}, "2h Labs (Web Tech, Networks), Tut."),
    "NB613": VenueSpec("NB613", "NB", 6, 75, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (Data Engineering, Big Data)"),
    "NB615": VenueSpec("NB615", "NB", 6, 70, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (Cloud, Cyber Security)"),
    "NB616": VenueSpec("NB616", "NB", 6, 70, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (Web Technologies, OOP)"),
    "NB617": VenueSpec("NB617", "NB", 6, 70, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (Big Data, Image Processing)"),
    "NB215": VenueSpec("NB215", "NB", 2, 70, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (Systems Programming, OS)"),
    "NB216": VenueSpec("NB216", "NB", 2, 70, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (Data Structures, Python)"),
    "NB217": VenueSpec("NB217", "NB", 2, 70, VenueType.LAB, {"P", "T_PROG"}, "2h Labs (Web Tech, Cyber Security)"),

    # --- 3 GPU Labs (Applied Facilities) ---
    "AFTF-12": VenueSpec("AFTF-12", "AF", 3, 75, VenueType.GPU_LAB, {"P", "P_GPU"}, "2h/3h Labs: Deep Learning, GenAI"),
    "AFTF-13": VenueSpec("AFTF-13", "AF", 3, 75, VenueType.GPU_LAB, {"P", "P_GPU"}, "2h/3h Labs: Deep Learning, Vision"),
    "AFTF-14": VenueSpec("AFTF-14", "AF", 3, 75, VenueType.GPU_LAB, {"P", "P_GPU"}, "2h/3h Labs: Computer Vision, MLOps"),

    # --- 2 Project Labs (Applied Facilities) ---
    "AFF-09": VenueSpec("AFF-09", "AF", 1, 75, VenueType.PROJECT_LAB, {"P", "PROJECT", "IDP"}, "2h/3h Labs: Capstone IDP, IoT"),
    "AFF-10": VenueSpec("AFF-10", "AF", 1, 75, VenueType.PROJECT_LAB, {"P", "PROJECT", "QALR"}, "2h/3h Labs: Capstone Projects, QALR"),

    # --- 8 Regular Classrooms (New Block) ---
    "NB607": VenueSpec("NB607", "NB", 6, 72, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (Core AIML), Math Tut."),
    "NB614": VenueSpec("NB614", "NB", 6, 60, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (CS/DS Core), Math Tut."),
    "NB618": VenueSpec("NB618", "NB", 6, 70, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (AIML/CS Core), Math Tut."),
    "NB514-A": VenueSpec("NB514-A", "NB", 5, 70, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (Year 3/4 Core)"),
    "NB514-B": VenueSpec("NB514-B", "NB", 5, 70, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (Year 3/4 Core)"),
    "NB518": VenueSpec("NB518", "NB", 5, 70, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (Year 2/3 Core)"),
    "NB418": VenueSpec("NB418", "NB", 4, 70, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (Electives, Placement)"),
    "NB218": VenueSpec("NB218", "NB", 2, 70, VenueType.CLASSROOM, {"L", "T_MATH", "T"}, "1h Lectures (Year 2 Foundations)"),

    # --- 4 Small Classrooms (New Block) ---
    "NB402": VenueSpec("NB402", "NB", 4, 36, VenueType.SMALL_CLASSROOM, {"L", "T", "ELECTIVE"}, "Small Cohorts (IoT, CSBS, Electives)"),
    "NB502": VenueSpec("NB502", "NB", 5, 36, VenueType.SMALL_CLASSROOM, {"L", "T", "ELECTIVE"}, "Small Cohorts (CSBS, Data Science)"),
    "NB602": VenueSpec("NB602", "NB", 6, 36, VenueType.SMALL_CLASSROOM, {"L", "T", "ELECTIVE"}, "Small Cohorts (B.Sc, M.Sc, Elective)"),
    "NB619": VenueSpec("NB619", "NB", 6, 32, VenueType.SMALL_CLASSROOM, {"L", "T", "ELECTIVE"}, "Research Cohorts (M.Tech, Special)"),
}

# Add normalized short-code aliases for easy lookup (e.g., "604" -> NB604)
_SHORT_CODE_ALIASES: Dict[str, str] = {
    "604": "NB604", "605": "NB605", "606": "NB606", "611": "NB611", "612": "NB612",
    "613": "NB613", "615": "NB615", "616": "NB616", "617": "NB617", "215": "NB215",
    "216": "NB216", "217": "NB217", "AFTF12": "AFTF-12", "AFTF13": "AFTF-13",
    "AFTF14": "AFTF-14", "AFF09": "AFF-09", "AFF10": "AFF-10", "AFF-9": "AFF-09", "AFF9": "AFF-09", "607": "NB607",
    "614": "NB614", "618": "NB618", "514A": "NB514-A", "514B": "NB514-B",
    "514-A": "NB514-A", "514-B": "NB514-B", "518": "NB518", "418": "NB418",
    "218": "NB218", "402": "NB402", "502": "NB502", "602": "NB602", "619": "NB619",
}


def get_venue_spec(room_code: str) -> Optional[VenueSpec]:
    """Retrieves the VenueSpec for a room code or short code."""
    if not room_code:
        return None
    code_upper = room_code.upper().strip()
    if code_upper in PHYSICAL_VENUES_39:
        return PHYSICAL_VENUES_39[code_upper]
    alias = _SHORT_CODE_ALIASES.get(code_upper)
    if alias and alias in PHYSICAL_VENUES_39:
        return PHYSICAL_VENUES_39[alias]
    return None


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
        # Fallback heuristic if room is not in primary 39
        r_upper = room_code.upper()
        if m in ("P", "LAB", "PRACTICAL"):
            return "LAB" in r_upper or "AF" in r_upper
        return True

    if m in ("P", "LAB", "PRACTICAL"):
        return spec.venue_type in (VenueType.LAB, VenueType.GPU_LAB, VenueType.PROJECT_LAB)
    
    if m in ("T", "TUTORIAL"):
        if is_programming:
            # Programming tutorials have dual-personality (labs and classrooms)
            return True
        else:
            # Math/analytical tutorials strictly require regular classrooms with boards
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


def infer_typology_from_code(subject_code: str) -> CourseTypology:
    """Infers institutional typology from course code name keywords."""
    sc = subject_code.upper().strip()
    # 1. Comprehensive Core
    if any(k in sc for k in ("DS", "DATA STRUCTURES", "DBMS", "DATABASE", "OOP", "OOPS")):
        return CourseTypology.CORE_COMPREHENSIVE
    # 2. Pure Theoretical
    elif any(k in sc for k in ("DMS", "DISCRETE", "MFCS", "KRR", "MATHEMATICAL")):
        return CourseTypology.PURE_THEORETICAL
    # 3. Professional & Analytical
    elif any(k in sc for k in ("QALR", "APTITUDE", "REASONING")):
        return CourseTypology.PROFESSIONAL_ANALYTICAL
    # 4. Experiential Micro-courses
    elif any(k in sc for k in ("IIC", "IDP", "AGENTIC", "ENVIRONMENTAL", "PROJECT")):
        return CourseTypology.EXPERIENTIAL_MICRO
    # 5. Standard Applied Core default
    else:
        return CourseTypology.STANDARD_APPLIED
