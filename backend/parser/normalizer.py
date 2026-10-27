import re
from typing import Tuple, Dict, Optional, Set, List


# Full-title → short-code bridge (50+ subject variants from VFSTR ACSE)
SUBJECT_TITLE_TO_CODE: Dict[str, str] = {
    # Core II Year AIML
    "DATA STRUCTURES": "DS",
    "STATISTICAL FOUNDATION FOR COMPUTING": "SFCDS",
    "STATISTICAL FOUNDATION": "SFCDS",
    "DISCRETE MATHEMATICAL STRUCTURES": "DMS",
    "DISCRETE MATHEMATICAL": "DMS",
    "DISCRETE MATH": "DMS",
    "ARTIFICIAL INTELLIGENCE": "AI",
    "DATABASE MANAGEMENT SYSTEMS": "DBMS",
    "DATABASE MANAGEMENT": "DBMS",
    "OBJECT ORIENTED PROGRAMMING": "OOPS",
    "OBJECT-ORIENTED PROGRAMMING": "OOPS",
    "DATA ENGINEERING FOUNDATIONS": "DEF",
    "DATA ENGINEERING": "DEF",
    # III Year
    "DEEP LEARNING": "DL",
    "WEB TECHNOLOGIES": "WT",
    "COMPUTER VISION": "CV",
    "ADVANCED DATA STRUCTURES": "ADS",
    "ADVANCED DATA STRUCTURES AND ALGORITHMS": "ADS",
    "MACHINE LEARNING OPERATIONS": "MLOP",
    "MLOPS": "MLOP",
    "INTERDISCIPLINARY PROJECT": "IDP",
    "INTER DISCIPLINARY PROJECT": "IDP",
    "IDP PROJECT": "IDP",
    # IV Year
    "GENERATIVE AI": "GENAI",
    "GENERATIVE ARTIFICIAL INTELLIGENCE": "GENAI",
    "GEN AI": "GENAI",
    "CRYPTOGRAPHY AND NETWORK SECURITY": "CNS",
    "CRYPTOGRAPHY & NETWORK SECURITY": "CNS",
    "INTERNET OF THINGS": "IOT",
    "TECHNICAL MANAGEMENT": "TM",
    # Special / common
    "MACHINE LEARNING": "ML",
    "NATURAL LANGUAGE PROCESSING": "NLP",
    "REINFORCEMENT LEARNING": "RL",
    "CLOUD COMPUTING": "CC",
    "OPERATIONS RESEARCH": "OR",
    "QUANTITATIVE APTITUDE": "QALR",
    "QUANTITATIVE ANALYSIS": "QALR",
    "OPEN ELECTIVE": "OE",
    "CAREER READINESS TRAINING": "CRT",
    "INNOVATION AND INCUBATION": "IIC",
    "SELF LEARNING": "SL_EL",
    "SL/EL/IL": "SL_EL",
}


def canonical_faculty_key(raw: Optional[str]) -> str:
    """
    Produces a normalized alphanumeric string for unambiguous faculty identity resolution.
    Strips honorifics (Dr, Prof, Mr, Ms, Mrs), removes punctuation, and collapses whitespace.
    """
    if not raw:
        return ""
    s = raw.strip()
    s = re.sub(r'^(dr\.|dr|prof\.|prof|mr\.|mr|ms\.|ms|mrs\.|mrs)\s*', '', s, flags=re.IGNORECASE)
    s = re.sub(r'[^a-zA-Z0-9]', '', s).lower()
    return s


def normalize_faculty_name(raw: Optional[str]) -> str:
    """
    Strips legend artefacts like '(P):' / '(L):' prefixes, leading dots,
    standardizes honorifics (e.g. 'Dr ' -> 'Dr. '), collapses whitespace,
    and removes trailing punctuation.
    """
    if not raw:
        return ""
    name = raw.strip()
    if "\n" in name or "\r" in name:
        lines = [line.strip() for line in re.split(r"[\r\n]+", name) if line.strip()]
        name = lines[0] if lines else ""
        if not name:
            return ""

    # Remove type-prefix artefacts e.g. "(P):Dr. Name", "(T&P):Name"
    name = re.sub(r'^\([A-Z&]+\)\s*:', '', name).strip()
    # Standardize honorifics e.g. 'Dr ' -> 'Dr. '
    name = re.sub(r'^(Dr|Prof|Mr|Ms|Mrs)\s+', r'\1. ', name, flags=re.IGNORECASE)
    # Remove leading dots or commas
    name = name.lstrip('.').lstrip(',').strip()
    # Collapse multiple spaces
    name = re.sub(r'\s+', ' ', name)
    return name


