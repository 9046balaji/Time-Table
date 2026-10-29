import re
from typing import Tuple, Dict, Optional, Set, List, Any, Callable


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
    "TEXT MINING": "TM",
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
    # Additional ACSE Academic Courses & Electives
    "OPTIMIZATION TECHNIQUES": "OT",
    "FOUNDATIONS OF DATA SCIENCE": "DSF",
    "FOUNDATIONS OF DATA SCIENCE AND EXPLORATORY DATA ANALYSIS": "DSF",
    "EXPLORATORY DATA ANALYSIS": "DSF",
    "WEB AND DATABASE SECURITY": "WDS",
    "ETHICS IN COMPUTING": "ECCS",
    "ETHICS IN COMPUTING AND CYBER SECURITY": "ECCS",
    "INTRUSION DETECTION": "ID&PS",
    "INTRUSION DETECTION AND PREVANTATION SYSTEMS": "ID&PS",
    "INTRUSION DETECTION AND PREVENTION SYSTEMS": "ID&PS",
    "AI INTEGRATED EMBEDDED SYSTEMS": "AI & IES",
    "AI INTEGRTED EMBEDDED SYSTEMS": "AI & IES",
    "CLOUD COMPUTING & ANALYTICS": "CCA",
    "CLOUD COMPUTING AND ANALYTICS": "CCA",
    "DIGITAL LOGIC & COMPUTER ORGANIZATION": "DLOC",
    "DIGITAL LOGIC AND COMPUTER ORGANIZATION": "DLOC",
    "MICROPROCESSORS AND MICROCONTROLLERS": "MPMC",
    "MATHEMATICAL FOUNDATIONS OF COMPUTER SCIENCE": "MFCS",
    "MATHEMATICAL FOUNDATIONS FOR CYBER SECURITY": "MFCS",
    "MATHEMATICAL FOUNDATIONS OF CYBER SECURITY": "MFCS",
    "KNOWLEDGE REPRESENTATION AND REASONING": "KRR",
    "INTER DEPARTMENTAL PROJECT": "IDP",
    "INTER DEPARTMENTAL PROJECT WITH AGENTIC TOOLS": "IDP",
    "INTRODUCTION TO INNOVATION, IP MANAGEMENT AND ENTREPRENEURSHIP": "IIMP",
    "INTRODUCTION TO INNOVATION, IP MANAGEMENT AND ENTREPRENEURSHIP (DEPARTMENT ELECTIVE)": "IIMP",
    "DATA MINING AND ANALYTICS": "DMA",
    "DATA MINING & ANALYTICS": "DMA",
    "POST QUANTUM CRYPTOGRAPHY": "PQC",
    "CODING COMPETENCY": "CC",
    "CODING COMPETENCY(CRT)": "CC",
    "CODING COMPETENCY (CRT)": "CC",
    "IOT ARCHITECTURE & PROTOCOLS": "IOT A & P",
    "IOT ARCHITECTURE AND PROTOCOLS": "IOT A & P",
    "APPLIED TIME SERIES ANALYSIS AND FORECASTING": "TSAF",
    "APPLIED TIME SERIES ANALYSIS AND FORECASTING (DE)": "TSAF",
}


def tokenize_name(name: Optional[str]) -> List[str]:
    """
    Splits a faculty name into lowercase alphanumeric word tokens,
    stripping honorifics, legend prefixes, and punctuation.
    """
    if not name:
        return []
    s = name.strip()
    s = re.sub(r'[\r\n].*', '', s).strip()
    s = s.rstrip('.').rstrip(':').rstrip(',').strip()
    s = re.sub(r'^\([A-Z&]+\)\s*:', '', s).strip()
    s = re.sub(r'^(dr\.|dr|prof\.|prof|mr\.|mr|ms\.|ms|mrs\.|mrs)\s*', '', s, flags=re.IGNORECASE)
    s = re.sub(r'[^a-zA-Z\s]', ' ', s)
    return [t.lower() for t in s.split() if t.strip()]


def canonical_faculty_key(raw: Optional[str]) -> str:
    """
    Produces a normalized alphanumeric string for unambiguous faculty identity resolution.
    Strips multiline artifacts, trailing punctuation, honorifics (Dr, Prof, Mr, Ms, Mrs),
    and non-alphanumeric characters, converting to lowercase.
    """
    if not raw:
        return ""
    tokens = tokenize_name(raw)
    return "".join(tokens)


