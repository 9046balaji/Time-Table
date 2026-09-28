"""
backend/solver/campus_spatial_matrix.py
Campus Building Transit Cost Matrix for SC-07 Block Locality Optimization.

Encodes campus geography into a lookup matrix of walking-time penalties for
transitioning between building blocks (NB = New Block, AF = Applied Facilities).
Used in the CP-SAT objective function to minimize inter-block travel.

VFSTR Campus Block Map (from VFSTR forensic audit):
- New Block (NB): Classrooms NB601–NB614, PC Labs NB611, NB606, NB601
- Applied Facilities (AF): GPU Labs AFTF-12, AFTF-13, AFTF-14
- Transit cost NB→AF: ~8 minutes (inter-block penalty weight = 40)
"""

from typing import Dict, Optional, Tuple, List, Set

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

# Block assignment for each room code prefix
_ROOM_TO_BLOCK: Dict[str, str] = {
    # New Block rooms (6th Floor)
    "NB601": "NB", "NB601A": "NB", "NB601-A": "NB", "NB602": "NB", "NB603": "NB",
    "NB604": "NB", "NB605": "NB", "NB606": "NB", "NB607": "NB", "NB608": "NB",
    "NB609": "NB", "NB610": "NB", "NB611": "NB", "NB612": "NB", "NB613": "NB",
    "NB614": "NB", "NB615": "NB", "NB616": "NB", "NB617": "NB", "NB618": "NB",
    "NB619": "NB", "NB619A": "NB", "NB619-A": "NB",
    # New Block rooms (5th Floor)
    "NB501": "NB", "NB501A": "NB", "NB501-A": "NB", "NB502": "NB", "NB514": "NB",
    "NB514-A": "NB", "NB514-B": "NB", "NB514A": "NB", "NB514B": "NB", "NB518": "NB",
    "NB519": "NB", "NB519A": "NB", "NB519-A": "NB",
    # New Block rooms (4th Floor)
    "NB402": "NB", "NB418": "NB",
    # New Block rooms (2nd Floor)
    "NB215": "NB", "NB216": "NB", "NB217": "NB", "NB218": "NB", "NB219": "NB", "NB-219": "NB",
    # Short codes (used in V5)
    "601": "NB", "602": "NB", "603": "NB", "604": "NB", "605": "NB",
    "606": "NB", "607": "NB", "608": "NB", "609": "NB", "610": "NB",
    "611": "NB", "612": "NB", "613": "NB", "614": "NB", "615": "NB",
    "616": "NB", "617": "NB", "618": "NB", "619": "NB",
    "501": "NB", "502": "NB", "514": "NB", "518": "NB",
    "402": "NB", "418": "NB",
    "215": "NB", "216": "NB", "217": "NB", "218": "NB", "219": "NB",
    # Applied Facilities (GPU & Project Labs)
    "AFTF-12": "AF", "AFTF-13": "AF", "AFTF-14": "AF",
    "AFTF12": "AF", "AFTF13": "AF", "AFTF14": "AF",
    "AFF-09": "AF", "AFF-10": "AF", "AFF09": "AF", "AFF10": "AF",
    "AF-09": "AF", "AF-10": "AF",
    # Virtual / online rooms — no transit penalty
    "VIRTUAL_LIBRARY": "VIRTUAL", "ONLINE": "VIRTUAL", "VIRTUAL": "VIRTUAL",
}

# Floor assignment for each room code
_ROOM_TO_FLOOR: Dict[str, int] = {
    # 2nd Floor (NB)
    "NB215": 2, "NB216": 2, "NB217": 2, "NB218": 2, "NB-219": 2, "NB219": 2,
    "215": 2, "216": 2, "217": 2, "218": 2, "219": 2,
    # 4th Floor (NB)
    "NB402": 4, "NB418": 4, "402": 4, "418": 4,
    # 5th Floor (NB)
    "NB501": 5, "NB501-A": 5, "NB501A": 5, "NB502": 5, "NB514": 5, "NB514-A": 5,
    "NB514-B": 5, "NB514A": 5, "NB514B": 5, "NB518": 5, "NB519-A": 5, "NB519A": 5,
    "501": 5, "502": 5, "514": 5, "518": 5,
    # 6th Floor (NB)
    "NB601": 6, "NB601A": 6, "NB601-A": 6, "NB602": 6, "NB604": 6, "NB605": 6,
    "NB606": 6, "NB607": 6, "NB608": 6, "NB611": 6, "NB612": 6, "NB613": 6,
    "NB614": 6, "NB615": 6, "NB616": 6, "NB617": 6, "NB618": 6, "NB619": 6, "NB619-A": 6,
    "601": 6, "602": 6, "604": 6, "605": 6, "606": 6, "607": 6, "608": 6, "611": 6,
    "612": 6, "613": 6, "614": 6, "615": 6, "616": 6, "617": 6, "618": 6, "619": 6,
    # Applied Facilities (AF)
    "AFTF-12": 3, "AFTF-13": 3, "AFTF-14": 3, "AFTF12": 3, "AFTF13": 3, "AFTF14": 3,
    "AFF-09": 1, "AFF-10": 1, "AFF09": 1, "AFF10": 1,
}

