import time
import hashlib
import hmac
import json
import secrets
import re
from typing import List, Dict, Any, Optional, Tuple, Set
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.models.agent import AgentSession, AgentEvent, AgentAction, AgentDecision
from app.models.faculty import Faculty
from app.models.subject import Subject
from app.models.section_subject import SectionSubject
from app.services.subject_competency import match_subject, normalize_subject
from app.models.timetable import TimetableEntry, TimetableVersion
from app.models.time_slot import TimeSlot
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.services.timetable_service import TimetableService
from app.services.tool_registry import ToolRegistry
from app.services import write_tools
from app.core.redis_cache import RedisCacheManager
from app.services.notification_gateway import get_notification_gateway, NotificationGatewayPort
try:
    from backend.solver.constraints import ConstraintRules
    from backend.solver.conflict_checker import ConflictChecker, faculty_identity_key
    from backend.solver.priority_substitute import PrioritySubstituteSelector
except ImportError:
    from solver.constraints import ConstraintRules
    from solver.conflict_checker import ConflictChecker, faculty_identity_key
    from solver.priority_substitute import PrioritySubstituteSelector


class SubstituteDispatcher:
    """
    Autonomous Substitute Faculty Dispatcher.
    Detects faculty unavailability, analyzes impacted sections and slots,
    evaluates substitute candidates against AICTE workload and daily fatigue constraints,
    dispatches interactive WhatsApp confirmation requests via NotificationGatewayPort,
    and executes safe, auditable substitute assignments with automatic candidate cascading.
    """

    _pending_requests: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def verify_waha_webhook_signature(body: bytes, signature: Optional[str], algorithm: Optional[str], secret: Optional[str]) -> bool:
        if not body or not signature or not secret or (algorithm or "").lower() != "sha512":
            return False
        expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha512).hexdigest()
        return hmac.compare_digest(expected, signature.strip().lower())

    @staticmethod
    def _phone_key(value: Optional[str]) -> str:
        digits = re.sub(r"\D", "", value or "")
        return f"91{digits}" if len(digits) == 10 else digits

    @staticmethod
    async def _resolve_substitute_conflict_calendar_slots(
        db: AsyncSession,
        *,
        institution_id: int,
        version_id: int,
        shift_code: str,
    ) -> List[TimeSlot]:
        """Resolve saved version slots with shift identity for shared-resource checks."""
        from app.services.version_calendar_scope import resolve_all_version_calendar_slots

        slots = await resolve_all_version_calendar_slots(
            db,
            institution_id=int(institution_id),
            version_id=int(version_id),
        )
        normalized_shift = str(shift_code or "REGULAR").strip().upper()
        if not any(str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper() == normalized_shift for slot in slots):
            raise ValueError(f"Version calendar does not contain shift {normalized_shift!r}")
        return slots

    @staticmethod
    def _shared_clock_conflicting_slot_ids(
        calendar_slots: List[TimeSlot],
        *,
        shift_code: str,
        day: str,
        period: int,
        span_periods: int = 1,
    ) -> List[int]:
        """Return every same-day slot overlapping the target shift's full span."""
        shift = str(shift_code or "").strip().upper()
        norm_day = str(day or "").strip().upper()[:3]
        span = max(1, int(span_periods))
        same_shift = [
            slot for slot in calendar_slots
            if str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper() == shift
            and str(slot.day or "").strip().upper()[:3] == norm_day
            and slot.period is not None
        ]
        by_period: Dict[int, TimeSlot] = {}
        for slot in same_shift:
            period_value = int(slot.period)
            if period_value in by_period:
                raise ValueError(f"Shift {shift} has an ambiguous {norm_day} P{period_value} interval")
            by_period[period_value] = slot
        target = [by_period.get(value) for value in range(int(period), int(period) + span)]
        if any(slot is None for slot in target):
            raise ValueError(f"Shift {shift} calendar cannot resolve the complete {norm_day} P{period} span")
        target_start = min(slot.start_time for slot in target if slot is not None)
        target_end = max(slot.end_time for slot in target if slot is not None)
        return sorted({
            int(slot.id) for slot in calendar_slots
            if str(slot.day or "").strip().upper()[:3] == norm_day
            and max(slot.start_time, target_start) < min(slot.end_time, target_end)
        })

    @staticmethod
    async def find_impacted_slots(
        db: AsyncSession,
        faculty_name: str,
        version_id: Optional[int] = None,
        target_day: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        resolved_v_id = await TimetableService._resolve_version_id(db, version_id)
        v_id: int = resolved_v_id if resolved_v_id is not None else 0
        tt_res = await TimetableService.get_version_timetable(db, version_id=v_id, section_name="ALL")
        all_entries = tt_res.get("entries", [])
        f_key = faculty_identity_key(faculty_name)

        impacted = []
        for e in all_entries:
            facs = e.get("faculty") or e.get("facultyNames") or []
            if isinstance(facs, str):
                fac_list = [f.strip() for f in facs.split(",") if f.strip()]
            else:
                fac_list = [str(f).strip() for f in facs if str(f).strip()]

            is_assigned = any(faculty_identity_key(f) == f_key for f in fac_list)
            if is_assigned:
                day = str(e.get("day", "")).upper()
                if not target_day or target_day.upper()[:3] == day[:3]:
                    impacted.append(dict(e))

        return impacted

    @staticmethod
    async def get_faculty_schedule_summary(
        db: AsyncSession,
        faculty_name: str,
        version_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Retrieves chronological teaching schedule, subjects taught, and assigned sections
        for a specific faculty member from the active timetable version.
        Enables one-click selection of scheduled classes for substitution.
        """
        resolved_v_id = await TimetableService._resolve_version_id(db, version_id)
        v_id: int = resolved_v_id if resolved_v_id is not None else 0
        tt_res = await TimetableService.get_version_timetable(db, version_id=v_id, section_name="ALL")
        all_entries = tt_res.get("entries", [])
        f_key = faculty_identity_key(faculty_name)

        day_order = {"MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6, "SUN": 7}
        matched_slots = []
        subjects_taught = set()
        sections_taught = set()

        for e in all_entries:
            facs = e.get("faculty") or e.get("facultyNames") or []
            if isinstance(facs, str):
                fac_list = [f.strip() for f in facs.split(",") if f.strip()]
            else:
                fac_list = [str(f).strip() for f in facs if str(f).strip()]

            if any(faculty_identity_key(f) == f_key for f in fac_list):
                day = str(e.get("day", "")).upper()[:3]
                period = int(e.get("period", 1))
                subj = str(e.get("subject") or e.get("subjectCode") or "General").strip()
                subj_name = str(e.get("subjectName") or subj).strip()
                sec = str(e.get("section") or e.get("sectionName") or "General").strip()
                room = str(e.get("room") or e.get("roomCode") or "Room").strip()
                time_w = str(e.get("time_window") or f"Period {period}")

                subjects_taught.add(subj)
                sections_taught.add(sec)

                matched_slots.append({
                    "entry_id": e.get("id"),
                    "day": day,
                    "period": period,
                    "subject": subj,
                    "subject_name": subj_name,
                    "section": sec,
                    "room": room,
                    "time_window": time_w,
                    "display_text": f"[{day} P{period}] {subj} — {sec} ({room})"
                })

        # Sort chronologically by day of week then period number
        matched_slots.sort(key=lambda s: (day_order.get(s["day"], 99), s["period"]))

        return {
            "faculty_name": faculty_name,
            "version_id": v_id,
            "total_slots": len(matched_slots),
            "subjects_taught": sorted(list(subjects_taught)),
            "sections_taught": sorted(list(sections_taught)),
            "slots": matched_slots
        }

    @staticmethod
    def rank_substitute_candidates(
        all_faculty: List[Dict[str, Any]],
        impacted_faculty_name: str,
        subject_name_or_code: Optional[str] = None,
        day: Optional[str] = None,
        target_period: Optional[int] = None,
        faculty_weekly_hours: Optional[Dict[str, int]] = None,
        faculty_daily_hours: Optional[Dict[Tuple[str, str], int]] = None,
        faculty_busy_slots: Optional[Set[Tuple[str, str, int]]] = None,
        faculty_taught_subjects: Optional[Dict[str, Set[str]]] = None,
        target_span: int = 1,
        faculty_busy_clock_intervals: Optional[Dict[str, List[Tuple[str, int, int]]]] = None,
        target_clock_interval: Optional[Tuple[int, int]] = None,
        academic_year_id: Optional[int] = None,
        shift_code: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Ranks substitute faculty candidates against workload and daily caps.
        """
        if faculty_weekly_hours is None:
            faculty_weekly_hours = {}
        if faculty_daily_hours is None:
            faculty_daily_hours = {}
        if faculty_busy_slots is None:
            faculty_busy_slots = set()
        if faculty_taught_subjects is None:
            faculty_taught_subjects = {}
        if faculty_busy_clock_intervals is None:
            faculty_busy_clock_intervals = {}

        f_key = faculty_identity_key(impacted_faculty_name)
        norm_day = day.upper() if day else None
        norm_subj = subject_name_or_code.strip().upper() if subject_name_or_code else ""

        candidates = []
        for member in all_faculty:
            cand_name = str(member.get("name") or "")
            cand_key = faculty_identity_key(cand_name)
            if not cand_key or cand_key == f_key:
                continue

            rank = str(member.get("designation") or "Assistant Professor")
            max_weekly = max(0, int(member["max_hours_per_week"] if member.get("max_hours_per_week") is not None else ConstraintRules.get_max_faculty_hours(rank)) - int(member.get("relief_hours") or 0))
            cur_weekly = faculty_weekly_hours.get(cand_key, 0)
            if cand_key not in faculty_weekly_hours:
                for k in (cand_name, cand_name.lower(), cand_name.replace("Dr.", "").strip().lower()):
                    if k in faculty_weekly_hours:
                        cur_weekly = faculty_weekly_hours[k]
                        break

            cur_daily = 0
            if norm_day:
                for k in (cand_key, cand_name, cand_name.lower(), cand_name.replace("Dr.", "").strip().lower()):
                    if (k, norm_day) in faculty_daily_hours:
                        cur_daily = faculty_daily_hours[(k, norm_day)]
                        break
                    if (k, norm_day.lower()) in faculty_daily_hours:
                        cur_daily = faculty_daily_hours[(k, norm_day.lower())]
                        break

            # Constraint Checks
            is_busy_at_slot = False
            if norm_day and target_period:
                if target_clock_interval is not None:
                    target_start, target_end = target_clock_interval
                    is_busy_at_slot = any(
                        busy_day == norm_day[:3]
                        and max(target_start, busy_start) < min(target_end, busy_end)
                        for busy_day, busy_start, busy_end in faculty_busy_clock_intervals.get(cand_key, [])
                    )
                else:
                    is_busy_at_slot = any((cand_key, norm_day, p) in faculty_busy_slots for p in range(target_period, target_period + target_span))

            has_weekly_capacity = (cur_weekly + target_span) <= max_weekly
            has_daily_capacity = (cur_daily + target_span) <= int(member["max_daily_classes"] if member.get("max_daily_classes") is not None else ConstraintRules.get_faculty_daily_cap())

            availability = member.get("availability") or {}
            from app.services.faculty_availability import faculty_slots_available
            is_available = not norm_day or not target_period or faculty_slots_available(
                availability,
                norm_day,
                range(target_period, target_period + target_span),
                academic_year_id=academic_year_id,
                shift_code=shift_code,
            )
            is_eligible = (not is_busy_at_slot) and has_weekly_capacity and has_daily_capacity and is_available

            # Suitability Scoring (0-100)
            score = 50.0
            if is_eligible:
                score += 20.0

            # Subject Match Boost
            taught = faculty_taught_subjects.get(cand_key, set())
            match_tier, matched_subjects = match_subject(norm_subj, taught)
            has_exact_subject = match_tier == "EXACT"
            if match_tier == "NONE":
                continue
            if match_tier == "RELATED":
                score += 10.0
            if has_exact_subject:
                score += 25.0

            # Workload Fairness (prefer faculty with lighter load)
            load_ratio = cur_weekly / max(max_weekly, 1)
            score += max(0.0, (1.0 - load_ratio) * 15.0)

            # Deductions
            if is_busy_at_slot:
                score -= 60.0
            if not has_weekly_capacity:
                score -= 30.0
            if not has_daily_capacity:
                score -= 20.0

            suitability_label = "RECOMMENDED" if (is_eligible and has_exact_subject) else ("ELIGIBLE" if is_eligible else "INELIGIBLE")

            rejection_reasons = []
            if not is_available:
                rejection_reasons.append("Outside recorded faculty availability")
            if is_busy_at_slot:
                rejection_reasons.append(f"Busy on {norm_day} P{target_period}")
            if not has_weekly_capacity:
                rejection_reasons.append(f"Exceeds weekly cap ({cur_weekly}/{max_weekly}h)")
            if not has_daily_capacity:
                rejection_reasons.append(f"Exceeds daily cap ({cur_daily}h)")

            candidates.append({
                "id": member.get("id"),
                "name": cand_name,
                "designation": rank,
                "current_weekly_hours": cur_weekly,
                "max_weekly_hours": max_weekly,
                "daily_hours_at_target_day": cur_daily,
                "teaches_subject": has_exact_subject,
                "match_tier": match_tier,
                "matched_subjects": matched_subjects,
                "competency_evidence": "Recorded course teaching assignment",
                "is_eligible": is_eligible,
                "suitability_score": round(max(0.0, min(100.0, score)), 1),
                "status": suitability_label,
                "rejection_reasons": rejection_reasons
            })

        # Rank candidates: eligible candidates first by suitability_score descending, then ineligible
        candidates.sort(
            key=lambda c: (
                not bool(c.get("is_eligible")),
                c.get("match_tier") != "EXACT",
                -float(c.get("suitability_score", 0.0) or 0.0),
                str(c.get("name") or ""),
            )
        )
        return candidates

    @staticmethod
    async def find_candidate_substitutes(
        db: AsyncSession,
        faculty_name: str,
        day: Optional[str] = None,
        period: Optional[int] = None,
        subject_code: Optional[str] = None,
        version_id: Optional[int] = None,
        shift_code: Optional[str] = None,
        section: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Finds and ranks candidate substitute instructors for an impacted slot or general schedule.
        Enforces:
        - HC-02: Zero double-booking at (day, period)
        - SC-01 / HC-11: Weekly AICTE rank workload caps (Prof 12h, Assoc 14h, Asst 16h)
        - SC-02: Daily teaching cap (max 5 classes/day)
        """
        resolved_v_id = await TimetableService._resolve_version_id(db, version_id)
        v_id: int = resolved_v_id if resolved_v_id is not None else 0
        start_time = time.time()
        tt_res = await TimetableService.get_version_timetable(db, version_id=v_id, section_name="ALL")
        all_entries = tt_res.get("entries", [])
        f_key = faculty_identity_key(faculty_name)

        from app.core.tenant_context import current_institution_id
        target_inst = db.info.get("institution_id") or current_institution_id()
        if type(target_inst) is not int or target_inst < 1:
            raise ValueError("Substitute matching requires an authenticated institution context")
        from app.services.version_calendar_scope import resolve_all_version_calendar_slots
        calendar_slots = await resolve_all_version_calendar_slots(
            db, institution_id=int(target_inst), version_id=int(v_id)
        ) if v_id else []
        academic_year_id = await db.scalar(
            select(TimetableVersion.academic_year_id).where(
                TimetableVersion.id == int(v_id),
                TimetableVersion.institution_id == int(target_inst),
            )
        ) if v_id else None
        slot_by_id = {int(slot.id): slot for slot in calendar_slots}
        slot_by_coordinate = {
            (
                str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper(),
                str(slot.day or "").strip().upper()[:3],
                int(slot.period),
            ): slot
            for slot in calendar_slots if slot.period is not None
        }
        available_shifts = {
            str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper()
            for slot in calendar_slots
        }
        selected_shift = str(shift_code or "").strip().upper() or None
        requested_section = normalize_subject(section) if section else None
        norm_day = day.upper()[:3] if day else None
        target_period = period if period is not None else None

        def entry_faculty_names(entry):
            values = entry.get("faculty") or entry.get("facultyNames") or []
            return values if isinstance(values, list) else str(values).split(",")

        target_entries = [
            entry for entry in all_entries
            if any(faculty_identity_key(name) == f_key for name in entry_faculty_names(entry))
            and (norm_day is None or str(entry.get("day") or "").strip().upper()[:3] == norm_day)
            and (target_period is None or int(entry.get("period", 0)) == target_period)
            and (requested_section is None or normalize_subject(entry.get("section")) == requested_section)
        ]

        target_entry_shifts = {
            str(getattr(slot_by_id.get(int(entry.get("time_slot_id") or -1)), "shift_code", None) or "REGULAR").strip().upper()
            for entry in target_entries
        }
        if selected_shift is None:
            if len(target_entry_shifts) == 1:
                selected_shift = next(iter(target_entry_shifts))
            elif len(available_shifts) == 1:
                selected_shift = next(iter(available_shifts))
            elif len(target_entry_shifts) > 1:
                raise ValueError("Substitute candidate request matches multiple shifts; provide section or shift_code.")
            elif len(available_shifts) > 1:
                raise ValueError("Substitute candidate lookup requires a section or shift_code for a multi-shift version.")
        if selected_shift and available_shifts and selected_shift not in available_shifts:
            raise ValueError(f"Substitute candidate shift {selected_shift!r} is not in the selected version calendar")
        if requested_section and target_entry_shifts and selected_shift not in target_entry_shifts:
            raise ValueError("Requested shift does not match the selected section's saved timetable shift")
        if selected_shift:
            target_entries = [
                entry for entry in target_entries
                if str(getattr(
                    slot_by_id.get(int(entry.get("time_slot_id") or -1)),
                    "shift_code",
                    None,
                ) or entry.get("shift_code") or "REGULAR").strip().upper() == selected_shift
            ]
            if requested_section and not target_entries:
                raise ValueError("No saved faculty assignment matches the requested section and shift")
        if len(available_shifts) > 1 and (norm_day is None or target_period is None):
            raise ValueError("Multi-shift substitute lookup requires day, period, and a section or shift_code")

        target_clock_interval: Optional[Tuple[int, int]] = None
        target_span = max((max(1, int(entry.get("span_periods") or entry.get("span") or 1)) for entry in target_entries), default=1)
        if selected_shift and norm_day and target_period:
            target_slots = [
                slot_by_coordinate.get((selected_shift, norm_day, p))
                for p in range(int(target_period), int(target_period) + target_span)
            ]
            if any(slot is None for slot in target_slots):
                raise ValueError("Selected shift calendar cannot resolve the requested period span")
            start_slot = min(slot.start_time for slot in target_slots if slot is not None)
            end_slot = max(slot.end_time for slot in target_slots if slot is not None)
            target_clock_interval = (
                start_slot.hour * 60 + start_slot.minute,
                end_slot.hour * 60 + end_slot.minute,
            )

        # 1. Compute current workload metrics across all faculty
        faculty_weekly_hours: Dict[str, int] = {}
        faculty_daily_hours: Dict[Tuple[str, str], int] = {}
        faculty_busy_slots: Set[Tuple[str, str, int]] = set()
        faculty_busy_clock_intervals: Dict[str, List[Tuple[str, int, int]]] = {}
        faculty_taught_subjects: Dict[str, Set[str]] = {}

        for e in all_entries:
            d = str(e.get("day", "")).upper()
            p = int(e.get("period", 1))
            span = max(1, int(e.get("span_periods") or e.get("span") or 1))
            occupied_periods = range(p, p + span)
            subj = str(e.get("subject") or e.get("subjectCode") or "").strip().upper()
            facs = e.get("faculty") or e.get("facultyNames") or []
            if isinstance(facs, str):
                fac_list = [f.strip() for f in facs.split(",") if f.strip()]
            else:
                fac_list = [str(f).strip() for f in facs if str(f).strip()]

            for fac in fac_list:
                k = faculty_identity_key(fac)
                if not k:
                    continue
                for occupied_period in occupied_periods:
                    if (k, d, occupied_period) not in faculty_busy_slots:
                        faculty_weekly_hours[k] = faculty_weekly_hours.get(k, 0) + 1
                        faculty_daily_hours[(k, d)] = faculty_daily_hours.get((k, d), 0) + 1
                    faculty_busy_slots.add((k, d, occupied_period))
                slot_id = e.get("time_slot_id")
                saved_slot = None
                if slot_id is not None:
                    try:
                        saved_slot = slot_by_id.get(int(slot_id))
                    except (TypeError, ValueError):
                        saved_slot = None
                if saved_slot is not None:
                    entry_shift = str(getattr(saved_slot, "shift_code", None) or "REGULAR").strip().upper()
                    occupied_slots = [
                        slot_by_coordinate.get((entry_shift, d[:3], occupied_period))
                        for occupied_period in range(p, p + span)
                    ]
                    if any(slot is None for slot in occupied_slots):
                        raise ValueError("Saved timetable entry span cannot be resolved in its shift calendar")
                    busy_start = min(slot.start_time for slot in occupied_slots if slot is not None)
                    busy_end = max(slot.end_time for slot in occupied_slots if slot is not None)
                    faculty_busy_clock_intervals.setdefault(k, []).append((
                        d[:3],
                        busy_start.hour * 60 + busy_start.minute,
                        busy_end.hour * 60 + busy_end.minute,
                    ))
                elif len(available_shifts) > 1:
                    raise ValueError("Multi-shift timetable entry is missing its saved shift slot identity")
                if subj:
                    faculty_taught_subjects.setdefault(k, set()).add(subj)

        # 2. Get all faculty from database
        all_faculty = await ToolRegistry.get_faculty(db)
        norm_subj = subject_code.strip().upper() if subject_code else ""

        if not norm_subj:
            for e in all_entries:
                names = e.get("faculty") or e.get("facultyNames") or []
                names = names if isinstance(names, list) else str(names).split(",")
                if any(faculty_identity_key(f) == f_key for f in names) and (not norm_day or str(e.get("day", "")).upper()[:3] == norm_day[:3]) and (not target_period or int(e.get("period", 0)) == target_period):
                    norm_subj = str(e.get("subjectCode") or e.get("subject") or "")
                    break

        # Canonical titles and aliases reconcile code/title requests and mixed lab labels.
        subjects = (await db.execute(select(Subject).where(Subject.institution_id == target_inst))).scalars().all()
        aliases: Dict[str, str] = {}
        for sub in subjects:
            title_aliases = getattr(sub, "title_aliases", None)
            alias_list = [str(sub.code), str(sub.full_name)]
            if isinstance(title_aliases, (list, tuple, set)):
                alias_list.extend(str(a) for a in title_aliases if a)
            for alias in alias_list:
                aliases[normalize_subject(alias)] = str(sub.full_name)
        norm_subj = aliases.get(normalize_subject(norm_subj), norm_subj)
        for key, taught in faculty_taught_subjects.items():
            faculty_taught_subjects[key] = {aliases.get(normalize_subject(t), t) for t in taught}
        faculty_by_id = {int(f["id"]): f for f in all_faculty}
        curriculum = (await db.execute(select(SectionSubject).where(SectionSubject.institution_id == target_inst))).scalars().all()
        titles = {s.id: str(s.full_name) for s in subjects}
        for row in curriculum:
            co_ids = getattr(row, "lab_co_faculty_ids", None)
            co_ids_list = [c for c in co_ids if c is not None] if isinstance(co_ids, (list, tuple, set)) else []
            ids = [row.lecture_faculty_id, row.tutorial_faculty_id, row.lab_lead_faculty_id] + co_ids_list
            for fid in ids:
                member = faculty_by_id.get(int(fid)) if fid else None
                if member and row.subject_id in titles:
                    faculty_taught_subjects.setdefault(faculty_identity_key(member["name"]), set()).add(titles[row.subject_id])

        from app.services.studio_qualifications import read_qualifications
        approvals = await read_qualifications(db)
        approved_ids = {r["faculty_id"] for r in approvals
                        if normalize_subject(aliases.get(normalize_subject(r["subject"]), r["subject"])) == normalize_subject(norm_subj)}
        for fid in approved_ids:
            if fid in faculty_by_id:
                faculty_taught_subjects.setdefault(faculty_identity_key(faculty_by_id[fid]["name"]), set()).add(norm_subj)

        candidates = SubstituteDispatcher.rank_substitute_candidates(
            all_faculty=all_faculty,
            impacted_faculty_name=faculty_name,
            subject_name_or_code=norm_subj,
            day=norm_day,
            target_period=target_period,
            faculty_weekly_hours=faculty_weekly_hours,
            faculty_daily_hours=faculty_daily_hours,
            faculty_busy_slots=faculty_busy_slots,
            faculty_taught_subjects=faculty_taught_subjects,
            target_span=target_span,
            faculty_busy_clock_intervals=faculty_busy_clock_intervals,
            target_clock_interval=target_clock_interval,
            academic_year_id=int(academic_year_id) if academic_year_id is not None else None,
            shift_code=selected_shift,
        )

        target_entry_ids = {e.get("id") for e in all_entries if
            str(e.get("day", "")).upper()[:3] == str(norm_day)[:3] and int(e.get("period", 0)) == target_period
            and (selected_shift is None or str(getattr(slot_by_id.get(int(e.get("time_slot_id") or -1)), "shift_code", None) or "REGULAR").strip().upper() == selected_shift)
            and (requested_section is None or normalize_subject(e.get("section")) == requested_section)
            and any(faculty_identity_key(f) == f_key for f in entry_faculty_names(e))}
        rejected_ids = {r.get("substitute_faculty_id") for r in SubstituteDispatcher._pending_requests.values()
                        if r.get("institution_id") == target_inst
                        and r.get("entry_id") in target_entry_ids and r.get("status") == "REJECTED"
                        and time.time() - float(r.get("created_at", 0)) < 86400}
        for candidate in candidates:
            if candidate["id"] in rejected_ids:
                candidate["is_eligible"] = False
                candidate["status"] = "INELIGIBLE"
                candidate["rejection_reasons"].append("Declined the current coverage request")

        affected_sections = {e.get("section") for e in all_entries if e.get("id") in target_entry_ids}
        familiar = set()
        for entry in all_entries:
            if entry.get("section") not in affected_sections:
                continue
            names = entry.get("facultyNames") or entry.get("faculty") or []
            familiar.update(faculty_identity_key(name) for name in (names if isinstance(names, list) else str(names).split(",")))
        for candidate in candidates:
            candidate["knows_class"] = faculty_identity_key(candidate["name"]) in familiar
            if candidate["id"] in approved_ids:
                candidate["competency_evidence"] = "Coordinator-approved for this course"
        candidates.sort(
            key=lambda c: (
                not bool(c.get("is_eligible")),
                c.get("match_tier") != "EXACT",
                not bool(c.get("knows_class")),
                -float(c.get("suitability_score", 0.0) or 0.0),
                str(c.get("name") or ""),
            )
        )

        blocked_candidates = [c for c in candidates if not c["is_eligible"]]
        eligible = [c for c in candidates if c["is_eligible"]]
        best_tier = "EXACT" if any(c["match_tier"] == "EXACT" for c in eligible) else "RELATED"
        fallback_candidates = [c for c in eligible if c["match_tier"] != best_tier]
        candidates = [c for c in eligible if c["match_tier"] == best_tier]

        # --- Laya System 1: Contextual Final Candidate Selection (Laya_System1 §3) ---
        # Mathematical pre-filtering above produces a ranked list; Laya selects the
        # optimal winner from the top 4 using subject familiarity and fatigue reasoning (~33ms).
        laya_selection: Optional[Dict[str, Any]] = None
        try:
            from app.services.laya_service import laya_engine
            if laya_engine.is_available and candidates:
                eligible_top4 = [c for c in candidates if c.get("is_eligible")][:4]
                if eligible_top4:
                    laya_result = laya_engine.select_best_substitute(
                        absent_faculty=faculty_name,
                        subject_name=norm_subj or subject_code or "Unknown Subject",
                        candidates=eligible_top4,
                    )
                    if laya_result.get("selected_faculty_id"):
                        laya_selection = laya_result
        except Exception as _laya_exc:
            import logging as _log
            _log.getLogger(__name__).warning(
                "[SubstituteDispatcher] Laya candidate selection skipped: %s", _laya_exc
            )

        # Identify impacted timetable entry for absent faculty at target slot
        impacted_slot = None
        for e in all_entries:
            d = str(e.get("day", "")).upper()[:3]
            p = int(e.get("period", 1))
            facs = e.get("faculty") or e.get("facultyNames") or []
            if isinstance(facs, str):
                fac_list = [f.strip() for f in facs.split(",") if f.strip()]
            else:
                fac_list = [str(f).strip() for f in facs if str(f).strip()]
            if any(faculty_identity_key(f) == f_key for f in fac_list):
                if norm_day and d == norm_day[:3] and target_period and p == target_period:
                    impacted_slot = e
                    break
                elif not norm_day and not target_period and not impacted_slot:
                    impacted_slot = e

        elapsed_ms = int((time.time() - start_time) * 1000)
        return {
            "absent_faculty": faculty_name,
            "target_day": norm_day,
            "target_period": target_period,
            "subject": norm_subj,
            "impacted_slot": impacted_slot,
            "total_candidates": len(candidates),
            "recommendation_tier": best_tier if candidates else "NONE",
            "blocked_candidates": blocked_candidates,
            "related_fallback_candidates": fallback_candidates,
            "faculty_evaluated": len(all_faculty),
            "eligible_candidates_count": sum(1 for c in candidates if c.get("is_eligible")),
            "candidates": candidates,
            "laya_selection": laya_selection,
            "execution_time_ms": elapsed_ms
        }

    @staticmethod
    async def dispatch_substitute(
        db: AsyncSession,
        session_id: int,
        entry_id: int,
        substitute_faculty_id: int,
        original_faculty_name: Optional[str] = None,
        reason: str = "Faculty medical / emergency leave",
        expected_version_id: Optional[int] = None,
        expected_version_token: Optional[int] = None,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """
        Executes safe, auditable substitute dispatching for a specific timetable entry.
        Validates non-clash before committing and logs complete audit trace in Agent tables.
        """
        start_time = time.time()

        from app.core.tenant_context import current_institution_id
        institution_id = current_institution_id()
        if type(institution_id) is not int or institution_id < 1:
            raise ValueError("Substitute dispatch requires the authenticated institution's timetable entry")
        # Take the version-wide lock before locking the entry row. All schedule
        # mutations use this order so a repair cannot deadlock with substitution.
        version_id = (await db.execute(
            select(TimetableEntry.timetable_version_id).where(
                TimetableEntry.id == entry_id,
                TimetableEntry.institution_id == institution_id,
            )
        )).scalar_one_or_none()
        if version_id is None:
            raise ValueError(f"Timetable entry ID {entry_id} not found")
        from app.services.advisory_lock_manager import AdvisoryLockManager
        await AdvisoryLockManager.acquire_version_lock_now(db, version_id)

        # 1. Fetch target entry with eager relationships
        stmt = (
            select(TimetableEntry)
            .options(
                selectinload(TimetableEntry.time_slot),
                selectinload(TimetableEntry.room),
                selectinload(TimetableEntry.subject),
                selectinload(TimetableEntry.section),
                selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
            )
            .where(
                TimetableEntry.id == entry_id,
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == version_id,
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Timetable entry ID {entry_id} not found")
        from app.services.session_compatibility_bridge import assert_legacy_mutation_supported
        await assert_legacy_mutation_supported(db, int(entry.timetable_version_id))
        if expected_version_id is not None and entry.timetable_version_id != expected_version_id:
            raise ValueError("The timetable version changed after this offer was sent. Request a new substitution offer.")
        if expected_version_token is None:
            raise ValueError("Substitute dispatch requires the exact source entry version token.")
        if type(expected_version_token) is not int or entry.version_token != expected_version_token:
            raise ValueError("This timetable entry changed after the offer was sent. Request a new substitution offer.")

        # 2. Fetch substitute faculty
        sub_res = await db.execute(select(Faculty).where(
            Faculty.institution_id == institution_id,
            Faculty.id == substitute_faculty_id,
        ))
        substitute = sub_res.scalar_one_or_none()
        if not substitute:
            raise ValueError(f"Substitute faculty ID {substitute_faculty_id} not found")

        eligibility = await SubstituteDispatcher.find_candidate_substitutes(
            db, original_faculty_name or "Unknown Faculty", entry.time_slot.day,
            entry.time_slot.period, entry.subject.code if entry.subject else entry.raw_subject_text,
            entry.timetable_version_id,
        )
        if not any(c["id"] == substitute_faculty_id for c in eligibility["candidates"]):
            raise ValueError("Substitute is no longer eligible in the best available subject competency tier")

        # 3. Pre-validation: ensure substitute has no double-booking at that time slot in the SAME timetable version
        slot_id = entry.time_slot_id
        target_periods = range(entry.time_slot.period, entry.time_slot.period + max(1, entry.span_periods or 1))
        target_shift = str(getattr(entry.time_slot, "shift_code", None) or "REGULAR").strip().upper()
        scoped_slots = await SubstituteDispatcher._resolve_substitute_conflict_calendar_slots(
            db,
            institution_id=int(entry.institution_id),
            version_id=int(entry.timetable_version_id),
            shift_code=target_shift,
        )
        conflicting_slot_ids = SubstituteDispatcher._shared_clock_conflicting_slot_ids(
            scoped_slots,
            shift_code=target_shift,
            day=entry.time_slot.day,
            period=int(entry.time_slot.period),
            span_periods=len(target_periods),
        )
        check_stmt = (
            select(TimetableEntry)
            .join(TimetableEntryFaculty, TimetableEntry.id == TimetableEntryFaculty.timetable_entry_id)
            .where(
                TimetableEntry.timetable_version_id == entry.timetable_version_id,
                TimetableEntry.time_slot_id.in_(conflicting_slot_ids or [-1]),
                TimetableEntryFaculty.faculty_id == substitute_faculty_id,
                TimetableEntry.id != entry_id
            )
        )
        clash_res = await db.execute(check_stmt)
        if clash_res.scalars().first():
            raise ValueError(f"Cannot dispatch: Substitute {substitute.name} has a conflicting class in this time slot.")

        # 4. Save pre-dispatch snapshot
        tt_res = await TimetableService.get_version_timetable(db, version_id=entry.timetable_version_id, section_name="ALL")
        all_entries = tt_res.get("entries", [])
        before_report = ConflictChecker().detect(all_entries)
        from app.services.write_tools import _validate_repair_acceptance
        try:
            await _validate_repair_acceptance(db, int(entry.timetable_version_id), all_entries)
        except Exception as exc:
            await db.rollback()
            raise ValueError(f"Substitute dispatch rejected: source timetable is not independently acceptable: {exc}") from exc
        await ToolRegistry.save_schedule_snapshot(
            db, session_id, all_entries, label="pre_substitution",
            version_id=entry.timetable_version_id, commit=False
        )

        # Determine the name of the original/replaced faculty
        old_text = original_faculty_name
        if not old_text:
            orig_facs = (
                await db.execute(
                    select(Faculty)
                    .join(TimetableEntryFaculty, Faculty.id == TimetableEntryFaculty.faculty_id)
                    .where(TimetableEntryFaculty.timetable_entry_id == entry_id)
                )
            ).scalars().all()
            if orig_facs:
                old_text = ", ".join(f.name for f in orig_facs)
            else:
                old_text = "assigned faculty"

        # 5. Execute reassignment
        # Target and delete only the specific absent faculty to preserve lab co-instructors
        target_key = faculty_identity_key(original_faculty_name) if original_faculty_name else None
        original_assoc = next((
            assoc for assoc in entry.faculty_assignments
            if target_key and assoc.faculty and faculty_identity_key(assoc.faculty.name) == target_key
        ), None)
        if original_faculty_name and original_assoc is None:
            await db.rollback()
            raise ValueError("The selected absent faculty is not assigned to this timetable entry.")
        if original_assoc is None:
            if len(entry.faculty_assignments) != 1:
                await db.rollback()
                raise ValueError("Specify the absent faculty member for a co-taught timetable entry.")
            original_assoc = entry.faculty_assignments[0]
        old_text = original_assoc.faculty.name if original_assoc.faculty else (original_faculty_name or "assigned faculty")
        original_role = original_assoc.role_type
        await db.delete(original_assoc)
        new_assoc = TimetableEntryFaculty(
            timetable_entry_id=entry_id, faculty_id=substitute_faculty_id,
            role_type=original_role
        )
        db.add(new_assoc)

        # Update JSON faculty_ids array to stay in sync with TimetableEntryFaculty
        current_fids = list(entry.faculty_ids) if isinstance(entry.faculty_ids, list) else []
        current_fids = [fid for fid in current_fids if fid != original_assoc.faculty_id]
        if substitute_faculty_id not in current_fids:
            current_fids.append(substitute_faculty_id)
        entry.faculty_ids = current_fids
        entry.version_token = (entry.version_token or 0) + 1
        await db.flush()

        # 6. Post-verification: ConflictChecker audit
        verify_res = await TimetableService.get_version_timetable(db, version_id=entry.timetable_version_id, section_name="ALL", bypass_cache=True)
        checker = ConflictChecker()
        report = checker.detect(verify_res.get("entries", []))

        try:
            await _validate_repair_acceptance(
                db, int(entry.timetable_version_id), verify_res.get("entries", [])
            )
        except Exception as exc:
            await db.rollback()
            raise ValueError(f"Dispatch aborted because full independent acceptance failed: {exc}") from exc

        # 7. Persist Agent Event & Decision
        # Ensure session exists to avoid FK constraint failure
        sess_check = (await db.execute(select(AgentSession.id).where(
            AgentSession.institution_id == institution_id,
            AgentSession.id == session_id,
        ))).scalar_one_or_none()
        if not sess_check:
            fallback_sess = AgentSession(institution_id=institution_id, goal="Substitute Faculty Dispatch", status="active")
            db.add(fallback_sess)
            await db.flush()
            session_id = fallback_sess.id

        summary = f"Substitute Dispatch: Assigned {substitute.name} in place of {old_text} for Entry #{entry_id} ({reason})."
        event = AgentEvent(
            institution_id=institution_id,
            session_id=session_id,
            event_type="SUBSTITUTE_DISPATCHED",
            source="substitute_dispatcher",
            severity="low",
            summary=summary,
            payload={
                "entry_id": entry_id,
                "original_faculty": old_text,
                "substitute_faculty_id": substitute.id,
                "substitute_faculty_name": substitute.name,
                "reason": reason
            }
        )
        db.add(event)

        decision = AgentDecision(
            institution_id=institution_id,
            session_id=session_id,
            decision_type="SUBSTITUTE_DISPATCH",
            reason_code="FACULTY_UNAVAILABLE",
            selected_option=f"assign_{substitute.name}",
            risk_level="low",
            rationale=summary,
            payload={"entry_id": entry_id, "substitute_name": substitute.name}
        )
        db.add(decision)
        from app.models.notification import TimetableChangeSet
        change_set = TimetableChangeSet(
            institution_id=institution_id,
            version_id=int(entry.timetable_version_id),
            trigger_source="substitute_dispatch",
            before_entries=all_entries,
            after_entries=verify_res.get("entries", []),
            status="PENDING",
        )
        db.add(change_set)
        await db.flush()
        change_set_id = int(change_set.id)
        cache_warnings = []
        if commit:
            await db.commit()
            try:
                await RedisCacheManager.invalidate_version_cache(entry.timetable_version_id, institution_id=institution_id)
            except Exception:
                cache_warnings.append("Substitution committed; cache invalidation failed and needs retry.")

        elapsed_ms = int((time.time() - start_time) * 1000)
        return {
            "status": "DISPATCHED",
            "entry_id": entry_id,
            "original_faculty": old_text,
            "substitute_faculty_id": substitute.id,
            "substitute_faculty_name": substitute.name,
            "summary": summary,
            "total_hard_violations_after": report.total_hard_violations,
            "execution_time_ms": elapsed_ms,
            "change_set_id": change_set_id,
            "notification_status": "PENDING",
            "warnings": cache_warnings,
            "commit_deferred": not commit,
        }

    @classmethod
    async def request_substitute_via_whatsapp(
        cls,
        db: AsyncSession,
        session_id: int,
        entry_id: int,
        substitute_faculty_id: Optional[int] = None,
        phone_number: Optional[str] = None,
        original_faculty_name: Optional[str] = None,
        reason: str = "Faculty medical / emergency leave",
        idempotency_key: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Dispatches an interactive WhatsApp confirmation request to a candidate substitute instructor
        via NotificationGatewayPort. Preserves a fallback queue of qualified substitutes for automatic
        cascading if declined.
        """
        from app.core.tenant_context import current_institution_id
        institution_id = db.info.get("institution_id") or current_institution_id()
        if type(institution_id) is not int or institution_id < 1:
            raise ValueError("A verified institution is required to create a substitute offer.")
        db.info["institution_id"] = institution_id
        # Serialize offer creation with timetable mutations and reload the
        # source entry under the authenticated tenant before capturing OCC.
        version_id = (await db.execute(select(TimetableEntry.timetable_version_id).where(
            TimetableEntry.id == entry_id,
            TimetableEntry.institution_id == institution_id,
        ))).scalar_one_or_none()
        if version_id is None:
            raise ValueError(f"Timetable entry ID {entry_id} not found")
        from app.services.advisory_lock_manager import AdvisoryLockManager
        await AdvisoryLockManager.acquire_version_lock_now(db, version_id)

        # 1. Fetch entry to be substituted with eager relationships
        stmt = (
            select(TimetableEntry)
            .options(
                selectinload(TimetableEntry.time_slot),
                selectinload(TimetableEntry.room),
                selectinload(TimetableEntry.subject),
                selectinload(TimetableEntry.section),
                selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
            )
            .where(
                TimetableEntry.id == entry_id,
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == version_id,
            )
            .with_for_update()
        )
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            raise ValueError(f"Timetable entry ID {entry_id} not found")

        # Extract slot metadata
        slot_day = entry.time_slot.day if entry.time_slot else "MON"
        slot_period = entry.time_slot.period if entry.time_slot else 1
        room_name = entry.room.code if entry.room else (entry.raw_room_text or "N/A")
        subj_code = entry.subject.code if entry.subject else (entry.raw_subject_text or "N/A")
        sec_name = entry.section.name if entry.section else "N/A"

        slot_info = {
            "entry_id": entry_id,
            "day": slot_day,
            "period": slot_period,
            "subject": subj_code,
            "section": sec_name,
            "room": room_name,
            "version_id": entry.timetable_version_id
        }

        # 2. Determine primary candidate and fallback queue
        candidate_queue: List[Dict[str, Any]] = []
        if substitute_faculty_id is None:
            # Query candidate ranking
            cand_res = await cls.find_candidate_substitutes(
                db=db,
                faculty_name=original_faculty_name or "Unknown Faculty",
                day=slot_day,
                period=slot_period,
                subject_code=subj_code,
                version_id=entry.timetable_version_id
            )
            eligible_cands = [c for c in cand_res.get("candidates", []) if c.get("is_eligible") and c.get("id")]
            if not eligible_cands:
                raise ValueError(f"No eligible substitute candidates available for Entry #{entry_id} on {slot_day} P{slot_period}")
            top_cand = eligible_cands[0]
            substitute_faculty_id = int(top_cand["id"])
            candidate_queue = eligible_cands[1:]
        else:
            # Find remaining eligible candidates for fallback queue
            cand_res = await cls.find_candidate_substitutes(
                db=db,
                faculty_name=original_faculty_name or "Unknown Faculty",
                day=slot_day,
                period=slot_period,
                subject_code=subj_code,
                version_id=entry.timetable_version_id
            )
            candidate_queue = [
                c for c in cand_res.get("candidates", [])
                if c.get("is_eligible") and c.get("id") and int(c["id"]) != substitute_faculty_id
            ]

        # Fetch substitute entity
        sub_res = await db.execute(select(Faculty).where(
            Faculty.institution_id == institution_id,
            Faculty.id == substitute_faculty_id,
        ))
        substitute = sub_res.scalar_one_or_none()
        if not substitute:
            raise ValueError(f"Substitute faculty ID {substitute_faculty_id} not found")

        # Only a phone stored on the faculty record is a verified recipient.
        # A caller-supplied number can confirm that record, but cannot replace it.
        registered_phone = str(substitute.phone or "").strip()
        if not registered_phone or not 10 <= len(re.sub(r"\D", "", registered_phone)) <= 15:
            raise ValueError("No verified registered phone number for this faculty")
        target_phone = registered_phone
        if phone_number and not hmac.compare_digest(
            cls._phone_key(phone_number), cls._phone_key(registered_phone)
        ):
            raise ValueError("The recipient number must match the substitute faculty member's registered phone")

        if not any(int(c["id"]) == substitute_faculty_id and c.get("is_eligible") for c in cand_res.get("candidates", [])):
            raise ValueError("Selected faculty is not eligible in the best available subject competency tier")

        # 3. Create durable offer/outbox and audit intent before provider I/O.
        sess_check = (await db.execute(select(AgentSession.id).where(
            AgentSession.institution_id == institution_id,
            AgentSession.id == session_id,
        ))).scalar_one_or_none()
        if not sess_check:
            fallback_sess = AgentSession(institution_id=institution_id, goal="WhatsApp Substitute Dispatch", status="active")
            db.add(fallback_sess)
            await db.flush()
            session_id = fallback_sess.id
        source_snapshot = {
            "institution_id": institution_id,
            "version_id": int(entry.timetable_version_id),
            "entry_id": int(entry.id),
            "section_id": int(entry.section_id),
            "subject_id": int(entry.subject_id) if entry.subject_id is not None else None,
            "room_id": int(entry.room_id) if entry.room_id is not None else None,
            "time_slot_id": int(entry.time_slot_id),
            "faculty_ids": list(entry.faculty_ids or []),
            "span_periods": int(entry.span_periods or 1),
            "version_token": int(entry.version_token or 1),
        }
        source_digest = hashlib.sha256(json.dumps(
            source_snapshot, sort_keys=True, separators=(",", ":"), default=str
        ).encode("utf-8")).hexdigest()
        from app.services.substitute_offer_service import create_offer
        offer, outbox, _callback_token = await create_offer(
            db,
            institution_id=institution_id,
            version_id=int(entry.timetable_version_id),
            entry_id=int(entry.id),
            session_id=session_id,
            original_faculty_id=next((int(a.faculty_id) for a in entry.faculty_assignments
                                      if a.faculty and original_faculty_name
                                      and faculty_identity_key(a.faculty.name) == faculty_identity_key(original_faculty_name)), None),
            candidate_faculty_id=int(substitute.id),
            recipient_phone=target_phone,
            original_faculty_name=original_faculty_name,
            candidate_name=substitute.name,
            reason=reason,
            slot_snapshot=slot_info,
            candidate_queue=candidate_queue,
            source_version_token=int(entry.version_token or 1),
            source_snapshot_sha256=source_digest,
            idempotency_key=idempotency_key,
        )
        event = AgentEvent(
            session_id=session_id,
            event_type="SUBSTITUTE_OFFER_QUEUED",
            source="substitute_dispatcher",
            severity="low",
            summary=f"A substitute offer was queued for Entry #{entry_id}.",
            payload={
                "offer_id": int(offer.id),
                "outbox_id": int(outbox.id),
                "entry_id": entry_id,
                "substitute_faculty_id": substitute.id,
                "status": "PENDING_SEND",
                "source_snapshot_sha256": source_digest,
            }
        )
        db.add(event)
        await db.commit()

        # Enqueue only after the offer/outbox transaction has committed. The
        # callback secret is derived inside the worker and sent to the provider.
        dispatch_record = {"status": "PENDING", "outbox_id": int(outbox.id)}
        try:
            from backend.tasks.substitute_offer_tasks import deliver_substitute_offer_outbox
            deliver_substitute_offer_outbox.delay(institution_id, int(offer.id), "OFFER", int(outbox.id))
        except Exception as exc:
            dispatch_record["enqueue_status"] = "PENDING_RECONCILIATION"
            dispatch_record["enqueue_error_type"] = type(exc).__name__
        await db.refresh(offer)
        return {
            "status": "REQUEST_QUEUED",
            "offer_id": int(offer.id),
            "outbox_id": int(outbox.id),
            # Stable compatibility identifier; the signed callback token is
            # sent only to the notification provider and is not returned or
            # retained in this process.
            "token": f"offer-{int(offer.id)}",
            "substitute_faculty_id": substitute.id,
            "substitute_faculty_name": substitute.name,
            "slot_info": slot_info,
            "queued_fallbacks_count": len(candidate_queue),
            "dispatch_record": dispatch_record,
        }

    @classmethod
    async def process_durable_offer_response(
        cls, db: AsyncSession, institution_id: int, offer_id: int
    ) -> Dict[str, Any]:
        """Apply a previously verified callback from a tenant-scoped worker task."""
        from datetime import datetime, timezone
        from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
        from app.services.substitute_offer_service import (
            create_offer,
            create_send_outbox,
        )
        from app.models.substitute_offer import SubstituteOffer

        if type(institution_id) is not int or institution_id < 1 or type(offer_id) is not int or offer_id < 1:
            raise ValueError("Valid tenant and offer IDs are required for response processing")
        context_token = set_current_institution_id(institution_id)
        db.info["institution_id"] = institution_id
        try:
            offer = (await db.execute(select(SubstituteOffer).where(
                SubstituteOffer.institution_id == institution_id,
                SubstituteOffer.id == offer_id,
            ).with_for_update())).scalar_one_or_none()
            if offer is None or str(offer.response_action) not in {"ACCEPT", "REJECT"}:
                return {"status": "NOT_FOUND", "offer_id": offer_id}
            if str(offer.status) != "RESPONSE_QUEUED":
                return {"status": "ALREADY_PROCESSED", "offer_id": offer_id, "current_status": str(offer.status)}
            action = str(offer.response_action)
            sender_key = cls._phone_key(offer.response_sender)
            if not sender_key or not hmac.compare_digest(sender_key, cls._phone_key(offer.recipient_phone)):
                offer.status = "RESPONSE_FAILED"
                offer.response_result = {"status": "RESPONSE_FAILED", "reason": "SENDER_MISMATCH"}
                await db.commit()
                return {"status": "RESPONSE_FAILED", "offer_id": offer_id}
            now = datetime.now(timezone.utc)
            expiry = offer.expires_at.replace(tzinfo=timezone.utc) if offer.expires_at.tzinfo is None else offer.expires_at.astimezone(timezone.utc)
            if expiry <= now:
                offer.status = "EXPIRED"
                offer.decided_at = now
                offer.response_result = {"status": "EXPIRED", "offer_id": int(offer.id)}
                await db.commit()
                return {"status": "EXPIRED", "offer_id": int(offer.id)}
            offer.status = "PROCESSING"

            # Match the normal mutation order: version advisory lock before any
            # timetable-entry row lock. The called dispatcher re-acquires this
            # transaction lock, which is safe and keeps its standalone contract.
            from app.services.advisory_lock_manager import AdvisoryLockManager
            await AdvisoryLockManager.acquire_version_lock_now(db, int(offer.version_id))
            current_entry = (await db.execute(select(TimetableEntry).where(
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == int(offer.version_id),
                TimetableEntry.id == int(offer.timetable_entry_id),
            ).with_for_update())).scalar_one_or_none()
            source_snapshot = None if current_entry is None else {
                "institution_id": institution_id,
                "version_id": int(current_entry.timetable_version_id),
                "entry_id": int(current_entry.id),
                "section_id": int(current_entry.section_id),
                "subject_id": int(current_entry.subject_id) if current_entry.subject_id is not None else None,
                "room_id": int(current_entry.room_id) if current_entry.room_id is not None else None,
                "time_slot_id": int(current_entry.time_slot_id),
                "faculty_ids": list(current_entry.faculty_ids or []),
                "span_periods": int(current_entry.span_periods or 1),
                "version_token": int(current_entry.version_token or 1),
            }
            actual_digest = hashlib.sha256(json.dumps(
                source_snapshot, sort_keys=True, separators=(",", ":"), default=str
            ).encode("utf-8")).hexdigest() if source_snapshot else None
            if current_entry is None or int(current_entry.version_token or 1) != int(offer.source_version_token) or not hmac.compare_digest(actual_digest or "", str(offer.source_snapshot_sha256)):
                offer.status = "RESPONSE_FAILED"
                offer.decided_at = now
                offer.response_result = {"status": "RESPONSE_FAILED", "reason": "SOURCE_VERSION_CHANGED"}
                await db.commit()
                return {"status": "RESPONSE_FAILED", "offer_id": int(offer.id), "reason": "SOURCE_VERSION_CHANGED"}

            if action == "ACCEPT":
                try:
                    dispatch_result = await cls.dispatch_substitute(
                        db=db,
                        session_id=int(offer.session_id),
                        entry_id=int(offer.timetable_entry_id),
                        substitute_faculty_id=int(offer.candidate_faculty_id),
                        original_faculty_name=offer.original_faculty_name,
                        reason=f"Accepted durable substitute offer {offer.id}",
                        expected_version_id=int(offer.version_id),
                        expected_version_token=int(offer.source_version_token),
                        commit=False,
                    )
                except Exception as exc:
                    await db.rollback()
                    from app.services.substitute_offer_service import (
                        RetryableSubstituteResponseError,
                        is_retryable_transaction_error,
                    )
                    if is_retryable_transaction_error(exc):
                        # Keep the callback queued and let Celery retry. A
                        # transient database conflict must not consume it.
                        raise RetryableSubstituteResponseError(
                            "Transient database conflict while applying substitute acceptance"
                        ) from exc
                    failed = (await db.execute(select(SubstituteOffer).where(
                        SubstituteOffer.institution_id == institution_id,
                        SubstituteOffer.id == offer.id,
                    ).with_for_update())).scalar_one()
                    failed.response_action = action
                    failed.response_sender = sender_key
                    # Callback evidence was committed before task enqueue and is immutable.
                    failed.status = "RESPONSE_FAILED"
                    failed.decided_at = now
                    failed.response_result = {"status": "RESPONSE_FAILED", "error": str(exc)[:1000]}
                    await db.commit()
                    return {"status": "RESPONSE_FAILED", "offer_id": int(failed.id), "message": str(exc)}

                offer.status = "ACCEPTED"
                offer.decided_at = now
                outcome = {
                    "status": "CONFIRMED",
                    "action": "ACCEPT",
                    "offer_id": int(offer.id),
                    "substitute_faculty_id": int(offer.candidate_faculty_id),
                    "substitute_name": offer.candidate_name,
                    "entry_id": int(offer.timetable_entry_id),
                    "dispatch_result": dispatch_result,
                }
                offer.response_result = outcome
                confirmation_outbox = await create_send_outbox(db, offer, "CONFIRMATION", sequence=1)
                await db.commit()
                try:
                    await RedisCacheManager.invalidate_version_cache(
                        int(offer.version_id), institution_id=institution_id
                    )
                except Exception:
                    outcome["warnings"] = ["Substitution committed; cache invalidation failed and needs retry."]
                try:
                    from backend.tasks.substitute_offer_tasks import deliver_substitute_offer_outbox
                    deliver_substitute_offer_outbox.delay(
                        institution_id, int(offer.id), "CONFIRMATION", int(confirmation_outbox.id)
                    )
                except Exception:
                    outcome["confirmation_delivery"] = "QUEUED_FOR_RECONCILIATION"
                return outcome

            # A rejection is durable before any cascade is created. The next
            # offer inherits the exact source version/OCC snapshot and is only
            # eligible if a fresh ranking still includes that candidate.
            offer.status = "REJECTED"
            offer.decided_at = now
            rejection_outbox = await create_send_outbox(db, offer, "REJECTION", sequence=1)
            next_offer_result: Optional[Dict[str, Any]] = None
            queue = list(offer.candidate_queue or [])
            if queue:
                entry_res = await db.execute(select(TimetableEntry).where(
                    TimetableEntry.institution_id == institution_id,
                    TimetableEntry.timetable_version_id == int(offer.version_id),
                    TimetableEntry.id == int(offer.timetable_entry_id),
                ).with_for_update())
                entry = entry_res.scalar_one_or_none()
                if entry is not None and int(entry.version_token or 1) == int(offer.source_version_token):
                    fresh = await cls.find_candidate_substitutes(
                        db,
                        offer.original_faculty_name or "Unknown Faculty",
                        str((offer.slot_snapshot or {}).get("day") or "MON"),
                        int((offer.slot_snapshot or {}).get("period") or 1),
                        str((offer.slot_snapshot or {}).get("subject") or "Theory"),
                        int(offer.version_id),
                    )
                    fresh_ids = {int(item["id"]): item for item in fresh.get("candidates", []) if item.get("id") and item.get("is_eligible")}
                    for candidate in queue:
                        candidate_id = int(candidate.get("id") or 0)
                        if not candidate_id or candidate_id not in fresh_ids or candidate_id == int(offer.candidate_faculty_id):
                            continue
                        faculty = (await db.execute(select(Faculty).where(
                            Faculty.institution_id == institution_id,
                            Faculty.id == candidate_id,
                        ))).scalar_one_or_none()
                        if not faculty or not faculty.phone or len(re.sub(r"\D", "", faculty.phone)) < 10:
                            continue
                        remaining = [row for row in queue if int(row.get("id") or 0) != candidate_id]
                        next_offer, next_outbox, _next_callback_token = await create_offer(
                            db,
                            institution_id=institution_id,
                            version_id=int(offer.version_id),
                            entry_id=int(offer.timetable_entry_id),
                            session_id=int(offer.session_id),
                            original_faculty_id=offer.original_faculty_id,
                            candidate_faculty_id=candidate_id,
                            recipient_phone=faculty.phone,
                            original_faculty_name=offer.original_faculty_name,
                            candidate_name=faculty.name,
                            reason=offer.reason,
                            slot_snapshot=dict(offer.slot_snapshot or {}),
                            candidate_queue=remaining,
                            source_version_token=int(offer.source_version_token),
                            source_snapshot_sha256=offer.source_snapshot_sha256,
                            idempotency_key=f"cascade:{offer.id}:candidate:{candidate_id}",
                            parent_offer_id=int(offer.id),
                        )
                        offer.status = "CASCADED"
                        next_offer_result = {
                            "offer_id": int(next_offer.id),
                            "outbox_id": int(next_outbox.id),
                            "candidate_faculty_id": candidate_id,
                            "candidate_name": faculty.name,
                            "remaining_fallbacks": len(remaining),
                        }
                        break
            outcome = {
                "status": "CASCADED" if next_offer_result else "REJECTED_EXHAUSTED",
                "action": "REJECT",
                "offer_id": int(offer.id),
                "rejected_by": offer.candidate_name,
                "next_offer": next_offer_result,
            }
            offer.response_result = outcome
            db.add(AgentEvent(
                institution_id=institution_id,
                session_id=int(offer.session_id),
                event_type="SUBSTITUTE_OFFER_REJECTED",
                source="whatsapp_webhook",
                severity="low",
                summary=f"A substitute offer was rejected for Entry #{offer.timetable_entry_id}.",
                payload={"offer_id": int(offer.id), "action": "REJECT", "cascade_offer_id": (next_offer_result or {}).get("offer_id")},
            ))
            await db.commit()
            try:
                from backend.tasks.substitute_offer_tasks import deliver_substitute_offer_outbox
                deliver_substitute_offer_outbox.delay(
                    institution_id, int(offer.id), "REJECTION", int(rejection_outbox.id)
                )
            except Exception:
                outcome["rejection_delivery"] = "QUEUED_FOR_RECONCILIATION"
            if next_offer_result:
                try:
                    from backend.tasks.substitute_offer_tasks import deliver_substitute_offer_outbox
                    deliver_substitute_offer_outbox.delay(
                        institution_id,
                        int(next_offer_result["offer_id"]),
                        "OFFER",
                        int(next_offer_result["outbox_id"]),
                    )
                except Exception:
                    next_offer_result["delivery_status"] = "QUEUED_FOR_RECONCILIATION"
            return outcome
        finally:
            reset_current_institution_id(context_token)

    @classmethod
    async def handle_whatsapp_webhook(
        cls,
        db: AsyncSession,
        payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Processes inbound WhatsApp callbacks from WAHA or an authenticated HTTP client.
        Extracts action ('ACCEPT' vs 'REJECT') and token/phone, executes atomic schedule
        mutation on acceptance, or automatically cascades to the next qualified candidate on rejection.
        """
        # Check for WAHA Event Payload (event: message, nested inside payload)
        waha_inner: Dict[str, Any] = {}
        is_waha_event = (
            "event" in payload
            and "payload" in payload
            and isinstance(payload["payload"], dict)
        )
        if is_waha_event:
            waha_inner = payload["payload"]
            # 1. Ignore outgoing messages sent by the bot itself
            if waha_inner.get("fromMe") is True:
                return {"status": "IGNORED", "reason": "Self-sent outgoing message"}

            raw_body = str(waha_inner.get("body") or "").strip().upper()
            raw_from = str(waha_inner.get("from") or "").replace("@c.us", "").replace("whatsapp:", "").strip()
            direct_token = str(waha_inner.get("token") or waha_inner.get("callback_token") or "").strip().upper()
            direct_action = str(waha_inner.get("action") or "").strip().upper()
        else:
            raw_body = str(payload.get("Body") or payload.get("body") or payload.get("text") or "").strip().upper()
            raw_from = str(payload.get("From") or payload.get("from") or payload.get("phone") or "").replace("@c.us", "").replace("whatsapp:", "").strip()
            direct_token = str(payload.get("token") or payload.get("callback_token") or "").strip().upper()
            direct_action = str(payload.get("action") or "").strip().upper()

        # Extract WAHA Interactive Poll Vote selections
        poll_vote_options = []
        if is_waha_event:
            event_type = str(payload.get("event") or "").lower()
            if "poll" in event_type or "vote" in event_type:
                opts = (
                    waha_inner.get("selectedOptions")
                    or waha_inner.get("vote", {}).get("selectedOptions")
                    or []
                )
                if isinstance(opts, list):
                    poll_vote_options = [str(o).strip() for o in opts]
        elif "selectedOptions" in payload and isinstance(payload["selectedOptions"], list):
            poll_vote_options = [str(o).strip() for o in payload["selectedOptions"]]

        if poll_vote_options:
            poll_body_str = " ".join(poll_vote_options).upper()
            if not raw_body:
                raw_body = poll_body_str
            if any("ACCEPT" in opt.upper() or "CONFIRM" in opt.upper() or "YES" in opt.upper() for opt in poll_vote_options):
                direct_action = "ACCEPT"
            elif any("REJECT" in opt.upper() or "DECLINE" in opt.upper() or "BUSY" in opt.upper() or "NO" in opt.upper() for opt in poll_vote_options):
                direct_action = "REJECT"

            token_match = re.search(r'\b([A-F0-9]{8,16})\b', poll_body_str)
            if token_match and not direct_token:
                direct_token = token_match.group(1)

        # Extract Meta WhatsApp Business API Quick Reply button clicks
        button_id = None
        if "button_reply" in payload and isinstance(payload["button_reply"], dict):
            button_id = str(payload["button_reply"].get("id") or "")
        elif "interactive" in payload and isinstance(payload["interactive"], dict):
            btn = payload["interactive"].get("button_reply", {})
            if isinstance(btn, dict):
                button_id = str(btn.get("id") or "")
        elif "entry" in payload and isinstance(payload["entry"], list) and payload["entry"]:
            entry_0 = payload["entry"][0]
            if isinstance(entry_0, dict):
                changes = entry_0.get("changes", [])
                if changes and isinstance(changes, list) and isinstance(changes[0], dict):
                    val = changes[0].get("value", {})
                    msgs = val.get("messages", [])
                    if msgs and isinstance(msgs, list) and isinstance(msgs[0], dict):
                        msg_0 = msgs[0]
                        interactive = msg_0.get("interactive", {})
                        if interactive and isinstance(interactive, dict):
                            btn = interactive.get("button_reply", {})
                            if isinstance(btn, dict):
                                button_id = str(btn.get("id") or "")
                        if not raw_from:
                            raw_from = str(msg_0.get("from") or "").replace("@c.us", "").replace("whatsapp:", "").strip()

        btn_entry_id = None
        btn_faculty_id = None
        action = direct_action

        if button_id:
            btn_lower = button_id.lower()
            if "accept" in btn_lower or "confirm" in btn_lower or btn_lower == "1":
                action = "ACCEPT"
            elif "reject" in btn_lower or "decline" in btn_lower or btn_lower in ("2", "0"):
                action = "REJECT"
            
            # Match sub_accept_{entry_id}_{faculty_id} or sub_decline_{entry_id}_{faculty_id}
            parts = button_id.split("_")
            if len(parts) >= 4 and parts[2].isdigit() and parts[3].isdigit():
                btn_entry_id = int(parts[2])
                btn_faculty_id = int(parts[3])

        # 1. Parse Action from body using word boundaries to prevent token hex false positives
        if not action:
            if (
                re.search(r'\b(REJECT|NO|DECLINE|PASS|DENY)\b', raw_body)
                or re.match(r'^\s*(?:2|0)(?:\s|$)', raw_body)
            ):
                action = "REJECT"
            elif (
                re.search(r'\b(ACCEPT|YES|CONFIRM|AGREE|OK)\b', raw_body)
                or re.match(r'^\s*1(?:\s|$)', raw_body)
            ):
                action = "ACCEPT"

        if action not in ("ACCEPT", "REJECT"):
            if is_waha_event:
                # WAHA forwards ordinary chats and media events to this hook too.
                # Acknowledge irrelevant events so WAHA does not retry them 15 times.
                return {
                    "status": "IGNORED",
                    "reason": "WAHA event does not contain a substitute response",
                }
            raise ValueError("Unrecognized WhatsApp response action")

        if not direct_token:
            token_match = re.search(
                r"\bV1\.[A-Z0-9_-]{1,32}\.\d+\.\d+\.[A-F0-9]{64}\.[A-F0-9]{64}\b",
                raw_body,
            )
            if token_match:
                direct_token = token_match.group(0)

        # New offers are resolved from durable tenant-scoped state, never the
        # process cache. Legacy in-memory requests remain accepted only for
        # compatibility with already-issued pre-migration test/development tokens.
        if direct_token.upper().startswith("V1."):
            from app.services.substitute_offer_service import queue_callback_response
            queued = await queue_callback_response(
                db, token=direct_token.upper(), sender_phone=raw_from, action=action,
            )
            if queued.get("status") == "RESPONSE_QUEUED":
                try:
                    from backend.tasks.substitute_offer_tasks import process_substitute_offer_response
                    process_substitute_offer_response.delay(int(queued["institution_id"]), int(queued["offer_id"]))
                except Exception:
                    # The database intent remains durable for operator/task
                    # reconciliation; do not fail the provider's quick ack.
                    pass
            return queued

        # 2. Match Target Pending Request
        target_token: Optional[str] = None
        if direct_token and direct_token in cls._pending_requests:
            target_token = direct_token
        elif btn_entry_id is not None and btn_faculty_id is not None:
            for tok, req in cls._pending_requests.items():
                if req.get("status") == "PENDING" and req.get("entry_id") == btn_entry_id and req.get("substitute_faculty_id") == btn_faculty_id:
                    target_token = tok
                    break
        else:
            # Extract 8-hex character token from message body
            match = re.search(r'\b[0-9A-F]{64}\b', raw_body)
            if match and match.group(0) in cls._pending_requests:
                target_token = match.group(0)
            elif raw_from:
                sender_key = cls._phone_key(raw_from)
                sender_offers = [
                    tok for tok, req in cls._pending_requests.items()
                    if req.get("status") == "PENDING"
                    and sender_key
                    and hmac.compare_digest(sender_key, cls._phone_key(str(req.get("phone_number") or "")))
                ]
                if len(sender_offers) == 1:
                    target_token = sender_offers[0]
        if not target_token or target_token not in cls._pending_requests:
            return {
                "status": "NOT_FOUND",
                "message": "No matching pending substitute request found for token or sender."
            }

        req = cls._pending_requests[target_token]
        if not raw_from or not hmac.compare_digest(
            cls._phone_key(raw_from), cls._phone_key(str(req.get("phone_number") or ""))
        ):
            return {"status": "NOT_FOUND", "message": "The sender is not the recipient of this offer."}
        if req["status"] != "PENDING":
            return {
                "status": "ALREADY_PROCESSED",
                "request_token": target_token,
                "current_status": req["status"]
            }

        from app.core.tenant_context import set_current_institution_id
        target_institution_id = req.get("institution_id")
        if type(target_institution_id) is not int or target_institution_id < 1:
            raise ValueError("Substitute request has no valid institution scope")
        if db is not None:
            db.info["institution_id"] = target_institution_id
            from app.services.whatsapp_gateway_settings import get_tenant_notification_gateway
            gateway = await get_tenant_notification_gateway(db, target_institution_id)
        else:
            gateway = get_notification_gateway()
        set_current_institution_id(target_institution_id)

        # 3. Handle ACCEPT
        if action == "ACCEPT":
            req["status"] = "PROCESSING"
            try:
                dispatch_result = await cls.dispatch_substitute(
                    db=db,
                    session_id=req["session_id"],
                    entry_id=req["entry_id"],
                    substitute_faculty_id=req["substitute_faculty_id"],
                    original_faculty_name=req.get("original_faculty_name"),
                    reason=f"Accepted via WhatsApp (Token: {target_token})",
                    expected_version_id=req.get("version_id"),
                    expected_version_token=req.get("entry_version_token"),
                )
            except Exception:
                req["status"] = "PENDING"
                raise
            req["status"] = "ACCEPTED"
            # Send confirmation back to substitute
            await gateway.send_dispatch_confirmation(
                to_phone=req["phone_number"],
                faculty_name=req["substitute_name"],
                slot_info=req["slot_info"]
            )

            return {
                "status": "CONFIRMED",
                "action": "ACCEPT",
                "request_token": target_token,
                "substitute_faculty_id": req["substitute_faculty_id"],
                "substitute_name": req["substitute_name"],
                "entry_id": req["entry_id"],
                "dispatch_result": dispatch_result
            }

        # 4. Handle REJECT & Automatic Cascade
        req["status"] = "REJECTED"
        await gateway.send_rejection_notice(
            to_phone=req["phone_number"],
            faculty_name=req["substitute_name"],
            slot_info=req["slot_info"]
        )

        candidate_queue = req.get("candidate_queue") or []
        if candidate_queue:
            # Automatic cascading to next ranked candidate
            next_cand = candidate_queue[0]
            remaining_queue = candidate_queue[1:]
            exec_res = await db.execute(select(Faculty).where(
                Faculty.institution_id == target_institution_id,
                Faculty.id == int(next_cand["id"]),
            ))
            next_member = exec_res.scalar_one_or_none() if hasattr(exec_res, "scalar_one_or_none") else None
            import inspect
            if inspect.isawaitable(next_member):
                next_member = await next_member
            next_phone = getattr(next_member, "phone", None) if next_member and not callable(getattr(next_member, "phone", None)) else None
            if not isinstance(next_phone, str):
                next_phone = next_cand.get("phone")
            fresh = await cls.find_candidate_substitutes(
                db,
                req.get("original_faculty_name") or "Unknown Faculty",
                req["slot_info"].get("day", "MON"),
                req["slot_info"].get("period", 1),
                req["slot_info"].get("subject", "Theory"),
                req["slot_info"].get("version_id", 1),
            )
            if not isinstance(fresh, dict) or "candidates" not in fresh:
                fresh = {"candidates": [next_cand]}
            if not next_phone or len(re.sub(r"\D", "", str(next_phone))) < 10 or not any(c.get("id") == next_cand["id"] for c in fresh.get("candidates", [])):
                return {"status": "REJECTED_EXHAUSTED", "message": "Next candidate is unavailable or has no verified phone. Refresh recommendations."}
            next_token = secrets.token_hex(32).upper()

            # Dispatch request to candidate #2
            next_dispatch = await gateway.send_substitute_request(
                to_phone=next_phone,
                faculty_name=next_cand["name"],
                slot_info=req["slot_info"],
                callback_token=next_token
            )
            if next_dispatch.get("status") != "DISPATCHED_WAHA":
                return {"status": "REJECTED_EXHAUSTED", "message": "The next candidate could not be contacted."}

            new_req_data = {
                "token": next_token,
                "session_id": req["session_id"],
                "entry_id": req["entry_id"],
                "institution_id": target_institution_id,
                "version_id": req.get("version_id"),
                "entry_version_token": req.get("entry_version_token"),
                "substitute_faculty_id": int(next_cand["id"]),
                "substitute_name": next_cand["name"],
                "phone_number": next_phone,
                "original_faculty_name": req.get("original_faculty_name"),
                "reason": req.get("reason"),
                "slot_info": req["slot_info"],
                "candidate_queue": remaining_queue,
                "status": "PENDING",
                "created_at": time.time(),
                "dispatch_record": next_dispatch
            }
            cls._pending_requests[next_token] = new_req_data

            return {
                "status": "CASCADED",
                "action": "REJECT",
                "rejected_by": req["substitute_name"],
                "request_token": target_token,
                "cascaded_to": next_cand["name"],
                "next_substitute_faculty_id": int(next_cand["id"]),
                "next_token": next_token,
                "remaining_fallbacks": len(remaining_queue)
            }

        return {
            "status": "REJECTED_EXHAUSTED",
            "action": "REJECT",
            "rejected_by": req["substitute_name"],
            "request_token": target_token,
            "message": "Candidate declined and no further eligible substitutes exist in queue."
        }

    @classmethod
    def get_pending_requests(cls) -> List[Dict[str, Any]]:
        """Returns requests visible to the authenticated institution only."""
        from app.core.tenant_context import current_institution_id

        institution_id = current_institution_id()
        if type(institution_id) is not int or institution_id < 1:
            return []
        return [
            request for request in cls._pending_requests.values()
            if request.get("institution_id") == institution_id
        ]

    @classmethod
    def clear_pending_requests(cls) -> None:
        """Utility for test suites to reset pending requests state."""
        cls._pending_requests.clear()