def match_faculty_algorithmically(
    raw_name: str,
    faculty_list: List[Any],
    get_name: Optional[Callable[[Any], str]] = None
) -> Tuple[Optional[Any], float, str]:
    """
    Pure algorithmic, non-hardcoded resolution of raw faculty strings against candidate records.
    Enforces strict mathematical uniqueness: ANY non-exact match is immediately rejected
    if more than one candidate in the pool satisfies the criteria.
    """
    if not raw_name:
        return None, 0.0, "empty_raw_name"
        
    raw_tokens = tokenize_name(raw_name)
    if not raw_tokens:
        return None, 0.0, "no_valid_tokens"
        
    raw_key = "".join(raw_tokens)
    
    def _name_of(item: Any) -> str:
        if get_name:
            return get_name(item)
        if isinstance(item, dict):
            return item.get("name", "")
        return getattr(item, "name", str(item))

    # Precompute tokens and keys for candidates
    candidates_info = []
    for f in faculty_list:
        f_name = _name_of(f)
        f_tokens = tokenize_name(f_name)
        f_key = "".join(f_tokens)
        candidates_info.append((f, f_name, f_tokens, f_key))

    # Tier 1: Exact token sequence match (Score 1.0)
    for f, f_name, f_tokens, f_key in candidates_info:
        if f_tokens == raw_tokens:
            return f, 1.0, f"exact_tokens({f_name})"

    # Tier 2: Exact collapsed alphanumeric key match (Score 1.0)
    for f, f_name, f_tokens, f_key in candidates_info:
        if f_key == raw_key:
            return f, 1.0, f"exact_key({f_name})"

    # Tier 3: Algorithmic Initial Expansion Match (Score 0.95)
    # Checks if raw initial token(s) match candidate prefix/surname initial with identical core token
    initial_tokens = [t for t in raw_tokens if len(t) <= 2]
    core_tokens = [t for t in raw_tokens if len(t) >= 4]

    if initial_tokens and core_tokens:
        matches = []
        for f, f_name, f_tokens, f_key in candidates_info:
            f_core = [t for t in f_tokens if len(t) >= 4]
            if all(ct in f_core for ct in core_tokens):
                f_other = [t for t in f_tokens if t not in core_tokens]
                all_initials_matched = True
                for init in initial_tokens:
                    if not any(ot.startswith(init) for ot in f_other):
                        all_initials_matched = False
                        break
                if all_initials_matched:
                    matches.append((f, f_name))
        if len(matches) == 1:
            return matches[0][0], 0.95, f"unique_initial_expansion({matches[0][1]})"
        elif len(matches) > 1:
            return None, 0.0, f"ambiguous_initial_expansion({len(matches)}_candidates)"

    # Tier 4: Multi-token Subset Match (Score 0.90)
    # Checks if raw multi-word core uniquely matches candidate when an initial is omitted
    if len(raw_tokens) >= 2 and all(len(t) >= 4 for t in raw_tokens):
        matches = []
        for f, f_name, f_tokens, f_key in candidates_info:
            if all(rt in f_tokens for rt in raw_tokens):
                matches.append((f, f_name))
        if len(matches) == 1:
            return matches[0][0], 0.90, f"unique_multi_token_subset({matches[0][1]})"
        elif len(matches) > 1:
            return None, 0.0, f"ambiguous_multi_token_subset({len(matches)}_candidates)"

    # Tier 5: Unique Distinctive Core Token Match (Score 0.85)
    # Only for single distinctive tokens >= 6 characters with unique candidate match
    if len(raw_tokens) == 1 and len(raw_tokens[0]) >= 6:
        target = raw_tokens[0]
        matches = []
        for f, f_name, f_tokens, f_key in candidates_info:
            if target in f_tokens:
                matches.append((f, f_name))
        if len(matches) == 1:
            return matches[0][0], 0.85, f"unique_distinctive_token({matches[0][1]})"
        elif len(matches) > 1:
            return None, 0.0, f"ambiguous_single_token({len(matches)}_candidates)"

    return None, 0.0, "no_match"



def normalize_faculty_name(raw: Optional[str]) -> str:
    """
    Strips legend artefacts like '(P):' / '(L):' prefixes, leading dots,
    standardizes honorifics (e.g. 'Dr ' -> 'Dr. '), collapses whitespace,
    and removes trailing punctuation without hardcoded name substitutions.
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
    # Remove leading and trailing dots or commas
    name = name.lstrip('.').lstrip(',').rstrip('.').rstrip(',').rstrip(':').strip()
    # Collapse multiple spaces
    name = re.sub(r'\s+', ' ', name)
    # Standardize honorifics e.g. 'Dr ' -> 'Dr. '
    name = re.sub(r'^(Dr|Prof|Mr|Ms|Mrs)\s+', r'\1. ', name, flags=re.IGNORECASE)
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
        words = set(re.findall(r'[A-Z0-9]+', up))
        if words & {'TOTAL', 'HOURS', 'HOUR', 'NIL', 'NONE', 'OUTSOURCE', 'TRAINER'} or '***' in up:
            continue
        if norm.strip().upper() in {'LAB', 'LABS', 'PRACTICAL', 'LECTURE', 'TUTORIAL', 'DEPARTMENT ELECTIVE', 'MINOR', 'HONOR'}:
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