# Transit cost matrix: (from_block, to_block) -> penalty weight for SC-07
_TRANSIT_COST: Dict[Tuple[str, str], int] = {
    ("NB", "NB"): 0,      # Same block — no penalty
    ("AF", "AF"): 0,      # Same block — no penalty
    ("NB", "AF"): 40,     # ~8 min walk — significant SC-07 penalty
    ("AF", "NB"): 40,     # Symmetric
    ("VIRTUAL", "NB"): 0,
    ("VIRTUAL", "AF"): 0,
    ("NB", "VIRTUAL"): 0,
    ("AF", "VIRTUAL"): 0,
    ("VIRTUAL", "VIRTUAL"): 0,
}


_DEFAULT_ROOM_TO_BLOCK = _ROOM_TO_BLOCK
_DEFAULT_ROOM_TO_FLOOR = _ROOM_TO_FLOOR
_DEFAULT_TRANSIT_COST = _TRANSIT_COST


class NumPyCampusSpatialMatrix:
    """
    Contiguous NumPy 2D uint16 Distance Matrix (Section 5.6 & Implementation 4).
    Replaces dictionary pointer-chasing with an L1-cache friendly flat 2D array.
    For N=35 rooms, 35 x 35 x 2 bytes = 2,450 bytes (fits entirely within L1 cache of 32 KB).
    """

    def __init__(self, rooms: Optional[List[str]] = None) -> None:
        if rooms is None:
            all_rooms = list(set(_ROOM_TO_BLOCK.keys()) | set(_ROOM_TO_FLOOR.keys()))
            rooms = sorted(all_rooms)

        self.rooms: List[str] = [r.strip().upper() for r in rooms]
        self.room_to_idx: Dict[str, int] = {r: i for i, r in enumerate(self.rooms)}
        self.N: int = len(self.rooms)

        if HAS_NUMPY:
            self.matrix = np.zeros((self.N, self.N), dtype=np.uint16)
            for i, r1 in enumerate(self.rooms):
                b1 = _ROOM_TO_BLOCK.get(r1, "NB")
                f1 = _ROOM_TO_FLOOR.get(r1, 6)
                for j, r2 in enumerate(self.rooms):
                    if i == j:
                        continue
                    b2 = _ROOM_TO_BLOCK.get(r2, "NB")
                    f2 = _ROOM_TO_FLOOR.get(r2, 6)
                    base_penalty = _TRANSIT_COST.get((b1, b2), 0)
                    floor_penalty = abs(f1 - f2) * 2 if b1 == b2 and b1 == "NB" else 0
                    self.matrix[i, j] = np.uint16(min(65535, base_penalty + floor_penalty))
        else:
            self.matrix = None

    def get_cost(self, r1: str, r2: str) -> int:
        """O(1) L1-cache friendly cost lookup between two rooms."""
        u1 = r1.strip().upper()
        u2 = r2.strip().upper()
        i1 = self.room_to_idx.get(u1)
        i2 = self.room_to_idx.get(u2)
        if i1 is not None and i2 is not None and self.matrix is not None:
            return int(self.matrix[i1, i2])
        b1 = _ROOM_TO_BLOCK.get(u1, "NB")
        b2 = _ROOM_TO_BLOCK.get(u2, "NB")
        return _TRANSIT_COST.get((b1, b2), 0)


