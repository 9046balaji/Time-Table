import re
from typing import List, Any, Optional, Dict


class ConflictPriorityRanker:
    """
    Ranks agent critiques by structural bottleneck severity.
    Replaces naive hard_vetoes[0] selection with topological root-cause triage.
    
    Conflict Hierarchy:
    - Tier 1: Physical Resource Collisions (Highest Priority, 900-1000)
    - Tier 2: Institutional Fixed Anchors (650-700)
    - Tier 3: Temporal Integrity & Breaks (450-500)
    - Tier 4: Quotas, Workload & Downstream Symptoms (100-200)
    """

    SEVERITY_WEIGHTS: Dict[str, int] = {
        # Tier 1: Physical Resource Collisions (Highest Priority)
        "HC-01_ROOM_CLASH": 1000,
        "HC-01": 1000,
        "ROOM_CLASH": 1000,
        "HC-02_FACULTY_DOUBLE_BOOK": 900,
        "HC-02": 900,
        "FACULTY_DOUBLE_BOOK": 900,
        "HC-03_SECTION_CLASH": 850,
        "HC-03": 850,
        
        # Tier 2: Institutional Anchors
        "HC-09_MINORS_HONORS": 700,
        "HC-09": 700,
        "MINORS_HONORS_PROTECTION": 700,
        "HC-10_SL_EL": 650,
        "HC-10": 650,
        "FOURTH_YEAR_SL_EL": 650,
        "HC-11_LEADERSHIP_EXCLUSION": 600,
        "HC-11": 600,
        
        # Tier 3: Temporal Integrity
        "HC-07_BREAK_PROTECTION": 500,
        "HC-07": 500,
        "BREAK_PROTECTION": 500,
        "LUNCH_PROTECTION": 500,
        "HC-08_LAB_CONSECUTIVE": 450,
        "HC-08": 450,
        "LAB_CONSECUTIVENESS": 450,
        
        # Tier 4: Quota & Workload Deviations (Downstream Symptoms)
        "SECTION_QUOTA": 200,
        "HC-12_SECTION_QUOTA": 200,
        "HC-12": 200,
        "HC-14_LIBRARY_PLACEMENT": 150,
        "HC-14": 150,
        "LIBRARY_RULE": 150,
        "HC-15_COUNSELLING": 150,
        "FACULTY_WORKLOAD_LIMIT": 100,
        "SC-01_WORKLOAD_EQUITY": 100,
        "SC-02_FACULTY_FATIGUE": 80,
    }

    @classmethod
    def get_critique_weight(cls, critique: Any) -> int:
        """Computes structural severity weight for an agent critique."""
        rule_id = str(getattr(critique, "rule_id", "")).upper().strip()
        
        # 1. Exact match in taxonomy
        if rule_id in cls.SEVERITY_WEIGHTS:
            return cls.SEVERITY_WEIGHTS[rule_id]

        # 2. Check prefix matching
        for key, weight in cls.SEVERITY_WEIGHTS.items():
            if key in rule_id or rule_id in key:
                return weight

        # 3. Message / text heuristics
        msg = str(getattr(critique, "message", "")).lower()
        slot = getattr(critique, "affected_slot", None) or {}
        
        if "room clash" in msg or "double book" in msg and "room" in msg:
            return 1000
        if "faculty clash" in msg or "faculty double" in msg or "double book" in msg:
            return 900
        if "cohort clash" in msg or "section clash" in msg:
            return 850
        if "minors" in msg or "honors" in msg:
            return 700
        if "sl/el" in msg or "self-learning" in msg or "experiential" in msg:
            return 650
        if "lunch" in msg or "break" in msg:
            return 500
        if "consecutive" in msg or "split" in msg:
            return 450
        if "quota" in msg:
            return 200
        if "library" in msg:
            return 150
        if "workload" in msg or "fatigue" in msg:
            return 100

        # Physical slot presence fallback
        score = 50
        if slot.get("room") or slot.get("roomCode"):
            score += 25
        if slot.get("faculty"):
            score += 25
        return score

    @classmethod
    def rank_critiques(cls, hard_vetoes: List[Any]) -> List[Any]:
        """Sorts critiques descending by structural bottleneck severity."""
        if not hard_vetoes:
            return []
        return sorted(hard_vetoes, key=cls.get_critique_weight, reverse=True)

    rank_conflicts = rank_critiques

    @classmethod
    def select_root_bottleneck(cls, hard_vetoes: List[Any]) -> Optional[Any]:
        """Selects the single root structural bottleneck to repair first."""
        ranked = cls.rank_critiques(hard_vetoes)
        return ranked[0] if ranked else None
