"""
backend/solver/interval_tree.py
Interval Tree & Segment Tree for Continuous Lab Spans & Break Guard Verification.

Synthesized from Section 5.3 of Timetable_Mathematical_Formulations_And_Data_Structures_Optimization_Report.md:
- Replaces naive linear slot iteration with an O(log P) Augmented Interval Tree.
- Supports fast collision and overlap queries for continuous 2h/3h practical sessions.
- Enforces morning break (09:55-10:10 / between P2 and P3) and lunch interval
  (12:40-13:40 / between P5 and P6) boundary crossings in logarithmic time.
"""

from typing import List, Tuple, Optional, Any, Dict


class IntervalNode:
    """Node in an augmented Interval Search Tree."""
    __slots__ = ("low", "high", "max_high", "data", "left", "right")

    def __init__(self, low: int, high: int, data: Optional[Any] = None) -> None:
        self.low: int = low          # Start period
        self.high: int = high        # End period (inclusive)
        self.max_high: int = high    # Maximum high in this subtree
        self.data: Any = data        # Associated payload (e.g., room, subject, section)
        self.left: Optional["IntervalNode"] = None
        self.right: Optional["IntervalNode"] = None


class IntervalTree:
    """
    Augmented Interval Search Tree for 1-indexed discrete time periods [1..8].
    Provides O(log N) insertion, overlap queries, and range clash detection.
    """

    # Periods bordering institutional breaks
    MORNING_BREAK_PERIODS = (2, 3)  # Crossing 2->3 crosses 09:55-10:10 AM break
    LUNCH_BREAK_PERIODS = (5, 6)    # Crossing 5->6 crosses 12:40-01:40 PM lunch

    def __init__(self) -> None:
        self.root: Optional[IntervalNode] = None
        self._size: int = 0

    @property
    def size(self) -> int:
        return self._size

    def is_empty(self) -> bool:
        return self.root is None

    def insert(self, low: int, high: int, data: Optional[Any] = None) -> None:
        """Inserts an interval [low, high] into the tree in O(log N) time."""
        if low > high:
            low, high = high, low
        self.root = self._insert_node(self.root, low, high, data)
        self._size += 1

    def _insert_node(
        self, node: Optional[IntervalNode], low: int, high: int, data: Optional[Any]
    ) -> IntervalNode:
        if node is None:
            return IntervalNode(low, high, data)

        if low < node.low:
            node.left = self._insert_node(node.left, low, high, data)
        else:
            node.right = self._insert_node(node.right, low, high, data)

        # Update max_high of current node
        node.max_high = max(
            node.high,
            node.left.max_high if node.left else -1,
            node.right.max_high if node.right else -1,
        )
        return node

    def overlaps_any(self, low: int, high: int) -> bool:
        """Returns True if [low, high] intersects any existing interval in O(log N) time."""
        return self.find_first_overlap(low, high) is not None

    def has_overlap(self, low: int, high: int) -> bool:
        """Alias for overlaps_any."""
        return self.overlaps_any(low, high)

    def find_all_overlapping(self, low: int, high: int) -> List[Tuple[int, int, Any]]:
        """Alias for find_all_overlaps."""
        return self.find_all_overlaps(low, high)

    def find_first_overlap(self, low: int, high: int) -> Optional[Tuple[int, int, Any]]:
        """Returns the first overlapping interval (low, high, data) or None."""
        if low > high:
            low, high = high, low
        curr = self.root
        while curr:
            # Check overlap with current node
            if curr.low <= high and low <= curr.high:
                return (curr.low, curr.high, curr.data)

            # If left subtree exists and could contain an overlap, search left
            if curr.left and curr.left.max_high >= low:
                curr = curr.left
            else:
                curr = curr.right
        return None

    def find_all_overlaps(self, low: int, high: int) -> List[Tuple[int, int, Any]]:
        """Finds all intervals in the tree that intersect [low, high]."""
        if low > high:
            low, high = high, low
        results: List[Tuple[int, int, Any]] = []
        self._find_all_overlaps(self.root, low, high, results)
        return results

    def _find_all_overlaps(
        self, node: Optional[IntervalNode], low: int, high: int, results: List[Tuple[int, int, Any]]
    ) -> None:
        if node is None:
            return

        if node.low <= high and low <= node.high:
            results.append((node.low, node.high, node.data))

        if node.left and node.left.max_high >= low:
            self._find_all_overlaps(node.left, low, high, results)

        # Search right subtree if the node's low is <= query high
        if node.right and node.low <= high:
            self._find_all_overlaps(node.right, low, high, results)

    @classmethod
    def crosses_morning_break(cls, low: int, high: int) -> bool:
        """Checks if interval [low, high] illegally crosses Morning Break (09:55-10:10)."""
        return low <= 2 and high >= 3

    @classmethod
    def crosses_lunch_break(cls, low: int, high: int) -> bool:
        """Checks if interval [low, high] illegally crosses Lunch Interval (12:40-13:40)."""
        return low <= 5 and high >= 6

    @classmethod
    def validate_lab_span(cls, start_period: int, duration: int) -> Dict[str, Any]:
        """
        Validates whether a continuous lab session [start, start + duration - 1]
        satisfies institutional non-crossing invariants.
        """
        end_period = start_period + duration - 1
        crosses_break = cls.crosses_morning_break(start_period, end_period)
        crosses_lunch = cls.crosses_lunch_break(start_period, end_period)
        exceeds_day = end_period > 8 or start_period < 1

        is_valid = not (crosses_break or crosses_lunch or exceeds_day)

        reasons = []
        if crosses_break:
            reasons.append("Lab session crosses mandatory Morning Break (09:55-10:10 / P2->P3)")
        if crosses_lunch:
            reasons.append("Lab session crosses mandatory Lunch Interval (12:40-13:40 / P5->P6)")
        if exceeds_day:
            reasons.append(f"Lab session [{start_period}..{end_period}] exceeds standard 8 periods/day")

        return {
            "start_period": start_period,
            "end_period": end_period,
            "duration": duration,
            "is_valid": is_valid,
            "crosses_morning_break": crosses_break,
            "crosses_lunch_interval": crosses_lunch,
            "reasons": reasons,
        }

    @classmethod
    def validate_continuous_span(cls, start_period: int, duration: int) -> Tuple[bool, str]:
        """Convenience method returning (is_valid, error_explanation)."""
        val = cls.validate_lab_span(start_period, duration)
        msg = "; ".join(val["reasons"]) if val["reasons"] else ""
        return val["is_valid"], msg


