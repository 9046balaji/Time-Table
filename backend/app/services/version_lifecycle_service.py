import logging
from typing import List, Dict, Any, Optional
from datetime import datetime
from sqlalchemy import select, delete, func, update
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException

from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.timetable_backup import TimetableVersionBackup, TimetableEntryBackup
from app.core.redis_cache import RedisCacheManager
from app.core.datetime_utils import format_indian_12h

logger = logging.getLogger("vfstr.version_lifecycle")


class VersionLifecycleService:
    @staticmethod
    def _tenant_id(db: AsyncSession) -> Optional[int]:
        info = getattr(db, "info", {})
        inst_id = info.get("institution_id") if isinstance(info, dict) else None
        if inst_id is None:
            from app.core.tenant_context import current_institution_id
            inst_id = current_institution_id()
        return inst_id if isinstance(inst_id, int) and not isinstance(inst_id, bool) and inst_id >= 1 else None

    @classmethod
    def _scope_tenant(cls, stmt: Any, model: Any, db: AsyncSession) -> Any:
        inst_id = cls._tenant_id(db)
        if inst_id is not None and hasattr(model, "institution_id"):
            return stmt.where(model.institution_id == inst_id)
        return stmt

    @staticmethod
    async def _validate_exact_curriculum_demand(db: AsyncSession, version: TimetableVersion) -> None:
        """Fail publication when persisted entries differ from this year's exact L/T/P source demand.

        This deliberately does not impose the unapproved static year quota or faculty-hour policy.
        """
        from app.models.section import Section
        from app.models.section_subject import SectionSubject
        from app.models.subject import Subject
        from app.models.time_slot import TimeSlot
        from backend.solver.demand_ledger import CurriculumDemandLedger

        institution_id = int(version.institution_id)
        sections = (await db.execute(
            select(Section).where(
                Section.institution_id == institution_id,
                Section.academic_year_id == version.academic_year_id,
                Section.is_active.is_(True),
            ).order_by(Section.id)
        )).scalars().all()
        if not sections:
            raise HTTPException(
                status_code=422,
                detail="EXACT_DEMAND_SOURCE_UNAVAILABLE: No active sections exist in the version's tenant and academic year.",
            )

        section_ids = [int(section.id) for section in sections]
        mapping_rows = (await db.execute(
            select(SectionSubject, Subject)
            .join(Subject, Subject.id == SectionSubject.subject_id)
            .where(
                SectionSubject.institution_id == institution_id,
                Subject.institution_id == institution_id,
                SectionSubject.section_id.in_(section_ids),
            )
            .order_by(SectionSubject.id)
        )).all()
        section_metadata = [
            {"id": int(section.id), "name": str(section.name), "year_level": int(section.year_level),
             "academic_year": str(section.academic_year_id)}
            for section in sections
        ]
        source_demand = []
        for mapping, subject in mapping_rows:
            for activity, quantity in (
                ("L", mapping.lecture_slots_needed),
                ("T", mapping.tutorial_slots_needed),
                ("P", mapping.lab_slots_needed),
            ):
                if int(quantity or 0) > 0:
                    source_demand.append({
                        "institution_id": institution_id,
                        "academic_year": str(version.academic_year_id),
                        "section_id": int(mapping.section_id),
                        "section_name": next((s.name for s in sections if s.id == mapping.section_id), ""),
                        "subject_id": int(subject.id), "subject_code": subject.code,
                        "subject_name": subject.full_name, "subject_type": activity,
                        "slots_needed": int(quantity),
                        "continuous_slots": (
                            int(mapping.lab_consecutive_override)
                            if activity == "P" and mapping.lab_consecutive_override else 1
                        ),
                    })
        if not source_demand:
            raise HTTPException(
                status_code=422,
                detail="EXACT_DEMAND_SOURCE_UNAVAILABLE: No positive L/T/P curriculum demand exists for the version's active sections.",
            )

        ledger = CurriculumDemandLedger.build_from_section_subjects(
            sections=section_metadata,
            section_subjects=source_demand,
            institution_id=institution_id,
        )
        entry_rows = (await db.execute(
            select(TimetableEntry, Section, Subject, TimeSlot)
            .join(Section, Section.id == TimetableEntry.section_id)
            .outerjoin(Subject, Subject.id == TimetableEntry.subject_id)
            .join(TimeSlot, TimeSlot.id == TimetableEntry.time_slot_id)
            .where(
                TimetableEntry.institution_id == institution_id,
                TimetableEntry.timetable_version_id == version.id,
                Section.institution_id == institution_id,
                Section.academic_year_id == version.academic_year_id,
                TimeSlot.institution_id == institution_id,
            )
            .order_by(TimetableEntry.id)
        )).all()
        candidate = [
            {
                "id": int(entry.id), "institution_id": institution_id,
                "academic_year": str(section.academic_year_id),
                "section_id": int(section.id), "section": str(section.name),
                "subject_id": entry.subject_id,
                "subject_code": subject.code if subject is not None else "",
                "subject": subject.code if subject is not None else "",
                "entry_type": entry.entry_type or "L", "day": slot.day,
                "period": slot.period, "time_slot_id": slot.id,
            }
            for entry, section, subject, slot in entry_rows
        ]
        report = ledger.reconcile_solution(candidate)
        if not report.is_complete:
            raise HTTPException(
                status_code=422,
                detail=(
                    "EXACT_CURRICULUM_DEMAND_MISMATCH: Timetable entries do not match the tenant's "
                    f"active-year L/T/P assignments ({report.total_unscheduled_periods} missing, "
                    f"{report.total_excess_periods} excess, {report.total_unmapped_periods} unmapped, "
                    f"{report.total_duplicate_periods} duplicate periods)."
                ),
            )

    @staticmethod
    async def archive_version(
        db: AsyncSession,
        version_id: int,
        deleted_by: str = "Coordinator"
    ) -> Dict[str, Any]:
        """
        Safely archives a timetable version, all its entries, and faculty mappings
        into PostgreSQL backup tables (timetable_versions_backup & timetable_entries_backup).
        """
        # 1. Fetch version record
        ver_stmt = VersionLifecycleService._scope_tenant(
            select(TimetableVersion).where(TimetableVersion.id == version_id),
            TimetableVersion,
            db,
        )
        ver_res = await db.execute(ver_stmt)
        version = ver_res.scalar_one_or_none()
        if not version:
            raise HTTPException(status_code=404, detail=f"Timetable version #{version_id} not found.")

        if version.session_contract_snapshot is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This version has a canonical session snapshot, but the legacy archive backup schema cannot preserve it. "
                    "Archiving is blocked to prevent loss of teaching-session identity."
                ),
            )

        if version.is_current:
            raise HTTPException(
                status_code=400,
                detail=f"Cannot delete active version #{version_id} ('{version.version_label}'). Please activate another version first."
            )

        # 2. Fetch all entries for this version
        entries_stmt = select(TimetableEntry).where(TimetableEntry.timetable_version_id == version_id)
        entries_res = await db.execute(entries_stmt)
        entries = entries_res.scalars().all()
        entry_ids = [e.id for e in entries]

        # 3. Fetch all faculty mappings
        faculty_mappings_by_entry: Dict[int, List[Dict[str, Any]]] = {}
        if entry_ids:
            fac_stmt = select(TimetableEntryFaculty).where(
                TimetableEntryFaculty.timetable_entry_id.in_(entry_ids)
            )
            fac_res = await db.execute(fac_stmt)
            for fm in fac_res.scalars().all():
                role_val = getattr(fm, "role_type", None) or getattr(fm, "role", None) or "LEAD"
                faculty_mappings_by_entry.setdefault(fm.timetable_entry_id, []).append({
                    "faculty_id": fm.faculty_id,
                    "role_type": role_val,
                    "role": role_val
                })

        # 4. Construct snapshot JSON for complete zero-loss restoration
        entries_snapshot = []
        for e in entries:
            entries_snapshot.append({
                "original_entry_id": e.id,
                "section_id": e.section_id,
                "subject_id": e.subject_id,
                "room_id": e.room_id,
                "time_slot_id": e.time_slot_id,
                "faculty_ids": e.faculty_ids,
                "entry_type": e.entry_type,
                "is_global_sync": e.is_global_sync,
                "span_periods": e.span_periods,
                "raw_subject_text": e.raw_subject_text,
                "raw_room_text": e.raw_room_text,
                "version_token": e.version_token,
                "faculty_mappings": faculty_mappings_by_entry.get(e.id, [])
            })

        # 5. Insert into timetable_versions_backup
        backup_ver = TimetableVersionBackup(
            institution_id=version.institution_id,
            original_version_id=version.id,
            version_label=version.version_label,
            academic_year_id=version.academic_year_id,
            valid_from=version.valid_from,
            source=version.source,
            notes=version.notes,
            slots_count=len(entries),
            deleted_by=deleted_by,
            snapshot_data=entries_snapshot
        )
        db.add(backup_ver)
        await db.flush()  # Populates backup_ver.id

        # 6. Insert relational entries into timetable_entries_backup
        for item in entries_snapshot:
            backup_entry = TimetableEntryBackup(
                backup_version_id=backup_ver.id,
                original_entry_id=item["original_entry_id"],
                section_id=item["section_id"],
                subject_id=item["subject_id"],
                room_id=item["room_id"],
                time_slot_id=item["time_slot_id"],
                faculty_ids=item["faculty_ids"],
                entry_type=item["entry_type"],
                is_global_sync=item["is_global_sync"],
                span_periods=item["span_periods"],
                raw_subject_text=item["raw_subject_text"],
                raw_room_text=item["raw_room_text"],
                faculty_mappings=item["faculty_mappings"]
            )
            db.add(backup_entry)

        # 7. Purge from primary tables
        if entry_ids:
            await db.execute(
                delete(TimetableEntryFaculty).where(
                    TimetableEntryFaculty.timetable_entry_id.in_(entry_ids)
                )
            )
        await db.execute(
            delete(TimetableEntry).where(TimetableEntry.timetable_version_id == version_id)
        )
        # Purge clash reports for this version if any exist
        from app.models.clash_report import ClashReport
        await db.execute(
            delete(ClashReport).where(ClashReport.timetable_version_id == version_id)
        )
        await db.delete(version)
        await db.commit()

        # 8. Invalidate Redis Cache
        try:
            await RedisCacheManager.invalidate_version_cache(version_id, institution_id=version.institution_id)
            await RedisCacheManager.clear_pattern("cache:timetable:*", institution_id=version.institution_id)
        except Exception as e:
            logger.warning(f"Cache invalidation failed: {e}")

        logger.info(
            f"Successfully backed up and archived version #{version_id} ('{version.version_label}') "
            f"with {len(entries)} entries to backup #{backup_ver.id}."
        )

        return {
            "success": True,
            "backup_id": backup_ver.id,
            "original_version_id": version_id,
            "version_label": version.version_label,
            "slots_archived": len(entries),
            "message": f"Version '{version.version_label}' (#{version_id}) safely archived to backup table."
        }

    @staticmethod
    async def batch_archive_versions(
        db: AsyncSession,
        version_ids: List[int],
        deleted_by: str = "Coordinator"
    ) -> Dict[str, Any]:
        """
        Batch archives multiple timetable versions into backup tables.
        """
        if not version_ids:
            raise HTTPException(status_code=400, detail="No version IDs provided for deletion.")

        results = []
        for vid in version_ids:
            res = await VersionLifecycleService.archive_version(db, vid, deleted_by=deleted_by)
            results.append(res)

        return {
            "success": True,
            "archived_count": len(results),
            "results": results,
            "message": f"Successfully archived {len(results)} timetable version(s) to secure backup storage."
        }

    @staticmethod
    async def list_archived_versions(db: AsyncSession) -> List[Dict[str, Any]]:
        """
        Lists all archived timetable versions stored in timetable_versions_backup.
        """
        stmt = VersionLifecycleService._scope_tenant(
            select(TimetableVersionBackup).order_by(TimetableVersionBackup.deleted_at.desc()),
            TimetableVersionBackup,
            db,
        )
        res = await db.execute(stmt)
        backups = res.scalars().all()

        results = []
        for b in backups:
            deleted_at_val = b.deleted_at or getattr(b, "created_at", None)
            results.append({
                "backup_id": b.id,
                "id": b.id,
                "original_version_id": b.original_version_id,
                "version_label": b.version_label,
                "academic_year_id": b.academic_year_id,
                "source": b.source,
                "notes": b.notes,
                "slots_count": b.slots_count,
                "deleted_at": deleted_at_val.isoformat() if deleted_at_val else None,
                "deleted_at_ist": format_indian_12h(deleted_at_val) if deleted_at_val else "N/A",
                "deleted_by": b.deleted_by,
                "session_contract_status": "UNAVAILABLE_LEGACY",
            })
        return results

    @staticmethod
    async def restore_version(
        db: AsyncSession,
        backup_id: int
    ) -> Dict[str, Any]:
        """
        Restores an archived timetable version from timetable_versions_backup back into primary tables.
        """
        stmt = VersionLifecycleService._scope_tenant(
            select(TimetableVersionBackup).where(TimetableVersionBackup.id == backup_id),
            TimetableVersionBackup,
            db,
        )
        res = await db.execute(stmt)
        backup = res.scalar_one_or_none()
        if not backup:
            raise HTTPException(status_code=404, detail=f"Archived version backup #{backup_id} not found.")

        # Check for label uniqueness in active versions
        existing_lbl_stmt = select(TimetableVersion).where(
            TimetableVersion.institution_id == backup.institution_id,
            TimetableVersion.version_label == backup.version_label,
        )
        existing_res = await db.execute(existing_lbl_stmt)
        existing_ver = existing_res.scalar_one_or_none()

        new_label = backup.version_label
        if existing_ver:
            # Suffix with RESTORED timestamp to guarantee zero clash with active version names
            ts_str = datetime.now().strftime("%m%d%H%M")
            new_label = f"{backup.version_label}_RESTORED_{ts_str}"

        # 1. Recreate TimetableVersion
        new_version = TimetableVersion(
            institution_id=backup.institution_id,
            academic_year_id=backup.academic_year_id,
            version_label=new_label,
            valid_from=backup.valid_from,
            is_current=False,
            source=f"RESTORED({backup.source})",
            notes=f"Restored from backup #{backup.id} (originally #{backup.original_version_id}): {backup.notes or ''}".strip()
        )
        db.add(new_version)
        await db.flush()  # Populates new_version.id

        # 2. Recreate TimetableEntries and faculty assignments from snapshot_data
        slots_restored = 0
        snapshot_entries = backup.snapshot_data or []
        for item in snapshot_entries:
            new_entry = TimetableEntry(
                institution_id=backup.institution_id,
                timetable_version_id=new_version.id,
                section_id=item["section_id"],
                subject_id=item.get("subject_id"),
                room_id=item.get("room_id"),
                time_slot_id=item["time_slot_id"],
                faculty_ids=item.get("faculty_ids"),
                entry_type=item.get("entry_type", "L"),
                is_global_sync=item.get("is_global_sync", False),
                span_periods=item.get("span_periods", 1),
                raw_subject_text=item.get("raw_subject_text"),
                raw_room_text=item.get("raw_room_text"),
                version_token=1
            )
            db.add(new_entry)
            await db.flush()

            # Restore faculty mappings
            for fm in item.get("faculty_mappings", []):
                role_val = fm.get("role_type") or fm.get("role") or "LEAD"
                new_fm = TimetableEntryFaculty(
                    timetable_entry_id=new_entry.id,
                    faculty_id=fm["faculty_id"],
                    role_type=role_val
                )
                db.add(new_fm)

            slots_restored += 1

        # 3. Remove from timetable_versions_backup (cascades to timetable_entries_backup)
        await db.delete(backup)
        await db.commit()

        # 4. Invalidate Redis Cache
        try:
            await RedisCacheManager.clear_pattern("cache:timetable:*", institution_id=backup.institution_id)
        except Exception as e:
            logger.warning(f"Cache invalidation failed: {e}")

        logger.info(
            f"Successfully restored backup #{backup_id} as version #{new_version.id} ('{new_label}') "
            f"with {slots_restored} slots."
        )

        return {
            "success": True,
            "restored_version_id": new_version.id,
            "version_label": new_label,
            "slots_restored": slots_restored,
            "session_contract_status": "UNAVAILABLE_LEGACY",
            "message": f"Version '{new_label}' successfully restored from backup with {slots_restored} scheduled slots."
        }

    @staticmethod
    async def batch_restore_versions(
        db: AsyncSession,
        backup_ids: List[int]
    ) -> Dict[str, Any]:
        """
        Batch restores multiple archived versions from backup storage.
        """
        if not backup_ids:
            raise HTTPException(status_code=400, detail="No backup IDs provided for restoration.")

        results = []
        for bid in backup_ids:
            res = await VersionLifecycleService.restore_version(db, bid)
            results.append(res)

        return {
            "success": True,
            "restored_count": len(results),
            "results": results,
            "message": f"Successfully restored {len(results)} version(s) from backup storage."
        }

    @staticmethod
    async def permanent_delete_archived(
        db: AsyncSession,
        backup_id: int
    ) -> Dict[str, Any]:
        """
        Permanently purges an archived backup record from timetable_versions_backup.
        """
        stmt = VersionLifecycleService._scope_tenant(
            select(TimetableVersionBackup).where(TimetableVersionBackup.id == backup_id),
            TimetableVersionBackup,
            db,
        )
        res = await db.execute(stmt)
        backup = res.scalar_one_or_none()
        if not backup:
            raise HTTPException(status_code=404, detail=f"Backup #{backup_id} not found.")

        lbl = backup.version_label
        await db.delete(backup)
        await db.commit()

        return {
            "success": True,
            "message": f"Archived version backup '{lbl}' permanently deleted."
        }

    @staticmethod
    async def batch_permanent_delete_archived(
        db: AsyncSession,
        backup_ids: List[int]
    ) -> Dict[str, Any]:
        """
        Permanently purges multiple archived backup records from timetable_versions_backup.
        """
        if not backup_ids:
            raise HTTPException(status_code=400, detail="No backup IDs provided for permanent deletion.")

        deleted_labels = []
        for bid in backup_ids:
            stmt = VersionLifecycleService._scope_tenant(
                select(TimetableVersionBackup).where(TimetableVersionBackup.id == bid),
                TimetableVersionBackup,
                db,
            )
            res = await db.execute(stmt)
            backup = res.scalar_one_or_none()
            if backup:
                deleted_labels.append(backup.version_label)
                await db.delete(backup)

        await db.commit()

        return {
            "success": True,
            "purged_count": len(deleted_labels),
            "purged_labels": deleted_labels,
            "message": f"Permanently deleted {len(deleted_labels)} archived version(s) from backup storage."
        }

    @staticmethod
    async def create_dummy_versions(
        db: AsyncSession,
        names: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Creates dummy timetable versions for testing batch delete and restore workflows.
        """
        # Get active academic year ID
        from app.models.academic_year import AcademicYear
        inst_id = VersionLifecycleService._tenant_id(db)
        ay_stmt = VersionLifecycleService._scope_tenant(
            select(AcademicYear).order_by(AcademicYear.is_current.desc(), AcademicYear.id.asc()).limit(1),
            AcademicYear,
            db,
        )
        ay_res = await db.execute(ay_stmt)
        ay = ay_res.scalar_one_or_none()
        ay_id = ay.id if ay else 1
        target_inst_id = inst_id or (ay.institution_id if ay else 1)

        created = []
        for name in names:
            clean_name = name.strip()
            if not clean_name:
                continue
            ver = TimetableVersion(
                institution_id=target_inst_id,
                academic_year_id=ay_id,
                version_label=clean_name,
                is_current=False,
                source="DUMMY_TEST",
                notes=f"Dummy test version created for batch deletion verification at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            )
            db.add(ver)
            await db.flush()
            created.append({
                "id": ver.id,
                "version_label": ver.version_label,
                "is_current": ver.is_current,
                "notes": ver.notes
            })

        await db.commit()
        try:
            await RedisCacheManager.clear_pattern("cache:timetable:*")
        except Exception:
            pass

        return created

    @staticmethod
    def classify_version_state(
        *,
        slots_count: int,
        sections_covered: int,
        total_active_sections: int,
        hard_violations_count: int = 0,
        is_current: bool = False,
        source: Optional[str] = None,
        notes: Optional[str] = None,
        period_config_snapshot: Optional[Dict[str, Any]] = None,
        constraint_config_snapshot: Optional[Dict[str, Any]] = None,
        session_contract_snapshot: Optional[Dict[str, Any]] = None,
        blank_rooms_count: int = 0,
        blank_faculty_count: int = 0,
    ) -> Dict[str, Any]:
        """Classify version lifecycle state, provenance, and publish eligibility cleanly."""
        has_period_snapshot = bool(period_config_snapshot)
        has_constraint_snapshot = bool(constraint_config_snapshot)
        has_session_contract_snapshot = bool(session_contract_snapshot)

        notes_upper = str(notes or "").upper()
        source_upper = str(source or "").upper()
        snap_dict = constraint_config_snapshot if isinstance(constraint_config_snapshot, dict) else {}
        is_provisional_flag = bool(
            snap_dict.get("provisional_class_coverage") is True
            or snap_dict.get("acceptance_profile") in {"CLASS_COMPLETE_ROOM_PENDING", "PROVISIONAL_CLASS_COVERAGE_ONLY"}
        )
        is_room_pending = bool(
            is_provisional_flag
            or source_upper == "CLASS_ONLY"
            or "CLASS_COMPLETE_ROOM_PENDING" in notes_upper
            or "ROOM-PENDING" in notes_upper
            or blank_rooms_count > 0
        )
        has_all_sections = total_active_sections > 0 and sections_covered >= total_active_sections

        if is_provisional_flag or is_room_pending:
            snapshot_provenance = "PROVISIONAL_ROOMLESS"
        elif has_period_snapshot and has_constraint_snapshot:
            snapshot_provenance = "SNAPSHOTTED"
        elif has_period_snapshot or has_constraint_snapshot or has_session_contract_snapshot:
            snapshot_provenance = "PARTIAL_SNAPSHOT"
        else:
            snapshot_provenance = "LEGACY_NO_SNAPSHOT"

        block_reasons: List[str] = []
        if slots_count <= 0:
            block_reasons.append("Version has 0 scheduled slots.")
        if is_room_pending:
            if blank_rooms_count > 0:
                block_reasons.append(f"Contains {blank_rooms_count} physical slot(s) missing room assignments.")
            else:
                block_reasons.append("Provisional room-pending schedule cannot be published as active.")
        if total_active_sections <= 0:
            block_reasons.append("No active sections exist in this institution to verify full coverage.")
        elif sections_covered < total_active_sections:
            block_reasons.append(
                f"Partial section coverage ({sections_covered}/{total_active_sections} active sections)."
            )
        if (hard_violations_count or 0) > 0:
            block_reasons.append(f"Contains {hard_violations_count} hard constraint violation(s).")
        if not (has_period_snapshot and has_constraint_snapshot):
            block_reasons.append("Missing immutable period and constraint configuration snapshots.")

        if slots_count <= 0:
            publication_status = "EMPTY"
        elif is_room_pending:
            publication_status = "CLASS_COMPLETE_ROOM_PENDING" if has_all_sections else "DRAFT"
        elif total_active_sections > 0 and sections_covered < total_active_sections:
            publication_status = "SCOPED_PARTIAL"
        elif (hard_violations_count or 0) > 0:
            publication_status = "DRAFT"
        elif is_current:
            publication_status = "PUBLISHED_COMPLETE"
        elif has_period_snapshot and has_constraint_snapshot:
            publication_status = "COMPLETE_READY"
        else:
            publication_status = "LEGACY_UNSNAPSHOTTED"

        return {
            "publication_status": publication_status,
            "sections_covered": sections_covered,
            "total_active_sections": total_active_sections,
            "blank_rooms_count": blank_rooms_count,
            "blank_faculty_count": blank_faculty_count,
            "has_period_snapshot": has_period_snapshot,
            "has_constraint_snapshot": has_constraint_snapshot,
            "has_session_contract_snapshot": has_session_contract_snapshot,
            "snapshot_provenance": snapshot_provenance,
            "is_room_pending": is_room_pending,
            "can_publish": len(block_reasons) == 0,
            "publish_block_reasons": block_reasons,
        }

    @staticmethod
    async def publish_version(
        db: AsyncSession,
        version_id: int,
        period_config_snapshot: Optional[Dict[str, Any]] = None,
        constraint_config_snapshot: Optional[Dict[str, Any]] = None,
        enforce_section_coverage: bool = True,
        enforce_snapshots: bool = True,
        enforce_room_completeness: bool = False,
    ) -> Dict[str, Any]:
        """
        Formally publishes a timetable version to make it active (is_current = True).
        
        Guarantees:
        1. Version must exist (and belong to active tenant if tenant-scoped).
        2. Room-pending / provisional class-only schedules are never promoted to active.
        3. If enforce_section_coverage=True: checks that every active section in the institution
           has at least one scheduled entry in this version.
        4. If enforce_snapshots=True: mandates that both period_config_snapshot and
           constraint_config_snapshot are populated.
        5. Atomically resets previous active versions to is_current=False and sets target version to is_current=True.
        6. Flushes and clears Redis cache.
        """
        # 1. Fetch version (tenant-scoped when active)
        ver_stmt = VersionLifecycleService._scope_tenant(
            select(TimetableVersion).where(TimetableVersion.id == version_id),
            TimetableVersion,
            db,
        )
        ver_res = await db.execute(ver_stmt)
        version = ver_res.scalar_one_or_none()
        if not version:
            raise HTTPException(status_code=404, detail=f"Timetable version #{version_id} not found.")

        # 2. Check snapshot requirement
        p_snap = period_config_snapshot or version.period_config_snapshot
        c_snap = constraint_config_snapshot or version.constraint_config_snapshot
        if enforce_snapshots and (not p_snap or not c_snap):
            raise HTTPException(
                status_code=400,
                detail="SNAPSHOT_REQUIRED: Published timetable versions must possess immutable period and constraint configuration snapshots."
            )

        # 2b. Reject explicitly provisional / room-pending class-only schedules
        c_snap_dict = c_snap if isinstance(c_snap, dict) else {}
        notes_upper = str(version.notes or "").upper()
        source_upper = str(version.source or "").upper()
        if (
            c_snap_dict.get("provisional_class_coverage") is True
            or c_snap_dict.get("acceptance_profile") in {"CLASS_COMPLETE_ROOM_PENDING", "PROVISIONAL_CLASS_COVERAGE_ONLY"}
            or source_upper == "CLASS_ONLY"
            or "CLASS_COMPLETE_ROOM_PENDING" in notes_upper
        ):
            raise HTTPException(
                status_code=422,
                detail="ROOM_PENDING_VERSION_CANNOT_PUBLISH: Provisional class-coverage or room-pending versions cannot be promoted to the active campus timetable."
            )

        # 3. Check section coverage (strictly scoped to version's institution)
        if enforce_section_coverage:
            from app.models.section import Section
            total_active_secs = (await db.execute(
                select(func.count(Section.id)).where(
                    Section.is_active == True,
                    Section.institution_id == version.institution_id,
                )
            )).scalar() or 0

            sched_secs_count = (await db.execute(
                select(func.count(func.distinct(TimetableEntry.section_id)))
                .where(
                    TimetableEntry.timetable_version_id == version_id,
                    TimetableEntry.institution_id == version.institution_id,
                )
            )).scalar() or 0

            if sched_secs_count < total_active_secs:
                raise HTTPException(
                    status_code=400,
                    detail=f"INSUFFICIENT_COVERAGE: Cannot publish timetable version covering only {sched_secs_count}/{total_active_secs} active sections."
                )

            # The public activation route enables section coverage. Keep its
            # exact L/T/P completeness gate aligned with generation and draft
            # persistence. Static quota and unapproved workload checks remain
            # outside this gate.
            await VersionLifecycleService._validate_exact_curriculum_demand(db, version)

        # 3b. Verify entries, room completeness (when enforced), and zero hard conflicts before publishing
        db_entry_count = (await db.execute(
            select(func.count(TimetableEntry.id)).where(
                TimetableEntry.timetable_version_id == version_id,
                TimetableEntry.institution_id == version.institution_id,
            )
        )).scalar() or 0
        if enforce_room_completeness and db_entry_count <= 0:
            raise HTTPException(
                status_code=422,
                detail="EMPTY_VERSION_CANNOT_PUBLISH: Cannot publish a timetable version with 0 scheduled slots.",
            )
        if enforce_room_completeness and db_entry_count > 0:
            from sqlalchemy import or_
            exempt_types = ("LIB", "LIBRARY", "BREAK", "LUNCH", "SL_EL", "CRT", "SL", "COUNSELLING", "MENTORING")
            raw_room_upper = func.upper(func.coalesce(TimetableEntry.raw_room_text, ""))
            blank_room_entries = (await db.execute(
                select(func.count(TimetableEntry.id)).where(
                    TimetableEntry.timetable_version_id == version_id,
                    TimetableEntry.institution_id == version.institution_id,
                    or_(
                        TimetableEntry.room_id.is_(None),
                        raw_room_upper.like("ROOM-PENDING%"),
                        raw_room_upper.contains("__CLASS_ONLY__"),
                    ),
                    ~func.upper(func.coalesce(TimetableEntry.entry_type, "L")).in_(exempt_types),
                )
            )).scalar() or 0
            if blank_room_entries > 0:
                raise HTTPException(
                    status_code=422,
                    detail=f"ROOM_PENDING_VERSION_CANNOT_PUBLISH: Cannot publish version with {blank_room_entries} slot(s) missing physical room assignments.",
                )
        if db_entry_count > 0:
            from app.services.timetable_service import TimetableService
            from solver.conflict_checker import ConflictChecker
            tt_data = await TimetableService.get_version_timetable(
                db, version_id=version_id, section_name="ALL", bypass_cache=True
            )
            tt_entries = tt_data.get("entries", [])
            if tt_entries:
                clash_report = ConflictChecker().detect(tt_entries)
                if clash_report.total_hard_violations > 0:
                    raise HTTPException(
                        status_code=400,
                        detail=f"HARD_VIOLATIONS_PRESENT: Cannot publish version with {clash_report.total_hard_violations} hard constraint violation(s)."
                    )

        # 4. Atomically demote existing current versions within the same institution (and academic year if scoped)
        demote_filters = [
            TimetableVersion.id != version_id,
            TimetableVersion.institution_id == version.institution_id,
        ]
        if getattr(version, "academic_year_id", None) is not None and hasattr(TimetableVersion, "academic_year_id"):
            demote_filters.append(TimetableVersion.academic_year_id == version.academic_year_id)
        await db.execute(
            update(TimetableVersion)
            .where(*demote_filters)
            .values(is_current=False)
        )

        # 5. Promote target version
        version.is_current = True
        if p_snap:
            version.period_config_snapshot = p_snap
        if c_snap:
            version.constraint_config_snapshot = c_snap

        await db.flush()
        await db.commit()

        try:
            await RedisCacheManager.clear_pattern("cache:timetable:*", institution_id=version.institution_id)
        except Exception as exc:
            logger.warning("Failed to clear timetable cache after publishing version %s: %s", version_id, exc)

        return {
            "version_id": version.id,
            "version_label": version.version_label,
            "is_current": version.is_current,
            "period_config_snapshot": version.period_config_snapshot,
            "constraint_config_snapshot": version.constraint_config_snapshot,
            "status": "PUBLISHED"
        }
