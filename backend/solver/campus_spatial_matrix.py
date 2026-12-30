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

import os
import re
from typing import Dict, Optional, Tuple, List, Set

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False

try:
    from backend.solver.legacy_compat import is_legacy_room_aliases_enabled
    from backend.solver.seed_loader import load_physical_venues_seed
except ImportError:
    from solver.legacy_compat import is_legacy_room_aliases_enabled
    from solver.seed_loader import load_physical_venues_seed

_VIRTUAL_ROOM_TOKENS = frozenset({"VIRTUAL_LIBRARY", "ONLINE", "VIRTUAL"})
_RE_NB_FLOOR = re.compile(r"NB[ -]?(\d)")
_RE_LEAD_FLOOR = re.compile(r"^(\d)\d{2}")

_LEGACY_MAPS_CACHE: Optional[Tuple[Dict[str, str], Dict[str, int]]] = None


def _get_legacy_room_maps() -> Tuple[Dict[str, str], Dict[str, int]]:
    """Lazily load VFSTR physical venue maps when legacy aliases are explicitly enabled."""
    global _LEGACY_MAPS_CACHE
    if _LEGACY_MAPS_CACHE is not None:
        return _LEGACY_MAPS_CACHE
    venues = load_physical_venues_seed()
    r2b: Dict[str, str] = {}
    r2f: Dict[str, int] = {}
    for _vk, _vdata in venues.items():
        _code = str(_vdata.get("code") or _vk).strip().upper()
        _bldg = str(_vdata.get("building") or "").upper()
        _blk_raw = str(_vdata.get("block") or "").upper()
        if "APPLIED" in _blk_raw or "AF" in _blk_raw or "AFTF" in _code or "AFF" in _code:
            _b = "AF"
        elif "LIBRARY" in _blk_raw or "VIRTUAL" in _blk_raw or "CENTRAL" in _blk_raw:
            _b = "VIRTUAL" if "VIRTUAL" in _code else "CL"
        elif _code.startswith("NB") or _bldg == "NB":
            _b = "NB"
        elif "DIVISIONAL" in _blk_raw or "H-BLOCK" in _blk_raw or "HB" in _blk_raw:
            _b = "HB"
        else:
            _b = "NB"
        try:
            _fl_str = str(_vdata.get("floor", "6")).upper().replace("AFTF", "3").replace("AFF", "1")
            _fl = int(re.sub(r"[^0-9]", "", _fl_str) or 6)
        except Exception:
            _fl = 3 if "AFTF" in _code else (1 if "AFF" in _code else 6)
        r2b[_code] = _b
        r2f[_code] = _fl
        for _a in _vdata.get("aliases", []):
            r2b[_a.upper().strip()] = _b
            r2f[_a.upper().strip()] = _fl
    _LEGACY_MAPS_CACHE = (r2b, r2f)
    return _LEGACY_MAPS_CACHE


_PHYSICAL_VENUES_SEED = (
    load_physical_venues_seed()
    if is_legacy_room_aliases_enabled()
    else {}
)

_DEFAULT_ROOM_TO_BLOCK: Dict[str, str] = {}
_DEFAULT_ROOM_TO_FLOOR: Dict[str, int] = {}

if is_legacy_room_aliases_enabled():
    _r2b0, _r2f0 = _get_legacy_room_maps()
    _DEFAULT_ROOM_TO_BLOCK.update(_r2b0)
    _DEFAULT_ROOM_TO_FLOOR.update(_r2f0)

_ROOM_TO_BLOCK = _DEFAULT_ROOM_TO_BLOCK
_ROOM_TO_FLOOR = _DEFAULT_ROOM_TO_FLOOR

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

_DEFAULT_TRANSIT_COST = _TRANSIT_COST