class DailyIntervalSchedule:
    """
    Manages IntervalTree schedules indexed by day for an individual entity (room, section, faculty).
    """

    DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT")

    def __init__(self, entity_id: str) -> None:
        self.entity_id = entity_id
        self.trees: Dict[str, IntervalTree] = {d: IntervalTree() for d in self.DAYS}

    def book_session(
        self, day: str, start_period: int, end_period: int, data: Optional[Any] = None
    ) -> bool:
        """
        Attempts to book session [start_period, end_period].
        Returns False immediately if overlapping or break crossing.
        """
        norm_day = day.upper()[:3]
        tree = self.trees.get(norm_day)
        if not tree:
            return False

        # Guard against break crossing
        span_val = IntervalTree.validate_lab_span(start_period, end_period - start_period + 1)
        if not span_val["is_valid"]:
            return False

        # Check existing overlap
        if tree.overlaps_any(start_period, end_period):
            return False

        tree.insert(start_period, end_period, data)
        return True

    def book_span(
        self, day: str, start_period: int, end_period: int, data: Optional[Any] = None
    ) -> Tuple[bool, str]:
        """Attempts to book session span, returning (is_success, error_reason)."""
        norm_day = day.upper()[:3]
        tree = self.trees.get(norm_day)
        if not tree:
            return False, f"Invalid day {day}"

        span_val = IntervalTree.validate_lab_span(start_period, end_period - start_period + 1)
        if not span_val["is_valid"]:
            return False, "; ".join(span_val["reasons"])

        if tree.overlaps_any(start_period, end_period):
            overlap = tree.find_first_overlap(start_period, end_period)
            if overlap is not None:
                return False, f"Clash detected with existing session at periods [{overlap[0]}..{overlap[1]}]"
            return False, "Clash detected with existing session"

        tree.insert(start_period, end_period, data)
        return True, ""

    def is_available(self, day: str, start_period: int, end_period: int) -> bool:
        norm_day = day.upper()[:3]
        tree = self.trees.get(norm_day)
        if not tree:
            return False
        return not tree.overlaps_any(start_period, end_period)
