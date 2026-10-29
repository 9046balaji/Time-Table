"""
backend/solver/combined_cohorts.py
Canonical Registry of Cross-Section Combined Class Directives & Section Anchor Venues.

Source: VFSTR_Timetable_Master_Pattern_Report.md (Section 4.4 & Section 5.3).
Empirical ground truth extracted from:
1. 'Section wise Faculty Allotment for 26 - 27 I Semester 01.09.2026 (2).xlsx'
2. 'ROOMS TIME TABLE.xlsx'
"""

from typing import List, Dict, Any, Optional, Set, Tuple


# ===========================================================================
# 1. The 26 Cross-Section Combined Class Directives (Section 4.4, HC-13)
# ===========================================================================

OFFICIAL_COMBINED_COHORT_DIRECTIVES: List[Dict[str, Any]] = [
    # 1. II CSBS + II DS-A: Probability and Statistics in 607
    {
        "id": "COMB_01",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II DS-A"],
        "subject_name": "Probability and Statistics",
        "subject_code": "PS",
        "designated_room": "607",
        "room_capacity_needed": 72,
    },
    # 2. II CSBS + II CS-A: Data Structures in 607
    {
        "id": "COMB_02",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II CS-A"],
        "subject_name": "Data Structures",
        "subject_code": "DS",
        "designated_room": "607",
        "room_capacity_needed": 72,
    },
    # 3. II CSBS + II DS-A: Database Management Systems in 607
    {
        "id": "COMB_03",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II DS-A"],
        "subject_name": "Database Management Systems",
        "subject_code": "DBMS",
        "designated_room": "607",
        "room_capacity_needed": 72,
    },
    # 4. II CSBS + II DS-B: Object Oriented Programming in 607
    {
        "id": "COMB_04",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II DS-B"],
        "subject_name": "Object Oriented Programming",
        "subject_code": "OOP",
        "designated_room": "607",
        "room_capacity_needed": 72,
    },
    # 5. II CSBS + III B.Sc Data Science: Operating Systems in 607
    {
        "id": "COMB_05",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["III BS(DS)"],
        "subject_name": "Operating Systems",
        "subject_code": "OS",
        "designated_room": "607",
        "room_capacity_needed": 72,
    },
    # 6. II IoT + II CS-B: Data Structures in 614
    {
        "id": "COMB_06",
        "primary_section": "II IOT-A",
        "secondary_sections": ["II CS-B"],
        "subject_name": "Data Structures",
        "subject_code": "DS",
        "designated_room": "614",
        "room_capacity_needed": 60,
    },
    # 7. II IoT + II DS-B: Database Management Systems in 614
    {
        "id": "COMB_07",
        "primary_section": "II IOT-A",
        "secondary_sections": ["II DS-B"],
        "subject_name": "Database Management Systems",
        "subject_code": "DBMS",
        "designated_room": "614",
        "room_capacity_needed": 60,
    },
    # 8. III AIML-F + II M.Sc Data Science: Deep Learning in AFTF-12
    {
        "id": "COMB_08",
        "primary_section": "III AIML-F",
        "secondary_sections": ["II MSC"],
        "subject_name": "Deep Learning",
        "subject_code": "DL",
        "designated_room": "AFTF-12",
        "room_capacity_needed": 75,
    },
    # 9. III AIML-F + II M.Sc Data Science: Fundamentals of Image Processing in AFTF-12
    {
        "id": "COMB_09",
        "primary_section": "III AIML-F",
        "secondary_sections": ["II MSC"],
        "subject_name": "Fundamentals of Image Processing",
        "subject_code": "FIP",
        "designated_room": "AFTF-12",
        "room_capacity_needed": 75,
    },
    # 10. III IoT + II M.Sc Data Science: Mobile Application Development in 402
    {
        "id": "COMB_10",
        "primary_section": "III IOT-A",
        "secondary_sections": ["II MSC"],
        "subject_name": "Mobile Application Development",
        "subject_code": "MAD",
        "designated_room": "402",
        "room_capacity_needed": 36,
    },
    # 11. III CSBS + IV CSBS: AI for Problem Solving in 502
    {
        "id": "COMB_11",
        "primary_section": "III CSBS-A",
        "secondary_sections": ["IV CSBS-A"],
        "subject_name": "AI for Problem Solving",
        "subject_code": "AIPS",
        "designated_room": "502",
        "room_capacity_needed": 36,
    },
    # 12. IV CSBS + II M.Sc Data Science: Big Data Analytics in 502
    {
        "id": "COMB_12",
        "primary_section": "IV CSBS-A",
        "secondary_sections": ["II MSC"],
        "subject_name": "Big Data Analytics",
        "subject_code": "BDA",
        "designated_room": "502",
        "room_capacity_needed": 36,
    },
    # 13. I B.S Data Science + I M.Sc Data Science: Statistics for Data Science - I in 602
    {
        "id": "COMB_13",
        "primary_section": "I BS(DS)",
        "secondary_sections": ["I MSC"],
        "subject_name": "Statistics for Data Science - I",
        "subject_code": "SFDS-1",
        "designated_room": "602",
        "room_capacity_needed": 36,
    },
    # 14. I B.S Data Science + I M.Sc Data Science: Agentic AI Tools in 602
    {
        "id": "COMB_14",
        "primary_section": "I BS(DS)",
        "secondary_sections": ["I MSC"],
        "subject_name": "Agentic AI Tools",
        "subject_code": "AIT",
        "designated_room": "602",
        "room_capacity_needed": 36,
    },
    # 15. III B.S Data Science + II M.Sc Data Science: Fundamentals of Image Processing in 602
    {
        "id": "COMB_15",
        "primary_section": "III BS(DS)",
        "secondary_sections": ["II MSC"],
        "subject_name": "Fundamentals of Image Processing",
        "subject_code": "FIP",
        "designated_room": "602",
        "room_capacity_needed": 36,
    },
    # 16. III B.S Data Science + II CSBS: Operating Systems in 602
    {
        "id": "COMB_16",
        "primary_section": "III BS(DS)",
        "secondary_sections": ["II CSBS-A"],
        "subject_name": "Operating Systems",
        "subject_code": "OS",
        "designated_room": "602",
        "room_capacity_needed": 36,
    },
    # 17. II B.Tech CS-A + II B.Tech CS-B: Quantitative Aptitude & Logical Reasoning in 514-A
    {
        "id": "COMB_17",
        "primary_section": "II CS-A",
        "secondary_sections": ["II CS-B"],
        "subject_name": "Quantitative Aptitude & Logical Reasoning",
        "subject_code": "QALR",
        "designated_room": "514-A",
        "room_capacity_needed": 70,
    },
    # 18. II DS-A + II DS-B: Quantitative Aptitude & Logical Reasoning in 514-B
    {
        "id": "COMB_18",
        "primary_section": "II DS-A",
        "secondary_sections": ["II DS-B"],
        "subject_name": "Quantitative Aptitude & Logical Reasoning",
        "subject_code": "QALR",
        "designated_room": "514-B",
        "room_capacity_needed": 70,
    },
    # 19. III CS-A + III DS-A: Generative AI in AFTF-13
    {
        "id": "COMB_19",
        "primary_section": "III CS-A",
        "secondary_sections": ["III DS-A"],
        "subject_name": "Generative AI",
        "subject_code": "GENAI",
        "designated_room": "AFTF-13",
        "room_capacity_needed": 75,
    },
    # 20. III CS-A + III DS-B: Natural Language Processing in AFTF-14
    {
        "id": "COMB_20",
        "primary_section": "III CS-A",
        "secondary_sections": ["III DS-B"],
        "subject_name": "Natural Language Processing",
        "subject_code": "NLP",
        "designated_room": "AFTF-14",
        "room_capacity_needed": 75,
    },
    # 21. IV CS-A + IV DS-A: Cloud Architecture & DevOps in 618
    {
        "id": "COMB_21",
        "primary_section": "IV CS-A",
        "secondary_sections": ["IV DS-A"],
        "subject_name": "Cloud Architecture & DevOps",
        "subject_code": "CAD",
        "designated_room": "618",
        "room_capacity_needed": 70,
    },
    # 22. II BS(DS) + II MSC: Advanced Database Systems in 501
    {
        "id": "COMB_22",
        "primary_section": "II BS(DS)",
        "secondary_sections": ["II MSC"],
        "subject_name": "Advanced Database Systems",
        "subject_code": "ADBS",
        "designated_room": "501",
        "room_capacity_needed": 63,
    },
    # 23. I MTECH + II MTECH: Research Methodologies & IPR in 601
    {
        "id": "COMB_23",
        "primary_section": "I MTECH",
        "secondary_sections": ["II MTECH"],
        "subject_name": "Research Methodologies & IPR",
        "subject_code": "RM-IPR",
        "designated_room": "601",
        "room_capacity_needed": 30,
    },
    # 24. III AIML-A + III AIML-B: Minor/Honor Cryptography in 218
    {
        "id": "COMB_24",
        "primary_section": "III AIML-A",
        "secondary_sections": ["III AIML-B"],
        "subject_name": "Cryptography & Network Security",
        "subject_code": "CNS",
        "designated_room": "218",
        "room_capacity_needed": 70,
    },
    # 25. III AIML-C + III AIML-D: Minor/Honor Machine Learning in 219
    {
        "id": "COMB_25",
        "primary_section": "III AIML-C",
        "secondary_sections": ["III AIML-D"],
        "subject_name": "Applied Machine Learning",
        "subject_code": "AML",
        "designated_room": "219",
        "room_capacity_needed": 70,
    },
    # 26. III AIML-E + III AIML-G: Minor/Honor Agentic Systems in 418
    {
        "id": "COMB_26",
        "primary_section": "III AIML-E",
        "secondary_sections": ["III AIML-G"],
        "subject_name": "Agentic Systems & Automation",
        "subject_code": "ASA",
        "designated_room": "418",
        "room_capacity_needed": 70,
    },
]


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
    for d in OFFICIAL_COMBINED_COHORT_DIRECTIVES:
        sec_ids = [d["primary_section"]] + list(d["secondary_sections"])
        raw_room = d.get("designated_room")
        canon_room = ConstraintRules.canonical_room_code(raw_room) if raw_room else None
        groups.append({
            "group_id": d["id"],
            "section_ids": sec_ids,
            "subject_ids": [d["subject_code"], d["subject_name"]],
            "room_id": canon_room,
            "capacity_needed": d["room_capacity_needed"],
        })
    return groups


