"""Phase 8 master-data reconciliation, multi-faculty backfill, and snapshot service."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.institution_config import InstitutionConstraintConfig
from app.models.multi_faculty_assignment import MultiFacultyAssignment
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.version_lifecycle_service import VersionLifecycleService
from app.services.wizard_generation_provenance import build_period_config_snapshot


class MasterDataReconciliationService:
    """Audits and idempotently reconciles master-data and snapshot gaps."""

    @staticmethod
    def _normalize_co_faculty_ids(raw: Any, primary_id: Optional[int]) -> List[int]:
        if not isinstance(raw, list):
            return []
        result: List[int] = []
        seen = set()
        for item in raw:
            try:
                fid = int(item)
            except (TypeError, ValueError):
                continue
            if fid <= 0 or fid == primary_id or fid in seen:
                continue
            seen.add(fid)
            result.append(fid)
        return result

    @classmethod
    async def audit_master_data(
        cls, db: AsyncSession, institution_id: int
    ) -> Dict[str, Any]:
        """Return a read-only diagnostic summary of master-data & snapshot gaps."""
        active_sections = (
            await db.execute(
                select(func.count(Section.id)).where(
                    Section.institution_id == institution_id,
                    Section.is_active == True,
                )
            )
        ).scalar() or 0

        versions = (
            await db.execute(
                select(TimetableVersion).where(
                    TimetableVersion.institution_id == institution_id
                )
            )
        ).scalars().all()

        entry_stats_rows = (
            await db.execute(
                select(
                    TimetableEntry.timetable_version_id,
                    func.count(TimetableEntry.id),
                    func.count(func.distinct(TimetableEntry.section_id)),
                    func.count(TimetableEntry.room_id),
                    func.count(TimetableEntry.faculty_ids),
                )
                .where(TimetableEntry.institution_id == institution_id)
                .group_by(TimetableEntry.timetable_version_id)
            )
        ).all()
        stats_by_ver = {
            int(row[0]): {
                "entry_count": int(row[1] or 0),
                "section_count": int(row[2] or 0),
                "room_assigned_count": int(row[3] or 0),
                "faculty_assigned_count": int(row[4] or 0),
            }
            for row in entry_stats_rows
        }

        current_version_issues: List[Dict[str, Any]] = []
        room_pending_versions: List[int] = []
        versions_missing_snapshots: List[int] = []

        for ver in versions:
            st = stats_by_ver.get(ver.id, {})
            entry_cnt = st.get("entry_count", 0)
            sec_cnt = st.get("section_count", 0)
            cls_state = VersionLifecycleService.classify_version_state(
                slots_count=entry_cnt,
                sections_covered=sec_cnt,
                total_active_sections=int(active_sections),
                is_current=bool(ver.is_current),
                source=ver.source,
                notes=ver.notes,
                period_config_snapshot=ver.period_config_snapshot,
                constraint_config_snapshot=ver.constraint_config_snapshot,
                session_contract_snapshot=ver.session_contract_snapshot,
                blank_rooms_count=max(0, entry_cnt - st.get("room_assigned_count", 0)),
                blank_faculty_count=max(0, entry_cnt - st.get("faculty_assigned_count", 0)),
            )
            if cls_state.get("lifecycle_state") == "CLASS_COMPLETE_ROOM_PENDING":
                room_pending_versions.append(ver.id)
            if ver.is_current and active_sections > 0 and sec_cnt < active_sections:
                current_version_issues.append(
                    {
                        "version_id": ver.id,
                        "version_label": ver.version_label,
                        "covered_sections": sec_cnt,
                        "active_sections": int(active_sections),
                    }
                )
            if ver.period_config_snapshot is None or ver.constraint_config_snapshot is None:
                versions_missing_snapshots.append(ver.id)

        sec_subs = (
            await db.execute(
                select(SectionSubject).where(
                    SectionSubject.institution_id == institution_id
                )
            )
        ).scalars().all()
        existing_mfa_ss_ids = set(
            (
                await db.execute(
                    select(MultiFacultyAssignment.section_subject_id).where(
                        MultiFacultyAssignment.institution_id == institution_id
                    )
                )
            ).scalars().all()
        )

        missing_mfa_count = 0
        blank_lead_faculty_count = 0
        for ss in sec_subs:
            co_ids = cls._normalize_co_faculty_ids(
                ss.lab_co_faculty_ids, ss.lab_lead_faculty_id or ss.lecture_faculty_id
            )
            if co_ids and ss.id not in existing_mfa_ss_ids:
                missing_mfa_count += 1
            if (ss.lecture_slots_needed or 0) > 0 and ss.lecture_faculty_id is None:
                blank_lead_faculty_count += 1
            elif (ss.lab_slots_needed or 0) > 0 and ss.lab_lead_faculty_id is None and ss.lecture_faculty_id is None:
                blank_lead_faculty_count += 1

        # Venue-type / GPU mismatches on current versions
        current_ver_ids = [v.id for v in versions if v.is_current]
        venue_type_mismatches = 0
        gpu_mismatches = 0
        if current_ver_ids:
            rows = (
                await db.execute(
                    select(
                        TimetableEntry.id,
                        Subject.slot_type,
                        Subject.gpu_required,
                        Room.room_type,
                        Room.gpu_capable,
                    )
                    .join(Subject, Subject.id == TimetableEntry.subject_id)
                    .join(Room, Room.id == TimetableEntry.room_id)
                    .where(
                        TimetableEntry.institution_id == institution_id,
                        TimetableEntry.timetable_version_id.in_(current_ver_ids),
                    )
                )
            ).all()
            for _, slot_type, req_gpu, room_type, gpu_cap in rows:
                is_lab_sub = str(slot_type or "").upper() in {"P", "LAB", "PRACTICAL"}
                is_lab_room = "LAB" in str(room_type or "").upper()
                if is_lab_sub and not is_lab_room:
                    venue_type_mismatches += 1
                if bool(req_gpu) and not bool(gpu_cap):
                    gpu_mismatches += 1

        return {
            "institution_id": institution_id,
            "active_sections": int(active_sections),
            "current_version_issues": current_version_issues,
            "room_pending_version_ids": room_pending_versions,
            "versions_missing_snapshots": versions_missing_snapshots,
            "missing_multi_faculty_assignments": missing_mfa_count,
            "blank_lead_faculty_assignments": blank_lead_faculty_count,
            "current_venue_type_mismatches": venue_type_mismatches,
            "current_gpu_mismatches": gpu_mismatches,
        }

    @classmethod
    async def reconcile_multi_faculty_assignments(
        cls,
        db: AsyncSession,
        institution_id: int,
        *,
        dry_run: bool = True,
    ) -> Dict[str, int]:
        """Idempotently backfill multi_faculty_assignments from section_subjects.lab_co_faculty_ids."""
        sec_subs = (
            await db.execute(
                select(SectionSubject).where(
                    SectionSubject.institution_id == institution_id
                )
            )
        ).scalars().all()
        existing_ss_ids = set(
            (
                await db.execute(
                    select(MultiFacultyAssignment.section_subject_id).where(
                        MultiFacultyAssignment.institution_id == institution_id
                    )
                )
            ).scalars().all()
        )

        scanned = 0
        inserted = 0
        skipped_existing = 0
        skipped_no_primary = 0

        for ss in sec_subs:
            if not ss.lab_co_faculty_ids:
                continue
            scanned += 1
            if ss.id in existing_ss_ids:
                skipped_existing += 1
                continue
            primary_id = ss.lab_lead_faculty_id or ss.lecture_faculty_id or ss.tutorial_faculty_id
            if not primary_id:
                skipped_no_primary += 1
                continue
            co_ids = cls._normalize_co_faculty_ids(ss.lab_co_faculty_ids, int(primary_id))
            if not co_ids:
                continue
            inserted += 1
            if not dry_run:
                db.add(
                    MultiFacultyAssignment(
                        institution_id=institution_id,
                        section_subject_id=ss.id,
                        primary_faculty_id=int(primary_id),
                        co_faculty_ids=co_ids,
                        role="LAB_CO_INSTRUCTORS",
                    )
                )
                existing_ss_ids.add(ss.id)

        if not dry_run and inserted > 0:
            await db.flush()

        return {
            "scanned": scanned,
            "inserted": inserted,
            "skipped_existing": skipped_existing,
            "skipped_no_primary": skipped_no_primary,
        }

    @classmethod
    async def backfill_historical_snapshots(
        cls,
        db: AsyncSession,
        institution_id: int,
        *,
        dry_run: bool = True,
    ) -> Dict[str, int]:
        """Populate NULL period_config_snapshot / constraint_config_snapshot without overwriting existing ones."""
        versions = (
            await db.execute(
                select(TimetableVersion).where(
                    TimetableVersion.institution_id == institution_id
                )
            )
        ).scalars().all()
        time_slots = (
            await db.execute(
                select(TimeSlot).where(TimeSlot.institution_id == institution_id)
            )
        ).scalars().all()
        constraints = (
            await db.execute(
                select(InstitutionConstraintConfig).where(
                    InstitutionConstraintConfig.institution_id == institution_id,
                    InstitutionConstraintConfig.is_active == True,
                )
            )
        ).scalars().all()

        constraint_summary = {
            "schema_version": 1,
            "provenance_origin": "HISTORICAL_BACKFILL",
            "active_rule_codes": sorted({str(c.constraint_code) for c in constraints if getattr(c, "constraint_code", None)}),
        }

        updated_period = 0
        updated_constraint = 0

        for ver in versions:
            if ver.period_config_snapshot is None and time_slots:
                year_slots = [
                    ts for ts in time_slots if ts.academic_year_id in (ver.academic_year_id, None)
                ]
                teaching = [
                    {
                        "id": ts.id,
                        "day": str(ts.day).strip().upper()[:3],
                        "period": int(ts.period),
                        "slot_name": ts.slot_label or f"P{ts.period}",
                        "start_time": ts.start_time.strftime("%H:%M") if ts.start_time else None,
                        "end_time": ts.end_time.strftime("%H:%M") if ts.end_time else None,
                        "is_blocked": bool(ts.is_blocked),
                        "shift_id": str(getattr(ts, "shift_code", None) or "REGULAR").upper(),
                    }
                    for ts in year_slots
                    if ts.period is not None and not ts.is_blocked
                ]
                if teaching and ver.academic_year_id:
                    shift_code = teaching[0]["shift_id"]
                    same_shift_teaching = [t for t in teaching if t["shift_id"] == shift_code]
                    snap = build_period_config_snapshot(
                        institution_id=institution_id,
                        academic_year_id=int(ver.academic_year_id),
                        shift_code=shift_code,
                        calendar_status="HISTORICAL_BACKFILL",
                        teaching_slots=same_shift_teaching,
                        blocked_intervals=[],
                    )
                    updated_period += 1
                    if not dry_run:
                        ver.period_config_snapshot = snap

            if ver.constraint_config_snapshot is None:
                updated_constraint += 1
                if not dry_run:
                    ver.constraint_config_snapshot = dict(constraint_summary)

        if not dry_run and (updated_period > 0 or updated_constraint > 0):
            await db.flush()

        return {
            "versions_scanned": len(versions),
            "period_snapshots_backfilled": updated_period,
            "constraint_snapshots_backfilled": updated_constraint,
        }
