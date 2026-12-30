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
        from solver.constraints import ConstraintRules

        warnings = []
        bottlenecks = []

        def _is_usable_calendar_slot(slot: Dict[str, Any]) -> bool:
            if slot.get("is_blocked", False):
                return False
            raw_period = slot.get("period")
            if isinstance(raw_period, bool) or raw_period is None:
                return False
            try:
                period = int(raw_period)
            except (TypeError, ValueError, OverflowError):
                return False
            if isinstance(raw_period, str):
                if raw_period.strip() not in {str(period), f"{period}.0"}:
                    return False
            elif raw_period != period:
                return False
            if period < 1:
                return False
            return not ConstraintRules.is_break_slot(period, slot.get("slot_name") or slot.get("slot_label") or "")

        capacity_slots = [slot for slot in time_slots if _is_usable_calendar_slot(slot)]
        total_usable_slots = len(capacity_slots)
        max_weekly_slots = total_usable_slots
        slots_by_shift: Dict[str, int] = {}
        coords_by_shift: Dict[str, set[tuple[str, int]]] = {}
        has_shift_scoped_slots = any(
            slot.get("shift_id") is not None or slot.get("shift_code") is not None
            for slot in time_slots
        )
        if has_shift_scoped_slots:
            for slot in capacity_slots:
                shift = str(slot.get("shift_id") or slot.get("shift_code") or "").strip().upper()
                if not shift:
                    continue
                slots_by_shift[shift] = slots_by_shift.get(shift, 0) + 1
                day = str(slot.get("day") or "").strip().upper()[:3]
                if day:
                    coords_by_shift.setdefault(shift, set()).add((day, int(slot["period"])))

        section_shift_by_id: Dict[str, str] = {}
        for section in sections:
            shift = str(section.get("shift_code") or section.get("shift_id") or "").strip().upper()
            if not shift:
                continue
            for identity in (section.get("id"), section.get("name")):
                if identity is not None:
                    section_shift_by_id[str(identity)] = shift

        def _section_calendar_capacity(section_id: str) -> int:
            shift = section_shift_by_id.get(str(section_id))
            if has_shift_scoped_slots and shift:
                return slots_by_shift.get(shift, 0)
            return max_weekly_slots

        def is_lab_room(r: Dict[str, Any]) -> bool:
            if r.get("is_lab") is True:
                return True
            rt = str(r.get("room_type") or r.get("type") or "").strip().lower()
            if rt in ("computer_lab", "gpu_lab", "project_room", "project_lab", "lab"):
                return True
            rid = str(r.get("id") or r.get("name") or "").upper()
            return bool(re.search(r"\bLAB\b", rid))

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

        # Compute discrete 2-hour practical window supply from actual configured usable coordinates.
        usable_coords = {
            (str(ts.get("day", "")).strip().upper()[:3], int(ts.get("period")))
            for ts in capacity_slots
        }
        valid_2h_windows = 0
        if usable_coords:
            periods_by_day: Dict[str, List[int]] = {}
            for day, period in usable_coords:
                periods_by_day.setdefault(day, []).append(period)
            for day, day_periods in periods_by_day.items():
                sorted_periods = sorted(set(day_periods))
                idx = 0
                while idx + 1 < len(sorted_periods):
                    if sorted_periods[idx + 1] == sorted_periods[idx] + 1:
                        valid_2h_windows += 1
                        idx += 2
                    else:
                        idx += 1

        total_lab_2h_supply_blocks = (len(computer_labs) + len(gpu_labs)) * valid_2h_windows
        gpu_lab_2h_supply_blocks = len(gpu_labs) * valid_2h_windows

        # Demand breakdown
        total_theory_demand_hours = 0
        total_lab_demand_hours = 0
        total_lab_2h_demand_blocks = 0
        gpu_lab_2h_demand_blocks = 0
        faculty_workload_hours: Dict[str, int] = {}
        faculty_display_names: Dict[str, str] = {}
        section_demand_hours: Dict[str, int] = {}
        section_has_counselling: Dict[str, bool] = {}

        for ss in section_subjects:
            sec_id = str(ss.get("section_id", "default_sec"))
            stype = str(ss.get("subject_type", "L") or "L").strip().upper()
            raw_slots = next(
                (ss.get(k) for k in ("total_slots_needed", "required_slots", "slots_needed") if ss.get(k) is not None),
                0,
            )
            slots = int(raw_slots or 0)
            cont = int(ss.get("continuous_slots", 1) or 1)
            primary_fac = ss.get("faculty_name", "")
            co_facs = ss.get("co_faculty", [])
            sub_code_u = str(ss.get("subject_code") or ss.get("subject") or "").strip().upper()
            sub_name_u = str(ss.get("subject_name") or ss.get("name") or "").strip().upper()
            is_virtual_activity = is_self_directed_activity(
                stype,
                ss.get("subject_code") or ss.get("subject"),
                ss.get("subject_name") or ss.get("name"),
            )

            section_demand_hours[sec_id] = section_demand_hours.get(sec_id, 0) + slots
            if "COUNSELLING" in sub_code_u or "COUNSELLING" in sub_name_u or "MENTORING" in sub_name_u or stype == "COUNSELLING":
                section_has_counselling[sec_id] = True

            if stype in {"P", "LAB", "PRACTICAL"}:
                total_lab_demand_hours += slots
                block_size = 2 if (cont >= 2 or slots >= 2) else 1
                blocks = (slots // block_size) if block_size == 2 else 0
                total_lab_2h_demand_blocks += blocks
                if ss.get("gpu_required") is True:
                    gpu_lab_2h_demand_blocks += blocks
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
            section_capacity = _section_calendar_capacity(sec_id)
            if total_slots > section_capacity:
                overloaded_sections.append(f"Section {sec_id} ({total_slots} slots/week > {section_capacity} max cap)")

        if overloaded_sections:
            msg = f"Section Slot Allocation Deficit: {len(overloaded_sections)} sections exceed {max_weekly_slots} slots/week max cap: {', '.join(overloaded_sections[:3])}"
            warnings.append(msg)
            bottlenecks.append({"type": "SECTION_SLOT_DEFICIT", "message": msg, "sections": overloaded_sections})

        pigeonhole_deficits = []
        for sec_id, total_slots in section_demand_hours.items():
            effective_usable = _section_calendar_capacity(sec_id)
            if total_slots > effective_usable:
                pigeonhole_deficits.append(f"Section {sec_id} ({total_slots} slots > {effective_usable} usable calendar slots)")

        if pigeonhole_deficits:
            msg = f"Pigeonhole Slot Deficit: {len(pigeonhole_deficits)} sections exceed usable calendar slots: {', '.join(pigeonhole_deficits[:3])}"
            warnings.append(msg)
            bottlenecks.append({"type": "YEAR_QUOTA_PIGEONHOLE_DEFICIT", "message": msg, "sections": pigeonhole_deficits})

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

        if total_lab_2h_demand_blocks > total_lab_2h_supply_blocks:
            msg = (
                f"2-Hour Lab Window Deficit (HC-08): Demanded {total_lab_2h_demand_blocks} continuous 2h lab blocks "
                f"exceeds {total_lab_2h_supply_blocks} valid Mon-Fri non-break 2h windows across {len(computer_labs) + len(gpu_labs)} labs."
            )
            warnings.append(msg)
            bottlenecks.append({"type": "LAB_2H_WINDOW_DEFICIT", "message": msg})

        if gpu_lab_2h_demand_blocks > gpu_lab_2h_supply_blocks:
            msg = (
                f"GPU 2-Hour Lab Window Deficit (SC-06/HC-08): Demanded {gpu_lab_2h_demand_blocks} GPU 2h blocks "
                f"exceeds {gpu_lab_2h_supply_blocks} valid Mon-Fri non-break 2h windows across {len(gpu_labs)} GPU labs."
            )
            warnings.append(msg)
            bottlenecks.append({"type": "GPU_LAB_2H_WINDOW_DEFICIT", "message": msg})

        # Check Faculty Individual Workload Caps only when explicit faculty caps are provided.
        # Avoid hardcoded designation caps that belong to a single institution's HR policy.
        overloaded_faculty = []
        if faculty_designations:
            norm_designations = {
                re.sub(r"\s+", " ", str(k).strip().upper()): str(v).strip()
                for k, v in faculty_designations.items()
            }
            for fac_key, hrs in faculty_workload_hours.items():
                desig = norm_designations.get(fac_key, "")
                if desig.isdigit() and hrs > int(desig):
                    overloaded_faculty.append(f"{faculty_display_names.get(fac_key, fac_key)} ({hrs}h/week, cap={int(desig)}h)")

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

        # Hard feasibility depends on physical capacity deficits, 2h lab windows, section caps, and graph clique bounds
        hard_deficits = [
            b for b in bottlenecks
            if b["type"] in (
                "CLASSROOM_DEFICIT",
                "LAB_DEFICIT",
                "LAB_2H_WINDOW_DEFICIT",
                "GPU_LAB_2H_WINDOW_DEFICIT",
                "SECTION_SLOT_DEFICIT",
                "YEAR_QUOTA_PIGEONHOLE_DEFICIT",
                "GRAPH_CLIQUE_UNSAT",
            )
        ]
        is_feasible = len(hard_deficits) == 0

        res = {
            "is_feasible": is_feasible,
            "classroom_occupancy_pct": classroom_occupancy_pct,
            "lab_occupancy_pct": lab_occupancy_pct,
            "total_theory_demand_hours": total_theory_demand_hours,
            "total_lab_demand_hours": total_lab_demand_hours,
            "lab_2h_demand_blocks": total_lab_2h_demand_blocks,
            "lab_2h_supply_blocks": total_lab_2h_supply_blocks,
            "gpu_lab_2h_demand_blocks": gpu_lab_2h_demand_blocks,
            "gpu_lab_2h_supply_blocks": gpu_lab_2h_supply_blocks,
            "warnings": warnings,
            "bottlenecks": bottlenecks
        }
        if graph_audit:
            res["graph_feasibility"] = graph_audit
        return res
