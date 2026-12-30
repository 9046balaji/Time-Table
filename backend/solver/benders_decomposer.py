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


from backend.solver.repair_resources import physical_venue_allowed


class LBBDTimetableSolver:
    """
    Logic-Based Benders Decomposition (LBBD) Solver.
    Decouples temporal allocation from physical venue matching.
    """

    def __init__(self, timeout_seconds: int = 15, max_benders_iterations: int = 5) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_benders_iterations = max_benders_iterations

    @staticmethod
    def _class_coverage_report(sections, section_subjects, schedule, *, institution_id: Optional[int] = None):
        """Reconcile an LBBD candidate against the exact supplied demand rows."""
        try:
            from backend.solver.demand_ledger import CurriculumDemandLedger
        except ImportError:
            from solver.demand_ledger import CurriculumDemandLedger

        resolved_inst_id = institution_id
        if resolved_inst_id is None:
            for item in (sections or []):
                raw = item.get("institution_id")
                if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                    resolved_inst_id = raw
                    break
        if resolved_inst_id is None:
            resolved_inst_id = 0

        ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=sections,
            section_subjects=section_subjects,
            institution_id=resolved_inst_id,
            inject_institutional_slots=False,
            apply_academic_normalizations=False,
        )
        report = ledger.reconcile_solution(schedule).to_dict()
        expected_sections = {
            str(section.get("name") or section.get("id") or "").strip().upper()
            for section in sections
            if str(section.get("name") or section.get("id") or "").strip()
        }
        covered_sections = {
            str(section.get("section_name") or "").strip().upper()
            for section in report.get("section_details", [])
            if str(section.get("section_name") or "").strip()
        }
        missing_section_demand = sorted(expected_sections - covered_sections)
        required = int(report.get("total_normalized_demand", 0) or 0)
        exact = bool(
            required > 0
            and report.get("is_complete") is True
            and report.get("total_valid_covered_periods") == required
            and report.get("total_unscheduled_periods") == 0
            and report.get("total_excess_periods") == 0
            and report.get("total_unmapped_periods") == 0
            and report.get("total_duplicate_periods") == 0
            and report.get("unexplained_demand_reductions") == 0
            and len(schedule) == required
            and not missing_section_demand
            and covered_sections == expected_sections
        )
        report["missing_selected_sections"] = missing_section_demand
        return report, exact

    def solve(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        *,
        section_batches: Optional[Dict[Any, List[Dict[str, Any]]]] = None,
        subject_profiles: Optional[Dict[Any, Dict[str, Any]]] = None,
        locked_entries: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Executes the LBBD iteration loop until a feasible room-matched schedule is obtained
        or infeasibility is mathematically proven.
        """
        # The master currently assigns independent period rows. Reject
        # requests it cannot bind as sessions before creating any candidate.
        shifts = {str(t.get("shift_code") or t.get("shift_id") or "").strip().upper()
                  for t in time_slots if t.get("period") and not t.get("is_blocked")}
        requested = {str(s.get("shift_code") or s.get("shift_id") or "").strip().upper()
                     for s in sections}
        if (len(shifts) > 1 or (requested - {""}) - shifts or any(
                int(ss.get("continuous_slots") or 1) != 1 or
                (str(ss.get("subject_type") or ss.get("activity_type")).upper() in {"P", "LAB", "PRACTICAL"}
                 and "continuous_slots" not in ss)
                for ss in section_subjects)):
            return dict(status="REJECTED", schedule=[], entries=[], total_entries=0,
                        validation_status="NOT_EVALUATED", class_coverage_accepted=False,
                        message="Benders requires one matching shift and single-period components")
        usable_slots = [
            t for t in time_slots
            if not t.get("is_blocked", False)
            and t.get("period") is not None
            and not ConstraintRules.is_break_slot(int(t["period"]))
        ]
        slot_ids = [t["id"] for t in usable_slots]
        pins = {}
        for entry in locked_entries or ():
            key = entry["section_id"], entry["subject_id"], entry["slot_id"]
            room = str(entry["room"]).upper()
            if key in pins or key[2] not in slot_ids or not any(
                (s.get("section_id"), s.get("subject_id")) == key[:2] for s in section_subjects
            ):
                raise ValueError("Invalid locked assignment")
            pins[key] = room

        # Prepare compatibility lookup for Hopcroft-Karp
        room_by_id = {str(r.get("code") or r.get("id")).upper(): r for r in rooms}
        available_room_codes = list(room_by_id.keys())

        benders_cuts: List[Dict[str, Any]] = []
        final_schedule: List[Dict[str, Any]] = []
        unassigned_sessions: List[Dict[str, Any]] = []

        for iteration in range(1, self.max_benders_iterations + 1):
            # -------------------------------------------------------------
            # Stage 1: Solve Master Problem (Temporal Allocation)
            # -------------------------------------------------------------
            master_res = self._solve_master_problem(
                sections, section_subjects, usable_slots, benders_cuts, **({"pins": pins} if pins else {})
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
            unassigned_sessions = []

            # Group active sessions by time slot
            sessions_by_slot: Dict[Any, List[Dict[str, Any]]] = {}
            for item in temp_schedule:
                sessions_by_slot.setdefault(item["slot_id"], []).append(item)

            for t_id, active_sessions in sessions_by_slot.items():
                session_keys = [f"{s['section_id']}::{s['subject_id']}" for s in active_sessions]

                # Build bipartite compatibility graph: session -> compatible rooms
                compat_graph: Dict[str, List[str]] = {}
                for s, key in zip(active_sessions, session_keys):
                    sec_size = int(s.get("student_count", 50))
                    stype = str(s.get("subject_type", "L")).upper()
                    batches = (section_batches or {}).get(s.get("section_id")) or (section_batches or {}).get(str(s.get("section_id")))
                    sub_prof = (subject_profiles or {}).get(s.get("subject_id")) or (subject_profiles or {}).get(str(s.get("subject_id"))) or {}
                    if stype == "P" and batches and (sub_prof.get("lab_batch_required", True) is not False):
                        batch_sizes = [int(b.get("student_count") or 0) for b in batches if int(b.get("student_count") or 0) > 0]
                        if batch_sizes:
                            sec_size = max(batch_sizes)
                    compat_rooms = [
                        rcode for rcode, rmeta in room_by_id.items()
                        if pins.get((s["section_id"], s["subject_id"], s["slot_id"]), rcode) == rcode
                        and rmeta.get("is_available", True) and physical_venue_allowed(
                            stype, rmeta.get("room_type"), rcode, s.get("subject_code", ""),
                            capacity=rmeta.get("capacity"), enrollment=sec_size)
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
                    unassigned_key_set = set(unassigned)
                    unassigned_sessions.extend(
                        {
                            "section_id": session["section_id"],
                            "subject_id": session["subject_id"],
                            "slot_id": t_id,
                        }
                        for session, key in zip(active_sessions, session_keys)
                        if key in unassigned_key_set
                    )
                    for session, key in zip(active_sessions, session_keys):
                        if key not in assignments:
                            continue
                        item_copy = dict(session)
                        item_copy["room"] = assignments[key]
                        item_copy["room_code"] = assignments[key]
                        venue = room_by_id[assignments[key]]
                        item_copy.update(room_id=venue.get("id"), room_type=venue["room_type"],
                                         room_capacity=venue["capacity"])
                        final_schedule.append(item_copy)
                else:
                    for s, key in zip(active_sessions, session_keys):
                        item_copy = dict(s)
                        item_copy["room"] = assignments[key]
                        item_copy["room_code"] = assignments[key]
                        venue = room_by_id[assignments[key]]
                        item_copy.update(room_id=venue.get("id"), room_type=venue["room_type"],
                                         room_capacity=venue["capacity"])
                        final_schedule.append(item_copy)

            # If all time slots are feasible under Hopcroft-Karp, return solution!
            if not slot_violations:
                final_status = master_res["status"]
                demand_report, class_coverage_accepted = self._class_coverage_report(
                    sections, section_subjects, final_schedule,
                )
                if not class_coverage_accepted:
                    return {
                        "status": "PARTIAL",
                        "solver_status": final_status,
                        "iterations": iteration,
                        "schedule": final_schedule,
                        "entries": final_schedule,
                        "total_entries": len(final_schedule),
                        "class_coverage_status": "FAIL",
                        "class_coverage_accepted": False,
                        "demand_report": demand_report,
                        "message": "LBBD master candidate failed exact supplied-demand reconciliation.",
                    }
                return {
                    # Room matching proves feasibility, not master optimality.
                    # Preserve CP-SAT's FEASIBLE status when the objective
                    # search stopped before proving optimality.
                    "status": final_status,
                    "iterations": iteration,
                    "schedule": final_schedule,
                    "entries": final_schedule,
                    "total_entries": len(final_schedule),
                    "class_coverage_status": "PASS",
                    "class_coverage_accepted": True,
                    "demand_report": demand_report,
                    "message": f"LBBD found a room-feasible schedule in {iteration} iteration(s) (master status: {final_status}).",
                }

            # Generate Benders combinatorial cuts for failed slots
            for viol in slot_violations:
                benders_cuts.append({
                    "slot_id": viol["slot_id"],
                    # Exclude only this exact simultaneous set. A slot-wide
                    # cardinality cap can wrongly block a different, fully
                    # room-compatible set of sessions at the same time.
                    "sessions": [
                        (item["section_id"], item["subject_id"])
                        for item in sessions_by_slot[viol["slot_id"]]
                    ],
                })

        demand_report, class_coverage_accepted = self._class_coverage_report(
            sections, section_subjects, final_schedule,
        )
        return {
            # The master candidate may satisfy temporal demand, but rooms for
            # every active session have not been found. Never advertise the
            # matched subset as a feasible timetable or hide omitted sessions.
            "status": "PARTIAL",
            "iterations": self.max_benders_iterations,
            "schedule": final_schedule,
            "entries": final_schedule,
            "total_entries": len(final_schedule),
            "unassigned_sessions": unassigned_sessions,
            "class_coverage_status": "PASS" if class_coverage_accepted else "FAIL",
            "class_coverage_accepted": class_coverage_accepted,
            "demand_report": demand_report,
            "message": "LBBD completed max iterations.",
        }

    def _solve_master_problem(
        self,
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        usable_slots: List[Dict[str, Any]],
        benders_cuts: List[Dict[str, Any]],
        pins=None,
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
                    if (s_id, sub_id, t_id) in (pins or {}):
                        model.add(var == 1)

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
                elif needed > 0:
                    # Do not silently treat demand with no legal time variable
                    # as satisfied. This can happen when every candidate slot
                    # is blocked or excluded by a hard rule.
                    model.add_bool_or([])

        # Inject Benders Combinatorial Infeasibility Cuts
        for cut in benders_cuts:
            t_id = cut["slot_id"]
            session_vars = [
                y[(section_id, subject_id, t_id)]
                for section_id, subject_id in cut.get("sessions", [])
                if (section_id, subject_id, t_id) in y
            ]
            if session_vars:
                model.add(sum(session_vars) <= len(session_vars) - 1)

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
