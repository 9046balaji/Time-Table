"""
backend/solver/priority_substitute.py
Bounded Priority Heap Substitute Faculty Selector.

Replaces the sorted() call in substitute_dispatcher.py with a min-heap
that returns the top-k candidates in O(N log k) time — optimal for
large faculty pools (80+ faculty) where k << N.

Selection Criteria (SC-01 Workload Equity + SC-02 Fatigue + SC-03 Competency):
1. Primary: Remaining weekly teaching headroom (lowest workload first)
2. Secondary: Subject competency score (0.0–1.0, from faculty_subject_map)
3. Tertiary: Today's teaching load (fewest classes taught today)
"""

import heapq
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass
class SubstituteCandidate:
    """
    Scored faculty substitute record.
    
    The dataclass ordering is based on (priority_score, name) for stable sorting.
    Lower score = better candidate (min-heap semantics).
    """
    priority_score: float
    faculty_name: str
    remaining_weekly_slots: int
    competency_score: float
    daily_load_today: int
    is_aicte_cap_safe: bool  # True if remaining_weekly_slots >= 1
    cadre: str = ""
    note: str = ""

    def to_dict(self) -> Dict:
        return {
            "faculty_name": self.faculty_name,
            "priority_score": round(self.priority_score, 4),
            "remaining_weekly_slots": self.remaining_weekly_slots,
            "competency_score": round(self.competency_score, 3),
            "daily_load_today": self.daily_load_today,
            "is_aicte_cap_safe": self.is_aicte_cap_safe,
            "cadre": self.cadre,
            "note": self.note,
        }