class CampusSpatialMatrix:
    """
    Pre-computed O(1) campus transit cost lookup.
    Initialise once at startup. Query via get_transit_cost() on every
    adjacent-period room-pair in the objective function.
    """

    def __init__(self) -> None:
        self._room_block: Dict[str, str] = {}
        self._room_floor: Dict[str, int] = {}
        # 1. Attempt dynamic load from PostgreSQL
        try:
            from app.services.constraint_context_service import ConstraintContextService
            db_blocks = ConstraintContextService.get_room_to_block()
            db_floors = ConstraintContextService.get_room_to_floor()
            for room, block in db_blocks.items():
                self._room_block[room.upper()] = block
            for room, floor in db_floors.items():
                self._room_floor[room.upper()] = floor
        except Exception:
            for room, block in _ROOM_TO_BLOCK.items():
                self._room_block[room.upper()] = block
            for room, floor in _ROOM_TO_FLOOR.items():
                self._room_floor[room.upper()] = floor
        self._numpy_matrix: NumPyCampusSpatialMatrix = NumPyCampusSpatialMatrix()

    def register_room(self, room_code: str, block: str) -> None:
        """Register a room with its building block (e.g., 'NB', 'AF')."""
        self._room_block[room_code.upper()] = block.upper()

    def get_block(self, room_code: str) -> str:
        """Returns the block identifier for a room (NB, AF, VIRTUAL, or UNKNOWN)."""
        if not room_code:
            return "VIRTUAL"
        code_upper = room_code.upper().strip()
        # Direct lookup
        if code_upper in self._room_block:
            return self._room_block[code_upper]
        # Prefix lookup for rooms like NB615, AFTF-15
        if code_upper.startswith("NB"):
            return "NB"
        if code_upper.startswith("AFTF") or code_upper.startswith("AF"):
            return "AF"
        if code_upper in ("VIRTUAL_LIBRARY", "ONLINE", "VIRTUAL"):
            return "VIRTUAL"
        return "UNKNOWN"

    def get_transit_cost(self, room_from: str, room_to: str) -> int:
        """
        Returns SC-07 transit penalty for moving between rooms in consecutive periods.
        
        O(1) L1-cache friendly lookup using NumPy 2D uint16 contiguous matrix.
        Returns 0 for same-block moves; 40 for inter-block NB↔AF transitions.
        """
        if self._numpy_matrix and self._numpy_matrix.matrix is not None:
            # Check if both rooms are indexed in numpy matrix
            norm_from = room_from.strip().upper()
            norm_to = room_to.strip().upper()
            if norm_from in self._numpy_matrix.room_to_idx and norm_to in self._numpy_matrix.room_to_idx:
                return self._numpy_matrix.get_cost(norm_from, norm_to)

        block_from = self.get_block(room_from)
        block_to = self.get_block(room_to)
        return _TRANSIT_COST.get((block_from, block_to), 0)

    def should_split_at_lunch(self, room_from: str, room_to: str, period_from: int) -> bool:
        """
        Returns True if an inter-block transition occurring adjacent to lunch (P5→P6)
        is acceptable (lunch serves as natural decompression buffer for SC-07).
        """
        is_lunch_boundary = (period_from == 5)
        cost = self.get_transit_cost(room_from, room_to)
        return is_lunch_boundary and cost > 0

    def is_forbidden_inter_block_sprint(
        self, room_from: str, room_to: str, period_from: int, period_to: int
    ) -> bool:
        """
        Micro-Pattern 10 (Section 3.1 & 7): Decoupled Block Transit.
        Students/faculty are never forced to walk between New Block (NB) and Applied Facilities (AF)
        during a 10-minute break. Inter-block moves must be decoupled by lunch (P5->P6).
        Returns True if a cross-block transition occurs during a 10-min break (forbidden sprint).
        """
        if abs(period_to - period_from) != 1:
            return False
        # If transition is across lunch (P5 -> P6 or P6 -> P5), it has a 60-min buffer and is allowed
        if {period_from, period_to} == {5, 6}:
            return False
        b_from = self.get_block(room_from)
        b_to = self.get_block(room_to)
        if b_from in ("VIRTUAL", "UNKNOWN") or b_to in ("VIRTUAL", "UNKNOWN"):
            return False
        return b_from != b_to


    def get_floor(self, room_code: str) -> int:
        """
        Returns the floor number (1-6) for a physical room, or 0 if unknown/virtual.
        Source: VFSTR_Timetable_Master_Pattern_Report.md (Section 5.1 & 5.2).
        """
        if not room_code:
            return 0
        code_upper = room_code.upper().strip()
        if code_upper in self._room_floor:
            return self._room_floor[code_upper]
        # Regex or substring heuristics: e.g. "NB604" -> 6, "NB218" -> 2
        import re
        m = re.search(r"NB[ -]?(\d)", code_upper)
        if m:
            return int(m.group(1))
        m2 = re.search(r"^(\d)\d{2}", code_upper)
        if m2:
            return int(m2.group(1))
        if "AFTF" in code_upper:
            return 3
        if "AFF" in code_upper:
            return 1
        return 0

    def get_floor_transit_cost(self, room_from: str, room_to: str) -> int:
        """
        Returns SC-06 Campus Floor Clustering penalty for moving between floors in consecutive periods.
        Weight 30: 10 points per floor difference within the same building.
        Penalizes scheduling consecutive classes on distant floors (e.g. 2nd floor -> 6th floor).
        """
        block_from = self.get_block(room_from)
        block_to = self.get_block(room_to)
        if block_from != block_to or block_from in ("VIRTUAL", "UNKNOWN"):
            return 0  # Inter-block transitions are already captured by get_transit_cost
        floor_from = self.get_floor(room_from)
        floor_to = self.get_floor(room_to)
        if floor_from == 0 or floor_to == 0:
            return 0
        diff = abs(floor_from - floor_to)
        if diff <= 1:
            return 0  # Adjacent or same floor has zero penalty
        return min(30, diff * 10)  # Capped at 30 pts (SC-06 prescribed weight)

    @staticmethod
    def get_anchor_room(section_name: str) -> Optional[str]:
        """
        Returns the designated primary anchor classroom for a section (SC-05).
        Source: VFSTR_Timetable_Master_Pattern_Report.md (Section 5.3).
        """
        try:
            from backend.solver.combined_cohorts import get_section_anchor_room
        except ImportError:
            from solver.combined_cohorts import get_section_anchor_room
        return get_section_anchor_room(section_name)


    def classify_schedule_locality(
        self, entries: list, section_name: str
    ) -> Dict[str, object]:
        """
        Classifies a section's weekly schedule for locality metrics.
        
        Returns:
            {
                "inter_block_transitions": int,
                "lunch_buffered_transitions": int,
                "total_transit_cost": int,
                "block_frequency": {"NB": n, "AF": m}
            }
        """
        from collections import defaultdict
        sorted_entries = sorted(
            [e for e in entries if e.get("section") == section_name or e.get("sectionName") == section_name],
            key=lambda e: (e.get("day", ""), int(e.get("period", 1)))
        )

        inter_block = 0
        lunch_buffered = 0
        total_cost = 0
        block_freq: Dict[str, int] = defaultdict(int)
        prev_day = prev_period = None
        prev_room = ""

        blocks_by_day: Dict[str, Set[str]] = defaultdict(set)

        for e in sorted_entries:
            room = str(e.get("room") or e.get("roomCode") or "")
            day = str(e.get("day") or "")
            period = int(e.get("period") or 1)
            block = self.get_block(room)
            block_freq[block] += 1
            if block in ("NB", "AF"):
                blocks_by_day[day].add(block)

            if prev_day == day and prev_period is not None:
                if abs(period - prev_period) == 1:
                    cost = self.get_transit_cost(prev_room, room)
                    if cost > 0:
                        inter_block += 1
                        total_cost += cost
                        if self.should_split_at_lunch(prev_room, room, prev_period):
                            lunch_buffered += 1

            prev_day, prev_period, prev_room = day, period, room

        total_days = len(blocks_by_day)
        zero_transit_days = sum(1 for blks in blocks_by_day.values() if len(blks) <= 1)
        zero_transit_pct = round((zero_transit_days / max(1, total_days)) * 100.0, 1)

        return {
            "inter_block_transitions": inter_block,
            "lunch_buffered_transitions": lunch_buffered,
            "total_transit_cost": total_cost,
            "block_frequency": dict(block_freq),
            "total_section_days": total_days,
            "zero_transit_days": zero_transit_days,
            "zero_transit_pct": zero_transit_pct,
            "is_zero_transit_compliant": zero_transit_pct >= 70.0,
        }



# Module-level singleton — initialized once at app startup
_spatial_matrix: Optional[CampusSpatialMatrix] = None


def get_campus_spatial_matrix() -> CampusSpatialMatrix:
    """Returns the module-level singleton CampusSpatialMatrix instance."""
    global _spatial_matrix
    if _spatial_matrix is None:
        _spatial_matrix = CampusSpatialMatrix()
    return _spatial_matrix