def extract_lead_and_co_faculty(raw: Optional[str]) -> Tuple[str, List[str]]:
    """
    Takes a multiline or combined lab/tutorial cell string (Lead Faculty + TAs)
    and returns (lead_faculty_name, [co_faculty_and_ta_names]).
    """
    if not raw:
        return "", []
    raw_str = raw.strip()
    if not raw_str or raw_str in ['***', 'None', '-']:
        return "", []

    tokens = re.split(r'[\r\n,;&/]+|\band\b|\bwith\b', raw_str, flags=re.IGNORECASE)
    clean_names: List[str] = []
    seen: Set[str] = set()
    for t in tokens:
        t = re.sub(r'^\s*\d+[\.\)\-]\s*', '', t).strip()
        norm = normalize_faculty_name(t)
        if not norm or len(norm) < 3:
            continue
        up = norm.upper()
        if any(k in up for k in [
            'TOTAL', 'HOUR', 'NIL', 'NONE', 'N/A', '***',
            'LECTURE', 'TUTORIAL', 'PRACTICAL', 'LAB', 'DEPARTMENT ELECTIVE',
            'MINOR', 'HONOR', 'OUT SOURCE', 'OUTSOURCE', 'TRAINER'
        ]):
            continue
        key = canonical_faculty_key(norm)
        if key not in seen:
            seen.add(key)
            clean_names.append(norm)

    if not clean_names:
        return "", []
    return clean_names[0], clean_names[1:]


def extract_individual_faculty_names(raw: Optional[str]) -> List[str]:
    """
    Splits multiline cells and multi-instructor strings (Lead Faculty + TAs)
    into individual clean normalized faculty names.
    Handles newlines, commas, semicolons, ampersands, slashes, and 'and'.
    Filters out noise tokens like 'TOTAL', 'HOURS', 'NIL', '***'.
    """
    lead, co_fac = extract_lead_and_co_faculty(raw)
    result = []
    if lead:
        result.append(lead)
    result.extend(co_fac)
    return result


def normalize_room_code(raw: Optional[str]) -> str:
    """
    Standardizes room strings, correcting known typos (e.g. UFTF-13 -> AFTF-13),
    stripping lock annotations, and categorizing external seminar halls.
    """
    if not raw:
        return ""
    room = raw.strip().upper()

    # Typo correction: UFTF-13 -> AFTF-13
    if "UFTF-13" in room:
        room = room.replace("UFTF-13", "AFTF-13")

    # Lock annotation removal e.g. AFTF-12(LOCK)
    if "LOCK" in room:
        room = re.sub(r"\(.*LOCK.*\)", "", room, flags=re.IGNORECASE).strip()

    # External venues
    if ":" in room or "SEMINAR" in room or "P-BLOCK" in room:
        room = "EXTERNAL"

    return room


def normalize_subject_code(subj_part: Optional[str]) -> Tuple[str, str]:
    """
    Given a raw legend subject part like 'Data Structures(L)' or 'DS(T&P)',
    returns (clean_code, type_suffix) e.g. ('DS', '(L)') or ('DS', '(T&P)').
    """
    if not subj_part:
        return "", ""
    
    subj_str = subj_part.strip()
    subj_upper = subj_str.upper()

    # Extract type suffix
    suffix = ""
    for s in ["(T&P)", "(T)", "(P)", "(L)"]:
        if s in subj_upper:
            suffix = s
            break

    # Strip suffix from the text to get bare title
    bare = re.sub(r'\([A-Z&]+\)', '', subj_str).strip()
    bare_upper = bare.upper()

    # Direct short-code match check
    if len(bare) <= 8 and bare_upper.replace("-", "").replace("_", "").isalpha():
        return bare_upper, suffix

    # Full-title lookup
    for title, code in SUBJECT_TITLE_TO_CODE.items():
        if title in bare_upper:
            return code, suffix

    # Fallback: return first word as code
    first_word = bare_upper.split()[0] if bare_upper.split() else bare_upper
    return first_word, suffix


def normalize_section_name(raw: Optional[str]) -> str:
    """Standardizes section header text."""
    if not raw:
        return ""
    clean_name = raw.replace("\n", " ").strip()
    clean_name = re.sub(r"\s+", " ", clean_name)
    return clean_name
