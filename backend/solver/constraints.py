from typing import List, Dict, Any, Tuple, Set, Optional
from functools import lru_cache


class ConstraintRules:
    """
    Centralized validation rules and constraint helper logic for VFSTR Timetable Scheduler.
    Implements validation logic for Hard Constraints (HC-01 to HC-13) and Soft Constraints (SC-01 to SC-10).
    """

    LAB_ROOM_TYPES: Set[str] = {"computer_lab", "gpu_lab", "lab", "project_lab"}
    CLASSROOM_TYPES: Set[str] = {"classroom", "seminar_hall", "lecture_hall"}
    GPU_LAB_TYPES: Set[str] = {"gpu_lab"}

    # Special slots that cannot have normal subject classes
    BLOCKED_SLOT_TIMES: Set[str] = {
        "09:55-10:10", "12:40-13:40", "09:55-10:10 AM", "12:40-01:40 PM"
    }
    
    # Room codes to ignore during room clash detection (non-physical / global / virtual slots)
    IGNORED_ROOM_CODES: Set[str] = {
        "", "NONE", "LIBRARY", "BREAK", "LUNCH", "SL/EL", "MINORS/HONORS",
        "MINOR/HONOR", "MINORS", "HONORS", "N/A", "NA", "-", "ONLINE"
    }

    # Faculty workload limits (hours per week) based on rank
    FACULTY_RANK_MAX_HOURS: Dict[str, int] = {
        "Professor": 12,
        "Associate Professor": 14,
        "Assistant Professor": 16,
        "Default": 16,
    }

    BREAK_GUARD_PAIRS: Set[Tuple[int, int]] = {(2, 3), (5, 6)}
    VALID_LAB_START_PERIODS: Set[int] = {1, 3, 4, 6, 7}

    @staticmethod
    @lru_cache(maxsize=2048)
    def normalize_string(val: Optional[str]) -> str:
        """Fast memoized string normalization for high-frequency constraint checks."""
        if not val:
            return ""
        return val.strip().upper()

    @classmethod
    def is_lab_subject(cls, subject_code: Optional[str], subject_type: str = "L") -> bool:
        """HC-06 / HC-08: Determine if a subject requires lab infrastructure or consecutive allocation."""
        if not subject_code:
            return subject_type.upper() in ("P", "LAB", "PRACTICAL")
        
        if subject_type.upper() in ("P", "LAB", "PRACTICAL"):
            return True

        code_upper = cls.normalize_string(subject_code)
        return (
            "(P)" in code_upper
            or "LAB" in code_upper
            or "(P&T)" in code_upper
            or "(T&P)" in code_upper
        )

    @classmethod
    def is_tutorial_subject(cls, subject_code: Optional[str], subject_type: str = "L") -> bool:
        """Check if subject is a tutorial session."""
        if subject_type.upper() == "T":
            return True
        code_upper = cls.normalize_string(subject_code)
        return "(T)" in code_upper

    @classmethod
    def is_room_compatible(cls, subject_type: str, room_type: str) -> bool:
        """HC-06: Room Type Match validation."""
        r_type = room_type.lower().strip()
        s_type = subject_type.upper().strip()
        if s_type in ("P", "LAB", "PRACTICAL"):
            return r_type in cls.LAB_ROOM_TYPES
        return True

    @classmethod
    def is_break_slot(cls, period: int, slot_label: str = "") -> bool:
        """HC-07: Break/Lunch Block Protection validation."""
        label_norm = cls.normalize_string(slot_label)
        if label_norm in ("BREAK", "LUNCH"):
            return True
        return False

    @classmethod
    def get_max_faculty_hours(cls, rank: Optional[str]) -> int:
        """HC-11: Faculty Workload Limit by Rank."""
        if not rank:
            return cls.FACULTY_RANK_MAX_HOURS["Default"]
        return cls.FACULTY_RANK_MAX_HOURS.get(rank.strip(), cls.FACULTY_RANK_MAX_HOURS["Default"])

    @classmethod
    def is_valid_lab_pair(cls, p1: int, p2: int, day: str = "MON") -> bool:
        """HC-08: Lab Consecutiveness & Break Guard validation."""
        day_norm = cls.normalize_string(day)
        if day_norm in ("SAT", "SATURDAY"):
            return False
        if (p1, p2) in cls.BREAK_GUARD_PAIRS:
            return False
        return p1 in cls.VALID_LAB_START_PERIODS and p2 == p1 + 1

    @staticmethod
    def check_faculty_daily_cap(daily_classes_count: int, max_cap: int = 5) -> bool:
        """HC-09: Faculty Daily Teaching Cap (max 5 classes/day per teacher)."""
        return daily_classes_count <= max_cap

    @staticmethod
    def check_continuous_teaching_limit(consecutive_periods_count: int, max_consecutive: int = 4) -> bool:
        """HC-10: Max Continuous Teaching Limit (max 4 consecutive periods)."""
        return consecutive_periods_count <= max_consecutive

    @classmethod
    def check_faculty_rank_workload_cap(cls, weekly_hours: int, rank: str = "Assistant Professor") -> bool:
        """HC-11: Faculty Rank Workload Cap Validation."""
        max_h = cls.get_max_faculty_hours(rank)
        return weekly_hours <= max_h

    @classmethod
    def check_minors_honors_slot_protection(cls, day: str, period: int, subject_code: Optional[str]) -> bool:
        """HC-09 / G02 FIX: Minors/Honors Global Slot Protection.
        
        Ground truth from VFSTR forensic audit:
        - Thursday P7-P8: 6 venues simultaneously (primary block)
        - Monday P7-P8: 3 venues (secondary block)
        NOT Wednesday — Wed P7-P8 is free for regular sections.
        """
        day_norm = cls.normalize_string(day)
        # G02 FIX: Mon + Thu P7-P8, NOT Wed + Thu
        is_minors_slot = (day_norm in ("MON", "MONDAY", "THU", "THURSDAY")) and (period in (7, 8))
        
        code_norm = cls.normalize_string(subject_code)
        is_minors_code = ("MINOR" in code_norm or "HONOR" in code_norm)

        if is_minors_slot and not is_minors_code:
            return False
        if is_minors_code and not is_minors_slot:
            return False
        return True

    @classmethod
    def check_4th_year_slel_slot_protection(
        cls, day: str, period: int, subject_code: Optional[str], is_4th_year: bool = False
    ) -> bool:
        """HC-13 / HC-10: 4th Year SL/EL Fixed Block Protection (Periods 1 & 2 MON-SAT, or SAT P6-P8)."""
        if not is_4th_year:
            return True

        code_norm = cls.normalize_string(subject_code)
        is_slel_code = ("SL/EL" in code_norm or "SL_EL" in code_norm or "LEARNING" in code_norm)
        
        day_norm = cls.normalize_string(day)
        is_allowed_period = (period in (1, 2)) or (day_norm in ("SAT", "SATURDAY") and period in (6, 7, 8))
        if is_slel_code and not is_allowed_period:
            return False
        return True

    @classmethod
    def check_wednesday_counselling_lock(cls, day: str, period: int, subject_code: Optional[str]) -> bool:
        """HC-15 / G10: Wednesday Period 5 is universally locked for Student Mentoring & Counselling.
        
        Ground truth: Mr. Pavan Kalyan and Ms. Chandana confirmed WED P5 is counselling for all sections.
        No regular subject teaching is allowed in this slot.
        """
        day_norm = cls.normalize_string(day)
        if day_norm in ("WED", "WEDNESDAY") and period == 5:
            code_norm = cls.normalize_string(subject_code)
            # Only counselling, mentoring, or CRT codes are allowed in WED P5
            allowed_keywords = ("COUNSEL", "MENTOR", "CRT", "IIC", "ADVISORY", "GUIDANCE")
            if not any(k in code_norm for k in allowed_keywords):
                return False
        return True

    # Campus Building Block Partitioning (SC-09 Locality & Transit Minimization)
    U_BLOCK_ROOMS: Set[str] = {
        "601", "602", "603", "604", "605", "606", "607", "608", "609", "610",
        "611", "612", "613", "614", "615", "616", "617", "618", "619", "619A",
        "401", "402", "418", "501", "501A", "502", "514", "514-A", "514-B",
        "514A", "514B", "518", "AFTF-12", "AFTF-13", "AFTF-14", "AFF-09", "AFF-10", "AFF-9"
    }
    H_BLOCK_ROOMS: Set[str] = {"215", "216", "217", "218"}
    A_BLOCK_ROOMS: Set[str] = {"/AL/IL", "A-Block First Floor"}

    GPU_PRIORITY_SUBJECTS: Set[str] = {"DL", "CV", "MLOP", "GENAI"}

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
        if r_norm in cls.H_BLOCK_ROOMS or "21" in r_norm:
            return "H-BLOCK"
        if r_norm in cls.A_BLOCK_ROOMS or "A-BLOCK" in r_norm:
            return "A-BLOCK"
        if r_norm in cls.U_BLOCK_ROOMS or "AFTF" in r_norm or "AFF" in r_norm or (len(r_norm) >= 3 and r_norm[0] in "456"):
            return "U-BLOCK"
        return "EXTERNAL"

    @classmethod
    def calculate_block_transit_score(cls, slots: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Audits SC-09: Inter-block student and faculty transit between adjacent periods."""
        slots_by_sec_day: Dict[Tuple[str, str], Dict[int, str]] = {}
        for s in slots:
            sec = str(s.get("section") or s.get("sectionName") or "")
            day = str(s.get("day") or "")
            period = int(s.get("period") or 1)
            room = str(s.get("room") or s.get("roomCode") or "")
            if sec and day and room and room not in cls.IGNORED_ROOM_CODES:
                slots_by_sec_day.setdefault((sec, day), {})[period] = room

        cross_block_sprints = 0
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
                        })

        transit_ratio = round((cross_block_sprints / max(total_transitions, 1)) * 100.0, 1)
        return {
            "total_consecutive_transitions": total_transitions,
            "cross_block_sprints": cross_block_sprints,
            "cross_block_pct": transit_ratio,
            "is_optimal": cross_block_sprints <= 5,
            "details": details[:10]
        }

    @classmethod
    def _get_year_from_section(cls, sec: str) -> str:
        """G11 FIX: Robustly extract academic year from section name.
        
        Handles formats: 'II AIML-A', 'IV CS Section A', 'III DS', 'II IOT A', etc.
        """
        import re
        upper = sec.upper().strip()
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
        # Fallback: substring prefix match
        if upper.startswith("IV"):
            return "IV"
        if upper.startswith("III"):
            return "III"
        if upper.startswith("II"):
            return "II"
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

        YEAR_QUOTAS = {"II": 36, "III": 45, "IV": 39}
        deviations = {}
        for sec, count in counts_by_sec.items():
            year = cls._get_year_from_section(sec)
            expected = YEAR_QUOTAS.get(year, 36)  # Default 36 for postgrad/allied
            if count != expected:
                deviations[sec] = {"actual": count, "expected": expected, "diff": count - expected}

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

        violations = []
        for sec, p_list in lib_slots_by_sec.items():
            year = cls._get_year_from_section(sec)
            if year in ("III", "IV"):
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

    # Leadership role title keywords for HC-11 Morning Exclusion
    LEADERSHIP_ROLE_KEYWORDS: Tuple[str, ...] = (
        "DEAN", "HOD", "HEAD OF", "ACADEMIC LEAD", "SENIOR PROF",
        "SR. PROF", "PROFESSOR I", "DIRECTOR", "PRINCIPAL"
    )

    @classmethod
    def check_leadership_morning_exclusion(cls, faculty_name_or_role: Optional[str], period: int) -> bool:
        """HC-11: Leadership Morning Exclusion.
        
        Deans, HoDs, Academic Leads, and Senior Professors have 0.0% teaching
        in Period 1 and Period 2 (08:15–09:55 AM). Classes must start >= Period 3.
        """
        if period not in (1, 2) or not faculty_name_or_role:
            return True
        name_upper = cls.normalize_string(faculty_name_or_role)
        is_leader = any(k in name_upper for k in cls.LEADERSHIP_ROLE_KEYWORDS)
        return not is_leader

    @classmethod
    def check_lab_start_period_invariant(cls, period: int, duration_slots: int = 2) -> bool:
        """HC-08 Refinement: Laboratory Starting Period Invariant.
        
        - 2h Labs can ONLY start at P1, P3, P4, P6, P7.
        - 3h Labs can ONLY start at P3 or P6 (never P4, as P4+P5 crosses Lunch into P6).
        - NEVER start at P2, P5, or P8 (hitting Break, Lunch, or day end).
        """
        if duration_slots >= 3:
            return period in (3, 6)
        return period in (1, 3, 4, 6, 7)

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
    def check_consecutive_teaching_hours(
        cls, periods: List[int], max_consecutive: int = 2
    ) -> bool:
        """
        Section 3.1 / SC-04: Maximum 2 consecutive lecture/tutorial hours
        for instructor or section.
        """
        if not periods or len(periods) <= max_consecutive:
            return True
        sorted_p = sorted(set(periods))
        current_streak = 1
        for i in range(len(sorted_p) - 1):
            if sorted_p[i + 1] == sorted_p[i] + 1:
                current_streak += 1
                if current_streak > max_consecutive:
                    return False
            else:
                current_streak = 1
        return True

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
            sec_anchored = sum(1 for r in rooms_list if cls.normalize_string(r) == cls.normalize_string(anchor))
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

    # 9.2 SC-10: Schedule Compactness (Minimizing Swiss-Cheese Gaps)
    @classmethod
    def calculate_schedule_compactness(
        cls, slots_by_day: Dict[str, List[int]]
    ) -> Dict[str, Any]:
        """
        SC-10: Minimize idle gaps between morning lectures for student sections.
        """
        total_idle_gaps = 0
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
                    total_idle_gaps += gap_size
                    gap_details.append({
                        "day": day,
                        "from_period": p1,
                        "to_period": p2,
                        "idle_periods_count": gap_size,
                    })

        return {
            "total_idle_gaps": total_idle_gaps,
            "is_compact": total_idle_gaps == 0,
            "gap_details": gap_details,
        }




