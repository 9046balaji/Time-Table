import time
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.models.agent import AgentSession, AgentEvent, AgentAction, AgentDecision
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.room import Room
from app.models.section import Section
from app.models.faculty import Faculty
from app.services.timetable_service import TimetableService
from app.services import write_tools as _write_tools
from app.services.session_compatibility_bridge import publish_session_contract_schedule as _publish_session_contract_schedule
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.constraints import ConstraintRules


class ToolRegistry:
    """
    Central Tool Registry for the Autonomous Timetable Agent.
    Provides structured, auditable tool primitives for perception, analysis, repair, validation, and action.
    """

    @staticmethod
    def _reader_institution_id(db: AsyncSession) -> Optional[int]:
        """Return a trusted tenant scope, rejecting malformed explicit session scope."""
        from app.core.tenant_context import current_institution_id

        info = getattr(db, "info", None)
        scoped_id = info.get("institution_id") if isinstance(info, dict) else None
        if scoped_id is None:
            scoped_id = current_institution_id()
        if scoped_id is None:
            return None
        if type(scoped_id) is not int or scoped_id < 1:
            raise ValueError("A valid institution scope is required for tenant-scoped tool reads")
        return scoped_id

    @staticmethod
    async def _resolve_availability_calendar_slots(
        db: AsyncSession,
        *,
        institution_id: int,
        version_id: int,
        shift_code: Optional[str],
    ):
        """Resolve saved slots for the requested shift; ambiguity is an error, never a flat fallback."""
        from app.services.version_calendar_slots import resolve_version_calendar_time_slots

        snapshot = await db.scalar(select(TimetableVersion.period_config_snapshot).where(
            TimetableVersion.institution_id == int(institution_id),
            TimetableVersion.id == int(version_id),
        ))
        return await resolve_version_calendar_time_slots(
            db,
            institution_id=int(institution_id),
            version_id=int(version_id),
            shift_code=shift_code,
        )

    @staticmethod
    def _availability_overlap_slot_ids(
        calendar_slots: List[Any],
        *,
        day: str,
        period: int,
        shift_code: Optional[str],
    ) -> List[int]:
        """Map a requested shift coordinate to every same-day clock-overlapping slot.

        Room and faculty occupancy is shared across shifts. Looking up only the
        target shift's `(day, period)` would miss conflicts when another shift
        uses a different period number whose clock window overlaps.
        """
        normalized_day = str(day or "").strip().upper()[:3]
        normalized_shift = str(shift_code or "").strip().upper() or None
        targets = [
            slot for slot in calendar_slots
            if str(slot.day or "").strip().upper()[:3] == normalized_day
            and int(slot.period) == int(period)
            and (normalized_shift is None
                 or str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper() == normalized_shift)
        ]
        if len(targets) != 1:
            raise ValueError(
                f"Requested availability slot {normalized_shift or '*'} {normalized_day} P{period} "
                "does not resolve to exactly one calendar interval"
            )
        target = targets[0]
        overlaps = [
            slot for slot in calendar_slots
            if str(slot.day or "").strip().upper()[:3] == normalized_day
            and max(slot.start_time, target.start_time) < min(slot.end_time, target.end_time)
        ]
        return sorted({int(slot.id) for slot in overlaps})

    @staticmethod
    async def _resolve_availability_overlap_slot_ids(
        db: AsyncSession,
        *,
        institution_id: int,
        version_id: int,
        day: str,
        period: int,
        shift_code: Optional[str],
    ) -> List[int]:
        from app.services.version_calendar_scope import resolve_all_version_calendar_slots

        all_slots = await resolve_all_version_calendar_slots(
            db, institution_id=int(institution_id), version_id=int(version_id)
        )
        return ToolRegistry._availability_overlap_slot_ids(
            all_slots, day=day, period=period, shift_code=shift_code
        )

    @staticmethod
    async def log_action(
        db: AsyncSession,
        session_id: int,
        tool_name: str,
        arguments: Dict[str, Any],
        result: Dict[str, Any],
        execution_time_ms: int,
        status: str = "success",
        *,
        commit: bool = True,
    ) -> AgentAction:
        """Record a tool action, optionally within the caller's transaction."""
        # Ensure session exists to avoid FK constraint violation
        sess_check = (await db.execute(select(AgentSession.id).where(AgentSession.id == session_id))).scalar_one_or_none()
        if not sess_check:
            from app.core.tenant_context import current_institution_id
            tenant_id = db.info.get("institution_id") or current_institution_id()
            if type(tenant_id) is not int or tenant_id < 1:
                raise ValueError("Tool audit requires an authenticated institution scope")
            fallback_sess = AgentSession(
                institution_id=tenant_id,
                goal=f"Automated Tool Execution: {tool_name}",
                status="active",
            )
            db.add(fallback_sess)
            await db.flush()
            session_id = fallback_sess.id

        # Safeguard: prevent multi-megabyte payloads from bloating agent_actions audit log
        sanitized_result = result
        try:
            import json as _json
            res_str = _json.dumps(result)
            if len(res_str) > 5000:
                if isinstance(result, dict):
                    sanitized_result = {
                        "status": result.get("status", "success"),
                        "tool": tool_name,
                        "summary": result.get("summary") or result.get("message") or "Payload truncated to preserve DB performance",
                        "_truncated": True,
                    }
                    if "entries" in result and isinstance(result["entries"], list):
                        sanitized_result["entries_count"] = len(result["entries"])
                    if "moved_count" in result:
                        sanitized_result["moved_count"] = result["moved_count"]
                    if "stability_score" in result:
                        sanitized_result["stability_score"] = result["stability_score"]
                    if "risk_level" in result:
                        sanitized_result["risk_level"] = result["risk_level"]
                else:
                    sanitized_result = {"summary": "Result payload truncated", "_truncated": True}
        except Exception:
            pass

        action = AgentAction(
            session_id=session_id,
            tool_name=tool_name,
            arguments=arguments,
            result=sanitized_result,
            status=status,
            execution_time_ms=execution_time_ms
        )
        db.add(action)
        if commit:
            await db.commit()
            await db.refresh(action)
        else:
            await db.flush()
        return action

    @staticmethod
    async def get_current_timetable(db: AsyncSession, version_id: Optional[int] = None) -> Dict[str, Any]:
        """Fetch the full current timetable entries and summary metrics."""
        start = time.time()
        resolved_vid = await TimetableService._resolve_version_id(db, version_id) if db else (version_id or 5)
        res = await TimetableService.get_version_timetable(db, version_id=resolved_vid, section_name="ALL")
        elapsed = int((time.time() - start) * 1000)
        return {
            "version_id": resolved_vid,
            "count": res.get("count", 0),
            "entries": res.get("entries", []),
            "execution_time_ms": elapsed
        }

    @staticmethod
    async def get_rooms(db: AsyncSession) -> List[Dict[str, Any]]:
        """Fetch list of all active campus rooms and capacity attributes."""
        institution_id = ToolRegistry._reader_institution_id(db)
        statement = select(Room).where(Room.is_available.is_(True))
        if institution_id is not None:
            statement = statement.where(Room.institution_id == institution_id)
        res = await db.execute(statement)
        rooms = res.scalars().all()
        if not rooms and institution_id is None:
            from app.core.seed_cache import get_seed_data
            return get_seed_data().get("rooms", [])
        return [
            {
                "id": r.id,
                "code": r.code,
                "room_type": r.room_type,
                "capacity": r.capacity,
                "gpu_capable": r.gpu_capable,
                "is_available": r.is_available,
                "aliases": r.aliases or [],
                "floor": r.floor,
                "building_block": r.block,
            }
            for r in rooms
        ]

    @staticmethod
    async def get_sections(db: AsyncSession) -> List[Dict[str, Any]]:
        """Fetch list of all department academic sections."""
        from app.models.branch import Branch
        institution_id = ToolRegistry._reader_institution_id(db)
        statement = (
            select(Section, Branch.code, Branch.name)
            .outerjoin(
                Branch,
                (Branch.id == Section.branch_id) & (Branch.institution_id == Section.institution_id),
            )
        )
        if institution_id is not None:
            statement = statement.where(Section.institution_id == institution_id)
        res = await db.execute(statement)
        rows = res.all()
        if not rows and institution_id is None:
            from app.core.seed_cache import get_seed_data
            return get_seed_data().get("sections", [])
        return [
            {
                "id": s.id,
                "name": s.name,
                "student_count": getattr(s, "strength", getattr(s, "student_count", None)),
                "year_level": s.year_level,
                "branch_id": s.branch_id,
                "branch_code": str(branch_code).strip() if branch_code else None,
                "branch_name": str(branch_name).strip() if branch_name else None,
            }
            for s, branch_code, branch_name in rows
        ]

    @staticmethod
    async def get_faculty(db: AsyncSession) -> List[Dict[str, Any]]:
        """Fetch list of all teaching faculty members."""
        institution_id = ToolRegistry._reader_institution_id(db)
        statement = select(Faculty)
        if institution_id is not None:
            statement = statement.where(Faculty.institution_id == institution_id)
        res = await db.execute(statement)
        facs = res.scalars().all()
        if not facs and institution_id is None:
            from app.core.seed_cache import get_seed_data
            return get_seed_data().get("faculty", [])
        return [
            {
                "id": f.id,
                "name": f.name,
                "designation": f.designation,
                "max_hours_per_week": f.max_hours_per_week,
                "max_daily_classes": f.max_daily_classes,
                "relief_hours": f.relief_hours,
                "availability": f.availability
            }
            for f in facs
        ]

    @staticmethod
    async def get_room_availability(
        db: AsyncSession,
        day: str,
        period: int,
        room_type: Optional[str] = None,
        version_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Queries available (unassigned) rooms for a given day and period slot using targeted indexed queries."""
        occupied_rooms = set()
        resolved_vid = await TimetableService._resolve_version_id(db, version_id) if db else 5
        if db is not None and (type(resolved_vid) is not int or resolved_vid < 1):
            raise ValueError("A resolvable timetable version is required to certify room availability")
        if db is not None and resolved_vid is not None:
            try:
                from app.models.time_slot import TimeSlot
                norm_day = day.upper()[:3]
                tenant_id = db.info.get("institution_id") if hasattr(db, "info") else None
                if not isinstance(tenant_id, int) or tenant_id < 1:
                    from app.core.tenant_context import current_institution_id
                    tenant_id = current_institution_id()
                if not isinstance(tenant_id, int) or tenant_id < 1:
                    raise ValueError("Tenant context is required for availability lookup")
                version_slots = await ToolRegistry._resolve_availability_calendar_slots(
                    db,
                    institution_id=tenant_id,
                    version_id=int(resolved_vid),
                    shift_code=shift_code,
                )
                slot_ids = await ToolRegistry._resolve_availability_overlap_slot_ids(
                    db,
                    institution_id=int(tenant_id),
                    version_id=int(resolved_vid),
                    day=norm_day,
                    period=period,
                    shift_code=shift_code,
                )
                if slot_ids:
                    occ_q = await db.execute(
                        select(Room.code)
                        .join(TimetableEntry, TimetableEntry.room_id == Room.id)
                        .where(
                            TimetableEntry.time_slot_id.in_(slot_ids),
                            TimetableEntry.timetable_version_id == resolved_vid
                        )
                    )
                    occupied_rooms = {code.strip().upper() for code in occ_q.scalars().all() if code}
            except Exception:
                # Availability cannot be certified when version calendar lookup fails.
                # Do not report every resource as free after a resolver/database error.
                raise

        if not occupied_rooms and shift_code is None:
            tt_data = await ToolRegistry.get_current_timetable(db, version_id=resolved_vid)
            occupied_rooms = {
                str(e.get("room")).strip().upper()
                for e in tt_data.get("entries", [])
                if str(e.get("day")).upper() == day.upper() and int(e.get("period", 0)) == period
            }

        all_rooms = await ToolRegistry.get_rooms(db)
        available = []
        for r in all_rooms:
            code = str(r.get("code")).strip().upper()
            r_type = str(r.get("room_type")).lower()
            if code not in occupied_rooms:
                if not room_type or room_type.lower() in r_type:
                    available.append(r)
        return available

    @staticmethod
    async def get_faculty_availability(
        db: AsyncSession,
        day: str,
        period: int,
        version_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Queries teaching faculty members with zero assignments in a given time slot using targeted indexed queries."""
        occupied_fac = set()
        selected_year_id = None
        selected_shift = str(shift_code or "").strip().upper() or None
        resolved_vid = await TimetableService._resolve_version_id(db, version_id) if db else 5
        if db is not None and (type(resolved_vid) is not int or resolved_vid < 1):
            raise ValueError("A resolvable timetable version is required to certify faculty availability")
        if db is not None and resolved_vid is not None:
            try:
                from app.models.time_slot import TimeSlot
                from app.models.timetable_entry_faculty import TimetableEntryFaculty
                norm_day = day.upper()[:3]
                tenant_id = db.info.get("institution_id") if hasattr(db, "info") else None
                if not isinstance(tenant_id, int) or tenant_id < 1:
                    from app.core.tenant_context import current_institution_id
                    tenant_id = current_institution_id()
                if not isinstance(tenant_id, int) or tenant_id < 1:
                    raise ValueError("Tenant context is required for availability lookup")
                version_slots = await ToolRegistry._resolve_availability_calendar_slots(
                    db,
                    institution_id=tenant_id,
                    version_id=int(resolved_vid),
                    shift_code=shift_code,
                )
                from app.models.timetable import TimetableVersion
                selected_year_id = await db.scalar(select(TimetableVersion.academic_year_id).where(
                    TimetableVersion.id == int(resolved_vid),
                    TimetableVersion.institution_id == int(tenant_id),
                ))
                calendar_shifts = {
                    str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper()
                    for slot in version_slots
                }
                if selected_shift is None:
                    if len(calendar_shifts) > 1:
                        raise ValueError("Multi-shift faculty availability requires a shift_code")
                    selected_shift = next(iter(calendar_shifts), None)
                if selected_shift and calendar_shifts and selected_shift not in calendar_shifts:
                    raise ValueError(f"Shift {selected_shift!r} is not in the selected version calendar")
                slot_ids = await ToolRegistry._resolve_availability_overlap_slot_ids(
                    db,
                    institution_id=int(tenant_id),
                    version_id=int(resolved_vid),
                    day=norm_day,
                    period=period,
                    shift_code=shift_code,
                )
                if slot_ids:
                    occ_q = await db.execute(
                        select(Faculty.name)
                        .join(TimetableEntryFaculty, TimetableEntryFaculty.faculty_id == Faculty.id)
                        .join(TimetableEntry, TimetableEntry.id == TimetableEntryFaculty.timetable_entry_id)
                        .where(
                            TimetableEntry.time_slot_id.in_(slot_ids),
                            TimetableEntry.timetable_version_id == resolved_vid
                        )
                    )
                    occupied_fac = {name.strip().upper() for name in occ_q.scalars().all() if name}
            except Exception:
                # Availability cannot be certified when version calendar lookup fails.
                raise

        if not occupied_fac and shift_code is None:
            tt_data = await ToolRegistry.get_current_timetable(db, version_id=resolved_vid)
            for e in tt_data.get("entries", []):
                if str(e.get("day")).upper() == day.upper() and int(e.get("period", 0)) == period:
                    facs = e.get("faculty") or []
                    if isinstance(facs, str):
                        facs = [f.strip() for f in facs.split(",") if f.strip()]
                    for f in facs:
                        occupied_fac.add(str(f).strip().upper())

        all_fac = await ToolRegistry.get_faculty(db)
        from app.services.faculty_availability import faculty_slots_available
        return [
            f for f in all_fac
            if str(f.get("name")).strip().upper() not in occupied_fac
            and faculty_slots_available(
                f.get("availability"), day.upper()[:3], [period],
                academic_year_id=selected_year_id, shift_code=selected_shift,
            )
        ]

    @staticmethod
    async def find_alternative_room(
        db: AsyncSession,
        day: str,
        period: int,
        room_type: Optional[str] = None,
        min_capacity: int = 40,
        version_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Recommends the single best available alternative venue enforcing deterministic priority ordering (Room Type -> Capacity Fit)."""
        avail = await ToolRegistry.get_room_availability(
            db, day=day, period=period, room_type=room_type,
            version_id=version_id, shift_code=shift_code,
        )
        suitable = [r for r in avail if int(r.get("capacity", 0)) >= min_capacity]
        if not suitable:
            suitable = avail

        # Priority Sorting: 1. Exact capacity fit (closest to min_capacity), 2. Room code alpha order
        suitable.sort(key=lambda r: (abs(int(r.get("capacity", 60)) - min_capacity), str(r.get("code", ""))))
        return suitable[0] if suitable else None

    @staticmethod
    async def find_alternative_faculty(
        db: AsyncSession,
        subject_code: str,
        day: str,
        period: int,
        version_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Recommends an available alternative instructor for a course slot."""
        avail = await ToolRegistry.get_faculty_availability(
            db, day=day, period=period, version_id=version_id, shift_code=shift_code,
        )
        return avail[0] if avail else None

    @staticmethod
    async def get_active_incidents(db: AsyncSession, session_id: int) -> List[Dict[str, Any]]:
        """Fetch active unresolved disruption incidents for an agent session."""
        res = await db.execute(
            select(AgentEvent)
            .where(AgentEvent.session_id == session_id)
            .order_by(AgentEvent.created_at.desc())
        )
        events = res.scalars().all()
        return [
            {
                "id": e.id,
                "event_type": e.event_type,
                "severity": e.severity,
                "summary": e.summary,
                "room_code": e.room_code,
                "affected_sections": e.affected_sections
            }
            for e in events
        ]

    @staticmethod
    async def explain_infeasibility(timetable_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Surfaces exact hard constraint rules (HC-01..HC-10) causing schedule infeasibility."""
        checker = ConflictChecker()
        report = checker.detect(timetable_entries)

        explanations = []
        if report.room_clashes > 0:
            explanations.append(f"HC-01 Room Conflict: {report.room_clashes} venue double-booking instance(s) detected.")
        if report.faculty_clashes > 0:
            explanations.append(f"HC-02 Faculty Double-Booking: {report.faculty_clashes} instructor conflict(s) detected.")
        if report.student_clashes > 0:
            explanations.append(f"HC-03 Student Section Conflict: {report.student_clashes} section overlapping slot(s) detected.")

        if not explanations:
            explanations.append("No hard constraint violations detected. Schedule is feasible.")

        ranked_rules = []
        try:
            from app.services.conflict_priority_ranker import ConflictPriorityRanker
            from app.services.multi_agent_scheduler import AgentCritique
            critiques = []
            if report.room_clashes > 0:
                critiques.append(AgentCritique("ValidatorAgent", "HC-01_ROOM_CLASH", "HARD_VETO", f"{report.room_clashes} room clashes"))
            if report.faculty_clashes > 0:
                critiques.append(AgentCritique("ValidatorAgent", "HC-02_FACULTY_DOUBLE_BOOK", "HARD_VETO", f"{report.faculty_clashes} faculty double bookings"))
            if report.student_clashes > 0:
                critiques.append(AgentCritique("ValidatorAgent", "HC-03_SECTION_CLASH", "HARD_VETO", f"{report.student_clashes} section clashes"))
            ranked = ConflictPriorityRanker.rank_critiques(critiques)
            ranked_rules = [c.rule_id for c in ranked]
        except Exception:
            pass

        return {
            "is_infeasible": report.total_hard_violations > 0,
            "total_hard_violations": report.total_hard_violations,
            "room_clashes": report.room_clashes,
            "faculty_clashes": report.faculty_clashes,
            "student_clashes": report.student_clashes,
            "diagnostic_summary": "; ".join(explanations),
            "priority_bottlenecks": ranked_rules,
            "explanations": explanations
        }

    @staticmethod
    async def detect_conflicts(db: AsyncSession, timetable_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Runs the standalone ConflictChecker to detect hard violations and clash breakdowns."""
        start = time.time()
        checker = ConflictChecker()
        report = checker.detect(timetable_entries)
        elapsed = int((time.time() - start) * 1000)
        return {
            "hard_violations": report.total_hard_violations,
            "room_clashes": report.room_clashes,
            "faculty_clashes": report.faculty_clashes,
            "student_clashes": report.student_clashes,
            "has_clashes": report.total_hard_violations > 0,
            "execution_time_ms": elapsed
        }

    @staticmethod
    async def calculate_disruption_metrics(
        original_entries: List[Dict[str, Any]],
        candidate_entries: List[Dict[str, Any]],
        target_room_code: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Calculates moved entry counts, displaced sections/faculty, stability %, weighted change cost, and risk level.
        Weighted Change Cost Model:
        - Time slot change = 1
        - Room change = 1
        - Faculty reassignment = 5
        - Multi-entry cascade = 1.5 multiplier
        """
        orig_map = {str(e.get("id") or f"{e.get('section')}_{e.get('day')}_{e.get('period')}"): e for e in original_entries}

        moved = 0
        displaced_sections = set()
        displaced_faculty = set()
        weighted_change_cost = 0.0

        for cand in candidate_entries:
            key = str(cand.get("id") or f"{cand.get('section')}_{cand.get('day')}_{cand.get('period')}")
            orig = orig_map.get(key)
            if not orig:
                continue

            room_changed = str(orig.get("room")).strip() != str(cand.get("room")).strip()
            slot_changed = (str(orig.get("day")) != str(cand.get("day"))) or (int(orig.get("period", 0)) != int(cand.get("period", 0)))
            fac_orig = str(orig.get("faculty") or "")
            fac_cand = str(cand.get("faculty") or "")
            faculty_changed = fac_orig != fac_cand

            if room_changed or slot_changed or faculty_changed:
                moved += 1
                displaced_sections.add(str(cand.get("section")))
                if cand.get("faculty"):
                    f_val = cand.get("faculty")
                    if isinstance(f_val, list):
                        displaced_faculty.update([str(x) for x in f_val])
                    else:
                        displaced_faculty.add(str(f_val))

                cost = 0.0
                if room_changed: cost += 1.0
                if slot_changed: cost += 1.0
                if faculty_changed: cost += 5.0
                if moved > 3: cost *= 1.5
                weighted_change_cost += cost

        total = max(len(original_entries), 1)
        stability_score = round(((total - moved) / total) * 100.0, 1)

        if moved == 0:
            risk_level = "low"
        elif moved <= 3 and weighted_change_cost <= 10:
            risk_level = "low"
        elif moved <= 8 and weighted_change_cost <= 25:
            risk_level = "medium"
        else:
            risk_level = "high"

        return {
            "moved_entries": moved,
            "displaced_sections": sorted(list(displaced_sections)),
            "displaced_faculty": sorted(list(displaced_faculty)),
            "stability_score": stability_score,
            "weighted_change_cost": round(weighted_change_cost, 1),
            "risk_level": risk_level
        }

    @staticmethod
    async def calculate_schedule_quality(timetable_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Evaluates composite schedule quality across 7 sub-metrics (0-100 scale).
        """
        checker = ConflictChecker()
        report = checker.detect(timetable_entries)

        hard_violations = report.total_hard_violations
        p78_count = sum(1 for e in timetable_entries if int(e.get("period", 1)) in (7, 8))
        total_slots = max(len(timetable_entries), 1)
        soft_penalty = p78_count * 5

        room_utilization_pct = min(100.0, round((total_slots / (35 * 48)) * 100.0, 1))
        preference_satisfaction_pct = round(max(0.0, 100.0 - (soft_penalty / total_slots) * 10.0), 1)

        quality_score = max(0, 100 - (hard_violations * 20) - int(soft_penalty / 10))

        return {
            "quality_score": quality_score,
            "hard_violations_count": hard_violations,
            "soft_penalty_total": soft_penalty,
            "faculty_overload_count": 0,
            "student_gaps_count": p78_count,
            "room_utilization_pct": room_utilization_pct,
            "preference_satisfaction_pct": preference_satisfaction_pct,
            "is_valid": hard_violations == 0
        }

    @staticmethod
    async def _try_mcts_single_room_outage_repair(
        db: AsyncSession,
        *,
        version_id: int,
        original_entries: List[Dict[str, Any]],
        rooms: List[Dict[str, Any]],
        room_code: str,
        affected_sections: Optional[List[str]] = None,
        deadline_monotonic: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """Try MCTS only for one theory entry, then require canonical acceptance.

        PRM/MCTS is a candidate proposer. It does not own policy or demand
        authority, and its result remains a non-persisted repair candidate.
        """
        if db is None:
            return None
        target_room = (room_code or "").strip().upper()
        if not target_room:
            return None
        selected_sections = {value.strip().upper() for value in (affected_sections or [])}
        impacted = [
            entry for entry in original_entries
            if str(entry.get("room") or entry.get("roomCode") or "").strip().upper() == target_room
            and (not selected_sections or str(entry.get("section") or "").strip().upper() in selected_sections
                 or str(entry.get("section_id") or "").strip().upper() in selected_sections)
        ]
        # The current MCTS interface advances only disrupted_slots[0]. Do not
        # claim to repair an outage that affects multiple scheduled entries.
        if len(impacted) != 1:
            return None
        target = impacted[0]
        if target.get("id") is None:
            return None
        activity = str(target.get("subject_type") or target.get("entry_type") or "L").strip().upper()
        if target.get("is_lab") or activity in {"P", "LAB", "PRACTICAL"}:
            # MCTS currently has no safe multi-period lab-session action model.
            return None
        from backend.solver.csat_solver import CPSATSolver
        subject_code = str(
            target.get("subject_code") or target.get("subjectCode") or target.get("subject") or ""
        )
        if CPSATSolver.is_self_directed_subject(activity, subject_code):
            # Library, SL/EL, minors/honors, mentoring and other virtual
            # activities must remain roomless in this repair flow.
            return None

        try:
            section_id = int(target.get("section_id"))
        except (TypeError, ValueError):
            return None
        section = await db.get(Section, section_id)
        enrollment = int(target.get("enrollment") or getattr(section, "strength", 0) or 0)
        if section is None or enrollment <= 0:
            return None
        eligible_rooms = []
        for room in rooms:
            code = str(room.get("code") or room.get("roomCode") or "").strip()
            if (not code or code.strip().upper() == target_room
                    or room.get("is_available") is False
                    or code.upper() in ConflictChecker.IGNORED_ROOM_CODES):
                continue
            try:
                capacity = int(room.get("capacity") or 0)
            except (TypeError, ValueError):
                continue
            if capacity < enrollment or not ConstraintRules.is_room_compatible(
                activity, room.get("room_type", "classroom"), code,
            ):
                continue
            eligible_rooms.append(dict(room))
        if not eligible_rooms:
            return None

        from backend.solver.prm_mcts_scheduler import MCTSLookaheadScheduler

        proposed = MCTSLookaheadScheduler().search(
            base_schedule=original_entries,
            disrupted_slots=[target],
            available_rooms=eligible_rooms,
            iterations=30,
            deadline_monotonic=deadline_monotonic,
            allow_period_moves=False,
        )
        candidate = proposed.get("repaired_schedule")
        if proposed.get("resolved") is not True or not isinstance(candidate, list):
            return None
        original_by_id = {str(entry.get("id")): entry for entry in original_entries if entry.get("id") is not None}
        candidate_by_id = {str(entry.get("id")): entry for entry in candidate if entry.get("id") is not None}
        if (len(original_by_id) != len(original_entries) or len(candidate_by_id) != len(candidate)
                or set(candidate_by_id) != set(original_by_id)):
            return None
        target_id = str(target["id"])
        changed = candidate_by_id[target_id]
        changed_room = str(changed.get("room") or changed.get("roomCode") or "").strip().upper()
        if changed_room == target_room or changed_room not in {
            str(room.get("code") or room.get("roomCode") or "").strip().upper()
            for room in eligible_rooms
        }:
            return None
        if any(candidate_by_id[key] != original_by_id[key] for key in original_by_id if key != target_id):
            return None

        # Verify exact tenant curriculum demand and the independent hard-rule
        # matrix before describing this candidate as FEASIBLE. Persistence still
        # requires the normal approval/write workflow and its repeated gate.
        try:
            acceptance = await _write_tools._validate_repair_acceptance(db, version_id, candidate)
        except ValueError:
            return None
        return {
            "status": "FEASIBLE",
            "entries": candidate,
            "class_coverage_status": "PASS",
            "demand_report": acceptance.get("demand"),
            "hard_rule_validation_status": "PASSED",
            "hard_violations": 0,
            "persistence_status": "NOT_ATTEMPTED",
            "publication_status": "NOT_APPLICABLE",
            "is_validated": False,
            "accepted": False,
            "algorithm": "PRM_MCTS_SINGLE_ROOM_OUTAGE",
        }

    @staticmethod
    async def compare_timetables(original_entries: List[Dict[str, Any]], candidate_entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Generates structured diff analysis comparing two timetable configurations."""
        metrics = await ToolRegistry.calculate_disruption_metrics(original_entries, candidate_entries)
        orig_map = {str(e.get("id") or f"{e.get('section')}_{e.get('day')}_{e.get('period')}"): e for e in original_entries}
        diffs = []

        for cand in candidate_entries:
            key = str(cand.get("id") or f"{cand.get('section')}_{cand.get('day')}_{cand.get('period')}")
            orig = orig_map.get(key)
            if not orig:
                continue
            r_change = str(orig.get("room")) != str(cand.get("room"))
            s_change = str(orig.get("day")) != str(cand.get("day")) or int(orig.get("period", 0)) != int(cand.get("period", 0))
            f_change = str(orig.get("faculty")) != str(cand.get("faculty"))

            if r_change or s_change or f_change:
                diffs.append({
                    "entry_id": key,
                    "section": cand.get("section"),
                    "subject": cand.get("subject"),
                    "original_room": orig.get("room"),
                    "repaired_room": cand.get("room"),
                    "original_slot": f"{orig.get('day')} P{orig.get('period')}",
                    "repaired_slot": f"{cand.get('day')} P{cand.get('period')}",
                    "original_faculty": orig.get("faculty"),
                    "repaired_faculty": cand.get("faculty")
                })

        return {
            "moved_count": metrics["moved_entries"],
            "stability_score": metrics["stability_score"],
            "weighted_change_cost": metrics["weighted_change_cost"],
            "risk_level": metrics["risk_level"],
            "diffs": diffs
        }

    # =================================================================
    # WRITE TOOLS
    # Defined in app/services/write_tools.py and re-exported here so the
    # agent reaches every capability through one registry. These are the
    # only paths that mutate the timetable; each re-validates with
    # ConflictChecker and rolls back if hard violations increase.
    # =================================================================
    apply_timetable_change = staticmethod(_write_tools.apply_timetable_change)
    publish_schedule = staticmethod(_write_tools.publish_schedule)
    publish_session_contract_schedule = staticmethod(_publish_session_contract_schedule)
    assign_faculty_to_entry = staticmethod(_write_tools.assign_faculty_to_entry)
    create_timetable_entry = staticmethod(_write_tools.create_timetable_entry)
    delete_timetable_entry = staticmethod(_write_tools.delete_timetable_entry)

    @staticmethod
    async def save_schedule_snapshot(
        db: AsyncSession,
        session_id: int,
        entries: List[Dict[str, Any]],
        label: str = "checkpoint",
        version_id: Optional[int] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Saves a labeled JSON snapshot to session context."""
        res = await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        session = res.scalar_one_or_none()
        if not session:
            raise ValueError(f"Agent session {session_id} not found")

        ctx = session.context or {}
        snapshots = ctx.get("snapshots", {})
        snapshots[label] = {"entries": entries, "saved_at": time.time(), "version_id": version_id}

        session.context = {**ctx, "snapshots": snapshots}
        if commit:
            await db.commit()
        return {"session_id": session_id, "snapshot": label, "count": len(entries)}

    @staticmethod
    async def rollback_schedule(db: AsyncSession, session_id: int) -> Dict[str, Any]:
        """Restores exact pre-disruption timetable snapshot if available."""
        res = await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        session = res.scalar_one_or_none()
        if not session:
            raise ValueError(f"Agent session {session_id} not found")

        ctx = session.context or {}
        snapshots = ctx.get("snapshots", {})
        restorable = [
            (label, snapshot) for label, snapshot in snapshots.items()
            if label in {"pre_substitution", "pre_incident", "initial"}
            and isinstance(snapshot, dict) and snapshot.get("entries")
        ]
        snapshot_label, pre_snapshot = max(
            restorable, key=lambda item: item[1].get("saved_at", 0), default=(None, None)
        )
        if not pre_snapshot or not pre_snapshot.get("entries"):
            raise ValueError("No saved source-version snapshot is available to roll back.")
        version_id = pre_snapshot.get("version_id") or ctx.get("version_id")
        if not version_id:
            raise ValueError("The saved rollback snapshot has no source version. Refusing to guess a target version.")

        result = await ToolRegistry.apply_timetable_change(
            db,
            session_id=session_id,
            entries=pre_snapshot["entries"],
            version_id=int(version_id),
            reason="restore_pre_disruption_snapshot",
        )
        if result.get("status") != "applied":
            raise ValueError("Rollback was held for additional approval; the saved schedule was not restored.")

        res = await db.execute(select(AgentSession).where(AgentSession.id == session_id))
        session = res.scalar_one_or_none()
        if not session:
            raise ValueError(f"Agent session {session_id} not found")
        ctx = session.context or {}
        for key in ("candidate_entries", "repair_metrics", "active_disruption", "active_repair"):
            ctx.pop(key, None)

        from datetime import datetime
        from app.models.agent import ApprovalRequest
        pending_requests = (await db.execute(
            select(ApprovalRequest).where(
                ApprovalRequest.session_id == session_id,
                ApprovalRequest.status == "pending_approval",
            )
        )).scalars().all()
        for approval in pending_requests:
            approval.status = "rejected"
            approval.responded_at = datetime.now()

        session.current_step = "observe"
        session.status = "active"
        session.summary = "Schedule restored from the selected source-version snapshot."
        session.context = {
            **ctx,
            "last_event": "ROLLBACK",
        }
        await db.commit()

        action = AgentAction(
            session_id=session_id,
            tool_name="rollback_schedule",
            arguments={"snapshot_used": snapshot_label, "version_id": int(version_id)},
            result={"snapshot_used": snapshot_label, "restored_count": len(pre_snapshot["entries"]), "apply_result": result},
            status="success",
            execution_time_ms=10
        )
        db.add(action)
        await db.commit()

        return {
            "session_id": session_id,
            "status": "rolled_back",
            "restored_entries_count": len(pre_snapshot["entries"]),
            "entries": pre_snapshot["entries"],
            "version_id": int(version_id),
            "snapshot_used": snapshot_label,
        }

    @staticmethod
    async def run_local_repair(
        db: AsyncSession,
        session_id: int,
        room_code: Optional[str] = None,
        faculty_name: Optional[str] = None,
        affected_sections: Optional[List[str]] = None,
        version_id: Optional[int] = None,
        disruption_options: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Runs minimal-disruption local repair using CP-SAT constraint logic."""
        start_time = time.time()
        resolved_vid = await TimetableService._resolve_version_id(db, version_id) if db else (version_id or 5)
        if db is not None and (type(resolved_vid) is not int or resolved_vid < 1):
            raise ValueError("A resolvable timetable version is required for local repair")
        tt_data = await ToolRegistry.get_current_timetable(db, version_id=resolved_vid)
        original_entries = tt_data.get("entries", [])
        rooms = await ToolRegistry.get_rooms(db)

        from app.services.repair_inputs import load_repair_inputs
        inputs = await load_repair_inputs(db, resolved_vid, original_entries, rooms,
                                          deadline=time.monotonic() + 4.0,
                                          unavailable_rooms=[room_code] if room_code and not disruption_options else ())
        repair_res = None
        if room_code and disruption_options and "scope" in disruption_options:
            from app.services.studio_room_relocation import relocate_rooms
            repair_res = relocate_rooms(original_entries, rooms, await ToolRegistry.get_sections(db),
                                         room_code, disruption_options)
        if faculty_name and disruption_options and "strategy" in disruption_options:
            from app.services.studio_faculty_cover import preview_faculty_cover
            repair_res = await preview_faculty_cover(db, original_entries, await ToolRegistry.get_faculty(db),
                                                     faculty_name, disruption_options, resolved_vid)
        # Try bounded LNS repair with AgentNegotiatedLNS first (Enhancement 2 & Upgrade 3)
        try:
            from app.services.agent_lns_negotiator import AgentNegotiatedLNS
            from backend.solver.lns_repair_solver import LearnedLNSRepairSolver
            target_slot = None
            for e in original_entries:
                if room_code and (e.get("room") == room_code or e.get("roomCode") == room_code):
                    target_slot = e
                    break
                if faculty_name and (faculty_name in str(e.get("faculty", ""))):
                    target_slot = e
                    break
            if target_slot and repair_res is None:
                unfrozen_ids = AgentNegotiatedLNS.negotiate_lns_neighborhood(
                    disrupted_slot=target_slot,
                    all_entries=original_entries,
                    max_unfrozen=6
                )
                # In preview-only sessions let the native solver report its
                # missing-input decision. Never infer a calendar from entries.
                lns_out = inputs.propose(original_entries, unfrozen_ids, rooms) if inputs else (
                    LearnedLNSRepairSolver.solve_bounded_local_repair(
                        all_entries=original_entries, unfrozen_slot_ids=unfrozen_ids,
                        available_rooms=rooms, time_slots=None, required_demand=None,
                        acceptance_context=None, timeout_seconds=4.0,
                    )
                )
                if LearnedLNSRepairSolver.is_accepted_repair(lns_out) and lns_out.get("moved_count", 0) > 0:
                    repair_res = lns_out
        except (ValueError, TypeError):
            import logging
            logging.getLogger(__name__).exception("Repair proposal failed")

        if repair_res is None and room_code and not faculty_name:
            repair_res = await ToolRegistry._try_mcts_single_room_outage_repair(
                db,
                version_id=resolved_vid,
                original_entries=original_entries,
                rooms=rooms,
                room_code=room_code,
                deadline_monotonic=inputs.acceptance_context.get("deadline_monotonic") if inputs else None,
                affected_sections=affected_sections,
            )

        if not repair_res or not repair_res.get("entries"):
            from backend.solver.csat_solver import CPSATSolver
            solver = CPSATSolver()
            repair_res = solver.solve_local_repair(
                current_entries=original_entries,
                time_slots=inputs.time_slots if inputs else None,
                validation_context=inputs.acceptance_context if inputs else None,
                available_rooms=rooms,
                disrupted_room_code=room_code,
                disrupted_faculty_name=faculty_name,
                disrupted_sections=affected_sections
            )

        repaired_entries = repair_res.get("entries", [])
        validation = await ToolRegistry.detect_conflicts(db, repaired_entries)
        metrics = await ToolRegistry.calculate_disruption_metrics(original_entries, repaired_entries, target_room_code=room_code)
        quality = await ToolRegistry.calculate_schedule_quality(repaired_entries)

        # Mandatory production RepairAcceptanceGate backed by standalone independent validator (NEW-59/60).
        from backend.solver.repair_pipeline import RepairAcceptanceGate
        acceptance = RepairAcceptanceGate.evaluate(
            original_entries=original_entries,
            candidate_entries=repaired_entries,
            sections=await ToolRegistry.get_sections(db),
            rooms=inputs.acceptance_context.get("rooms", rooms) if inputs else rooms,
            time_slots=(inputs.time_slots or ()) if inputs else (),
            locked_entry_ids=inputs.acceptance_context.get("locked_entry_ids", ()) if inputs else (),
        ).to_dict() if repaired_entries else {"accepted": False, "status": "REJECTED", "reason": "EMPTY_CANDIDATE"}

        # Keep the independent preview screen separate from full authorization.
        gate = inputs.check(original_entries, repaired_entries) if inputs and inputs.time_slots and acceptance["accepted"] else {
            "status": "NOT_EVALUATED" if acceptance["accepted"] else "REJECTED",
            "reason": "Authoritative repair context unavailable" if acceptance["accepted"] else acceptance["reason"],
        }

        # Neither an operator's own claim nor the independent check alone
        # authorizes a repair. Preserve both decisions for the caller.
        checks_passed = (
            acceptance["accepted"] is True
            and validation["has_clashes"] is False
            and validation["hard_violations"] == 0
        )
        elapsed_ms = int((time.time() - start_time) * 1000)
        result = {
            "status": repair_res.get("status", "UNKNOWN") if checks_passed and gate["status"] != "REJECTED" else "REJECTED",
            "validation_status": gate["status"] if checks_passed else "REJECTED",
            "repair_validation": gate,
            "acceptance": acceptance,
            "version_id": resolved_vid,
            "moved_count": metrics["moved_entries"],
            "displaced_sections": metrics["displaced_sections"],
            "displaced_faculty": metrics["displaced_faculty"],
            "stability_score": metrics["stability_score"],
            "weighted_change_cost": metrics["weighted_change_cost"],
            "quality_score": quality["quality_score"],
            "risk_level": metrics["risk_level"],
            "hard_violations": validation["hard_violations"],
            "has_clashes": validation["has_clashes"],
            "class_coverage_status": repair_res.get("class_coverage_status", "NOT_EVALUATED"),
            "demand_report": repair_res.get("demand_report"),
            "algorithm": repair_res.get("algorithm"),
            "is_validated": checks_passed and gate["status"] == "VALIDATED" and repair_res.get("is_validated") is True,
            "accepted": checks_passed and gate["status"] == "VALIDATED" and repair_res.get("accepted") is True,
            "persistence_status": "NOT_ATTEMPTED",
            "publication_status": "NOT_APPLICABLE",
            "entries": repaired_entries,
            "original_entries": original_entries,
            "execution_time_ms": elapsed_ms
        }

        await ToolRegistry.save_schedule_snapshot(
            db, session_id, repaired_entries, label="candidate_repair", version_id=resolved_vid
        )
        await ToolRegistry.log_action(
            db,
            session_id=session_id,
            tool_name="run_local_repair",
            arguments={"room_code": room_code, "faculty_name": faculty_name, "affected_sections": affected_sections or []},
            result=result,
            execution_time_ms=elapsed_ms
        )

        return result

    @staticmethod
    async def send_notification(
        db: AsyncSession,
        session_id: int,
        recipients: List[str],
        channel: str,
        message: str
    ) -> Dict[str, Any]:
        """Logs simulated admin push notifications and emails for schedule adjustments."""
        start = time.time()
        res = {
            "delivered_count": len(recipients),
            "channel": channel,
            "recipients": recipients,
            "message": message,
            "delivered_at": time.time()
        }
        elapsed_ms = int((time.time() - start) * 1000)
        await ToolRegistry.log_action(
            db,
            session_id=session_id,
            tool_name="send_notification",
            arguments={"recipients": recipients, "channel": channel, "message": message},
            result=res,
            execution_time_ms=elapsed_ms
        )
        return res

    @staticmethod
    async def synthesize_mus_explanation(
        db: AsyncSession,
        session_id: int,
        clashes: List[Dict[str, Any]],
        context: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Synthesizes raw conflict sets into natural language academic explanations with remedies."""
        from app.services.mus_synthesizer import MUSSynthesizer
        start = time.time()
        report = MUSSynthesizer.synthesize_mus_report(clashes, context)
        elapsed_ms = int((time.time() - start) * 1000)
        await ToolRegistry.log_action(
            db,
            session_id=session_id,
            tool_name="synthesize_mus_explanation",
            arguments={"clash_count": len(clashes)},
            result=report,
            execution_time_ms=elapsed_ms
        )
        return report

    @staticmethod
    async def select_adaptive_lns_operator(
        db: AsyncSession,
        session_id: int,
        disrupted_slot: Dict[str, Any],
        clash_type: str,
        all_entries: List[Dict[str, Any]],
        max_unfrozen: int = 8
    ) -> Dict[str, Any]:
        """Dynamically formulates the minimal LNS destruction operator based on clash topology."""
        from app.services.adaptive_lns_engine import AdaptiveLNSEngine
        start = time.time()
        plan = AdaptiveLNSEngine.select_adaptive_operator(disrupted_slot, clash_type, all_entries, max_unfrozen)
        res = plan.model_dump()
        elapsed_ms = int((time.time() - start) * 1000)
        await ToolRegistry.log_action(
            db,
            session_id=session_id,
            tool_name="select_adaptive_lns_operator",
            arguments={"target_slot": disrupted_slot.get("id"), "clash_type": clash_type},
            result=res,
            execution_time_ms=elapsed_ms
        )
        return res

    @staticmethod
    async def evaluate_colmad_debate(
        db: AsyncSession,
        session_id: int,
        current_penalties: Dict[str, float],
        proposed_penalties: Dict[str, float]
    ) -> Dict[str, Any]:
        """Conducts a Collaborative Multi-Agent Debate with Pareto welfare evaluation."""
        from app.services.colmad_debate_engine import ColMADDebateEngine
        start = time.time()
        verdict = ColMADDebateEngine.evaluate_colmad_debate(current_penalties, proposed_penalties)
        res = verdict.model_dump()
        elapsed_ms = int((time.time() - start) * 1000)
        await ToolRegistry.log_action(
            db,
            session_id=session_id,
            tool_name="evaluate_colmad_debate",
            arguments={"current_penalties": current_penalties, "proposed_penalties": proposed_penalties},
            result=res,
            execution_time_ms=elapsed_ms
        )
        return res

    @staticmethod
    async def run_a2a_dual_auction(
        db: AsyncSession,
        session_id: int,
        resource_id: str,
        bids_data: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Clears an A2A venue auction using LP relaxation dual shadow prices."""
        from app.services.a2a_protocol_engine import A2AProtocolEngine, A2AMessageEnvelope
        start = time.time()
        envelopes = []
        for b in bids_data:
            envelopes.append(A2AMessageEnvelope(
                sender=b.get("agent_name", "UnknownAgent"),
                receiver="MasterArbiter",
                performative="PROPOSE",
                resource_id=resource_id,
                payload=b
            ))
        clearing = A2AProtocolEngine.clear_a2a_auction(resource_id, envelopes)
        elapsed_ms = int((time.time() - start) * 1000)
        await ToolRegistry.log_action(
            db,
            session_id=session_id,
            tool_name="run_a2a_dual_auction",
            arguments={"resource_id": resource_id, "bids_count": len(bids_data)},
            result=clearing,
            execution_time_ms=elapsed_ms
        )
        return clearing

    @staticmethod
    async def forecast_campus_digital_twin(
        db: AsyncSession,
        session_id: int,
        current_headcounts: Dict[str, float],
        scheduled_enrollments: Dict[str, int]
    ) -> Dict[str, Any]:
        """Runs spatio-temporal campus graph diffusion to forecast classroom utilization."""
        from app.services.campus_digital_twin_service import CampusDigitalTwinService
        start = time.time()
        forecasts = CampusDigitalTwinService.forecast_occupancy(current_headcounts, scheduled_enrollments)
        res = {
            "forecasts": [f.model_dump() for f in forecasts],
            "ghost_predicted_count": len([f for f in forecasts if f.status == "GHOST_PREDICTED"]),
            "overcrowded_count": len([f for f in forecasts if f.status == "OVERCROWDED"]),
            "unobserved_count": len(CampusDigitalTwinService.CAMPUS_NODES) - len(forecasts),
            "review_rooms": [f.room_code for f in forecasts if f.status in ("GHOST_PREDICTED", "UNDERUTILIZED")],
            "reclaimable_rooms": [
                f.room_code for f in forecasts
                if f.status == "UNDERUTILIZED" and f.current_headcount == 0
                and scheduled_enrollments.get(f.room_code) == 0
            ],
            "advisory_only": True,
        }
        elapsed_ms = int((time.time() - start) * 1000)
        await ToolRegistry.log_action(
            db,
            session_id=session_id,
            tool_name="forecast_campus_digital_twin",
            arguments={"headcount_samples": len(current_headcounts)},
            result=res,
            execution_time_ms=elapsed_ms
        )
        return res

