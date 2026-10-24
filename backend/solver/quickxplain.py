"""
backend/solver/quickxplain.py
QuickXplain Minimal Unsatisfiable Subset (MUS) Algorithm for Constraint Optimization.

Synthesized from Junker (2004): Fast conflict detection by recursive divide-and-conquer.
Given a conflicting timetable with overlapping constraints or clashing slots, QuickXplain
isolates the irreducible Minimal Unsatisfiable Subset (MUS) in O(k * log(n/k)) consistency checks.
Every constraint in the MUS is necessary for the conflict: removing any single constraint renders
the subset satisfiable.
"""

import logging
from typing import List, Dict, Any, Set, Tuple, Optional, Callable
from backend.solver.conflict_checker import ConflictChecker, ClashReport
from app.services.mus_synthesizer import MUSSynthesizer, ConflictExplanation

logger = logging.getLogger(__name__)


class QuickXplain:
    """
    Recursive divide-and-conquer Minimal Unsatisfiable Subset (MUS) extractor.
    """

    def __init__(self, checker: Optional[ConflictChecker] = None):
        self.checker = checker or ConflictChecker()

    def is_consistent(self, entries: List[Dict[str, Any]]) -> bool:
        """Consistency oracle: returns True if schedule has 0 hard constraint violations."""
        if not entries:
            return True
        report: ClashReport = self.checker.detect(entries)
        return report.total_hard_violations == 0

    def find_minimal_unsatisfiable_subset(
        self,
        background: List[Dict[str, Any]],
        constraints: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Public entry point for QuickXplain.
        Returns the minimal irreducible subset of `constraints` that conflicts with `background`.
        """
        # If background is already inconsistent, the conflict is in background
        if not self.is_consistent(background):
            return self._qx([], background)

        # If combined is consistent, no conflict exists
        if self.is_consistent(background + constraints):
            return []

        return self._qx(background, constraints)

    def _qx(
        self,
        b: List[Dict[str, Any]],
        c: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Recursive core of QuickXplain (Junker 2004).
        b: background consistent set
        c: active candidate constraints to partition
        """
        # Base case 1: empty constraints
        if not c:
            return []

        # If b is inconsistent, no constraints from c are needed
        if not self.is_consistent(b):
            return []

        # Base case 2: singleton constraint
        if len(c) == 1:
            return list(c)

        # Divide into two halves
        split_idx = len(c) // 2
        c1 = c[:split_idx]
        c2 = c[split_idx:]

        # Test b + c1
        if not self.is_consistent(b + c1):
            # The conflict is contained within c1
            return self._qx(b, c1)

        # Delta2: conflict in c2 given b + c1
        delta2 = self._qx(b + c1, c2)

        # Delta1: conflict in c1 given b + delta2
        delta1 = self._qx(b + delta2, c1)

        return delta1 + delta2

    def explain_conflict(
        self,
        mus_entries: List[Dict[str, Any]]
    ) -> List[ConflictExplanation]:
        """
        Bridges the raw isolated MUS entries to human-actionable ConflictExplanations
        using MUSSynthesizer.
        """
        report = self.checker.detect(mus_entries)
        explanations = []

        for clash in report.details:
            clash_dict = {
                "type": clash.clash_type,
                "day": clash.day,
                "period": clash.period,
                "coordinate": [clash.day, clash.period],
                "room": clash.key if clash.clash_type == "ROOM" else None,
                "faculty": clash.key if clash.clash_type == "FACULTY" else None,
                "section": clash.section_a,
                "other_section": clash.section_b,
                "subject": clash.subject_a,
                "other_subject": clash.subject_b,
                "message": clash.message,
            }
            exp = MUSSynthesizer.synthesize_conflict_explanation(clash_dict)
            explanations.append(exp)

        return explanations
