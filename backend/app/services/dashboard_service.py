"""Compact, read-only, tenant/version-scoped evidence for the main dashboard.

This service deliberately returns counts and bounded findings, not timetable rows.
Curriculum reconciliation uses the same canonical ledger as publication.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.version_lifecycle_service import VersionLifecycleService
from backend.solver.demand_ledger import CurriculumDemandLedger


class DashboardService:
    @staticmethod
    async def inventory(db: AsyncSession, institution_id: int) -> dict:
        """Institution-wide records, independent of version and infrastructure telemetry."""
        def count(model):
            return select(func.count(model.id)).where(model.institution_id == institution_id).scalar_subquery()

        students = select(func.coalesce(func.sum(Section.strength), 0)).where(
            Section.institution_id == institution_id, Section.is_active.is_(True),
        ).scalar_subquery()
        totals = select(
            count(Section).label("total_sections"), count(Faculty).label("total_faculty"),
            count(Subject).label("total_subjects"), students.label("total_students"),
        ).subquery()
        rooms = select(Room.room_type, func.count(Room.id).label("quantity")).where(
            Room.institution_id == institution_id,
        ).group_by(Room.room_type).subquery()
        stmt = select(totals, rooms).select_from(totals.outerjoin(rooms, true()))
        rows = (await db.execute(stmt)).mappings().all()
        by_type = {row["room_type"]: row["quantity"] for row in rows if row["room_type"] is not None}
        return {
            **{key: rows[0][key] for key in totals.c.keys()},
            "rooms_by_type": by_type, "total_rooms": sum(by_type.values()),
        }

    @staticmethod
    def _booked_room_periods(entry_rows, calendar_coordinates) -> int:
        """Count physical room coordinates, expanding only unprojected spans."""
        shift_scoped = any(len(coordinate) == 3 for coordinate in calendar_coordinates)
        explicit = {
            (
                int(section.id),
                str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper(),
                str(slot.day).upper(),
                int(slot.period),
                entry.subject_id,
            )
            for entry, section, _, slot, _ in entry_rows if slot.period is not None
        }
        booked = set()
        for entry, section, _, slot, room in entry_rows:
            if room is None or not room.is_available or "virtual" in str(room.room_type).lower() or slot.period is None:
                continue
            day = str(slot.day).upper()
            period = int(slot.period)
            shift = str(getattr(slot, "shift_code", None) or "REGULAR").strip().upper()
            span = max(1, int(entry.span_periods or 1))
            sibling = span > 1 and any(
                (int(section.id), shift, day, period + offset, entry.subject_id) in explicit
                for offset in (-1, 1)
            )
            for offset in range(1 if sibling else span):
                if shift_scoped:
                    coordinate = (shift, day, period + offset)
                    if coordinate in calendar_coordinates:
                        booked.add((int(room.id), *coordinate))
                elif (day, period + offset) in calendar_coordinates:
                    booked.add((int(room.id), day, period + offset))
        return len(booked)

    @staticmethod
    async def summary(db: AsyncSession, institution_id: int, version_id: int | None = None) -> dict:
        if type(institution_id) is not int or institution_id < 1:
            raise HTTPException(status_code=403, detail="Institution scope is required")

        versions = select(TimetableVersion).where(TimetableVersion.institution_id == institution_id)
        if version_id is not None:
            version = (await db.execute(versions.where(TimetableVersion.id == version_id))).scalar_one_or_none()
            if version is None:
                raise HTTPException(status_code=404, detail="Timetable version not found")
            selection_basis = "EXPLICIT"
        else:
            version = (await db.execute(
                versions.where(TimetableVersion.is_current.is_(True)).order_by(TimetableVersion.id.desc()).limit(1)
            )).scalar_one_or_none()
            selection_basis = "CURRENT"
            if version is None:
                version = (await db.execute(versions.order_by(TimetableVersion.id.desc()).limit(1))).scalar_one_or_none()
                selection_basis = "LATEST_FALLBACK" if version else "NONE"

        active_sections = []
        entry_rows = []
        if version is not None:
            active_sections = (await db.execute(select(Section).where(
                Section.institution_id == institution_id,
                Section.academic_year_id == version.academic_year_id,
                Section.is_active.is_(True),
            ).order_by(Section.id))).scalars().all()
            entry_rows = (await db.execute(
                select(TimetableEntry, Section, Subject, TimeSlot, Room)
                .join(Section, Section.id == TimetableEntry.section_id)
                .outerjoin(Subject, and_(Subject.id == TimetableEntry.subject_id,
                                         Subject.institution_id == institution_id))
                .join(TimeSlot, TimeSlot.id == TimetableEntry.time_slot_id)
                .outerjoin(Room, and_(Room.id == TimetableEntry.room_id,
                                      Room.institution_id == institution_id))
                .where(
                    TimetableEntry.institution_id == institution_id,
                    TimetableEntry.timetable_version_id == version.id,
                    Section.institution_id == institution_id,
                    TimeSlot.institution_id == institution_id,
                )
                .order_by(TimetableEntry.id)
            )).all()

        if len(entry_rows) > 20000:
            raise HTTPException(status_code=422, detail="Version exceeds the bounded dashboard summary size")

        active_section_ids = {int(section.id) for section in active_sections}
        represented = {int(section.id) for _, section, _, _, _ in entry_rows
                       if int(section.id) in active_section_ids}
        roomless = sum(entry.room_id is None for entry, _, _, _, _ in entry_rows)
        unresolved_room_refs = sum(entry.room_id is not None and room is None
                                   for entry, _, _, _, room in entry_rows)
        unavailable_rooms = sum(
            room is not None and room.is_available is False for _, _, _, _, room in entry_rows
        )
        capacity_shortfalls = sum(
            room is not None and room.capacity < section.strength
            for _, section, _, _, room in entry_rows
        )

        # Persisted practical periods can be projected as one row per coordinate
        # while retaining span_periods=2 metadata on both rows. Expand a span
        # only when its sibling coordinate is absent.
        calendar_metrics_status = "MEASURED"
        calendar_metrics_detail = None
        booked_count: int | None = None
        if version is not None and not version.period_config_snapshot:
            # Legacy versions predate immutable calendar snapshots. Their entry
            # and curriculum evidence can still be summarized, but today's
            # calendar is not proof of the calendar that was in force when
            # those entries were generated. Keep the dashboard usable while
            # leaving this calendar-dependent metric explicitly unmeasured.
            calendar_rows = []
            booked_count = None
            calendar_metrics_status = "UNAVAILABLE_LEGACY_SNAPSHOT"
            calendar_metrics_detail = (
                "This timetable has no saved historical calendar. Room-period usage was not measured."
            )
        elif version is not None:
            from app.services.version_calendar_scope import resolve_all_version_calendar_slots
            try:
                calendar_slots = await resolve_all_version_calendar_slots(
                    db, institution_id=institution_id, version_id=int(version.id)
                )
            except ValueError:
                # An immutable snapshot may outlive its persisted slot identities.
                # Keep independent evidence visible and fail publication closed.
                calendar_rows = []
                calendar_metrics_status = "INCOMPATIBLE_SNAPSHOT"
                calendar_metrics_detail = (
                    "The saved calendar could not be matched to this version's persisted teaching slots. "
                    "Review the academic period and shifts before generating a new version."
                )
            else:
                calendar_rows = [
                    (str(slot.shift_code).strip().upper(), slot.day, slot.period)
                    for slot in calendar_slots if slot.period is not None
                ]
        else:
            calendar_rows = []
            booked_count = None
            calendar_metrics_status = "NOT_MEASURED"
            calendar_metrics_detail = "No timetable version is selected."
        if calendar_metrics_status == "MEASURED":
            calendar_coordinates = {
                (str(row[0]).upper(), str(row[1]).upper(), int(row[2]))
                if len(row) == 3 else (str(row[0]).upper(), int(row[1]))
                for row in calendar_rows
            }
            booked_count = DashboardService._booked_room_periods(entry_rows, calendar_coordinates)

        room_count = await db.scalar(select(func.count(Room.id)).where(Room.institution_id == institution_id))
        available_room_count = await db.scalar(select(func.count(Room.id)).where(
            Room.institution_id == institution_id, Room.is_available.is_(True)
        ))
        faculty_count = await db.scalar(select(func.count(Faculty.id)).where(Faculty.institution_id == institution_id))
        subject_count = await db.scalar(select(func.count(Subject.id)).where(Subject.institution_id == institution_id))

        curriculum = await DashboardService._curriculum(db, institution_id, version, active_sections, entry_rows)
        version_summary = None
        if version is not None:
            classification = VersionLifecycleService.classify_version_state(
                slots_count=len(entry_rows),
                sections_covered=len(represented),
                total_active_sections=len(active_sections),
                hard_violations_count=getattr(version, "hard_violations_count", 0) or 0,
                is_current=bool(version.is_current),
                source=getattr(version, "source", None),
                notes=getattr(version, "notes", None),
                period_config_snapshot=version.period_config_snapshot,
                constraint_config_snapshot=version.constraint_config_snapshot,
                session_contract_snapshot=version.session_contract_snapshot,
                blank_rooms_count=roomless,
                blank_faculty_count=0,
            )
            publish_block_reasons = list(classification["publish_block_reasons"])
            if calendar_metrics_status != "MEASURED":
                publish_block_reasons.append(calendar_metrics_detail)
            if curriculum["status"] != "MEASURED":
                publish_block_reasons.append("Exact curriculum demand could not be evaluated.")
            elif not curriculum["is_complete"]:
                publish_block_reasons.append(
                    f"Exact curriculum demand is incomplete ({curriculum['missing_periods']} missing, "
                    f"{curriculum['unmapped_periods']} unmapped)."
                )
            version_summary = {
                "id": version.id,
                "label": version.version_label,
                "academic_year_id": version.academic_year_id,
                "is_current": bool(version.is_current),
                "selection_basis": selection_basis,
                "publication_status": classification["publication_status"],
                "can_publish": len(publish_block_reasons) == 0,
                "publish_block_reasons": publish_block_reasons,
                "publication_readiness_scope": "CLASSIFICATION_AND_EXACT_DEMAND_PRECHECK",
                "sections_covered": len(represented),
                "total_active_sections": len(active_sections),
            }

        source_as_of = max(
            (entry.updated_at for entry, _, _, _, _ in entry_rows if entry.updated_at is not None),
            default=None,
        )
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_as_of": source_as_of.isoformat() if source_as_of else None,
            "source_as_of_scope": "TIMETABLE_ENTRIES_ONLY",
            "version": version_summary,
            "inventory": {
                "active_sections": len(active_sections) if version else None,
                "students": sum(int(section.strength or 0) for section in active_sections) if version else None,
                "faculty": int(faculty_count or 0),
                "subjects": int(subject_count or 0),
                "rooms": int(room_count or 0),
                "available_rooms": int(available_room_count or 0),
            },
            "schedule": {
                "entries": len(entry_rows) if version else None,
                "sections_represented": len(represented) if version else None,
                "roomless_entries": roomless if version else None,
                "unresolved_room_references": unresolved_room_refs if version else None,
                "booked_physical_room_periods": booked_count if version else None,
                "calendar_metrics_status": calendar_metrics_status,
                "calendar_metrics_detail": calendar_metrics_detail,
                "assignments_in_unavailable_rooms": unavailable_rooms if version else None,
                "individual_section_capacity_shortfalls": capacity_shortfalls if version else None,
                "capacity_fit_status": "PARTIAL_COMBINED_COHORTS_NOT_AGGREGATED" if version else "NOT_MEASURED",
            },
            "curriculum": curriculum,
        }

    @staticmethod
    async def _curriculum(db, institution_id, version, sections, entry_rows):
        if version is None or not sections:
            return {"status": "NOT_MEASURED", "reason": "No selected version or active sections"}
        section_by_id = {int(section.id): section for section in sections}
        mappings = (await db.execute(
            select(SectionSubject, Subject)
            .join(Subject, Subject.id == SectionSubject.subject_id)
            .where(
                SectionSubject.institution_id == institution_id,
                Subject.institution_id == institution_id,
                SectionSubject.section_id.in_(list(section_by_id)),
            ).order_by(SectionSubject.id)
        )).all()
        source_demand = []
        for mapping, subject in mappings:
            section = section_by_id.get(int(mapping.section_id))
            if section is None:
                continue
            for activity, quantity in (("L", mapping.lecture_slots_needed),
                                       ("T", mapping.tutorial_slots_needed),
                                       ("P", mapping.lab_slots_needed)):
                if int(quantity or 0) > 0:
                    source_demand.append({
                        "institution_id": institution_id,
                        "academic_year": str(version.academic_year_id),
                        "section_id": int(section.id), "section_name": section.name,
                        "subject_id": int(subject.id), "subject_code": subject.code,
                        "subject_name": subject.full_name, "subject_type": activity,
                        "slots_needed": int(quantity),
                        "continuous_slots": int(mapping.lab_consecutive_override)
                        if activity == "P" and mapping.lab_consecutive_override else 1,
                    })
        if not source_demand:
            return {"status": "NOT_MEASURED", "reason": "No positive L/T/P source demand"}
        ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=[{
                "id": int(section.id), "name": section.name,
                "year_level": int(section.year_level),
                "academic_year": str(section.academic_year_id),
            } for section in sections],
            section_subjects=source_demand,
            institution_id=institution_id,
        )
        candidate = [{
            "id": int(entry.id), "institution_id": institution_id,
            "academic_year": str(section.academic_year_id),
            "section_id": int(section.id), "section": section.name,
            "subject_id": entry.subject_id,
            "subject_code": subject.code if subject else "",
            "subject": subject.code if subject else "",
            "entry_type": entry.entry_type or "L",
            "day": slot.day, "period": slot.period, "time_slot_id": slot.id,
        } for entry, section, subject, slot, _ in entry_rows]
        # Exact demand matching is CPU-heavy for full-year drafts. Keep the
        # FastAPI event loop responsive while retaining the publication ledger.
        report = await asyncio.to_thread(ledger.reconcile_solution, candidate)
        details = report.to_dict()
        return {
            "status": "MEASURED",
            "required_periods": report.total_normalized_demand,
            "valid_covered_periods": report.total_valid_covered_periods,
            "missing_periods": report.total_unscheduled_periods,
            "excess_periods": report.total_excess_periods,
            "unmapped_periods": report.total_unmapped_periods,
            "duplicate_periods": report.total_duplicate_periods,
            "complete_sections": report.complete_sections_count,
            "incomplete_sections": report.incomplete_sections_count,
            "is_complete": report.is_complete,
            "section_findings": [
                {"section_name": row["section_name"], "missing_periods": row["missing_periods"],
                 "valid_covered_periods": row["valid_covered_periods"],
                 "required_periods": row["normalized_required_periods"]}
                for row in details["section_details"] if not row["is_complete"]
            ][:8],
        }