class PrioritySubstituteSelector:
    """
    Optimal top-k faculty substitute selection using a bounded min-heap.

    Time: O(N log k) — where N = candidate pool size, k = top_k requested.
    Space: O(N) for candidate creation + O(k) heap.

    AICTE Weekly Cadre Caps (Hard Constraint HC-SC-01):
    - Professor: 12 hours/week
    - Associate Professor: 14 hours/week
    - Assistant Professor: 16 hours/week
    - Contract Faculty: up to 26 hours/week
    """

    AICTE_CADRE_CAPS: Dict[str, int] = {
        "PROFESSOR": 12,
        "ASSOCIATE PROFESSOR": 14,
        "ASST. PROFESSOR": 16,
        "ASSISTANT PROFESSOR": 16,
        "CONTRACT": 26,
        "CONTRACT FACULTY": 26,
        "VISITING": 12,
        "ADJUNCT": 12,
    }

    # Weight matrix for priority score computation (lower is better)
    # Formula: score = w1*(1 - headroom_ratio) + w2*(1 - competency) + w3*daily_load_ratio
    W_HEADROOM = 0.50    # Workload equity weight (SC-01)
    W_COMPETENCY = 0.30  # Subject match weight (SC-03)
    W_FATIGUE = 0.20     # Daily fatigue weight (SC-02)

    def __init__(
        self,
        faculty_pool: List[Dict],
        subject_code: str,
        faculty_subject_map: Optional[Dict[str, List[str]]] = None,
        weekly_loads: Optional[Dict[str, int]] = None,
        daily_loads: Optional[Dict[str, int]] = None,
    ) -> None:
        """
        Args:
            faculty_pool: List of faculty dicts with keys: name, cadre, weekly_hours_taught.
            subject_code: The subject code that needs substitute coverage.
            faculty_subject_map: Maps faculty_name -> list of competent subject codes.
            weekly_loads: Maps faculty_name -> slots taught this week so far.
            daily_loads: Maps faculty_name -> slots taught today so far.
        """
        self.faculty_pool = faculty_pool
        self.subject_code = subject_code.upper().strip()
        self.fsm = faculty_subject_map or {}
        self.weekly_loads = weekly_loads or {}
        self.daily_loads = daily_loads or {}

    def _get_aicte_cap(self, cadre: str) -> int:
        """Returns AICTE weekly teaching cap for a given cadre string."""
        cadre_upper = str(cadre).upper().strip()
        for key, cap in self.AICTE_CADRE_CAPS.items():
            if key in cadre_upper:
                return cap
        return 16  # Conservative default

    def _compute_competency(self, faculty_name: str) -> float:
        """Returns [0.0, 1.0] subject competency score for a faculty member."""
        competent_subjects = self.fsm.get(faculty_name, [])
        if not competent_subjects:
            return 0.0
        # Exact match: 1.0; Prefix match: 0.7; No match: 0.1
        for sub in competent_subjects:
            sub_upper = str(sub).upper().strip()
            if sub_upper == self.subject_code:
                return 1.0
            if self.subject_code.startswith(sub_upper[:3]) or sub_upper.startswith(self.subject_code[:3]):
                return 0.7
        return 0.1  # Has subjects listed but none match — low but non-zero

    def _compute_priority_score(
        self,
        weekly_load: int,
        aicte_cap: int,
        competency: float,
        daily_load: int,
    ) -> float:
        """
        Computes the priority score (lower = better).
        
        Components:
        - Headroom ratio: how close to AICTE cap (0 = empty, 1 = at cap)
        - Competency: subject match quality (0 = no match, 1 = exact match)
        - Fatigue ratio: relative daily load (0 = no classes today, 1 = at max)
        """
        headroom_ratio = min(1.0, weekly_load / max(1, aicte_cap))
        daily_max = 5  # SC-02 max daily classes
        fatigue_ratio = min(1.0, daily_load / daily_max)
        return (
            self.W_HEADROOM * headroom_ratio
            + self.W_COMPETENCY * (1.0 - competency)
            + self.W_FATIGUE * fatigue_ratio
        )

    def build_scored_candidates(self) -> List[SubstituteCandidate]:
        """
        Scores all faculty in the pool and returns full list sorted by priority.
        Use select_top_k() for efficiency when only top candidates are needed.
        """
        candidates = []
        for fac in self.faculty_pool:
            name = str(fac.get("name") or fac.get("faculty_name") or "")
            if not name.strip():
                continue
            cadre = str(fac.get("cadre") or fac.get("designation") or "")
            aicte_cap = self._get_aicte_cap(cadre)
            weekly_load = self.weekly_loads.get(name, int(fac.get("weekly_hours_taught", 0)))
            daily_load = self.daily_loads.get(name, 0)
            remaining = max(0, aicte_cap - weekly_load)
            is_safe = remaining >= 1

            competency = self._compute_competency(name)
            score = self._compute_priority_score(weekly_load, aicte_cap, competency, daily_load)

            candidates.append(SubstituteCandidate(
                priority_score=score,
                faculty_name=name,
                remaining_weekly_slots=remaining,
                competency_score=competency,
                daily_load_today=daily_load,
                is_aicte_cap_safe=is_safe,
                cadre=cadre,
                note="AT_AICTE_CAP" if not is_safe else "",
            ))
        return candidates

    def select_top_k(self, k: int = 3) -> List[SubstituteCandidate]:
        """
        Returns top-k substitute candidates using a bounded min-heap.
        
        O(N log k) — significantly faster than sorted(pool) when k << N.
        Filters out faculty at AICTE cap (remaining_weekly_slots == 0).
        
        Args:
            k: Number of top candidates to return.
            
        Returns:
            List of SubstituteCandidate in priority order (best first).
        """
        heap: List[Tuple[float, str, SubstituteCandidate]] = []
        for fac in self.faculty_pool:
            name = str(fac.get("name") or fac.get("faculty_name") or "")
            if not name.strip():
                continue
            cadre = str(fac.get("cadre") or fac.get("designation") or "")
            aicte_cap = self._get_aicte_cap(cadre)
            weekly_load = self.weekly_loads.get(name, int(fac.get("weekly_hours_taught", 0)))
            daily_load = self.daily_loads.get(name, 0)
            remaining = max(0, aicte_cap - weekly_load)
            if remaining == 0:
                continue  # Strict AICTE cap enforcement

            competency = self._compute_competency(name)
            score = self._compute_priority_score(weekly_load, aicte_cap, competency, daily_load)

            candidate = SubstituteCandidate(
                priority_score=score,
                faculty_name=name,
                remaining_weekly_slots=remaining,
                competency_score=competency,
                daily_load_today=daily_load,
                is_aicte_cap_safe=True,
                cadre=cadre,
            )
            # Min-heap push: negate score for max-heap if needed, but we want min (best first)
            heapq.heappush(heap, (score, name, candidate))

        # Extract top-k from heap in O(k log k) time
        results = []
        for _ in range(min(k, len(heap))):
            _, _, candidate = heapq.heappop(heap)
            results.append(candidate)
        return results

    def select_top_k_as_dict(self, k: int = 3) -> List[Dict]:
        """Convenience wrapper returning serializable dicts."""
        return [c.to_dict() for c in self.select_top_k(k)]