class NumPyCampusSpatialMatrix:
    """
    Contiguous NumPy 2D uint16 Distance Matrix (Section 5.6 & Implementation 4).
    Replaces dictionary pointer-chasing with an L1-cache friendly flat 2D array.
    For N=35 rooms, 35 x 35 x 2 bytes = 2,450 bytes (fits entirely within L1 cache of 32 KB).
    """

    def __init__(
        self, rooms: Optional[List[str]] = None, *, source: Optional["CampusSpatialMatrix"] = None,
    ) -> None:
        self.source = source if source is not None else CampusSpatialMatrix()
        # An explicit legacy opt-in may run with an otherwise empty synthetic
        # tenant. Never replace supplied room metadata or tenant transit costs.
        if (source is None and self.source._legacy_room_aliases
                and not self.source._room_block and not self.source._transit_cost):
            blocks, floors = _get_legacy_room_maps()
            self.source._room_block.update(blocks)
            self.source._room_floor.update(floors)
            self.source._use_tenant_transit = False
        if rooms is None:
            rooms = sorted(self.source._room_block.keys() | self.source._room_floor.keys())
        self.rooms = list(dict.fromkeys(r.strip().upper() for r in rooms))
        self.room_to_idx = {r: i for i, r in enumerate(self.rooms)}
        self.N = len(self.rooms)
        self._revision = self.source.revision
        self.matrix = self._build()

    def _cost(self, first: str, second: str) -> int:
        return (self.source.get_transit_cost(first, second)
                + self.source.get_floor_transit_cost(first, second))

    def _build(self):
        if not HAS_NUMPY:
            return None
        matrix = np.zeros((self.N, self.N), dtype=np.uint16)
        for i, first in enumerate(self.rooms):
            for j, second in enumerate(self.rooms):
                cost = self._cost(first, second)
                if not 0 <= cost <= 65535:
                    # Do not truncate a tenant cost to fit the optional accelerator.
                    return None
                matrix[i, j] = cost
        return matrix

    def get_cost(self, r1: str, r2: str) -> int:
        """Use scalar rules for misses and invalidate after room metadata changes."""
        if self._revision != self.source.revision:
            self.matrix = self._build()
            self._revision = self.source.revision
        first, second = r1.strip().upper(), r2.strip().upper()
        i, j = self.room_to_idx.get(first), self.room_to_idx.get(second)
        if self.matrix is not None and i is not None and j is not None:
            return int(self.matrix[i, j])
        return self._cost(first, second)


