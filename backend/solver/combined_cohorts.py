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
    # 1. II CSBS + II DS-A: Probability and Statistics in NB607
    {
        "id": "COMB_01",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II DS-A"],
        "subject_name": "Probability and Statistics",
        "subject_code": "PS",
        "designated_room": "NB607",
        "room_capacity_needed": 72,
    },
    # 2. II CSBS + II CS-A: Data Structures in NB607
    {
        "id": "COMB_02",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II CS-A"],
        "subject_name": "Data Structures",
        "subject_code": "DS",
        "designated_room": "NB607",
        "room_capacity_needed": 72,
    },
    # 3. II CSBS + II DS-A: Database Management Systems in NB607
    {
        "id": "COMB_03",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II DS-A"],
        "subject_name": "Database Management Systems",
        "subject_code": "DBMS",
        "designated_room": "NB607",
        "room_capacity_needed": 72,
    },
    # 4. II CSBS + II DS-B: Object Oriented Programming in NB607
    {
        "id": "COMB_04",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["II DS-B"],
        "subject_name": "Object Oriented Programming",
        "subject_code": "OOP",
        "designated_room": "NB607",
        "room_capacity_needed": 72,
    },
    # 5. II CSBS + III B.Sc Data Science: Operating Systems in NB607
    {
        "id": "COMB_05",
        "primary_section": "II CSBS-A",
        "secondary_sections": ["III BS(DS)"],
        "subject_name": "Operating Systems",
        "subject_code": "OS",
        "designated_room": "NB607",
        "room_capacity_needed": 72,
    },
    # 6. II IoT + II CS-B: Data Structures in NB614
    {
        "id": "COMB_06",
        "primary_section": "II IOT-A",
        "secondary_sections": ["II CS-B"],
        "subject_name": "Data Structures",
        "subject_code": "DS",
        "designated_room": "NB614",
        "room_capacity_needed": 60,
    },
    # 7. II IoT + II DS-B: Database Management Systems in NB614
    {
        "id": "COMB_07",
        "primary_section": "II IOT-A",
        "secondary_sections": ["II DS-B"],
        "subject_name": "Database Management Systems",
        "subject_code": "DBMS",
        "designated_room": "NB614",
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
    # 10. III IoT + II M.Sc Data Science: Mobile Application Development in NB402
    {
        "id": "COMB_10",
        "primary_section": "III IOT-A",
        "secondary_sections": ["II MSC"],
        "subject_name": "Mobile Application Development",
        "subject_code": "MAD",
        "designated_room": "NB402",
        "room_capacity_needed": 36,
    },
    # 11. III CSBS + IV CSBS: AI for Problem Solving in NB502
    {
        "id": "COMB_11",
        "primary_section": "III CSBS-A",
        "secondary_sections": ["IV CSBS-A"],
        "subject_name": "AI for Problem Solving",
        "subject_code": "AIPS",
        "designated_room": "NB502",
        "room_capacity_needed": 36,
    },
    # 12. IV CSBS + II M.Sc Data Science: Big Data Analytics in NB502
    {
        "id": "COMB_12",
        "primary_section": "IV CSBS-A",
        "secondary_sections": ["II MSC"],
        "subject_name": "Big Data Analytics",
        "subject_code": "BDA",
        "designated_room": "NB502",
        "room_capacity_needed": 36,
    },
    # 13. I B.S Data Science + I M.Sc Data Science: Statistics for Data Science - I in NB602
    {
        "id": "COMB_13",
        "primary_section": "I BS(DS)",
        "secondary_sections": ["I MSC"],
        "subject_name": "Statistics for Data Science - I",
        "subject_code": "SFDS-1",
        "designated_room": "NB602",
        "room_capacity_needed": 36,
    },
    # 14. I B.S Data Science + I M.Sc Data Science: Agentic AI Tools in NB602
    {
        "id": "COMB_14",
        "primary_section": "I BS(DS)",
        "secondary_sections": ["I MSC"],
        "subject_name": "Agentic AI Tools",
        "subject_code": "AIT",
        "designated_room": "NB602",
        "room_capacity_needed": 36,
    },
    # 15. III B.S Data Science + II M.Sc Data Science: Fundamentals of Image Processing in NB602
    {
        "id": "COMB_15",
        "primary_section": "III BS(DS)",
        "secondary_sections": ["II MSC"],
        "subject_name": "Fundamentals of Image Processing",
        "subject_code": "FIP",
        "designated_room": "NB602",
        "room_capacity_needed": 36,
    },
    # 16. III B.S Data Science + II CSBS: Operating Systems in NB602
    {
        "id": "COMB_16",
        "primary_section": "III BS(DS)",
        "secondary_sections": ["II CSBS-A"],
        "subject_name": "Operating Systems",
        "subject_code": "OS",
        "designated_room": "NB602",
        "room_capacity_needed": 36,
    },
    # 17. II B.Tech CS-A + II B.Tech CS-B: Quantitative Aptitude & Logical Reasoning in NB514-A
    {
        "id": "COMB_17",
        "primary_section": "II CS-A",
        "secondary_sections": ["II CS-B"],
        "subject_name": "Quantitative Aptitude & Logical Reasoning",
        "subject_code": "QALR",
        "designated_room": "NB514-A",
        "room_capacity_needed": 70,
    },
    # 18. II DS-A + II DS-B: Quantitative Aptitude & Logical Reasoning in NB514-B
    {
        "id": "COMB_18",
        "primary_section": "II DS-A",
        "secondary_sections": ["II DS-B"],
        "subject_name": "Quantitative Aptitude & Logical Reasoning",
        "subject_code": "QALR",
        "designated_room": "NB514-B",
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
    # 21. IV CS-A + IV DS-A: Cloud Architecture & DevOps in NB618
    {
        "id": "COMB_21",
        "primary_section": "IV CS-A",
        "secondary_sections": ["IV DS-A"],
        "subject_name": "Cloud Architecture & DevOps",
        "subject_code": "CAD",
        "designated_room": "NB618",
        "room_capacity_needed": 70,
    },
    # 22. II BS(DS) + II MSC: Advanced Database Systems in NB501
    {
        "id": "COMB_22",
        "primary_section": "II BS(DS)",
        "secondary_sections": ["II MSC"],
        "subject_name": "Advanced Database Systems",
        "subject_code": "ADBS",
        "designated_room": "NB501",
        "room_capacity_needed": 63,
    },
    # 23. I MTECH + II MTECH: Research Methodologies & IPR in NB601A
    {
        "id": "COMB_23",
        "primary_section": "I MTECH",
        "secondary_sections": ["II MTECH"],
        "subject_name": "Research Methodologies & IPR",
        "subject_code": "RM-IPR",
        "designated_room": "NB601A",
        "room_capacity_needed": 30,
    },
    # 24. III AIML-A + III AIML-B: Minor/Honor Cryptography in NB218
    {
        "id": "COMB_24",
        "primary_section": "III AIML-A",
        "secondary_sections": ["III AIML-B"],
        "subject_name": "Cryptography & Network Security",
        "subject_code": "CNS",
        "designated_room": "NB218",
        "room_capacity_needed": 70,
    },
    # 25. III AIML-C + III AIML-D: Minor/Honor Machine Learning in NB219
    {
        "id": "COMB_25",
        "primary_section": "III AIML-C",
        "secondary_sections": ["III AIML-D"],
        "subject_name": "Applied Machine Learning",
        "subject_code": "AML",
        "designated_room": "NB219",
        "room_capacity_needed": 70,
    },
    # 26. III AIML-E + III AIML-G: Minor/Honor Agentic Systems in NB418
    {
        "id": "COMB_26",
        "primary_section": "III AIML-E",
        "secondary_sections": ["III AIML-G"],
        "subject_name": "Agentic Systems & Automation",
        "subject_code": "ASA",
        "designated_room": "NB418",
        "room_capacity_needed": 70,
    },
]


def get_official_combined_groups() -> List[Dict[str, Any]]:
    """
    Transforms the official combined cohort directives into solver-ready combined_groups.
    Each group specifies:
      - section_ids: [primary_sec, secondary_sec_1, ...]
      - subject_ids: [sub_code, ...]
      - room_id: designated_room
    """
    groups = []
    for d in OFFICIAL_COMBINED_COHORT_DIRECTIVES:
        sec_ids = [d["primary_section"]] + list(d["secondary_sections"])
        groups.append({
            "group_id": d["id"],
            "section_ids": sec_ids,
            "subject_ids": [d["subject_code"], d["subject_name"]],
            "room_id": d["designated_room"],
            "capacity_needed": d["room_capacity_needed"],
        })
    return groups


# ===========================================================================
# 2. Section "Home Room" / Venue Anchoring Registry (Section 5.3, SC-05)
# ===========================================================================

SECTION_ANCHOR_ROOMS: Dict[str, str] = {
    # 4th Year Anchors
    "IV DS-A": "NB613", "IV DS": "NB613", "4DS": "NB613",
    "IV CS-A": "NB606", "IV CS": "NB606", "4CS": "NB606",
    "IV CSBS-A": "NB502", "IV CSBS": "NB502", "4CSBS": "NB502",
    "IV AIML-A": "NB514-A", "IV AIML-B": "NB514-B", "IV AIML-C": "NB518",
    "IV AIML-D": "NB618", "IV AIML-E": "NB614",

    # 3rd Year Anchors
    "III CSBS-A": "NB502", "III CSBS": "NB502", "3CSBS": "NB502",
    "III IOT-A": "NB402", "III IOT": "NB402", "3IOT": "NB402",
    "III CS-A": "NB618", "III CS": "NB618", "3CS": "NB618",
    "III DS-A": "NB501", "III DS-B": "NB501-A",
    "III AIML-A": "NB218", "III AIML-B": "NB219", "III AIML-C": "NB418",
    "III AIML-D": "NB514", "III AIML-E": "NB518", "III AIML-F": "AFTF-12", "III AIML-G": "AFTF-13",

    # 2nd Year Anchors (Anchored on NB 6th Floor to minimize transit)
    "II AIML-A": "NB604", "II AIML-B": "NB605",
    "II AIML-C": "NB611", "2AC": "NB611",
    "II AIML-D": "NB612", "II AIML-E": "NB615", "II AIML-F": "NB616",
    "II AIML-G": "NB617", "II AIML-H": "NB601", "II AIML-I": "NB606",
    "II AIML-J": "NB608", "II AIML-K": "NB613", "II AIML-L": "NB619",
    "II DS-A": "NB613", "2DSA": "NB613",
    "II DS-B": "NB614",
    "II CSBS-A": "NB607", "II CSBS": "NB607", "2CSBS": "NB607",
    "II IOT-A": "NB614", "II IOT": "NB614", "2IOT": "NB614",
    "II CS-A": "NB218", "II CS-B": "NB219",

    # Allied & Specialized Programs
    "I BS(DS)": "NB602", "II BS(DS)": "NB501", "III BS(DS)": "NB602",
    "I MSC": "NB602", "II MSC": "NB502",
    "I MTECH": "NB601A", "II MTECH": "NB601A",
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

    # 1. Query dynamic PostgreSQL context
    try:
        from app.services.constraint_context_service import ConstraintContextService
        anchors = ConstraintContextService.get_section_anchor_rooms()
        if sec_norm in anchors:
            return anchors[sec_norm]
        cleaned = sec_norm.replace(" ", "").replace("_", "-")
        for k, v in anchors.items():
            if k.replace(" ", "").replace("_", "-") == cleaned:
                return v
    except Exception:
        pass

    # 2. Fallback to default catalog
    if sec_norm in SECTION_ANCHOR_ROOMS:
        return SECTION_ANCHOR_ROOMS[sec_norm]

    # Try tokenized match (e.g. "II AIML - A" -> "II AIML-A")
    cleaned = sec_norm.replace(" ", "").replace("_", "-")
    for k, v in SECTION_ANCHOR_ROOMS.items():
        if k.replace(" ", "").replace("_", "-") == cleaned:
            return v
    return None
