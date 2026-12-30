"""
backend/solver/hopcroft_karp_rooms.py
Hopcroft-Karp Maximum Bipartite Matching for Optimal Venue Allocation.

Solves session-to-room assignment in O(E * sqrt(V)) time.
Used in solve_local_repair() Stage 1 to replace the O(N*M) greedy loop
with a mathematically optimal bipartite matching.

Partition U: Academic sessions requiring a venue.
Partition V: Available classrooms / labs.
Edge (u, v): session u can be placed in room v (capacity + type compatible).
"""

from collections import deque
from typing import Dict, List, Optional, Tuple


def _positive_recorded_integer(value: object) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value.is_integer() and value > 0 else None
    if isinstance(value, str) and value.strip().isdecimal():
        parsed = int(value.strip())
        return parsed if parsed > 0 else None
    return None


class HopcroftKarpRoomAssigner:
    """
    Computes maximum cardinality room assignment for a single time slot.

    Performance:
    - Time: O(E * sqrt(V)) where E = compatibility edges, V = rooms
    - For 44 sections and 39 rooms: sub-millisecond execution
    - Provides mathematical proof of maximum room placement (no guessing)
    """

    INF = float("inf")

    def __init__(
        self,
        sessions: List[str],
        rooms: List[str],
        compatibility_graph: Dict[str, List[str]],
    ) -> None:
        """
        Args:
            sessions: List of session IDs requiring room assignment.
            rooms: List of room codes available for this time slot.
            compatibility_graph: Maps session_id -> list of compatible room_codes.
                                  Compatibility means: capacity >= section size AND
                                  room type matches subject type.
        """
        self.sessions = sessions
        self.rooms = rooms
        self.adj = compatibility_graph  # session -> list of compatible rooms
        self.pair_u: Dict[str, Optional[str]] = {u: None for u in sessions}
        self.pair_v: Dict[str, Optional[str]] = {v: None for v in rooms}
        self.dist: Dict[Optional[str], float] = {}

    def _bfs(self) -> bool:
        """BFS phase: find shortest augmenting path lengths."""
        queue: deque = deque()
        for u in self.sessions:
            if self.pair_u[u] is None:
                self.dist[u] = 0
                queue.append(u)
            else:
                self.dist[u] = self.INF

        self.dist[None] = self.INF

        while queue:
            u = queue.popleft()
            if self.dist[u] < self.dist[None]:
                for v in self.adj.get(u, []):
                    next_u = self.pair_v.get(v)
                    if self.dist.get(next_u, self.INF) == self.INF:
                        self.dist[next_u] = self.dist[u] + 1
                        if next_u is not None:
                            queue.append(next_u)

        return self.dist[None] != self.INF

    def _dfs(self, u: Optional[str]) -> bool:
        """DFS phase: find and augment along a layered path."""
        if u is not None:
            for v in self.adj.get(u, []):
                next_u = self.pair_v.get(v)
                if self.dist.get(next_u, self.INF) == self.dist.get(u, self.INF) + 1:
                    if self._dfs(next_u):
                        self.pair_v[v] = u
                        self.pair_u[u] = v
                        return True
            self.dist[u] = self.INF
            return False
        return True

    def compute_max_matching(self) -> Tuple[int, Dict[str, str], List[str]]:
        """
        Executes the Hopcroft-Karp algorithm to find the maximum matching.

        Returns:
            Tuple of:
                matching_size: Total sessions successfully assigned.
                assignments: Dict mapping session_id -> room_code.
                unassigned_sessions: Sessions that could not be placed
                                     (capacity/type bottleneck — require escalation).
        """
        matching = 0
        while self._bfs():
            for u in self.sessions:
                if self.pair_u[u] is None and self._dfs(u):
                    matching += 1

        assignments = {u: v for u, v in self.pair_u.items() if v is not None}
        unassigned = [u for u, v in self.pair_u.items() if v is None]
        return matching, assignments, unassigned

    @classmethod
    def build_compatibility_graph(
        cls,
        sessions: List[Dict],
        rooms: List[Dict],
    ) -> Dict[str, List[str]]:
        """
        Builds the bipartite compatibility graph for a set of sessions and rooms.

        A session (section + subject type + size) is compatible with a room if:
        1. HC-05: room.capacity >= section.student_count
        2. HC-06: room.room_type matches subject_type (lab subjects need lab rooms)

        Args:
            sessions: List of dicts with keys: id, subject_type, student_count
            rooms: List of dicts with keys: id, code, room_type, capacity

        Returns:
            Dict mapping session_id -> [compatible_room_codes]
        """
        LAB_TYPES = {"lab", "computer_lab", "gpu_lab", "project_lab"}
        graph: Dict[str, List[str]] = {}

        invalid_rooms = [
            str(room.get("code") or room.get("id") or "unknown")
            for room in rooms
            if _positive_recorded_integer(room.get("capacity")) is None
        ]
        if invalid_rooms:
            raise ValueError(
                "Room matching requires positive recorded capacity; invalid for "
                + ", ".join(invalid_rooms[:10]) + "."
            )

        for sess in sessions:
            sess_id = str(sess.get("id") or sess.get("session_id", ""))
            sub_type = str(sess.get("subject_type", "L")).upper()
            raw_size = sess.get("student_count") if sess.get("student_count") is not None else sess.get("strength")
            size = _positive_recorded_integer(raw_size)
            if size is None:
                raise ValueError(
                    f"Room matching requires positive recorded enrollment for session {sess_id or 'unknown'}."
                )
            needs_lab = sub_type in ("P", "LAB", "PRACTICAL")

            compatible: List[str] = []
            for room in rooms:
                r_code = str(room.get("code") or room.get("id") or "")
                r_type = str(room.get("room_type", "classroom")).lower()
                r_cap = _positive_recorded_integer(room.get("capacity"))
                if r_cap is None:
                    continue

                # HC-05: Capacity check
                if r_cap < size:
                    continue
                # HC-06: Room type check
                if needs_lab and r_type not in LAB_TYPES:
                    continue
                if not needs_lab and r_type in LAB_TYPES:
                    continue  # Don't waste labs on theory sessions

                compatible.append(r_code)

            graph[sess_id] = compatible

        return graph
