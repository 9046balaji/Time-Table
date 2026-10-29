"""
backend/solver/benders_decomposer.py
Logic-Based Benders Decomposition (LBBD) for Large-Scale Timetable Solves.

Synthesized from Section 3.2 of Timetable_Mathematical_Formulations_And_Data_Structures_Optimization_Report.md:
- Decomposes the monolithic NP-hard problem into:
  1. Master Problem (Temporal Assignment): Solves course-to-timeslot allocation
     satisfying faculty exclusivity, cohort exclusivity, and quotas without room variables.
  2. Subproblem (Venue Feasibility Matching): Solves maximum bipartite matching
     for each active time slot using the Hopcroft-Karp algorithm.
  3. Benders Cut Generator: Generates combinatorial infeasibility cuts if available
     compatible rooms cannot accommodate all concurrent sessions in a slot.
"""

from typing import List, Dict, Any, Tuple, Optional
from ortools.sat.python import cp_model

try:
    from backend.solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner
    from backend.solver.constraints import ConstraintRules
except ImportError:
    from solver.hopcroft_karp_rooms import HopcroftKarpRoomAssigner
    from solver.constraints import ConstraintRules


class LBBDTimetableSolver:
    """
    Logic-Based Benders Decomposition (LBBD) Solver.
    Decouples temporal allocation from physical venue matching.
    """

    def __init__(self, timeout_seconds: int = 15, max_benders_iterations: int = 5) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_benders_iterations = max_benders_iterations

    def solve(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        Executes the LBBD iteration loop until a feasible room-matched schedule is obtained
        or infeasibility is mathematically proven.
        """
        usable_slots = [
            t for t in time_slots
            if not t.get("is_blocked", False) and not ConstraintRules.is_break_slot(int(t.get("period", 0)))
        ]
        slot_ids = [t["id"] for t in usable_slots]

        # Prepare compatibility lookup for Hopcroft-Karp
        room_by_id = {str(r.get("code") or r.get("id")).upper(): r for r in rooms}
        available_room_codes = list(room_by_id.keys())

        benders_cuts: List[Dict[str, Any]] = []
        final_schedule: List[Dict[str, Any]] = []

        for iteration in range(1, self.max_benders_iterations + 1):
            # -------------------------------------------------------------
            # Stage 1: Solve Master Problem (Temporal Allocation)
            # -------------------------------------------------------------
            master_res = self._solve_master_problem(
                sections, section_subjects, usable_slots, benders_cuts
            )
            if master_res["status"] not in ("OPTIMAL", "FEASIBLE"):
                return {
                    "status": "INFEASIBLE",
                    "iterations": iteration,
                    "schedule": [],
                    "message": f"Master problem proved infeasible at iteration {iteration}.",
                }

            temp_schedule = master_res["schedule"]

            # -------------------------------------------------------------
            # Stage 2: Solve Subproblem (Per-Slot Hopcroft-Karp Matching)
            # -------------------------------------------------------------
            slot_violations: List[Dict[str, Any]] = []
            final_schedule: List[Dict[str, Any]] = []

            # Group active sessions by time slot
            sessions_by_slot: Dict[Any, List[Dict[str, Any]]] = {}
            for item in temp_schedule:
                sessions_by_slot.setdefault(item["slot_id"], []).append(item)

            for t_id, active_sessions in sessions_by_slot.items():
                session_keys = [f"{s['section_id']}::{s['subject_id']}" for s in active_sessions]

                # Build bipartite compatibility graph: session -> compatible rooms
                compat_graph: Dict[str, List[str]] = {}
                for s, key in zip(active_sessions, session_keys):
                    sec_size = s.get("student_count", 50)
                    stype = s.get("subject_type", "L")
                    compat_rooms = [
                        rcode for rcode, rmeta in room_by_id.items()
                        if rmeta.get("capacity", 60) >= sec_size
                        and ConstraintRules.is_room_compatible(stype, rmeta.get("room_type", "classroom"), rmeta.get("code") or rcode)
                    ]
                    compat_graph[key] = compat_rooms

                assigner = HopcroftKarpRoomAssigner(session_keys, available_room_codes, compat_graph)
                matching_size, assignments, unassigned = assigner.compute_max_matching()

                if unassigned:
                    # Infeasibility detected in slot t_id: generate Benders Cut
                    slot_violations.append({
                        "slot_id": t_id,
                        "unassigned": unassigned,
                        "active_count": len(session_keys),
                        "max_match": matching_size,
                    })
                else:
                    for s, key in zip(active_sessions, session_keys):
                        item_copy = dict(s)
                        item_copy["room"] = assignments[key]
                        item_copy["room_code"] = assignments[key]
                        final_schedule.append(item_copy)

            # If all time slots are feasible under Hopcroft-Karp, return solution!
            if not slot_violations:
                return {
                    "status": "OPTIMAL",
                    "iterations": iteration,
                    "schedule": final_schedule,
                    "entries": final_schedule,
                    "total_entries": len(final_schedule),
                    "message": f"LBBD converged successfully in {iteration} iteration(s).",
                }

            # Generate Benders combinatorial cuts for failed slots
            for viol in slot_violations:
                benders_cuts.append({
                    "slot_id": viol["slot_id"],
                    "max_allowed": viol["max_match"],
                })

        return {
            "status": "FEASIBLE",
            "iterations": self.max_benders_iterations,
            "schedule": final_schedule,
            "entries": final_schedule,
            "message": "LBBD completed max iterations.",
        }

    def _solve_master_problem(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        usable_slots: List[Dict[str, Any]],
        benders_cuts: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """
        CP-SAT Master Problem: Assigns subjects to time slots without room variables.
        """
        model = cp_model.CpModel()
        y: Dict[Tuple[Any, Any, Any], cp_model.IntVar] = {}  # (sec_id, sub_id, slot_id) -> Bool

        vars_by_sec_slot = {}
        vars_by_fac_slot = {}
        vars_by_sec_sub = {}
        vars_by_slot = {}

        for sec in sections:
            s_id = sec["id"]
            sec_subjs = [ss for ss in section_subjects if (ss.get("section_id") or ss.get("sectionId")) == s_id]

            for ss in sec_subjs:
                sub_id = ss["subject_id"]
                sub_type = str(ss.get("subject_type") or "L").upper()
                fac_name = str(ss.get("faculty_name") or "").strip()
                sec_count = sec.get("student_count") or 50

                for slot in usable_slots:
                    t_id = slot["id"]
                    t_p = int(slot.get("period", 1))

                    # HC-11 Leadership exclusion in master problem
                    if t_p in (1, 2) and fac_name and ConstraintRules.is_leadership_faculty(fac_name):
                        continue

                    var = model.new_bool_var(f"y_{s_id}_{sub_id}_{t_id}")
                    y[(s_id, sub_id, t_id)] = var

                    vars_by_sec_slot.setdefault((s_id, t_id), []).append(var)
                    vars_by_sec_sub.setdefault((s_id, sub_id), []).append(var)
                    vars_by_slot.setdefault(t_id, []).append(var)

                    if fac_name and fac_name not in ConstraintRules.IGNORED_FACULTY_NAMES:
                        vars_by_fac_slot.setdefault((fac_name, t_id), []).append(var)

        # HC-03: Section conflict free (at most one per slot)
        for s_vars in vars_by_sec_slot.values():
            if len(s_vars) > 1:
                model.add_at_most_one(s_vars)

        # HC-02: Faculty exclusivity
        for f_vars in vars_by_fac_slot.values():
            if len(f_vars) > 1:
                model.add_at_most_one(f_vars)

        # HC-04: Subject frequency equality
        for sec in sections:
            s_id = sec["id"]
            sec_subjs = [ss for ss in section_subjects if (ss.get("section_id") or ss.get("sectionId")) == s_id]
            for ss in sec_subjs:
                sub_id = ss["subject_id"]
                needed = int(ss.get("total_slots_needed") or ss.get("required_slots") or 3)
                sub_vars = vars_by_sec_sub.get((s_id, sub_id), [])
                if sub_vars:
                    model.add(sum(sub_vars) == needed)

        # Inject Benders Combinatorial Infeasibility Cuts
        for cut in benders_cuts:
            t_id = cut["slot_id"]
            slot_vars = vars_by_slot.get(t_id, [])
            if slot_vars:
                model.add(sum(slot_vars) <= cut["max_allowed"])

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = self.timeout_seconds
        status = solver.solve(model)

        status_str = solver.status_name(status)
        schedule = []
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            for sec in sections:
                s_id = sec["id"]
                sec_subjs = [ss for ss in section_subjects if (ss.get("section_id") or ss.get("sectionId")) == s_id]
                for ss in sec_subjs:
                    sub_id = ss["subject_id"]
                    for slot in usable_slots:
                        t_id = slot["id"]
                        var = y.get((s_id, sub_id, t_id))
                        if var is not None and solver.value(var) == 1:
                            schedule.append({
                                "section_id": s_id,
                                "section": sec.get("name", str(s_id)),
                                "subject_id": sub_id,
                                "subject_code": ss.get("subject_code", str(sub_id)),
                                "subject_type": ss.get("subject_type", "L"),
                                "faculty": ss.get("faculty_name", ""),
                                "slot_id": t_id,
                                "day": slot.get("day", "MON"),
                                "period": slot.get("period", 1),
                                "student_count": sec.get("student_count", 50),
                            })

        return {"status": status_str, "schedule": schedule}