# ===========================================================================
# 2. Section "Home Room" / Venue Anchoring Registry (Section 5.3, SC-05)
# ===========================================================================

SECTION_ANCHOR_ROOMS: Dict[str, str] = {
    # 4th Year Anchors
    "IV DS-A": "613", "IV DS": "613", "4DS": "613",
    "IV CS-A": "606", "IV CS": "606", "4CS": "606",
    "IV CSBS-A": "502", "IV CSBS": "502", "4CSBS": "502",
    "IV AIML-A": "514-A", "IV AIML-B": "514-B", "IV AIML-C": "518",
    "IV AIML-D": "618", "IV AIML-E": "614",

    # 3rd Year Anchors
    "III CSBS-A": "502", "III CSBS": "502", "3CSBS": "502",
    "III IOT-A": "402", "III IOT": "402", "3IOT": "402",
    "III CS-A": "618", "III CS": "618", "3CS": "618",
    "III DS-A": "501", "III DS-B": "501-A",
    "III AIML-A": "218", "III AIML-B": "219", "III AIML-C": "418",
    "III AIML-D": "514", "III AIML-E": "518", "III AIML-F": "AFTF-12", "III AIML-G": "AFTF-13",

    # 2nd Year Anchors (Anchored on NB 6th Floor to minimize transit)
    "II AIML-A": "604", "II AIML-B": "605",
    "II AIML-C": "611", "2AC": "611",
    "II AIML-D": "612", "II AIML-E": "615", "II AIML-F": "616",
    "II AIML-G": "617", "II AIML-H": "601", "II AIML-I": "606",
    "II AIML-J": "608", "II AIML-K": "613", "II AIML-L": "619",
    "II DS-A": "613", "2DSA": "613",
    "II DS-B": "614",
    "II CSBS-A": "607", "II CSBS": "607", "2CSBS": "607",
    "II IOT-A": "614", "II IOT": "614", "2IOT": "614",
    "II CS-A": "218", "II CS-B": "219",

    # Allied & Specialized Programs
    "I BS(DS)": "602", "II BS(DS)": "501", "III BS(DS)": "602",
    "I MSC": "602", "II MSC": "502",
    "I MTECH": "601", "II MTECH": "601",
}


_DEFAULT_SECTION_ANCHOR_ROOMS: Dict[str, str] = SECTION_ANCHOR_ROOMS
_DEFAULT_COMBINED_COHORTS: List[Dict[str, Any]] = OFFICIAL_COMBINED_COHORT_DIRECTIVES


def get_official_combined_cohort_directives() -> List[Dict[str, Any]]:
    """Fetches combined cohort directives dynamically from PostgreSQL context, falling back to defaults."""
    try:
        from app.services.constraint_context_service import ConstraintContextService
        cohorts = ConstraintContextService.get_combined_cohorts()
        if cohorts:
            return cohorts
    except Exception:
        pass
    return OFFICIAL_COMBINED_COHORT_DIRECTIVES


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
