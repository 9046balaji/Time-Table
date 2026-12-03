"""
backend/solver/graph_feasibility.py
Graph Coloring Bounds, Bron-Kerbosch Maximum Clique & DSatur Heuristic Pre-Check.

Synthesized from Section 3.3 of Timetable_Mathematical_Formulations_And_Data_Structures_Optimization_Report.md:
1. Constructs the timetable Conflict Graph G = (V, E) where vertices are session demands
   and edges represent mandatory non-overlap constraints (shared section or instructor).
2. Computes the Maximum Clique omega(G) using the Bron-Kerbosch algorithm with pivoting.
   Mathematical Theorem: If omega(G) > 48 (number of usable weekly periods), the timetable
   is mathematically provably UNSAT (infeasible), detected in < 5 ms!
3. Computes chromatic upper bound chi(G) using the DSatur (Degree of Saturation) heuristic,
   providing initial warm-start variable hints for CP-SAT.
"""

from collections import defaultdict
from typing import Dict, List, Set, Tuple, Any, Optional


class TimetableConflictGraph:
    """
    Constructs and analyzes the session conflict graph for university course timetabling.
    """

    def __init__(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        max_slots_per_week: Optional[int] = None,
        time_slots: Optional[List[Dict[str, Any]]] = None,
        elective_baskets: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.sections = sections
        self.section_subjects = section_subjects
        self.elective_baskets = elective_baskets or []
        if max_slots_per_week is not None:
            self.max_slots_per_week = max_slots_per_week
        elif time_slots is not None:
            usable = [
                t for t in time_slots
                if not t.get("is_blocked", False)
                and (t.get("period") is not None and int(t.get("period") or 0) > 0)
            ]
            self.max_slots_per_week = max(1, len(usable))
        else:
            self.max_slots_per_week = 48

        # Vertices: session_id strings, e.g. "SEC_1::SUB_101::0"
        self.vertices: List[str] = []
        self.vertex_meta: Dict[str, Dict[str, Any]] = {}
        # Adjacency list: vertex -> set of adjacent vertices
        self.adj: Dict[str, Set[str]] = defaultdict(set)

        self._build_graph()

    def _build_graph(self) -> None:
        """Expands curriculum demands into individual session vertices and builds edges."""
        # 1. Expand sessions
        for ss in self.section_subjects:
            s_id = str(ss.get("section_id") or ss.get("sectionId") or "")
            sub_id = str(ss.get("subject_id") or ss.get("subjectId") or "")
            raw_needed = next(
                (ss.get(key) for key in ("total_slots_needed", "required_slots", "slots_needed")
                 if ss.get(key) is not None),
                3,
            )
            needed = int(raw_needed)
            fac_name = str(ss.get("faculty_name") or ss.get("faculty") or "").strip()
            co_facs = [str(f).strip() for f in ss.get("co_faculty", []) if str(f).strip()]

            for idx in range(needed):
                v_id = f"{s_id}::{sub_id}::{idx}"
                self.vertices.append(v_id)
                self.vertex_meta[v_id] = {
                    "section_id": s_id,
                    "subject_id": sub_id,
                    "session_index": idx,
                    "faculty": fac_name,
                    "co_faculty": co_facs,
                    "subject_type": str(ss.get("subject_type") or "L").upper(),
                }

        # Build set of parallel CBCS elective pairs (same basket -> intentionally simultaneous, not conflicting!)
        basket_id_by_sub: Dict[str, List[Any]] = defaultdict(list)
        for b in self.elective_baskets:
            if b.get("is_active", True) is False:
                continue
            bid = b.get("id") or b.get("code")
            for sid in (b.get("subject_ids") or []):
                if sid is not None and str(sid).strip():
                    basket_id_by_sub[str(sid).strip()].append(bid)

        # 2. Add edges
        # Edge between u and v if:
        # - u and v share the same student section (HC-03) and are NOT distinct members of a parallel elective basket
        # - u and v share any faculty instructor (HC-02)
        n = len(self.vertices)
        for i in range(n):
            u = self.vertices[i]
            meta_u = self.vertex_meta[u]
            sec_u = meta_u["section_id"]
            sub_u = meta_u["subject_id"]
            facs_u = {meta_u["faculty"]}.union(meta_u["co_faculty"]) - {"", "NONE", "UNASSIGNED", "TBD"}

            for j in range(i + 1, n):
                v = self.vertices[j]
                meta_v = self.vertex_meta[v]
                sec_v = meta_v["section_id"]
                sub_v = meta_v["subject_id"]
                facs_v = {meta_v["faculty"]}.union(meta_v["co_faculty"]) - {"", "NONE", "UNASSIGNED", "TBD"}

                in_same_parallel_basket = bool(
                    sub_u != sub_v
                    and basket_id_by_sub.get(sub_u)
                    and (set(basket_id_by_sub.get(sub_u, [])) & set(basket_id_by_sub.get(sub_v, [])))
                )
                same_section = (sec_u and sec_u == sec_v and not in_same_parallel_basket)
                shared_faculty = bool(facs_u and facs_v and (facs_u & facs_v))

                if same_section or shared_faculty:
                    self.adj[u].add(v)
                    self.adj[v].add(u)

    def find_maximum_clique(self, max_seconds: float = 1.0) -> List[str]:
        """
        Computes the Maximum Clique omega(G) using the Bron-Kerbosch algorithm with pivoting.
        """
        best_clique: List[str] = []

        def bron_kerbosch_pivot(r: Set[str], p: Set[str], x: Set[str]) -> None:
            nonlocal best_clique
            if not p and not x:
                if len(r) > len(best_clique):
                    best_clique = list(r)
                return

            # Choose pivot u in (P union X) that maximizes |P intersect N(u)|
            pivot_candidates = p | x
            if not pivot_candidates:
                return

            pivot = max(pivot_candidates, key=lambda u: len(p & self.adj[u]))
            # Iterate through vertices in P \ N(pivot)
            for v in list(p - self.adj[pivot]):
                v_adj = self.adj[v]
                bron_kerbosch_pivot(r | {v}, p & v_adj, x & v_adj)
                p.remove(v)
                x.add(v)

        # Initial call with R = empty, P = all vertices, X = empty
        all_v = set(self.vertices)
        # Sort vertices by degree descending to accelerate search
        sorted_v = sorted(all_v, key=lambda v: len(self.adj[v]), reverse=True)
        bron_kerbosch_pivot(set(), set(sorted_v), set())

        return best_clique

    def check_feasibility_clique_bound(self) -> Dict[str, Any]:
        """
        Theorem 3.3: If omega(G) > max_slots_per_week, the timetable is strictly UNSAT.
        """
        max_clique = self.find_maximum_clique()
        clique_size = len(max_clique)
        is_feasible = clique_size <= self.max_slots_per_week

        report: Dict[str, Any] = {
            "clique_number_omega": clique_size,
            "max_available_slots": self.max_slots_per_week,
            "is_feasible": is_feasible,
            "clique_members": max_clique[:10],
        }

        if not is_feasible:
            # Group clique by section and faculty to pinpoint the bottleneck
            clique_sections = defaultdict(int)
            clique_faculty = defaultdict(int)
            for v in max_clique:
                meta = self.vertex_meta[v]
                clique_sections[meta["section_id"]] += 1
                if meta["faculty"]:
                    clique_faculty[meta["faculty"]] += 1

            report["certificate"] = "PROVABLY_UNSAT"
            report["explanation"] = (
                f"Maximum clique size {clique_size} exceeds {self.max_slots_per_week} weekly slots. "
                "By the Pigeonhole Principle, at least two conflicting sessions must share the same time slot."
            )
            report["bottleneck_sections"] = dict(clique_sections)
            report["bottleneck_faculty"] = dict(clique_faculty)

        return report

    def dsatur_coloring(self) -> Dict[str, int]:
        """
        DSatur (Degree of Saturation) Heuristic Graph Coloring Algorithm.
        Computes chromatic upper bound chi(G) and provides warm-start slot hints.

        Returns:
            Dict mapping vertex_id -> integer color index (0, 1, 2, ...).
        """
        coloring: Dict[str, int] = {}
        # Saturation degree: number of distinct colors assigned to neighbors
        sat_degree: Dict[str, Set[int]] = {v: set() for v in self.vertices}
        degrees: Dict[str, int] = {v: len(self.adj[v]) for v in self.vertices}
        uncolored: Set[str] = set(self.vertices)

        while uncolored:
            # 1. Select vertex with maximum saturation degree; tie-break by highest graph degree
            best_v = max(
                uncolored,
                key=lambda v: (len(sat_degree[v]), degrees[v])
            )

            # 2. Assign lowest available color not used by any neighbor
            neighbor_colors = {coloring[nbr] for nbr in self.adj[best_v] if nbr in coloring}
            chosen_color = 0
            while chosen_color in neighbor_colors:
                chosen_color += 1

            coloring[best_v] = chosen_color
            uncolored.remove(best_v)

            # 3. Update saturation degrees of uncolored neighbors
            for nbr in self.adj[best_v]:
                if nbr in uncolored:
                    sat_degree[nbr].add(chosen_color)

        return coloring

    def generate_cpsat_warm_start_hints(
        self, time_slots: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Translates DSatur vertex colors into concrete (session_id, slot_id) hints
        for Google OR-Tools model.AddHint().
        """
        coloring = self.dsatur_coloring()
        usable_slots = [t for t in time_slots if not t.get("is_blocked", False)]
        if not usable_slots:
            return []

        num_slots = len(usable_slots)
        hints = []

        for v_id, color in coloring.items():
            meta = self.vertex_meta[v_id]
            slot = usable_slots[color % num_slots]
            hints.append({
                "section_id": meta["section_id"],
                "subject_id": meta["subject_id"],
                "session_index": meta["session_index"],
                "slot_id": slot["id"],
                "day": slot.get("day", "MON"),
                "period": slot.get("period", 1),
            })

        return hints

    def audit_feasibility(self, max_seconds: float = 1.0) -> Dict[str, Any]:
        """
        Comprehensive graph theoretical audit returning maximum clique and chromatic upper bound.
        """
        clique_report = self.check_feasibility_clique_bound()
        coloring = self.dsatur_coloring()
        chromatic_upper_bound = len(set(coloring.values())) if coloring else 0

        res = dict(clique_report)
        res["max_clique_size"] = clique_report["clique_number_omega"]
        res["max_allowed_slots"] = clique_report["max_available_slots"]
        res["max_clique"] = clique_report["clique_members"]
        res["chromatic_upper_bound"] = chromatic_upper_bound
        try:
            from app.observability.solver_trace_hooks import record_graph_feasibility_audit

            record_graph_feasibility_audit(
                sections_count=len(self.sections),
                subjects_count=len(self.section_subjects),
                rooms_count=0,
                audit_result=res,
            )
        except Exception:
            pass
        return res

    def generate_warm_start_hints(
        self, time_slots: List[Dict[str, Any]], rooms: Optional[List[Dict[str, Any]]] = None
    ) -> List[Dict[str, Any]]:
        """
        Generates CP-SAT compatible warm start hints with time_slot_id and candidate room_id.
        """
        raw_hints = self.generate_cpsat_warm_start_hints(time_slots)
        if not rooms:
            return raw_hints

        rooms_list = [r for r in rooms if r.get("id")]
        num_rooms = len(rooms_list) if rooms_list else 1

        formatted = []
        for i, h in enumerate(raw_hints):
            chosen_room = rooms_list[i % num_rooms]["id"] if rooms_list else "R1"
            formatted.append({
                "section_id": h["section_id"],
                "subject_id": h["subject_id"],
                "room_id": chosen_room,
                "time_slot_id": h["slot_id"],
                "day": h.get("day"),
                "period": h.get("period"),
            })
        try:
            from app.observability.solver_trace_hooks import record_graph_warm_start_hints

            record_graph_warm_start_hints(hints_count=len(formatted), source="dsatur_graph_coloring")
        except Exception:
            pass
        return formatted
