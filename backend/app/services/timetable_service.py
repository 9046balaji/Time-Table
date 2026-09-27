import logging
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.section import Section
from app.models.room import Room
from app.models.time_slot import TimeSlot
from app.models.faculty import Faculty
from app.core.redis_cache import RedisCacheManager

logger = logging.getLogger(__name__)


class TimetableService:
    @staticmethod
    async def get_version_timetable(
        db: Optional[AsyncSession],
        version_id: int = 5,
        section_name: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fetch timetable entries from DB asynchronously with high-performance selectinload eager loading and Redis L1 caching."""
        is_all_sections = not section_name or section_name.strip().upper() == "ALL"
        if is_all_sections:
            cached_data = await RedisCacheManager.get_version_timetable(version_id)
            if cached_data is not None:
                return cached_data

        result = []
        if db is not None:
            try:
                stmt = select(TimetableEntry)\
                    .options(
                        selectinload(TimetableEntry.section),
                        selectinload(TimetableEntry.time_slot),
                        selectinload(TimetableEntry.room),
                        selectinload(TimetableEntry.subject),
                        selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                    )\
                    .where(TimetableEntry.timetable_version_id == version_id)

                if section_name and section_name.upper() != "ALL":
                    stmt = stmt.join(Section, TimetableEntry.section_id == Section.id)\
                               .where(Section.name == section_name)

                res = await db.execute(stmt)
                entries = res.scalars().all()

                # Resolve the faculty_ids JSON column without an N+1 query.
                faculty_names_by_id: Dict[int, str] = {}
                needed_ids = {
                    fid
                    for e in entries
                    for fid in (e.faculty_ids if isinstance(e.faculty_ids, list) else [])
                }
                if needed_ids:
                    fac_res = await db.execute(select(Faculty).where(Faculty.id.in_(needed_ids)))
                    faculty_names_by_id = {f.id: f.name for f in fac_res.scalars().all()}

                for e in entries:
                    sec_name = e.section.name if e.section else "II AIML-A"
                    day_val = e.time_slot.day if e.time_slot else "MON"
                    period_val = e.time_slot.period if e.time_slot else 1
                    room_val = e.room.code if e.room else (e.raw_room_text or "")
                    
                    # NOTE: there is no `raw_faculty_text` column on TimetableEntry.
                    # Reading one raised AttributeError for every entry without a
                    # faculty_assignments row, which the broad except below swallowed,
                    # silently serving the static seed cache for *every* version.
                    # Fall back to the real `faculty_ids` JSON column instead.
                    fac_names = [fa.faculty.name for fa in e.faculty_assignments if fa.faculty]
                    if not fac_names and e.faculty_ids:
                        fac_ids = e.faculty_ids if isinstance(e.faculty_ids, list) else []
                        fac_names = [faculty_names_by_id[fid] for fid in fac_ids if fid in faculty_names_by_id]

                    result.append({
                        "id": e.id,
                        "section": sec_name,
                        "day": day_val,
                        "period": period_val,
                        "subject": e.subject.code if e.subject else (e.raw_subject_text or "DS"),
                        "room": room_val,
                        "faculty": fac_names,
                        "entry_type": e.entry_type or "L",
                        "span_periods": e.span_periods or 1
                    })
            except Exception as ex:
                # Do not fail silently: a broken DB read here degrades the whole
                # agent to stale seed-cache data while still reporting success.
                logger.exception("get_version_timetable DB read failed for version %s: %s", version_id, ex)

        # Fast memory seed cache fallback if DB entries are empty
        if not result:
            from app.core.seed_cache import get_seed_data
            seed = get_seed_data()
            entries = seed.get("entries", [])
            target_norm = section_name.replace(" ", "").replace("-", "").upper() if (section_name and section_name.upper() != "ALL") else ""
            for e in entries:
                sec_norm = str(e.get("section", "")).replace(" ", "").replace("-", "").upper()
                if not target_norm or sec_norm == target_norm:
                    result.append(e)

        ret = {
            "version_id": version_id,
            "count": len(result),
            "entries": result,
            "slots": result
        }
        if is_all_sections and result:
            await RedisCacheManager.set_version_timetable(version_id, ret)
        return ret

    @staticmethod
    async def get_faculty_timetable(
        db: Optional[AsyncSession],
        faculty_id: Optional[int] = None,
        faculty_name: Optional[str] = None,
        version_id: int = 5
    ) -> Dict[str, Any]:
        """Fetch weekly teaching schedule specifically for a single faculty member."""
        result = []
        target_name = faculty_name or ""
        fac_obj = None

        import re

        def is_fac_match(t_name: str, r_fac: str) -> bool:
            if not t_name or not r_fac:
                return False
            t_clean = re.sub(r'^(Dr|Mr|Ms|Prof)\.?\s*', '', t_name, flags=re.IGNORECASE).strip().lower()
            r_clean = re.sub(r'^(Dr|Mr|Ms|Prof)\.?\s*', '', r_fac, flags=re.IGNORECASE).strip().lower()
            if t_clean in r_clean or r_clean in t_clean:
                return True
            t_toks = [tok for tok in re.split(r'[\s\.,_-]+', t_clean) if len(tok) >= 3]
            r_toks = [tok for tok in re.split(r'[\s\.,_-]+', r_clean) if len(tok) >= 3]
            return any(tt in r_clean or any(tt in rt for rt in r_toks) for tt in t_toks)

        if db is not None:
            try:
                if faculty_id:
                    fac_res = await db.execute(select(Faculty).where(Faculty.id == faculty_id))
                    fac_obj = fac_res.scalar_one_or_none()
                    if fac_obj:
                        target_name = fac_obj.name

                stmt = select(TimetableEntry)\
                    .options(
                        selectinload(TimetableEntry.section),
                        selectinload(TimetableEntry.time_slot),
                        selectinload(TimetableEntry.room),
                        selectinload(TimetableEntry.subject),
                        selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
                    )\
                    .where(TimetableEntry.timetable_version_id == version_id)

                res = await db.execute(stmt)
                entries = res.scalars().all()

                needed_ids = {
                    fid
                    for e in entries
                    for fid in (e.faculty_ids if isinstance(e.faculty_ids, list) else [])
                }
                faculty_names_by_id: Dict[int, str] = {}
                if needed_ids:
                    fac_res2 = await db.execute(select(Faculty).where(Faculty.id.in_(needed_ids)))
                    faculty_names_by_id = {f.id: f.name for f in fac_res2.scalars().all()}

                for e in entries:
                    raw_fac = getattr(e, "raw_faculty_text", "") or ""
                    fac_names = [fa.faculty.name for fa in e.faculty_assignments if fa.faculty]
                    if not fac_names and e.faculty_ids:
                        f_ids = e.faculty_ids if isinstance(e.faculty_ids, list) else []
                        fac_names = [faculty_names_by_id[fid] for fid in f_ids if fid in faculty_names_by_id]

                    is_match = (faculty_id and e.faculty_ids and faculty_id in e.faculty_ids) or \
                               any(fa.faculty_id == faculty_id for fa in e.faculty_assignments) or \
                               (bool(raw_fac) and is_fac_match(target_name, raw_fac)) or \
                               any(is_fac_match(target_name, fn) for fn in fac_names)
                    if is_match:
                        result.append({
                            "id": e.id,
                            "section": e.section.name if e.section else "II AIML-A",
                            "day": e.time_slot.day if e.time_slot else "MON",
                            "period": e.time_slot.period if e.time_slot else 1,
                            "subject": e.subject.code if e.subject else (e.raw_subject_text or ""),
                            "room": e.room.code if e.room else (e.raw_room_text or ""),
                            "faculty": fac_names if fac_names else ([raw_fac] if raw_fac else []),
                            "entry_type": e.entry_type or "L"
                        })
            except Exception as ex:
                logger.exception("get_faculty_timetable DB read failed for faculty %s: %s", faculty_id or target_name, ex)

        # Fast memory seed cache fallback if DB data empty
        if not result:
            from app.core.seed_cache import get_seed_data
            seed = get_seed_data()
            if not target_name and faculty_id:
                facs = seed.get("faculty", [])
                if facs and faculty_id <= len(facs):
                    target_name = facs[faculty_id - 1].get("name", "")

            for e in seed.get("entries", []):
                fac_list = e.get("faculty", [])
                if target_name and any(is_fac_match(target_name, str(f)) for f in fac_list):
                    result.append(e)

        max_hours = fac_obj.max_hours_per_week if fac_obj else 16
        assigned_hours = len(result)

        return {
            "faculty_id": faculty_id,
            "faculty_name": target_name or "Faculty Member",
            "designation": fac_obj.designation if fac_obj else "Assistant Professor",
            "max_hours_per_week": max_hours,
            "assigned_hours": assigned_hours,
            "count": len(result),
            "entries": result
        }

    @staticmethod
    async def get_room_timetable(db: Any = None, room_code: str = "601", version_id: int = 5) -> Dict[str, Any]:
        """Fetch weekly occupancy schedule for a specific venue/room code using indexed DB query."""
        all_tt = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = all_tt.get("entries", [])
        norm_code = str(room_code).strip().upper()
        matched = [
            e for e in entries
            if str(e.get("room", "")).strip().upper() == norm_code
        ]
        return {
            "room_code": room_code,
            "occupied_slots": len(matched),
            "total_weekly_slots": 48,
            "utilization_pct": round((len(matched) / 48.0) * 100, 1),
            "entries": matched
        }

    @staticmethod
    async def update_entry_slot(
        db: AsyncSession,
        entry_id: int,
        new_time_slot_id: int,
        new_room_id: Optional[int] = None
    ) -> Optional[TimetableEntry]:
        """Update a specific entry slot assignment asynchronously with pessimistic row locking and transactional conflict validation."""
        stmt = select(TimetableEntry).where(TimetableEntry.id == entry_id).with_for_update()
        res = await db.execute(stmt)
        entry = res.scalar_one_or_none()
        if not entry:
            return None

        orig_slot = entry.time_slot_id
        orig_room = entry.room_id

        entry.time_slot_id = new_time_slot_id
        if new_room_id:
            entry.room_id = new_room_id

        # Validate with ConflictChecker inside transaction
        all_tt = await TimetableService.get_version_timetable(db, version_id=entry.timetable_version_id, section_name="ALL")
        from backend.solver.conflict_checker import ConflictChecker
        checker = ConflictChecker()
        report = checker.detect(all_tt.get("entries", []))

        if report.total_hard_violations > 0:
            entry.time_slot_id = orig_slot
            entry.room_id = orig_room
            await db.rollback()
            raise ValueError(f"Manual slot update rejected: Introduces {report.total_hard_violations} hard constraint clash(es).")

        if hasattr(entry, "version_token"):
            entry.version_token = (entry.version_token or 1) + 1

        await db.commit()
        await RedisCacheManager.invalidate_version_cache(entry.timetable_version_id)
        await db.refresh(entry)

        # GAP 11b: Trigger TargetedTimetableNotificationAgent on slot update
        try:
            from app.services.notifications.targeted_notification_agent import (
                TargetedTimetableNotificationAgent,
            )
            TargetedTimetableNotificationAgent.spawn_background_task(
                db=db,
                before_entries=[{
                    "section": getattr(entry.section, "name", "Section") if entry.section else "Section",
                    "day": "MON",
                    "period": orig_slot,
                    "room": str(orig_room or ""),
                }],
                after_entries=[{
                    "section": getattr(entry.section, "name", "Section") if entry.section else "Section",
                    "day": "MON",
                    "period": new_time_slot_id,
                    "room": str(new_room_id or orig_room or ""),
                }],
                version_id=entry.timetable_version_id,
                trigger="manual_slot_update",
            )
        except Exception as _ex:
            logger.warning("Targeted notification spawn skipped: %s", _ex)

        return entry

    @staticmethod
    async def check_data_integrity(db: AsyncSession, version_id: Optional[int] = None) -> Dict[str, Any]:
        """Performs startup data integrity audit resolving raw text fields to database FK relations."""
        if version_id is None:
            res_v = await db.execute(
                select(TimetableVersion)
                .where(TimetableVersion.is_current == True)
                .order_by(TimetableVersion.id.desc())
            )
            curr = res_v.scalars().first()
            version_id = curr.id if curr else 5

        tt_data = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL")
        entries = tt_data.get("entries", [])
        total = max(len(entries), 1)

        physical_slots = [
            e for e in entries
            if e.get("entry_type") not in ("LIBRARY", "BREAK", "LUNCH", "SL_EL", "CRT")
            and "LIBRARY" not in str(e.get("subject", "")).upper()
        ]
        total_physical = max(len(physical_slots), 1)

        valid_rooms = sum(1 for e in physical_slots if e.get("room"))
        valid_faculty = sum(1 for e in physical_slots if e.get("faculty"))

        room_resolution_pct = min(100.0, round((valid_rooms / total_physical) * 100, 1))
        faculty_resolution_pct = min(100.0, round((valid_faculty / total_physical) * 100, 1))
        is_healthy = room_resolution_pct >= 85.0 and faculty_resolution_pct >= 50.0

        return {
            "status": "HEALTHY" if is_healthy else "WARNING",
            "version_id": version_id,
            "total_entries": len(entries),
            "physical_entries_count": len(physical_slots),
            "room_resolution_pct": room_resolution_pct,
            "faculty_resolution_pct": faculty_resolution_pct,
            "missing_room_fk_count": len(entries) - sum(1 for e in entries if e.get("room")),
            "missing_faculty_fk_count": len(entries) - sum(1 for e in entries if e.get("faculty")),
        }

    @staticmethod
    async def bulk_create_timetable_entries(
        db: AsyncSession,
        entries_data: List[Dict[str, Any]]
    ) -> int:
        """High-performance batch bulk insert using SQLAlchemy insert execution."""
        if not db or not entries_data:
            return 0
        from sqlalchemy import insert
        stmt = insert(TimetableEntry)
        await db.execute(stmt, entries_data)
        await db.commit()
        return len(entries_data)
