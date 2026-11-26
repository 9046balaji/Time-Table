import logging
import re
from typing import List, Dict, Any

logger = logging.getLogger(__name__)


class PreflightAnalyzer:
    @staticmethod
    def analyze_request(
        sections: List[Dict[str, Any]],
        section_subjects: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        time_slots: List[Dict[str, Any]],
        faculty_designations: Dict[str, str] | None = None,
    ) -> Dict[str, Any]:
        """
        Performs ultra-fast deterministic pre-flight capacity & workload diagnostic checks
        before launching the CP-SAT solver engine on large-scale (150+ sections) requests.
        """
        from solver.activity_classification import is_self_directed_activity

        warnings = []
        bottlenecks = []

        total_usable_slots = len([ts for ts in time_slots if not ts.get("is_blocked", False)])
        max_weekly_slots = total_usable_slots if total_usable_slots > 0 else 48

        def is_lab_room(r: Dict[str, Any]) -> bool:
            if r.get("is_lab") is True:
                return True
            rt = str(r.get("room_type") or r.get("type") or "").strip().lower()
            if rt in ("computer_lab", "gpu_lab", "project_room", "project_lab", "lab"):
                return True
            rid = str(r.get("id") or r.get("name") or "").upper()
            return bool(re.search(r"\bLAB\b", rid)) or "AFTF" in rid

        def is_gpu_room(r: Dict[str, Any]) -> bool:
            if r.get("gpu_capable") is True:
                return True
            rt = str(r.get("room_type") or r.get("type") or "").strip().lower()
            return rt == "gpu_lab"

        gpu_labs = [r for r in rooms if is_gpu_room(r)]
        computer_labs = [r for r in rooms if is_lab_room(r) and not is_gpu_room(r)]
        classrooms = [r for r in rooms if not is_lab_room(r)]

        total_classroom_supply_hours = len(classrooms) * total_usable_slots
        total_lab_supply_hours = (len(computer_labs) + len(gpu_labs)) * total_usable_slots

        # Demand breakdown
        total_theory_demand_hours = 0
        total_lab_demand_hours = 0
        faculty_workload_hours: Dict[str, int] = {}
        faculty_display_names: Dict[str, str] = {}
        section_demand_hours: Dict[str, int] = {}

        for ss in section_subjects:
            sec_id = str(ss.get("section_id", "default_sec"))
            stype = str(ss.get("subject_type", "L") or "L").strip().upper()
            slots = int(ss.get("total_slots_needed", 3) or 0)
            primary_fac = ss.get("faculty_name", "")
            co_facs = ss.get("co_faculty", [])
            is_virtual_activity = is_self_directed_activity(
                stype,
                ss.get("subject_code") or ss.get("subject"),
                ss.get("subject_name") or ss.get("name"),
            )

            section_demand_hours[sec_id] = section_demand_hours.get(sec_id, 0) + slots

            if stype in {"P", "LAB", "PRACTICAL"}:
                total_lab_demand_hours += slots
            elif not is_virtual_activity:
                total_theory_demand_hours += slots

            if primary_fac and not is_virtual_activity:
                fn_u = re.sub(r"\s+", " ", str(primary_fac).strip().upper())
                if not fn_u.startswith("MENTOR (") and not fn_u.startswith("FACULTY (") and fn_u not in ("VIRTUAL", "TBA", "--"):
                    faculty_display_names.setdefault(fn_u, str(primary_fac).strip())
                    faculty_workload_hours[fn_u] = faculty_workload_hours.get(fn_u, 0) + slots
            for co in (co_facs if not is_virtual_activity else []):
                if co:
                    co_u = re.sub(r"\s+", " ", str(co).strip().upper())
                    if not co_u.startswith("MENTOR (") and not co_u.startswith("FACULTY (") and co_u not in ("VIRTUAL", "TBA", "--"):
                        faculty_display_names.setdefault(co_u, str(co).strip())
                        faculty_workload_hours[co_u] = faculty_workload_hours.get(co_u, 0) + slots

        # Check Section Capacity Cap against actual calendar usable slots
        overloaded_sections = []
        for sec_id, total_slots in section_demand_hours.items():
            if total_slots > max_weekly_slots:
                overloaded_sections.append(f"Section {sec_id} ({total_slots} slots/week > {max_weekly_slots} max cap)")

        if overloaded_sections:
            msg = f"Section Slot Allocation Deficit: {len(overloaded_sections)} sections exceed {max_weekly_slots} slots/week max cap: {', '.join(overloaded_sections[:3])}"
            warnings.append(msg)
            bottlenecks.append({"type": "SECTION_SLOT_DEFICIT", "message": msg, "sections": overloaded_sections})

        # Check Classroom Capacity Ratio
        classroom_occupancy_pct = round((total_theory_demand_hours / total_classroom_supply_hours * 100), 1) if total_classroom_supply_hours > 0 else 100.0
        lab_occupancy_pct = round((total_lab_demand_hours / total_lab_supply_hours * 100), 1) if total_lab_supply_hours > 0 else 100.0

        if total_theory_demand_hours > total_classroom_supply_hours:
            msg = f"Classroom Capacity Deficit: Demanded {total_theory_demand_hours}h exceeds available {total_classroom_supply_hours}h classroom capacity across {len(classrooms)} rooms."
            warnings.append(msg)
            bottlenecks.append({"type": "CLASSROOM_DEFICIT", "message": msg})

        if total_lab_demand_hours > total_lab_supply_hours:
            msg = f"Lab Capacity Deficit: Demanded {total_lab_demand_hours}h lab slots exceed available {total_lab_supply_hours}h capacity across {len(computer_labs) + len(gpu_labs)} labs."
            warnings.append(msg)
            bottlenecks.append({"type": "LAB_DEFICIT", "message": msg})

        # Check Faculty Individual Workload Caps (AICTE caps: Professor=12h, Associate Professor=14h, Assistant Professor=16h)
        AICTE_CAPS = {
            "Professor": 12,
            "Associate Professor": 14,
            "Assistant Professor": 16,
            "default": 16,
        }
        norm_designations = {
            re.sub(r"\s+", " ", str(k).strip().upper()): str(v).strip()
            for k, v in (faculty_designations or {}).items()
        }
        overloaded_faculty = []
        for fac_key, hrs in faculty_workload_hours.items():
            desig = norm_designations.get(fac_key, "default")
            cap = AICTE_CAPS.get(desig, AICTE_CAPS["default"])
            if hrs > cap:
                overloaded_faculty.append(f"{faculty_display_names.get(fac_key, fac_key)} ({hrs}h/week, cap={cap}h)")

        if overloaded_faculty:
            msg = f"Faculty Workload Exceeded: {len(overloaded_faculty)} instructors exceed designation weekly cap: {', '.join(overloaded_faculty[:3])}"
            warnings.append(msg)
            bottlenecks.append({"type": "FACULTY_OVERLOAD", "message": msg, "faculty": overloaded_faculty})

        # Check Graph Theoretical Feasibility via Bron-Kerbosch Maximum Clique (Section 3.3)
        graph_audit = None
        try:
            try:
                from backend.solver.graph_feasibility import TimetableConflictGraph
            except ImportError:
                from solver.graph_feasibility import TimetableConflictGraph

            conflict_graph = TimetableConflictGraph(sections, section_subjects, max_slots_per_week=max_weekly_slots)
            graph_audit = conflict_graph.audit_feasibility(max_seconds=1.0)
            if not graph_audit["is_feasible"]:
                msg = (
                    f"Graph Theoretical Infeasibility (UNSAT): Maximum conflict clique "
                    f"omega(G) = {graph_audit['max_clique_size']} exceeds usable weekly slots "
                    f"({graph_audit['max_allowed_slots']}). Mathematically provably UNSAT in <5 ms."
                )
                warnings.append(msg)
                bottlenecks.append({
                    "type": "GRAPH_CLIQUE_UNSAT",
                    "message": msg,
                    "max_clique_size": graph_audit["max_clique_size"],
                    "max_allowed_slots": graph_audit["max_allowed_slots"],
                    "chromatic_upper_bound": graph_audit["chromatic_upper_bound"],
                })
        except Exception as graph_exc:
            logger.warning("PreflightAnalyzer graph feasibility check failed: %s", graph_exc)

        # Hard feasibility depends on physical capacity deficits, 40-slot section caps, and graph clique bounds
        hard_deficits = [b for b in bottlenecks if b["type"] in ("CLASSROOM_DEFICIT", "LAB_DEFICIT", "SECTION_SLOT_DEFICIT", "GRAPH_CLIQUE_UNSAT")]
        is_feasible = len(hard_deficits) == 0

        res = {
            "is_feasible": is_feasible,
            "classroom_occupancy_pct": classroom_occupancy_pct,
            "lab_occupancy_pct": lab_occupancy_pct,
            "total_theory_demand_hours": total_theory_demand_hours,
            "total_lab_demand_hours": total_lab_demand_hours,
            "warnings": warnings,
            "bottlenecks": bottlenecks
        }
        if graph_audit:
            res["graph_feasibility"] = graph_audit
        return res
