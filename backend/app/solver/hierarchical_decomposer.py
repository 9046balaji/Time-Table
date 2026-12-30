import time
from typing import List, Dict, Any, Optional, Set, Tuple
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.timetable_service import TimetableService
from app.services.tool_registry import ToolRegistry
try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import ConflictChecker
    from backend.solver.csat_solver import CPSATSolver
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.conflict_checker import ConflictChecker
    from solver.csat_solver import CPSATSolver


class HierarchicalDecomposer:
    """
    Hierarchical Domain Decomposition Solver Engine (V2 Architecture).
    Decomposes institutional-scale timetable solving into:
    - Phase 1: Macro Global Anchor Solver (Minors/Honors, 4th Year SL/EL, Shared GPU Lab Locks)
    - Phase 2: Parallel Per-Year Micro-Solvers (Year 2, Year 3, Year 4 solved concurrently with frozen global slots)
    - Phase 3: Unified Assembly & Ground-Truth Verification
    """

    @staticmethod
    async def solve_hierarchically(
        db: AsyncSession,
        version_id: Optional[int] = None,
        timeout_seconds: int = 30
    ) -> Dict[str, Any]:
        """
        Executes hierarchical two-phase decomposition solving.
        """
        start_time = time.perf_counter()

        # 1. Ingest baseline timetable entries
        tt_res = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        all_entries = tt_res.get("entries", [])
        available_rooms = await ToolRegistry.get_rooms(db)

        # An absent tenant/version source is not a successful solve.  In
        # particular, do not return COMPLETED/is_feasible=True for an empty
        # list: downstream callers could mistake that for an accepted draft.
        if not all_entries:
            return {
                "status": "EMPTY",
                "solver_engine": "Hierarchical Domain Decomposer V2",
                "runtime_seconds": round(max(0.0, time.perf_counter() - start_time), 2),
                "total_slots": 0,
                "macro_locked_slots": 0,
                "micro_solved_slots": 0,
                "hard_violations": None,
                "room_clashes": None,
                "faculty_clashes": None,
                "student_clashes": None,
                "is_feasible": None,
                "entries": [],
                "detail": "No timetable entries are available for the requested tenant/version.",
            }

        # 2. Phase 1: Macro Global Anchor Extraction
        # Lock policy-configured institutional blocks (e.g., Minors/Honors, SL/EL, specialized labs)
        global_locked_entries: List[Dict[str, Any]] = []
        flexible_entries: List[Dict[str, Any]] = []

        gpu_room_codes = {
            str(r.get("code") or r.get("id") or "").upper()
            for r in available_rooms
            if r.get("gpu_capable") is True
            or str(r.get("room_type") or "").strip().lower() == "gpu_lab"
        }

        for e in all_entries:
            day = str(e.get("day", "")).upper()
            period = int(e.get("period", 1))
            code = str(e.get("subject") or e.get("subjectCode") or "")
            sec = str(e.get("section", ""))
            room = str(e.get("room") or e.get("roomCode") or "").upper()

            is_minors = "MINOR" in code.upper() or "HONOR" in code.upper()
            sec_year = ConstraintRules._get_year_from_section(sec)
            try:
                from backend.solver.activity_classification import is_self_directed_activity
            except ImportError:
                from solver.activity_classification import is_self_directed_activity
            is_slel = is_self_directed_activity(
                subject_code=code,
                subject_type=str(e.get("entry_type") or e.get("subject_type") or ""),
                subject_name=str(e.get("subject_name") or e.get("name") or ""),
            ) and sec_year == "IV"
            is_gpu = (room in gpu_room_codes) or bool(e.get("gpu_capable")) or (
                str(e.get("room_type") or "").strip().lower() == "gpu_lab"
            )

            if is_minors or is_slel or is_gpu:
                global_locked_entries.append(dict(e))
            else:
                flexible_entries.append(dict(e))

        # 3. Phase 2: Domain Decomposition into Per-Year Micro-Buckets (G11 FIX: robust year matching)
        year_2_entries = [e for e in flexible_entries if ConstraintRules._get_year_from_section(str(e.get("section", ""))) == "II"]
        year_3_entries = [e for e in flexible_entries if ConstraintRules._get_year_from_section(str(e.get("section", ""))) == "III"]
        year_4_entries = [e for e in flexible_entries if ConstraintRules._get_year_from_section(str(e.get("section", ""))) == "IV"]
        other_entries = [e for e in flexible_entries if e not in year_2_entries and e not in year_3_entries and e not in year_4_entries]

        # 4. Phase 3: Solve Intra-Year Micro-Solvers with Cumulative Reservation Matrix & Envelopes (Upgrade 5)
        # Global Resource Reservation Envelopes prevent earlier cohorts (Year 2) from monopolizing GPU venues
        GPU_LAB_RESERVATION_ENVELOPES: Dict[str, int] = {
            "Year-2": 16,  # 35% cap (16h/week)
            "Year-3": 22,  # 45% cap (22h/week)
            "Year-4": 10,  # 20% cap (10h/week)
        }

        solver = CPSATSolver()
        from app.services.repair_inputs import load_repair_inputs
        inputs = await load_repair_inputs(
            db, tt_res.get("version_id") or version_id, all_entries, available_rooms,
            deadline=time.monotonic() + max(0.0, timeout_seconds - (time.perf_counter() - start_time)),
        )
        if inputs:
            inputs.acceptance_context["locked_entry_ids"].update(str(e["id"]) for e in global_locked_entries)
        repaired_components = []
        cumulative_context = list(global_locked_entries)
        gpu_hours_used: Dict[str, int] = {"Year-2": 0, "Year-3": 0, "Year-4": 0}

        for y_label, y_entries in [("Year-2", year_2_entries), ("Year-3", year_3_entries), ("Year-4", year_4_entries)]:
            if not y_entries:
                continue

            # Scope rooms based on reservation envelope cap
            max_gpu = GPU_LAB_RESERVATION_ENVELOPES.get(y_label, 16)
            scoped_rooms = available_rooms
            if gpu_hours_used[y_label] >= max_gpu:
                scoped_rooms = [
                    r for r in available_rooms
                    if str(r.get("code") or r.get("id") or "").upper() not in gpu_room_codes
                ]

            combined_workload = cumulative_context + y_entries
            micro_res = solver.solve_local_repair(
                current_entries=combined_workload,
                available_rooms=scoped_rooms,
                time_slots=inputs.time_slots if inputs else None,
                validation_context=inputs.acceptance_context if inputs else None,
                priority_level="BALANCED"
            )
            solved_all = micro_res.get("entries", combined_workload)
            y_solved = solved_all[len(cumulative_context):]

            # Track GPU hours allocated
            gpu_count = sum(
                1 for e in y_solved
                if str(e.get("room") or e.get("roomCode") or "").upper() in gpu_room_codes
                or bool(e.get("gpu_capable"))
                or str(e.get("room_type") or "").strip().lower() == "gpu_lab"
            )
            gpu_hours_used[y_label] += gpu_count

            repaired_components.extend(y_solved)
            cumulative_context.extend(y_solved)

        repaired_components.extend(other_entries)

        # 5. Re-integrate with Global Locked Slots
        final_entries = global_locked_entries + repaired_components

        # 6. Verify with Ground-Truth ConflictChecker
        checker = ConflictChecker()
        report = checker.detect(final_entries)
        gate = inputs.check(all_entries, final_entries) if inputs else {"status": "NOT_EVALUATED"}
        accepted = report.is_valid and gate["status"] == "VALIDATED"

        elapsed_sec = round(max(0.0, time.perf_counter() - start_time), 2)
        return {
            "status": "COMPLETED" if accepted else gate["status"],
            "accepted": accepted,
            "validation_status": gate["status"],
            "solver_engine": "Hierarchical Domain Decomposer V2",
            "runtime_seconds": elapsed_sec,
            "total_slots": len(final_entries),
            "macro_locked_slots": len(global_locked_entries),
            "micro_solved_slots": len(repaired_components),
            "hard_violations": report.total_hard_violations,
            "room_clashes": report.room_clashes,
            "faculty_clashes": report.faculty_clashes,
            "student_clashes": report.student_clashes,
            "is_feasible": accepted,
            "entries": final_entries
        }
