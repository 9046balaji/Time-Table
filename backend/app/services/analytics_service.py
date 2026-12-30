"""
Visual Analytics & Metrics Aggregation Service for VFSTR ACSE Timetable Scheduler.
Gathers high-performance analytical data across 5 core operational domains:
1. Physical Space & Venue Utilization
2. Faculty Workload & AICTE Cadre Ceilings
3. Curriculum Structure & Section Academic Quotas
4. Student Welfare, Diurnal Rhythm & Campus Transit
5. Solver Convergence, Clash Step-Down & Multi-Agent Telemetry

Only directly supported observations are reported. Metrics that have no
authoritative source in the current schema are returned as unknown or omitted;
an absent audit is not treated as a clean audit.
"""

import logging
import math
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, or_
from sqlalchemy.orm import selectinload

from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.clash_report import ClashReport
from app.models.solver_run import SolverRun
from app.models.solve_job import SolveJob, SolveJobEvent

logger = logging.getLogger(__name__)


class AnalyticsService:

    @classmethod
    def _tenant_id(cls, db: AsyncSession) -> Optional[int]:
        from app.core.tenant_context import current_institution_id
        info = getattr(db, "info", None)
        inst_id = info.get("institution_id") if isinstance(info, dict) else None
        if inst_id is None:
            inst_id = current_institution_id()
        if inst_id is None:
            return None
        if type(inst_id) is not int or inst_id < 1:
            raise ValueError("Analytics reads require a valid institution scope")
        return inst_id

    @classmethod
    async def _resolve_version_id(cls, db: AsyncSession, version_id: Optional[int] = None) -> Optional[int]:
        tenant_id = cls._tenant_id(db)
        if version_id:
            if tenant_id is not None:
                v_check = await db.execute(
                    select(TimetableVersion.id).filter(
                        TimetableVersion.id == version_id,
                        TimetableVersion.institution_id == tenant_id,
                    ).limit(1)
                )
                return v_check.scalar()
            return version_id
        # Pick current active version, or fallback to the highest ID version
        q_cur = select(TimetableVersion.id).filter(TimetableVersion.is_current == True)
        if tenant_id is not None:
            q_cur = q_cur.filter(TimetableVersion.institution_id == tenant_id)
        res = await db.execute(q_cur.limit(1))
        vid = res.scalar()
        if vid:
            return vid
        q_latest = select(TimetableVersion.id)
        if tenant_id is not None:
            q_latest = q_latest.filter(TimetableVersion.institution_id == tenant_id)
        res_latest = await db.execute(q_latest.order_by(TimetableVersion.id.desc()).limit(1))
        return res_latest.scalar()

    @classmethod
    async def _version_calendar_slot_ids(cls, db: AsyncSession, tenant_id: Optional[int], version_id: Optional[int]) -> Optional[list[int]]:
        if tenant_id is None:
            return None
        if version_id is None:
            from app.models.time_slot import TimeSlot
            distinct_shifts = {
                str(s).strip().upper()
                for s in (await db.execute(select(TimeSlot.shift_code).where(
                    TimeSlot.institution_id == tenant_id,
                    TimeSlot.academic_year_id.is_(None),
                ).distinct())).scalars().all()
                if s and str(s).strip()
            }
            target_shift = (
                next(iter(distinct_shifts))
                if len(distinct_shifts) == 1
                else ("REGULAR" if "REGULAR" in distinct_shifts else None)
            )
            if target_shift is None:
                return []
            rows = (await db.execute(select(TimeSlot.id).where(
                TimeSlot.institution_id == tenant_id,
                TimeSlot.academic_year_id.is_(None),
                TimeSlot.shift_code == target_shift,
            ))).scalars().all()
            return [int(value) for value in rows]
        version = (await db.execute(select(TimetableVersion.period_config_snapshot).where(
            TimetableVersion.id == version_id,
            TimetableVersion.institution_id == tenant_id,
        ))).scalar_one_or_none()
        # Older analytics fixtures/versions sometimes carry a non-calendar
        # policy blob in this column. Keep the pre-snapshot inventory behavior
        # for those legacy records; v2 snapshots always go through integrity
        # verification and explicit per-shift resolution below.
        if isinstance(version, dict) and version.get("schema_version") != 2 \
                and not version.get("shift_code") and not version.get("teaching_slots"):
            return None
        from app.services.version_calendar_scope import resolve_all_version_calendar_slots
        rows = await resolve_all_version_calendar_slots(
            db,
            institution_id=tenant_id,
            version_id=version_id,
        )
        return [int(row.id) for row in rows]

    @classmethod
    async def get_overview(cls, db: AsyncSession, version_id: Optional[int] = None) -> Dict[str, Any]:
        """Gathers top-level KPI metrics across university entities and active timetable."""
        tenant_id = cls._tenant_id(db)
        vid = await cls._resolve_version_id(db, version_id)

        # 1. Total Student Strength
        sec_q = select(func.sum(Section.strength), func.count(Section.id)).filter(Section.is_active == True)
        if tenant_id is not None:
            sec_q = sec_q.filter(Section.institution_id == tenant_id)
        sec_res = await db.execute(sec_q)
        total_students, total_sections = sec_res.first() or (0, 0)
        total_students = int(total_students or 0)
        total_sections = int(total_sections or 0)

        # 2. Total Faculty Pool
        fac_q = select(func.count(Faculty.id))
        if tenant_id is not None:
            fac_q = fac_q.filter(Faculty.institution_id == tenant_id)
        fac_res = await db.execute(fac_q)
        total_faculty = fac_res.scalar() or 0

        # 3. Total Physical Venues
        room_q = select(func.count(Room.id))
        if tenant_id is not None:
            room_q = room_q.filter(Room.institution_id == tenant_id)
        room_res = await db.execute(room_q)
        total_rooms = room_res.scalar() or 0
        available_room_q = select(func.count(Room.id)).filter(Room.is_available == True)
        if tenant_id is not None:
            available_room_q = available_room_q.filter(Room.institution_id == tenant_id)
        available_room_res = await db.execute(available_room_q)
        available_rooms = int(available_room_res.scalar() or 0)

        # Resolve the selected version's exact calendar once, then use those
        # persisted slot IDs for both sides of the occupancy calculation. A
        # same-tenant entry can still reference a slot from another academic
        # year/shift when the database contains inconsistent legacy data.
        calendar_slot_ids = (
            await cls._version_calendar_slot_ids(db, tenant_id, vid)
            if vid is not None else None
        )

        # 4. Total Curriculum Subjects
        sub_q = select(func.count(Subject.id))
        if tenant_id is not None:
            sub_q = sub_q.filter(Subject.institution_id == tenant_id)
        sub_res = await db.execute(sub_q)
        total_subjects = sub_res.scalar() or 0

        # 5. Version Info & Clash Gate
        version_label = f"Version {vid}" if vid else "Active Timetable"
        total_clashes: Optional[int] = None
        room_clashes: Optional[int] = None
        faculty_clashes: Optional[int] = None
        scheduled_slots: Optional[int] = None
        scheduled_periods: Optional[int] = None
        occupied_room_periods = 0
        clash_audit_recorded = False

        if vid:
            v_res = await db.execute(select(TimetableVersion).filter(TimetableVersion.id == vid, TimetableVersion.institution_id == tenant_id))
            v_obj = v_res.scalar_one_or_none()
            if v_obj:
                version_label = v_obj.version_label or f"Version {vid}"

            clash_counts_res = await db.execute(
                select(ClashReport.clash_type, func.count(ClashReport.id))
                .filter(ClashReport.timetable_version_id == vid, ClashReport.institution_id == tenant_id)
                .group_by(ClashReport.clash_type)
            )
            clash_dict = dict(clash_counts_res.all())
            clash_audit_recorded = bool(clash_dict)
            if clash_audit_recorded:
                room_clashes = clash_dict.get("ROOM")
                faculty_clashes = clash_dict.get("FACULTY")
                total_clashes = sum(clash_dict.values())

            # Count total scheduled slots for this version
            slots_res = await db.execute(
                select(func.count(TimetableEntry.id)).filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)
            )
            scheduled_slots = slots_res.scalar() or 0
            period_total_res = await db.execute(
                select(func.sum(TimetableEntry.span_periods)).filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)
            )
            period_total = period_total_res.scalar()
            scheduled_periods = period_total if period_total is not None else 0
            occupied_stmt = (
                select(Room.id, TimeSlot.day, TimeSlot.period, TimetableEntry.span_periods)
                .join(TimetableEntry, TimetableEntry.room_id == Room.id)
                .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
                .filter(
                    TimetableEntry.timetable_version_id == vid,
                    TimetableEntry.institution_id == tenant_id,
                    TimeSlot.institution_id == tenant_id,
                    TimeSlot.period.is_not(None),
                    Room.is_available == True,
                )
            )
            if calendar_slot_ids is not None:
                occupied_stmt = occupied_stmt.filter(
                    TimeSlot.id.in_(calendar_slot_ids or [-1])
                )
            occupied_res = await db.execute(occupied_stmt)
            occupied_room_period_keys: set[Tuple[int, str, int]] = set()
            for room_id, day, period, span in occupied_res.all():
                if period is not None:
                    occupied_room_period_keys.update(
                        (int(room_id), str(day), int(period) + offset)
                        for offset in range(int(span or 1))
                    )
            occupied_room_periods = len(occupied_room_period_keys)

        # 6. Room utilization against the selected version's persisted calendar.
        # A tenant can have calendars for several academic years and shifts;
        # counting all of them inflates the denominator for a single version.
        calendar_slots_stmt = select(func.count(TimeSlot.id)).filter(
            TimeSlot.period.is_not(None),
            TimeSlot.is_blocked == False,
            TimeSlot.institution_id == tenant_id,
        )
        if calendar_slot_ids is not None:
            calendar_slots_stmt = calendar_slots_stmt.filter(TimeSlot.id.in_(calendar_slot_ids or [-1]))
        calendar_slot_count = await db.scalar(calendar_slots_stmt)
        max_possible_slots = available_rooms * (calendar_slot_count or 0)
        occupancy_rate = (
            round((occupied_room_periods / max_possible_slots) * 100, 1)
            if vid is not None and total_rooms > 0 and max_possible_slots > 0 and scheduled_slots is not None
            else None
        )

        # Calculate SL/EL protected hours dynamically from 4th-year entries
        slel_stmt = (
            select(func.sum(TimetableEntry.span_periods))
            .join(Section, TimetableEntry.section_id == Section.id)
            .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
            .filter(
                TimetableEntry.timetable_version_id == vid,
                TimetableEntry.institution_id == tenant_id,
                Section.institution_id == tenant_id,
                TimeSlot.institution_id == tenant_id,
                Section.year_level == 4,
                TimeSlot.period.in_([1, 2]),
                TimetableEntry.entry_type == "SL_EL",
            )
        )
        if calendar_slot_ids is not None:
            slel_stmt = slel_stmt.filter(TimeSlot.id.in_(calendar_slot_ids or [-1]))
        slel_res = await db.execute(slel_stmt)
        sl_el_value = slel_res.scalar()
        sl_el_hours = sl_el_value if vid is not None and sl_el_value is not None else None

        return {
            "version_id": vid,
            "version_label": version_label,
            "total_students": total_students,
            "total_sections": total_sections,
            "total_faculty": total_faculty,
            "total_rooms": total_rooms,
            "available_rooms": available_rooms,
            "total_subjects": total_subjects,
            "scheduled_slots": scheduled_slots,
            "scheduled_periods": scheduled_periods,
            "occupancy_rate": occupancy_rate,
            "total_clashes": total_clashes,
            "room_clashes": room_clashes,
            "faculty_clashes": faculty_clashes,
            "aicte_compliance_rate": None,
            "aicte_compliance_status": "NOT_EVALUATED",
            "zero_clash_gate": None,
            "clash_audit_status": "RECORDED_ROWS_UNVERIFIED_COMPLETENESS" if clash_audit_recorded else "NOT_RECORDED",
            "clash_breakdown": {
                "room_clashes": room_clashes,
                "faculty_clashes": faculty_clashes,
                "quota_clashes": None,
            },
            "key_ratios": {
                "student_faculty_ratio": f"{round(total_students / total_faculty, 1)}:1" if total_faculty else None,
                "avg_seat_utilization": f"{round(occupancy_rate, 1)}%" if occupancy_rate is not None else None,
                "weekly_total_periods": scheduled_periods,
                "sl_el_protected_hours": sl_el_hours,
            },
        }

    @classmethod
    async def get_space_analytics(
        cls, db: AsyncSession, version_id: Optional[int] = None, block: Optional[str] = None
    ) -> Dict[str, Any]:
        """Domain 1: Physical Space, Venue Capacity Fit & 6x8 Period Heatmap."""
        vid = await cls._resolve_version_id(db, version_id)
        calendar_slot_ids = await cls._version_calendar_slot_ids(db, cls._tenant_id(db), vid)

        # Keep full inventory counts, but use only currently available rooms in
        # occupancy denominators and occupied-room utilization.
        room_stmt = select(Room)
        tenant_id = cls._tenant_id(db)
        if tenant_id is not None:
            room_stmt = room_stmt.filter(Room.institution_id == tenant_id)
        if block:
            room_stmt = room_stmt.filter(Room.block == block)
        rooms_res = await db.execute(room_stmt)
        rooms = rooms_res.scalars().all()
        total_rooms = len(rooms)
        available_rooms = [room for room in rooms if room.is_available]
        available_room_ids = {int(room.id) for room in available_rooms}

        # 2. Fetch timetable entries with section, subject, and time_slot
        entries_stmt = (
            select(TimetableEntry)
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)
            .order_by(TimetableEntry.id.asc())
            .options(
                selectinload(TimetableEntry.room),
                selectinload(TimetableEntry.section),
                selectinload(TimetableEntry.subject),
                selectinload(TimetableEntry.time_slot),
            )
        )
        if block is not None:
            selected_room_ids = [int(r.id) for r in rooms]
            entries_stmt = entries_stmt.filter(TimetableEntry.room_id.in_(selected_room_ids)) if selected_room_ids else entries_stmt.filter(TimetableEntry.id == -1)
        entries_res = await db.execute(entries_stmt)
        entries = entries_res.scalars().all()

        coverage_stmt = select(
            func.count(TimetableEntry.id),
            func.count(TimetableEntry.room_id),
        ).filter(TimetableEntry.timetable_version_id == vid)
        if tenant_id is not None:
            coverage_stmt = coverage_stmt.filter(TimetableEntry.institution_id == tenant_id)
        coverage_result = await db.execute(coverage_stmt)
        scheduled_entries, room_assigned_entries = coverage_result.one()
        scheduled_entries = int(scheduled_entries or 0)
        room_assigned_entries = int(room_assigned_entries or 0)
        roomless_entries = max(0, scheduled_entries - room_assigned_entries)
        coverage_rate = (
            round(room_assigned_entries / scheduled_entries * 100, 1)
            if scheduled_entries
            else None
        )
        coverage_status = (
            "NOT_MEASURED"
            if scheduled_entries == 0
            else "PARTIAL" if roomless_entries else "MEASURED"
        )
        has_room_occupancy_evidence = room_assigned_entries > 0

        # Scatter Fit: Section Strength vs Room Capacity
        scatter_data = []
        occupied_rooms_by_slot: Dict[Tuple[str, int], set[int]] = {}
        room_by_physical_period: Dict[Tuple[int, str, int], Any] = {}
        room_type_hours: Dict[str, int] = {}
        block_hours: Dict[str, int] = {}
        gpu_hours: Dict[str, int] = {}

        # Initialize GPU rooms dynamically from database
        for r in available_rooms:
            if r.gpu_capable or (r.room_type == "gpu_lab"):
                gpu_hours[str(r.code)] = 0

        for e in entries:
            # Scatter Fit point
            if e.room and e.section:
                cap = e.room.capacity
                strength = e.section.strength
                ratio = (cap / strength) if strength and cap is not None else None
                fit_status = "not_measured" if ratio is None else "capacity_sufficient"
                if ratio is not None and ratio < 1.0:
                    fit_status = "capacity_shortfall"

                scatter_data.append({
                    "entry_id": e.id,
                    "room_code": e.room.code,
                    "section_name": e.section.name,
                    "subject_code": e.subject.code if e.subject else e.raw_subject_text,
                    "capacity": cap,
                    "strength": strength,
                    "block": e.room.block,
                    "fit_status": fit_status,
                    "ratio": round(ratio, 2) if ratio is not None else None,
                })

            # Period Occupancy
            if e.time_slot and e.time_slot.day and e.time_slot.period:
                span = int(e.span_periods or 1)
                for offset in range(span):
                    key = (str(e.time_slot.day), int(e.time_slot.period) + offset)
                    if e.room_id is not None:
                        room_id = int(e.room_id)
                        if room_id in available_room_ids:
                            occupied_rooms_by_slot.setdefault(key, set()).add(room_id)
                        if e.room is not None and room_id in available_room_ids:
                            room_by_physical_period.setdefault((room_id, key[0], key[1]), e.room)


        # Count physical room-period use once even when a joint cohort has
        # multiple section rows for the same room and time.
        for (room_id, _day, _period), room in room_by_physical_period.items():
            rt = str(room.room_type or "unknown")
            room_type_hours[rt] = room_type_hours.get(rt, 0) + 1
            b_name = str(room.block or "unknown")
            block_hours[b_name] = block_hours.get(b_name, 0) + 1
            r_code = str(room.code)
            if r_code in gpu_hours or room.gpu_capable:
                gpu_hours[r_code] = gpu_hours.get(r_code, 0) + 1

        # A calendar grid alone is not occupancy evidence. Do not report every
        # slot as 0% occupied when this version has no room-assigned entries.
        if has_room_occupancy_evidence:
            calendar_res = await db.execute(
                select(TimeSlot.day, TimeSlot.period)
                .filter(TimeSlot.period.is_not(None), TimeSlot.is_blocked == False, TimeSlot.institution_id == tenant_id)
                .filter(TimeSlot.id.in_(calendar_slot_ids) if calendar_slot_ids is not None else True)
                .distinct()
                .order_by(TimeSlot.day, TimeSlot.period)
            )
            calendar_coordinates = calendar_res.all()
        else:
            calendar_coordinates = []
        periods_by_day: Dict[str, List[int]] = {}
        for day, period in calendar_coordinates:
            periods_by_day.setdefault(str(day), []).append(int(period))
        heatmap_matrix = []

        for d in periods_by_day:
            day_row = {"day": d, "slots": []}
            for p in periods_by_day[d]:
                occ = len(occupied_rooms_by_slot.get((d, p), set()))
                rate = round((occ / len(available_rooms)) * 100, 1) if available_rooms else None
                day_row["slots"].append({
                    "period": p,
                    "occupied_rooms": occ,
                    "total_rooms": total_rooms,
                    "available_rooms": len(available_rooms),
                    "rate": rate,
                    "status": "NOT_MEASURED" if rate is None else "MEASURED",
                })
            heatmap_matrix.append(day_row)

        # Distinct room types directly from rooms table
        distinct_types = sorted(list({r.room_type for r in rooms if r.room_type}))
        formatted_room_types = [
            {
                "type": rt.replace("_", " ").title(),
                "hours": room_type_hours.get(rt, 0),
                "rooms": sum(1 for r in rooms if r.room_type == rt),
            }
            for rt in distinct_types
        ]

        # Distinct blocks directly from rooms table with exact live metrics
        distinct_blocks = sorted(list({r.block for r in rooms if r.block}))
        formatted_blocks = [
            {
                "block": b,
                "hours": block_hours.get(b, 0),
                "rooms": sum(1 for r in rooms if r.block == b),
            }
            for b in distinct_blocks
        ]

        building_blocks = []
        for b in distinct_blocks:
            b_rooms = [r for r in rooms if r.block == b]
            b_available_rooms = [r for r in b_rooms if r.is_available]
            b_classrooms = sum(1 for r in b_rooms if "class" in (r.room_type or "").lower() or "lecture" in (r.room_type or "").lower() or ("room" in (r.room_type or "").lower() and "lab" not in (r.room_type or "").lower()))
            b_gpu = sum(1 for r in b_rooms if r.gpu_capable or (r.room_type == "gpu_lab"))
            b_labs = sum(1 for r in b_rooms if "lab" in (r.room_type or "").lower() and not (r.gpu_capable or r.room_type == "gpu_lab"))
            b_cap = sum(r.capacity for r in b_rooms) if all(r.capacity is not None for r in b_rooms) else None
            b_hours = block_hours.get(b, 0)
            max_b_slots = len(b_available_rooms) * len(calendar_coordinates)
            b_occ = (
                round((b_hours / max_b_slots) * 100, 1)
                if has_room_occupancy_evidence and max_b_slots
                else None
            )

            building_blocks.append({
                "name": b,
                "classrooms": b_classrooms,
                "computerLabs": b_labs,
                "gpuLabs": b_gpu,
                "totalCapacity": b_cap,
                "occupancyRate": b_occ,
                "hours": b_hours,
                "rooms": len(b_rooms),
            })
        building_blocks.sort(key=lambda x: x["totalCapacity"], reverse=True)

        gpu_load = [
            {"cluster": k, "weekly_hours": v, "max_capacity": None}
            for k, v in sorted(gpu_hours.items())
        ]

        return {
            "total_venues": total_rooms,
            "available_venues": len(available_rooms),
            "unavailable_venues": total_rooms - len(available_rooms),
            "room_assignment_coverage": {
                "scheduled_entries": scheduled_entries,
                "room_assigned_entries": room_assigned_entries,
                "roomless_entries": roomless_entries,
                "coverage_rate": coverage_rate,
                "status": coverage_status,
            },
            "scatter_fit": scatter_data,
            "scatter_fit_total": len(scatter_data),
            "occupancy_heatmap": heatmap_matrix,
            "room_types": formatted_room_types,
            "blocks": formatted_blocks,
            "building_blocks": building_blocks,
            "gpu_cluster_load": gpu_load,
        }

    @classmethod
    async def get_faculty_analytics(
        cls, db: AsyncSession, version_id: Optional[int] = None, cadre: Optional[str] = None
    ) -> Dict[str, Any]:
        """Domain 2: Faculty Workload, AICTE Cadre Ceilings, Fatigue & Diurnal Curve."""
        vid = await cls._resolve_version_id(db, version_id)
        calendar_slot_ids = await cls._version_calendar_slot_ids(db, cls._tenant_id(db), vid)
        tenant_id = cls._tenant_id(db)
        version_entry_count = (
            (await db.scalar(select(func.count(TimetableEntry.id)).filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)) or 0)
            if vid is not None else 0
        )

        # 1. Fetch Faculty list
        fac_stmt = select(Faculty)
        if tenant_id is not None:
            fac_stmt = fac_stmt.filter(Faculty.institution_id == tenant_id)
        if cadre:
            fac_stmt = fac_stmt.filter(Faculty.cadre == cadre)
        fac_res = await db.execute(fac_stmt)
        faculty_list = fac_res.scalars().all()
        fac_map = {f.id: f for f in faculty_list}

        entries_stmt = (
            select(TimetableEntry)
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)
            .options(
                selectinload(TimetableEntry.time_slot),
                selectinload(TimetableEntry.subject),
                selectinload(TimetableEntry.section),
                selectinload(TimetableEntry.faculty_assignments),
            )
        )
        entries_res = await db.execute(entries_stmt)
        entries = entries_res.scalars().all()

        faculty_hours: Dict[int, int] = {}
        faculty_daily_hours = {}  # fac_id -> {day: hours}
        period_cadre_counts = {}  # period -> {Senior: X, Junior: Y}
        normalized_assignment_entries = 0
        legacy_assignment_entries = 0
        unassigned_teaching_entries = 0
        unassigned_teaching_rows: List[Dict[str, Any]] = []

        for e in entries:
            normalized_ids = [a.faculty_id for a in (e.faculty_assignments or []) if a.faculty_id]
            if normalized_ids:
                normalized_assignment_entries += 1
                f_ids = normalized_ids
            else:
                f_ids = e.faculty_ids or []
                if f_ids:
                    legacy_assignment_entries += 1
                elif e.entry_type == "L" and e.subject and getattr(e.subject, "lecture_faculty_id", None):
                    # Keep the lecture-only fallback for imported legacy rows;
                    # never infer lab/tutorial staff from the lecture teacher.
                    f_ids = [e.subject.lecture_faculty_id]
                    legacy_assignment_entries += 1
                elif e.entry_type in {"L", "T", "P"}:
                    unassigned_teaching_entries += 1
                    unassigned_teaching_rows.append({
                        "entry_id": int(e.id),
                        "section": e.section.name if e.section else f"Section {e.section_id}",
                        "subject": (e.subject.code if e.subject else e.raw_subject_text) or "Unmapped subject",
                        "entry_type": str(e.entry_type),
                        "day": e.time_slot.day if e.time_slot else None,
                        "period": int(e.time_slot.period) if e.time_slot and e.time_slot.period else None,
                    })
            # Duplicate JSON values or join rows must not inflate workload.
            f_ids = list(dict.fromkeys(f_ids))

            span = int(e.span_periods or 1)
            day = e.time_slot.day if e.time_slot else None
            period = e.time_slot.period if e.time_slot else None

            for raw_fid in f_ids:
                try:
                    fid = int(raw_fid)
                except (TypeError, ValueError):
                    continue
                if fid in fac_map:
                    f_id_int = int(fid)
                    faculty_hours[f_id_int] = faculty_hours.get(f_id_int, 0) + span

                    if fid not in faculty_daily_hours:
                        faculty_daily_hours[fid] = {}
                    if day is not None:
                        faculty_daily_hours[fid][day] = faculty_daily_hours[fid].get(day, 0) + span

                    desig = (fac_map[fid].designation or "").strip().lower()
                    cadre = (fac_map[fid].cadre or "").strip().lower()
                    is_senior = (
                        any(token in desig for token in ("dean", "head", "hod", "academic lead"))
                        or ("professor" in desig and "assistant" not in desig and "associate" not in desig)
                        or "senior professor" in cadre
                    )
                    c_group = "Senior Leadership" if is_senior else "Faculty / Lab Instructors"

                    if period:
                        if period not in period_cadre_counts:
                            period_cadre_counts[period] = {"Senior Leadership": 0, "Faculty / Lab Instructors": 0}
                        period_cadre_counts[period][c_group] += 1

        # AICTE Cadre Caps Grouped Bar
        cadre_hours: Dict[str, List[float]] = {
            "Professor": [],
            "Associate Professor": [],
            "Assistant Professor": [],
            "Adjunct / Contract": [],
            "Unclassified": [],
        }
        cadre_relief: Dict[str, List[float]] = {
            "Professor": [],
            "Associate Professor": [],
            "Assistant Professor": [],
            "Adjunct / Contract": [],
            "Unclassified": [],
        }
        cadre_faculty_counts: Dict[str, int] = {
            "Professor": 0,
            "Associate Professor": 0,
            "Assistant Professor": 0,
            "Adjunct / Contract": 0,
            "Unclassified": 0,
        }
        recorded_caps: Dict[str, List[float]] = {name: [] for name in cadre_hours}

        for f in faculty_list:
            hrs = float(faculty_hours.get(f.id, 0))
            rel = float(f.relief_hours or 0)
            designation = (f.designation or "").strip().lower()
            if f.is_external or (f.cadre and "contract" in f.cadre.lower()):
                cadre_key = "Adjunct / Contract"
            elif "associate" in designation:
                cadre_key = "Associate Professor"
            elif "assistant" in designation:
                cadre_key = "Assistant Professor"
            elif "professor" in designation:
                cadre_key = "Professor"
            else:
                cadre_key = "Unclassified"

            cadre_hours[cadre_key].append(hrs)
            cadre_relief[cadre_key].append(rel)
            cadre_faculty_counts[cadre_key] += 1
            if f.max_hours_per_week is not None:
                recorded_caps[cadre_key].append(float(f.max_hours_per_week))

        aicte_chart_data = []
        for cname in cadre_hours:
            h_list = cadre_hours[cname]
            r_list = cadre_relief[cname]
            f_count = cadre_faculty_counts[cname]
            avg_hrs = round(sum(h_list) / len(h_list), 1) if h_list and version_entry_count else None
            avg_rel = round(sum(r_list) / len(r_list), 1) if r_list else 0.0
            cap_values = recorded_caps[cname]
            recorded_cap = cap_values[0] if len(cap_values) == f_count and cap_values and len(set(cap_values)) == 1 else None
            aicte_chart_data.append({
                "cadre": cname,
                "assigned_hours": avg_hrs,
                "relief_hours": avg_rel,
                "aicte_cap": None,
                "recorded_max_hours_per_week": recorded_cap,
                "compliance_status": "NOT_EVALUATED_NO_APPROVED_POLICY",
                "total_effective": None,
                "faculty_count": f_count,
            })

        # Daily Fatigue Histogram (SC-02)
        fatigue_by_day = []
        day_stmt = select(TimeSlot.day).filter(TimeSlot.institution_id == tenant_id)
        if calendar_slot_ids is not None:
            day_stmt = day_stmt.filter(TimeSlot.id.in_(calendar_slot_ids))
        day_res = await db.execute(day_stmt.distinct().order_by(TimeSlot.day))
        days_order = [str(row[0]) for row in day_res.all()]
        for d in days_order:
            light, moderate, heavy, overload = 0, 0, 0, 0
            for fid, dmap in faculty_daily_hours.items():
                dh = dmap.get(d, 0)
                if dh == 0:
                    continue
                elif dh <= 2:
                    light += 1
                elif dh <= 4:
                    moderate += 1
                elif dh == 5:
                    heavy += 1
                else:
                    overload += 1

            fatigue_by_day.append({
                "day": d,
                "Observed 1-2h": light if version_entry_count else None,
                "Observed 3-4h": moderate if version_entry_count else None,
                "Observed exactly 5h": heavy if version_entry_count else None,
                "Observed over 5h": overload if version_entry_count else None,
                "fatigue_policy_status": "NOT_EVALUATED",
            })

        # Diurnal Teaching Curve (HC-11 Verification)
        diurnal_curve = []
        periods_stmt = select(TimeSlot.period).filter(TimeSlot.period.is_not(None), TimeSlot.institution_id == tenant_id)
        if calendar_slot_ids is not None:
            periods_stmt = periods_stmt.filter(TimeSlot.id.in_(calendar_slot_ids))
        periods_res = await db.execute(periods_stmt.distinct().order_by(TimeSlot.period))
        periods = [int(row[0]) for row in periods_res.all()]
        for p in periods:
            p_counts = period_cadre_counts.get(p, {"Senior Leadership": 0, "Faculty / Lab Instructors": 0})
            senior_val = p_counts.get("Senior Leadership", 0)
            junior_val = p_counts.get("Faculty / Lab Instructors", 0)
            diurnal_curve.append({
                "period": f"P{p}",
                "Senior Leadership": senior_val if version_entry_count else None,
                "Faculty / Instructors": junior_val if version_entry_count else None,
            })

        # Top 15 Faculty Leaderboard
        sorted_fac = sorted(faculty_list, key=lambda f: faculty_hours.get(f.id, 0), reverse=True)[:15]
        leaderboard = [
            {
                "id": f.id,
                "name": f.name,
                "designation": f.designation,
                "hours": faculty_hours.get(f.id, 0) if version_entry_count else None,
                "relief": f.relief_hours or 0,
                "max_cap": None,
                "recorded_max_hours_per_week": f.max_hours_per_week,
            }
            for f in sorted_fac
        ]

        # Radar 6-Axis Balance Score (Ground truth compliance)
        radar_scores: List[Dict[str, Any]] = []

        return {
            "aicte_cap_compliance": aicte_chart_data,
            "daily_fatigue_histogram": fatigue_by_day,
            "diurnal_teaching_curve": diurnal_curve,
            "top_faculty_leaderboard": leaderboard,
            "faculty_radar_scores": radar_scores,
            "faculty_radar_status": "NOT_EVALUATED_NO_APPROVED_TARGETS",
            "faculty_assignment_coverage": {
                "normalized_assignment_entries": normalized_assignment_entries,
                "legacy_assignment_entries": legacy_assignment_entries,
                "unassigned_teaching_entries": unassigned_teaching_entries,
                "unassigned_teaching_rows": unassigned_teaching_rows,
                "status": "MEASURED_WITH_UNASSIGNED_ENTRIES" if unassigned_teaching_entries else "MEASURED",
            },
        }

    @classmethod
    async def get_curriculum_analytics(
        cls, db: AsyncSession, version_id: Optional[int] = None, year: Optional[int] = None
    ) -> Dict[str, Any]:
        """Domain 3: Curriculum L-T-P Composition, Section Quotas (HC-12), and Institutional Locks."""
        vid = await cls._resolve_version_id(db, version_id)
        tenant_id = cls._tenant_id(db)
        version_entry_count = (
            (await db.scalar(select(func.count(TimetableEntry.id)).filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)) or 0)
            if vid is not None else 0
        )

        # 1. Fetch Subjects and compute L-T-P balance
        sub_stmt = select(Subject)
        if tenant_id is not None:
            sub_stmt = sub_stmt.filter(Subject.institution_id == tenant_id)
        sub_res = await db.execute(sub_stmt)
        subjects = sub_res.scalars().all()

        total_lecture_hrs = sum(s.lecture_hours or 0 for s in subjects)
        total_tutorial_hrs = sum(s.tutorial_hours or 0 for s in subjects)
        total_lab_hrs = sum(s.lab_hours or 0 for s in subjects)

        # Query live count of SL/EL, Minors, Library entries
        slel_cnt_res = await db.execute(
            select(func.sum(TimetableEntry.span_periods))
            .filter(
                TimetableEntry.timetable_version_id == vid,
                TimetableEntry.institution_id == tenant_id,
                TimetableEntry.entry_type == "SL_EL",
            )
        )
        slel_value = slel_cnt_res.scalar()
        slel_hrs = (slel_value or 0) if vid is not None and version_entry_count else None

        minors_cnt_res = await db.execute(
            select(func.sum(TimetableEntry.span_periods))
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id, TimetableEntry.entry_type == "M_H")
        )
        minors_value = minors_cnt_res.scalar()
        minors_hrs = (minors_value or 0) if vid is not None and version_entry_count else None

        lib_cnt_res = await db.execute(
            select(func.sum(TimetableEntry.span_periods))
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id, TimetableEntry.entry_type == "LIBRARY")
        )
        lib_value = lib_cnt_res.scalar()
        lib_hrs = (lib_value or 0) if vid is not None and version_entry_count else None

        ltp_treemap = [
            {"name": "Lecture Theory (L)", "size": total_lecture_hrs, "color": "#1E40AF"},
            {"name": "Practical Labs (P)", "size": total_lab_hrs, "color": "#7C3AED"},
            {"name": "Tutorials (T)", "size": total_tutorial_hrs, "color": "#059669"},
            {"name": "Self-Learning (SL/EL)", "size": slel_hrs, "color": "#D97706"},
            {"name": "Minors & Honors", "size": minors_hrs, "color": "#4F46E5"},
            {"name": "Library & Mentoring", "size": lib_hrs, "color": "#0891B2"},
        ]

        # 2. Section Weekly Quota Compliance Tracker (HC-12)
        sec_stmt = select(Section).filter(Section.is_active == True)
        if tenant_id is not None:
            sec_stmt = sec_stmt.filter(Section.institution_id == tenant_id)
        if year:
            sec_stmt = sec_stmt.filter(Section.year_level == year)
        sec_res = await db.execute(sec_stmt)
        sections = sec_res.scalars().all()

        entry_counts_res = await db.execute(
            select(TimetableEntry.section_id, func.sum(TimetableEntry.span_periods))
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)
            .group_by(TimetableEntry.section_id)
        )
        sec_hour_map = dict(entry_counts_res.all())

        quota_tracker = []
        for s in sections:
            actual = sec_hour_map.get(s.id, 0)
            quota_tracker.append({
                "section": s.name,
                "year_level": s.year_level,
                "actual_hours": actual if version_entry_count else None,
                "target_quota": None,
                "compliance": None,
                "compliance_status": "NOT_EVALUATED_NO_APPROVED_QUOTA",
            })

        # Project-specified lock descriptions are shown only as unapproved
        # definitions; no pass/fail result is claimed without policy evidence.
        protected_locks = [
            {
                "code": "HC-07",
                "name": "Lunch & Tea Break Block",
                "window": "Configured break & lunch intervals",
                "status": "NOT_EVALUATED",
                "satisfied": None,
                "definition_status": "PROPOSED_UNAPPROVED",
            },
            {
                "code": "HC-09",
                "name": "Minors & Honors Window",
                "window": "Wednesday & Thursday P7-P8",
                "status": "NOT_EVALUATED",
                "satisfied": None,
                "definition_status": "PROPOSED_UNAPPROVED",
            },
            {
                "code": "HC-10",
                "name": "4th Year SL/EL Protection",
                "window": "P1-P2 Monday-Saturday (12 single periods)",
                "status": "NOT_EVALUATED",
                "satisfied": None,
                "definition_status": "PROPOSED_UNAPPROVED",
            },
            {
                "code": "HC-14",
                "name": "2nd Year Mid-Week Library",
                "window": "Wednesday P3-P5 (1 slot/wk)",
                "status": "NOT_EVALUATED",
                "satisfied": None,
                "definition_status": "PROPOSED_UNAPPROVED",
            },
            {
                "code": "HC-15",
                "name": "Student Counselling & Mentoring",
                "window": "Wednesday Period 5",
                "status": "NOT_EVALUATED",
                "satisfied": None,
                "definition_status": "PROPOSED_UNAPPROVED",
            },
        ]

        # 4. Spaced Repetition Theory Day Spreading Distribution (SC-04)
        rep_res = await db.execute(
            select(TimetableEntry.section_id, TimetableEntry.subject_id, TimeSlot.day)
            .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id, TimeSlot.institution_id == tenant_id, TimetableEntry.subject_id.is_not(None))
        )
        days_by_section_subject: Dict[Tuple[int, int], set[str]] = {}
        for section_id, subject_id, day in rep_res.all():
            days_by_section_subject.setdefault((int(section_id), int(subject_id)), set()).add(str(day))
        patterns = {"Alternating (Mon-Wed-Fri)": 0, "Spaced (Tue-Thu-Sat)": 0, "Clustered (Consecutive Days)": 0}
        for d_set in days_by_section_subject.values():
            if len(d_set) <= 1:
                continue
            if d_set == {"MON", "WED", "FRI"}:
                patterns["Alternating (Mon-Wed-Fri)"] += 1
            elif d_set == {"TUE", "THU", "SAT"}:
                patterns["Spaced (Tue-Thu-Sat)"] += 1
            else:
                patterns["Clustered (Consecutive Days)"] += 1
        rep_total = sum(patterns.values())
        spaced_repetition = [
            {"pattern": "Alternating (Mon-Wed-Fri)", "count": patterns["Alternating (Mon-Wed-Fri)"], "percentage": round((patterns["Alternating (Mon-Wed-Fri)"] / rep_total) * 100, 1) if rep_total else None, "target": None},
            {"pattern": "Spaced (Tue-Thu-Sat)", "count": patterns["Spaced (Tue-Thu-Sat)"], "percentage": round((patterns["Spaced (Tue-Thu-Sat)"] / rep_total) * 100, 1) if rep_total else None, "target": None},
            {"pattern": "Other multi-day patterns", "count": patterns["Clustered (Consecutive Days)"], "percentage": round((patterns["Clustered (Consecutive Days)"] / rep_total) * 100, 1) if rep_total else None, "target": None},
        ]

        return {
            "ltp_composition": ltp_treemap,
            "ltp_source": "TENANT_MASTER_SUBJECT_DEMAND",
            "section_quota_tracker": quota_tracker,
            "protected_locks": protected_locks,
            "spaced_repetition": spaced_repetition,
        }

    @classmethod
    async def get_welfare_analytics(cls, db: AsyncSession, version_id: Optional[int] = None) -> Dict[str, Any]:
        """Domain 4: Student Diurnal Rhythm, Cognitive Load & Campus Transit."""
        vid = await cls._resolve_version_id(db, version_id)
        tenant_id = cls._tenant_id(db)
        calendar_slot_ids = await cls._version_calendar_slot_ids(db, tenant_id, vid)
        version_entry_count = (
            (await db.scalar(select(func.count(TimetableEntry.id)).filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id)) or 0)
            if vid is not None else 0
        )

        # 1. Diurnal Cognitive Flow Curve from live entries
        flow_res = await db.execute(
            select(TimeSlot.period, Room.room_type, TimetableEntry.entry_type,
                   TimetableEntry.raw_subject_text, TimetableEntry.span_periods)
            .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
            .outerjoin(Room, TimetableEntry.room_id == Room.id)
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id, TimeSlot.institution_id == tenant_id, TimeSlot.period.is_not(None))
            .order_by(TimeSlot.period)
        )
        flow_by_period: Dict[int, Dict[str, int]] = {}
        for period, room_type, entry_type, raw_text, span in flow_res.all():
            metrics = flow_by_period.setdefault(int(period), {"theory": 0, "lab": 0, "slel": 0, "total": 0})
            span_value = int(span or 1)
            metrics["total"] += span_value
            if str(room_type or "").lower() == "classroom":
                metrics["theory"] += span_value
            if str(room_type or "").lower() in {"computer_lab", "gpu_lab"}:
                metrics["lab"] += span_value
            if str(entry_type or "").upper() == "SL_EL":
                metrics["slel"] += span_value
        cognitive_flow = []
        for p, metrics in sorted(flow_by_period.items()):
            tot = metrics["total"]
            period_label = f"P{p}"
            cognitive_flow.append({
                "period": period_label,
                "core_theory": round((metrics["theory"] / tot) * 100, 1) if tot else None,
                "active_lab": round((metrics["lab"] / tot) * 100, 1) if tot else None,
                "sl_el_freshness": round((metrics["slel"] / tot) * 100, 1) if tot else None,
            })

        # 2. Observed idle periods using the selected tenant calendar and span.
        gap_stmt = (
            select(Section.year_level, Section.id, TimeSlot.day, TimeSlot.period, TimetableEntry.span_periods)
            .join(TimetableEntry, TimetableEntry.section_id == Section.id)
            .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id, Section.institution_id == tenant_id, TimeSlot.institution_id == tenant_id, TimeSlot.period.is_not(None))
        )
        gaps_res = await db.execute(gap_stmt)
        gaps_by_year = {2: 0, 3: 0, 4: 0}
        occupied_by_section_day: Dict[Tuple[int, str, str], set[int]] = {}
        for y, sec_id, day, start_period, span in gaps_res.all():
            if y in gaps_by_year and start_period is not None:
                key = (y, str(sec_id), str(day))
                occupied_by_section_day.setdefault(key, set()).update(
                    range(int(start_period), int(start_period) + int(span or 1))
                )
        calendar_days_result = await db.execute(
            select(TimeSlot.day, TimeSlot.period)
            .filter(TimeSlot.period.is_not(None), TimeSlot.is_blocked == False, TimeSlot.institution_id == tenant_id)
            .filter(TimeSlot.id.in_(calendar_slot_ids) if calendar_slot_ids is not None else True)
            .distinct()
        )
        available_by_day: Dict[str, set[int]] = {}
        for day, period in calendar_days_result.all():
            available_by_day.setdefault(str(day), set()).add(int(period))
        for (year_level, _section_id, day), occupied in occupied_by_section_day.items():
            if len(occupied) < 2:
                continue
            between = set(range(min(occupied), max(occupied) + 1))
            gaps_by_year[year_level] += len((between & available_by_day.get(day, set())) - occupied)

        total_gaps = sum(gaps_by_year.values()) if version_entry_count else None
        gaps_observed: Dict[int, Optional[int]] = dict(gaps_by_year) if version_entry_count else {2: None, 3: None, 4: None}
        idle_gaps = [
            {"cohort": "2nd Year", "reference_baseline": None, "observed_idle_gaps": gaps_observed[2], "comparison_status": "NO_APPROVED_BASELINE" if version_entry_count else "NO_SCHEDULE_DATA"},
            {"cohort": "3rd Year", "reference_baseline": None, "observed_idle_gaps": gaps_observed[3], "comparison_status": "NO_APPROVED_BASELINE" if version_entry_count else "NO_SCHEDULE_DATA"},
            {"cohort": "4th Year", "reference_baseline": None, "observed_idle_gaps": gaps_observed[4], "comparison_status": "NO_APPROVED_BASELINE" if version_entry_count else "NO_SCHEDULE_DATA"},
            {"cohort": "Total Idle Gaps", "reference_baseline": None, "observed_idle_gaps": total_gaps, "comparison_status": "NO_APPROVED_BASELINE" if version_entry_count else "NO_SCHEDULE_DATA"},
        ]

        # 3. Campus Transit Burden (SC-07) from live room transitions
        trans_res = await db.execute(
            select(Section.id, TimeSlot.day, TimeSlot.period, TimeSlot.start_time, TimeSlot.end_time, Room.block)
            .join(TimetableEntry, TimetableEntry.section_id == Section.id)
            .join(TimeSlot, TimetableEntry.time_slot_id == TimeSlot.id)
            .join(Room, TimetableEntry.room_id == Room.id)
            .filter(TimetableEntry.timetable_version_id == vid, TimetableEntry.institution_id == tenant_id, Section.institution_id == tenant_id, TimeSlot.institution_id == tenant_id, Room.institution_id == tenant_id, TimeSlot.period.is_not(None))
            .order_by(Section.id, TimeSlot.day, TimeSlot.period)
        )
        transitions = {}
        t_rows = trans_res.all()
        for i in range(len(t_rows) - 1):
            s1, d1, p1, start1, end1, b1 = t_rows[i]
            s2, d2, p2, start2, end2, b2 = t_rows[i+1]
            if s1 == s2 and d1 == d2 and p2 == p1 + 1 and end1 == start2 and b1 and b2 and b1 != b2:
                pair = f"{b1.split('/')[0].strip()} to {b2.split('/')[0].strip()}"
                transitions[pair] = transitions.get(pair, 0) + 1

        transit_burden = [
            {"transition": k, "frequency_weekly": v, "decoupled_by_lunch": None, "status": "OBSERVED_TRANSITIONS_ONLY"}
            for k, v in transitions.items()
        ]

        return {
            "cognitive_flow": cognitive_flow,
            "idle_gaps_comparison": idle_gaps,
            "campus_transit_burden": transit_burden,
        }

    @classmethod
    async def get_solver_analytics(cls, db: AsyncSession, version_id: Optional[int] = None) -> Dict[str, Any]:
        """Domain 5: Solver Convergence, Clash Reduction Trajectory & Multi-Agent Telemetry."""
        vid = await cls._resolve_version_id(db, version_id)
        tenant_id = cls._tenant_id(db)

        # 1. Revision Clash Trajectory from live database versions
        v_res = await db.execute(
            select(TimetableVersion.id, TimetableVersion.version_label, TimetableVersion.source, TimetableVersion.solver_run_id)
            .filter(TimetableVersion.institution_id == tenant_id)
            .order_by(TimetableVersion.id.asc())
        )
        versions = v_res.all()

        # Query clash counts per version
        clash_summary_res = await db.execute(
            select(
                ClashReport.timetable_version_id,
                ClashReport.clash_type,
                func.count(ClashReport.id),
            )
            .group_by(ClashReport.timetable_version_id, ClashReport.clash_type)
            .filter(ClashReport.institution_id == tenant_id)
        )
        clash_by_v: Dict[int, Dict[str, int]] = {}
        for row in clash_summary_res.all():
            v_id, clash_type, count = row
            clash_by_v.setdefault(v_id, {})[str(clash_type)] = int(count)

        revision_trajectory = []
        for v_id, v_label, v_source, solver_id in versions:
            c_info = clash_by_v.get(v_id)
            if c_info is None:
                room_clashes = faculty_clashes = total_clashes = None
                audit_status = "NOT_RECORDED"
            else:
                room_clashes = c_info.get("ROOM")
                faculty_clashes = c_info.get("FACULTY")
                total_clashes = sum(c_info.values())
                audit_status = "RECORDED_ROWS_UNVERIFIED_COMPLETENESS"
            revision_trajectory.append({
                "version": v_label,
                "room_clashes": room_clashes,
                "faculty_clashes": faculty_clashes,
                "total": total_clashes,
                "audit_status": audit_status,
            })

        # Keep the most relevant historical versions if more than 6 exist
        # Keep all versions; filtering to hard-coded labels hides evidence.

        # 2. 15 Hard + 12 Soft Constraint Compliance Radar for active version
        # Reuse the tenant-scoped grouped aggregate above instead of issuing a
        # second query for the selected version's rows.
        curr_clash_dict = clash_by_v.get(vid, {})
        constraint_radar = [
            {"constraint": rule_code, "name": name, "score": None,
             "violations": curr_clash_dict.get(clash_type), "type": "Hard",
             "status": "RECORDED_VIOLATIONS" if clash_type in curr_clash_dict else "NOT_EVALUATED"}
            for clash_type, rule_code, name in (
                ("ROOM", "HC-01", "Room Exclusivity"),
                ("FACULTY", "HC-02", "Faculty Exclusivity"),
                ("SECTION", "HC-03", "Section Exclusivity"),
            )
        ]
        constraint_radar.extend([
            {"constraint": code, "name": name, "type": kind, "score": None,
             "violations": None, "status": "NOT_EVALUATED"}
            for code, name, kind in (
                ("HC-08", "Lab Span and Lunch Guard", "Hard"),
                ("HC-11", "Leadership Morning Exclusion", "Hard"),
                ("HC-12", "Section Weekly Quotas", "Hard"),
                ("SC-01", "Faculty Workload Equity", "Soft"),
                ("SC-02", "Daily Faculty Fatigue", "Soft"),
                ("SC-04", "Theory Day Spreading", "Soft"),
                ("SC-06", "GPU Lab Suitability", "Soft"),
                ("SC-07", "Campus Block Locality", "Soft"),
                ("SC-11", "Student Compactness", "Soft"),
            )
        ])

        # SolverRun stores final run fields, not per-iteration objective/bound
        # samples. Resolve the run attached to this selected version only.
        selected_version_row = next((row for row in versions if row[0] == vid), None)
        solver_run_id = selected_version_row[3] if selected_version_row else None
        latest_run = None
        if solver_run_id is not None:
            sr_res = await db.execute(select(SolverRun).filter(
                SolverRun.id == solver_run_id, SolverRun.institution_id == tenant_id,
            ).limit(1))
            latest_run = sr_res.scalar_one_or_none()

        solver_run_events: List[Dict[str, Any]] = []
        if latest_run is not None:
            job_res = await db.execute(
                select(SolveJob).where(
                    SolveJob.institution_id == tenant_id,
                    SolveJob.solver_run_id == latest_run.id,
                ).order_by(SolveJob.created_at.desc()).limit(1)
            )
            job = job_res.scalar_one_or_none()
            if job is not None:
                event_res = await db.execute(
                    select(SolveJobEvent).where(
                        SolveJobEvent.institution_id == tenant_id,
                        SolveJobEvent.job_id == job.id,
                    ).order_by(SolveJobEvent.sequence.desc()).limit(100)
                )
                ordered_events = list(reversed(event_res.scalars().all()))
                solver_run_events = [{
                    "sequence": event.sequence,
                    "event_type": event.event_type,
                    "status": event.status,
                    "at": event.created_at.isoformat() if event.created_at else None,
                    "payload": event.payload or {},
                } for event in ordered_events]

        # AgentDecision/AgentRun are institution/session scoped and have no
        # version link or named-agent identity suitable for this chart.
        solver_convergence: List[Dict[str, Any]] = []
        for event in solver_run_events:
            payload = event.get("payload") or {}
            if (event.get("event_type") != "solver_progress"
                    or payload.get("metrics_source") != "CP_SAT_SOLUTION_CALLBACK"):
                continue

            def finite_number(value: Any) -> Optional[float]:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    return None
                number = float(value)
                return number if math.isfinite(number) else None

            elapsed = finite_number(payload.get("elapsed_seconds"))
            objective = finite_number(payload.get("objective_value"))
            bound = finite_number(payload.get("best_objective_bound"))
            gap = finite_number(payload.get("relative_gap"))
            if elapsed is None or (objective is None and bound is None):
                continue
            point: Dict[str, Any] = {"time_sec": elapsed}
            if objective is not None:
                point["integer_objective"] = objective
            if bound is not None:
                point["best_lp_bound"] = bound
            if gap is not None:
                point["relative_gap"] = gap
            solver_convergence.append(point)
        agent_decisions: List[Dict[str, Any]] = []

        return {
            "revision_trajectory": revision_trajectory,
            "constraint_radar": constraint_radar,
            "solver_convergence": solver_convergence,
            "solver_run_events": solver_run_events,
            "agent_decisions": agent_decisions,
            "solver_convergence_status": (
                "MEASURED_CP_SAT_INCUMBENT_BOUND_SAMPLES" if solver_convergence
                else "STATUS_EVENTS_ONLY_NO_ITERATION_METRICS" if solver_run_events
                else "NOT_RECORDED_PER_ITERATION"
            ),
            "agent_decisions_status": "NOT_VERSION_LINKED",
            "solver_run": ({
                "id": latest_run.id,
                "algorithm": latest_run.algorithm,
                "status": latest_run.status,
                "runtime_seconds": latest_run.runtime_seconds,
                "hard_violations": latest_run.hard_violations,
                "soft_violations": latest_run.soft_violations,
                "fitness_score": latest_run.fitness_score,
                "generation_count": latest_run.generation_count,
            } if latest_run else None),
        }