class CampusSpatialMatrix:
    """
    Pre-computed O(1) campus transit cost lookup.
    Initialise once at startup. Query via get_transit_cost() on every
    adjacent-period room-pair in the objective function.
    """

    def __init__(self, *, enable_legacy_room_aliases: Optional[bool] = None) -> None:
        self.revision = 0
        self._room_block: Dict[str, str] = {}
        self._room_floor: Dict[str, int] = {}
        self._block_cache: Dict[str, str] = {}
        self._floor_cache: Dict[str, int] = {}
        self._transit_cost: Dict[Tuple[str, str], int] = {}
        self._use_tenant_transit: bool = False
        self._cache_institution_id: Optional[int] = None
        self._legacy_room_aliases: bool = is_legacy_room_aliases_enabled(
            explicit=enable_legacy_room_aliases
        )
        # 1. Attempt dynamic load from PostgreSQL tenant context
        try:
            from app.core.tenant_context import current_institution_id
            from app.services.constraint_context_service import ConstraintContextService
            self._cache_institution_id = current_institution_id()
            db_blocks = ConstraintContextService.get_room_to_block()
            db_floors = ConstraintContextService.get_room_to_floor()
            db_transit = ConstraintContextService.get_transit_costs()
            for room, block in db_blocks.items():
                self._room_block[room.upper().strip()] = str(block).strip().upper()
            for room, floor in db_floors.items():
                self._room_floor[room.upper().strip()] = int(floor)
            if self._cache_institution_id is not None or db_transit:
                self._use_tenant_transit = True
                for (fb, tb), cost in db_transit.items():
                    self._transit_cost[(str(fb).strip().upper(), str(tb).strip().upper())] = int(cost)
        except Exception:
            pass
        if self._legacy_room_aliases and self._cache_institution_id is None and not self._room_block:
            r2b, r2f = _get_legacy_room_maps()
            for room, block in r2b.items():
                self._room_block[room.upper().strip()] = block.upper()
            for room, floor in r2f.items():
                self._room_floor[room.upper().strip()] = floor

    def invalidate_cache(self) -> None:
        """Invalidate normalized room->block/floor lookup caches (NEW-57)."""
        self.revision += 1
        self._block_cache.clear()
        self._floor_cache.clear()

    def register_room(self, room_code: str, block: str, *, floor: Optional[int] = None) -> None:
        """Register a room with its building block (and optional floor), updating caches."""
        rc = room_code.upper().strip()
        blk = block.upper().strip()
        new_floor = int(floor) if floor is not None else None
        self._room_block[rc] = blk
        if new_floor is not None:
            self._room_floor[rc] = new_floor
        self.invalidate_cache()

    def get_block(self, room_code: str) -> str:
        """Returns the block identifier for a room from configured metadata (or VIRTUAL/UNKNOWN)."""
        if not room_code:
            return "VIRTUAL"
        cached = self._block_cache.get(room_code)
        if cached is not None:
            return cached
        code_upper = room_code.upper().strip()
        blk = self._room_block.get(code_upper)
        if blk is None:
            if code_upper in _VIRTUAL_ROOM_TOKENS:
                blk = "VIRTUAL"
            elif self._legacy_room_aliases:
                if code_upper.startswith("NB") or code_upper.isdigit():
                    blk = "NB"
                elif code_upper.startswith("AFTF") or code_upper.startswith("AF"):
                    blk = "AF"
                else:
                    blk = "UNKNOWN"
            else:
                blk = "UNKNOWN"
        self._block_cache[room_code] = blk
        return blk

    def get_transit_cost(self, room_from: str, room_to: str) -> int:
        """Returns SC-07 transit penalty using fast O(1) cached dict lookup.

        Prefers tenant-scoped DB `block_transit_costs` when loaded via
        ConstraintContextService; falls back to legacy matrix only when explicitly
        enabled via tenant policy / legacy flag outside tenant context.
        """
        bf_u = self.get_block(room_from)
        bt_u = self.get_block(room_to)
        if bf_u == bt_u:
            return 0
        if self._use_tenant_transit:
            return self._transit_cost.get((bf_u, bt_u), self._transit_cost.get((bt_u, bf_u), 0))
        if self._legacy_room_aliases:
            return _TRANSIT_COST.get((bf_u, bt_u), 0)
        return 0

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
        """Returns the floor number for a physical room, or 0 if unknown/virtual."""
        if not room_code:
            return 0
        cached = self._floor_cache.get(room_code)
        if cached is not None:
            return cached
        code_upper = room_code.upper().strip()
        fl = self._room_floor.get(code_upper)
        if fl is None:
            fl = 0
            if self._legacy_room_aliases:
                m = _RE_NB_FLOOR.search(code_upper)
                if m:
                    fl = int(m.group(1))
                else:
                    m2 = _RE_LEAD_FLOOR.search(code_upper)
                    if m2:
                        fl = int(m2.group(1))
                    elif "AFTF" in code_upper:
                        fl = 3
                    elif "AFF" in code_upper:
                        fl = 1
        self._floor_cache[room_code] = fl
        return fl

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
    """Returns a tenant-scoped CampusSpatialMatrix instance (invalidates on tenant switch)."""
    global _spatial_matrix
    cur_inst: Optional[int] = None
    try:
        from app.core.tenant_context import current_institution_id
        cur_inst = current_institution_id()
    except Exception:
        cur_inst = None
    cur_legacy = is_legacy_room_aliases_enabled()
    if (
        _spatial_matrix is None
        or _spatial_matrix._cache_institution_id != cur_inst
        or _spatial_matrix._legacy_room_aliases != cur_legacy
    ):
        _spatial_matrix = CampusSpatialMatrix()
    return _spatial_matrix
