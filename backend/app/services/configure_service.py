import os
import io
import csv
import logging
from typing import List, Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text, func, or_, inspect

logger = logging.getLogger(__name__)

from app.core.exceptions import (
    ResourceNotFoundException,
    ConflictException,
    CapacityExceededException
)
from app.repositories.faculty_repository import FacultyRepository
from app.repositories.room_repository import RoomRepository
from app.repositories.subject_repository import SubjectRepository
from app.repositories.section_repository import SectionRepository
from app.models.section_subject import SectionSubject
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.subject import Subject
from app.models.section import Section
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.combined_cohort import CombinedCohort
from app.models.clash_report import ClashReport
from app.models.department import Department
from app.models.multi_faculty_assignment import MultiFacultyAssignment
from app.core.redis_cache import RedisCacheManager
from app.schemas.configure import (
    FacultyCreate, FacultyUpdate, FacultyResponse,
    RoomCreate, RoomUpdate, RoomResponse,
    SubjectCreate, SubjectUpdate, SubjectResponse,
    SectionCreate, SectionUpdate, SectionResponse,
    SectionSubjectMapRequest, SectionSubjectMapResponse,
    CSVImportResult
)


from app.models.system_setting import SystemSetting


class ConfigureService:
    """Service layer orchestrating business logic and transaction boundaries for entity configuration."""
    def __init__(self, db: AsyncSession):
        self.db = db
        self.faculty_repo = FacultyRepository(db)
        self.room_repo = RoomRepository(db)
        self.subject_repo = SubjectRepository(db)
        self.section_repo = SectionRepository(db)

    @staticmethod
    async def _invalidate_entity_caches(entity_type: str) -> None:
        """Invalidate both solver context and API entity caches after mutations."""
        from app.services.constraint_context_service import ConstraintContextService
        ConstraintContextService.invalidate_cache()
        await RedisCacheManager.invalidate_entities_cache(entity_type)

    async def _resolve_version_id(self, version_id: Optional[int] = None) -> Optional[int]:
        if version_id:
            return version_id
        try:
            v_stmt = select(TimetableVersion.id).where(TimetableVersion.is_current == True).order_by(TimetableVersion.id.desc()).limit(1)
            v_res = await self.db.execute(v_stmt)
            vid = v_res.scalar()
            if vid:
                return vid
            v_stmt2 = select(TimetableEntry.timetable_version_id).group_by(TimetableEntry.timetable_version_id).order_by(TimetableEntry.timetable_version_id.desc()).limit(1)
            v_res2 = await self.db.execute(v_stmt2)
            vid2 = v_res2.scalar()
            if vid2:
                return vid2
            v_stmt3 = select(TimetableVersion.id).order_by(TimetableVersion.id.desc()).limit(1)
            v_res3 = await self.db.execute(v_stmt3)
            return v_res3.scalar()
        except Exception as ex:
            logger.warning(f"Failed to resolve active version in configure service: {ex}")
            return None

    async def _table_exists(self, table_name: str) -> bool:
        connection = await self.db.connection()
        return await connection.run_sync(lambda sync_connection: inspect(sync_connection).has_table(table_name))

    @staticmethod
    def _room_response(room: Room) -> RoomResponse:
        """Serialize legacy room rows without allowing duplicate aliases to break reads."""
        values = {
            field_name: getattr(room, field_name, field.default)
            for field_name, field in RoomResponse.model_fields.items()
        }
        aliases = values.get("aliases") or []
        values["aliases"] = sorted({str(alias).strip().upper() for alias in aliases if str(alias).strip()})
        return RoomResponse.model_validate(values)

    # ---------------------------------------------------------
    # FACULTY SERVICES
    # ---------------------------------------------------------
    async def list_faculty(
        self,
        dept_id: Optional[int] = None,
        designation: Optional[str] = None,
        search: Optional[str] = None,
        version_id: Optional[int] = None
    ) -> List[FacultyResponse]:
        total_count = await self.faculty_repo.count()
        if total_count > 0:
            items = await self.faculty_repo.find_by_filters(dept_id=dept_id, designation=designation, search=search)
            target_vid = await self._resolve_version_id(version_id)
            fac_stats: Dict[int, Dict[str, Any]] = {}
            if target_vid:
                try:
                    agg_stmt = text("""
                        SELECT subq.f_id::int AS faculty_id,
                               SUM(COALESCE(te.span_periods, 1)) AS current_weekly_hours,
                               ARRAY_REMOVE(ARRAY_AGG(DISTINCT COALESCE(sub.code, te.raw_subject_text)), NULL) AS subjects_taught,
                               ARRAY_REMOVE(ARRAY_AGG(DISTINCT sec.name), NULL) AS assigned_sections
                        FROM (
                            SELECT tef.timetable_entry_id, tef.faculty_id::text AS f_id
                            FROM timetable_entry_faculty tef
                            JOIN timetable_entries te ON te.id = tef.timetable_entry_id
                            WHERE te.timetable_version_id = :vid
                            UNION
                            SELECT te.id AS timetable_entry_id, jsonb_array_elements_text(te.faculty_ids) AS f_id
                            FROM timetable_entries te
                            WHERE te.timetable_version_id = :vid
                              AND te.faculty_ids IS NOT NULL
                              AND jsonb_typeof(te.faculty_ids) = 'array'
                        ) subq
                        JOIN timetable_entries te ON te.id = subq.timetable_entry_id
                        LEFT JOIN subjects sub ON sub.id = te.subject_id
                        LEFT JOIN sections sec ON sec.id = te.section_id
                        WHERE subq.f_id ~ '^[0-9]+$'
                        GROUP BY subq.f_id::int
                    """)
                    agg_data = await self.db.execute(agg_stmt, {"vid": target_vid})
                    for r in agg_data:
                        fac_stats[r.faculty_id] = {
                            "current_weekly_hours": r.current_weekly_hours,
                            "subjects_taught": [s for s in (r.subjects_taught or []) if s and str(s).strip()],
                            "assigned_sections": [s for s in (r.assigned_sections or []) if s and str(s).strip()],
                        }
                except Exception as ex:
                    logger.warning(f"Error querying faculty timetable stats for version {target_vid}: {ex}")

            res_list = []
            for f in items:
                fac_resp = FacultyResponse.model_validate(f)
                if f.id in fac_stats:
                    st = fac_stats[f.id]
                    fac_resp.current_weekly_hours = st["current_weekly_hours"]
                    fac_resp.subjects_taught = st["subjects_taught"]
                    fac_resp.assigned_sections = st["assigned_sections"]
                res_list.append(fac_resp)
            return res_list


        # Seed cache fallback only if DB table is completely empty/unseeded
        from app.core.seed_cache import get_seed_data
        seed = get_seed_data()
        fallback = [FacultyResponse(**f) for f in seed.get("faculty", [])]
        if designation:
            fallback = [f for f in fallback if f.designation == designation]
        if search:
            fallback = [f for f in fallback if search.lower() in f.name.lower()]
        return fallback

    async def create_faculty(self, payload: FacultyCreate) -> FacultyResponse:
        if payload.employee_id:
            existing = await self.faculty_repo.get_by_employee_id(payload.employee_id)
            if existing:
                raise ConflictException(f"Faculty with Employee ID '{payload.employee_id}' already exists.")

        created = await self.faculty_repo.create(payload.model_dump())
        await self._invalidate_entity_caches("faculty")
        return FacultyResponse.model_validate(created)

    async def update_faculty(self, faculty_id: int, payload: FacultyUpdate) -> FacultyResponse:
        if payload.employee_id:
            existing = await self.faculty_repo.get_by_employee_id(payload.employee_id)
            if existing and existing.id != faculty_id:
                raise ConflictException(f"Faculty with Employee ID '{payload.employee_id}' already exists.")
        updated = await self.faculty_repo.update(faculty_id, payload.model_dump(exclude_unset=True))
        if not updated:
            raise ResourceNotFoundException("Faculty member", faculty_id)
        await self._invalidate_entity_caches("faculty")
        return FacultyResponse.model_validate(updated)

    async def delete_faculty(self, faculty_id: int) -> None:
        curriculum_refs = (
            await self.db.execute(
                select(func.count()).select_from(SectionSubject).where(
                    or_(
                        SectionSubject.lecture_faculty_id == faculty_id,
                        SectionSubject.tutorial_faculty_id == faculty_id,
                        SectionSubject.lab_lead_faculty_id == faculty_id,
                    )
                )
            )
        ).scalar() or 0
        timetable_refs = (
            await self.db.execute(
                select(func.count()).select_from(TimetableEntryFaculty).where(
                    TimetableEntryFaculty.faculty_id == faculty_id
                )
            )
        ).scalar() or 0
        legacy_faculty_ids = (
            await self.db.execute(
                select(TimetableEntry.faculty_ids).where(TimetableEntry.faculty_ids.is_not(None))
            )
        ).scalars().all()
        legacy_timetable_refs = sum(
            1
            for faculty_ids in legacy_faculty_ids
            if isinstance(faculty_ids, list)
            and any(str(candidate) == str(faculty_id) for candidate in faculty_ids)
        )
        lab_co_faculty_ids = (
            await self.db.execute(
                select(SectionSubject.lab_co_faculty_ids).where(SectionSubject.lab_co_faculty_ids.is_not(None))
            )
        ).scalars().all()
        lab_co_refs = sum(
            1
            for faculty_ids in lab_co_faculty_ids
            if isinstance(faculty_ids, list)
            and any(str(candidate) == str(faculty_id) for candidate in faculty_ids)
        )
        department_head_refs = (
            await self.db.execute(
                select(func.count()).select_from(Department).where(Department.head_faculty_id == faculty_id)
            )
        ).scalar() or 0
        multi_primary_refs = 0
        multi_co_refs = 0
        # This legacy table is optional in older deployments. Guard its use so
        # faculty deletion remains safe during rolling schema upgrades.
        if await self._table_exists(MultiFacultyAssignment.__tablename__):
            multi_primary_refs = (
                await self.db.execute(
                    select(func.count()).select_from(MultiFacultyAssignment).where(
                        MultiFacultyAssignment.primary_faculty_id == faculty_id
                    )
                )
            ).scalar() or 0
            multi_co_faculty_ids = (
                await self.db.execute(
                    select(MultiFacultyAssignment.co_faculty_ids).where(
                        MultiFacultyAssignment.co_faculty_ids.is_not(None)
                    )
                )
            ).scalars().all()
            multi_co_refs = sum(
                1
                for faculty_ids in multi_co_faculty_ids
                if isinstance(faculty_ids, list)
                and any(str(candidate) == str(faculty_id) for candidate in faculty_ids)
            )
        total_curriculum_refs = curriculum_refs + lab_co_refs
        total_timetable_refs = timetable_refs + legacy_timetable_refs
        total_governance_refs = department_head_refs + multi_primary_refs + multi_co_refs
        if total_curriculum_refs or total_timetable_refs or total_governance_refs:
            raise ConflictException(
                "Faculty cannot be deleted while referenced by "
                f"{total_curriculum_refs} curriculum assignment(s) and "
                f"{total_timetable_refs} timetable assignment(s) and "
                f"{total_governance_refs} governance/multi-faculty assignment(s). "
                "Reassign those records first."
            )
        deleted = await self.faculty_repo.delete(faculty_id)
        if not deleted:
            raise ResourceNotFoundException("Faculty member", faculty_id)
        await self._invalidate_entity_caches("faculty")

    # ---------------------------------------------------------
    # ROOM & VENUE SERVICES
    # ---------------------------------------------------------
    async def list_rooms(
        self,
        room_type: Optional[str] = None,
        block: Optional[str] = None,
        floor: Optional[str] = None,
        gpu_capable: Optional[bool] = None,
        is_available: Optional[bool] = None,
        search: Optional[str] = None,
        version_id: Optional[int] = None
    ) -> List[RoomResponse]:
        total_count = await self.room_repo.count()
        if total_count > 0:
            items = await self.room_repo.find_by_filters(
                room_type=room_type,
                block=block,
                floor=floor,
                gpu_capable=gpu_capable,
                is_available=is_available,
                search=search,
            )
            target_vid = await self._resolve_version_id(version_id)
            room_stats: Dict[int, Dict[str, int]] = {}
            if target_vid:
                try:
                    stmt = text("""
                        SELECT room_id,
                               COUNT(id) AS session_count,
                               SUM(COALESCE(span_periods, 1)) AS occupied_periods
                        FROM timetable_entries
                        WHERE timetable_version_id = :vid AND room_id IS NOT NULL
                        GROUP BY room_id
                    """)
                    r_res = await self.db.execute(stmt, {"vid": target_vid})
                    for row in r_res:
                        room_stats[row.room_id] = {
                            "session_count": int(row.session_count or 0),
                            "occupied_periods": int(row.occupied_periods or 0),
                        }
                except Exception as ex:
                    logger.warning(f"Error querying room stats for version {target_vid}: {ex}")

            res_list = []
            for r in items:
                r_resp = self._room_response(r)
                if r.id in room_stats:
                    stats = room_stats[r.id]
                    occ = stats["occupied_periods"]
                    r_resp.occupied_slots = occ
                    r_resp.session_count = stats["session_count"]
                    r_resp.utilization_pct = round((occ / 48.0) * 100, 1)
                res_list.append(r_resp)
            return res_list


        # Seed cache fallback only if DB table is completely empty/unseeded
        from app.core.seed_cache import get_seed_data
        seed = get_seed_data()
        fallback = [RoomResponse(**r) for r in seed.get("rooms", [])]
        if room_type:
            fallback = [r for r in fallback if r.room_type == room_type]
        if block:
            fallback = [r for r in fallback if r.block == block]
        if floor:
            fallback = [r for r in fallback if str(r.floor) == str(floor)]
        if gpu_capable is not None:
            fallback = [r for r in fallback if r.gpu_capable == gpu_capable]
        if is_available is not None:
            fallback = [r for r in fallback if r.is_available == is_available]
        if search:
            fallback = [r for r in fallback if search.lower() in r.code.lower()]
        return fallback

    async def create_room(self, payload: RoomCreate) -> RoomResponse:
        existing = await self.room_repo.get_by_code(payload.code)
        if existing:
            raise ConflictException(f"Room code '{payload.code}' already exists.")

        created = await self.room_repo.create(payload.model_dump())
        await self._invalidate_entity_caches("rooms")
        return self._room_response(created)

    async def update_room(self, room_id: int, payload: RoomUpdate) -> RoomResponse:
        if payload.code:
            existing = await self.room_repo.get_by_code(payload.code)
            if existing and existing.id != room_id:
                raise ConflictException(f"Room code '{payload.code}' already exists.")
        updated = await self.room_repo.update(room_id, payload.model_dump(exclude_unset=True))
        if not updated:
            raise ResourceNotFoundException("Room venue", room_id)
        await self._invalidate_entity_caches("rooms")
        return self._room_response(updated)

    async def delete_room(self, room_id: int) -> None:
        references = {
            "timetable assignments": (
                await self.db.execute(
                    select(func.count()).select_from(TimetableEntry).where(TimetableEntry.room_id == room_id)
                )
            ).scalar() or 0,
            "section anchors": (
                await self.db.execute(
                    select(func.count()).select_from(Section).where(Section.anchor_room_id == room_id)
                )
            ).scalar() or 0,
            "combined cohorts": (
                await self.db.execute(
                    select(func.count()).select_from(CombinedCohort).where(CombinedCohort.designated_room_id == room_id)
                )
            ).scalar() or 0,
            "clash reports": (
                await self.db.execute(
                    select(func.count()).select_from(ClashReport).where(ClashReport.room_id == room_id)
                )
            ).scalar() or 0,
        }
        active_references = {label: count for label, count in references.items() if count}
        if active_references:
            summary = ", ".join(f"{count} {label}" for label, count in active_references.items())
            raise ConflictException(
                f"Venue cannot be deleted while referenced by {summary}. "
                "Mark it unavailable or reassign those records first."
            )
        deleted = await self.room_repo.delete(room_id)
        if not deleted:
            raise ResourceNotFoundException("Room venue", room_id)
        await self._invalidate_entity_caches("rooms")

    # ---------------------------------------------------------
    # CURRICULUM SUBJECT SERVICES
    # ---------------------------------------------------------
    async def list_subjects(
        self,
        slot_type: Optional[str] = None,
        is_lab: Optional[bool] = None,
        search: Optional[str] = None
    ) -> List[SubjectResponse]:
        total_count = await self.subject_repo.count()
        if total_count > 0:
            items = await self.subject_repo.find_by_filters(slot_type=slot_type, is_lab=is_lab, search=search)
            return [SubjectResponse.model_validate(s) for s in items]

        # Seed cache fallback only if DB table is completely empty/unseeded
        from app.core.seed_cache import get_seed_data
        seed = get_seed_data()
        fallback = [SubjectResponse(**s) for s in seed.get("subjects", [])]
        if slot_type:
            fallback = [s for s in fallback if s.slot_type == slot_type]
        if search:
            fallback = [s for s in fallback if search.lower() in s.code.lower() or search.lower() in s.full_name.lower()]
        return fallback

    async def create_subject(self, payload: SubjectCreate) -> SubjectResponse:
        existing = await self.subject_repo.get_by_code(payload.code)
        if existing:
            raise ConflictException(f"Subject code '{payload.code}' already exists.")

        created = await self.subject_repo.create(payload.model_dump())
        return SubjectResponse.model_validate(created)

    async def update_subject(self, subject_id: int, payload: SubjectUpdate) -> SubjectResponse:
        updated = await self.subject_repo.update(subject_id, payload.model_dump(exclude_unset=True))
        if not updated:
            raise ResourceNotFoundException("Subject curriculum", subject_id)
        return SubjectResponse.model_validate(updated)

    async def delete_subject(self, subject_id: int) -> None:
        deleted = await self.subject_repo.delete(subject_id)
        if not deleted:
            raise ResourceNotFoundException("Subject curriculum", subject_id)

    # ---------------------------------------------------------
    # SECTION SERVICES
    # ---------------------------------------------------------
    async def list_sections(
        self,
        year_level: Optional[int] = None,
        branch_id: Optional[int] = None,
        search: Optional[str] = None,
        version_id: Optional[int] = None
    ) -> List[SectionResponse]:
        total_count = await self.section_repo.count()
        if total_count > 0:
            items = await self.section_repo.find_by_filters(year_level=year_level, branch_id=branch_id, search=search)
            target_vid = await self._resolve_version_id(version_id)
            sec_stats: Dict[int, int] = {}
            if target_vid:
                try:
                    stmt = text("""
                        SELECT section_id, COUNT(id) as slot_count
                        FROM timetable_entries
                        WHERE timetable_version_id = :vid
                        GROUP BY section_id
                    """)
                    s_res = await self.db.execute(stmt, {"vid": target_vid})
                    for row in s_res:
                        sec_stats[row.section_id] = row.slot_count
                except Exception as ex:
                    logger.warning(f"Error querying section stats for version {target_vid}: {ex}")

            res_list = []
            for s in items:
                s_resp = SectionResponse.model_validate(s)
                if s.id in sec_stats:
                    s_resp.scheduled_slots = sec_stats[s.id]
                res_list.append(s_resp)
            return res_list


        # Seed cache fallback only if DB table is completely empty/unseeded
        from app.core.seed_cache import get_seed_data
        seed = get_seed_data()
        fallback = [SectionResponse(**s) for s in seed.get("sections", [])]
        if year_level is not None:
            fallback = [s for s in fallback if s.year_level == year_level]
        if search:
            fallback = [s for s in fallback if search.lower() in s.name.lower()]
        return fallback

    async def create_section(self, payload: SectionCreate) -> SectionResponse:
        existing = await self.section_repo.get_by_name(payload.name)
        if existing:
            raise ConflictException(f"Section name '{payload.name}' already exists.")

        data = payload.model_dump()
        name_upper = (payload.name or "").upper()
        if "CSBS" in name_upper:
            data["branch_id"] = 4
        elif "IOT" in name_upper:
            data["branch_id"] = 5
        elif "DS" in name_upper or "DATA" in name_upper:
            data["branch_id"] = 3
        elif "AIML" in name_upper or "AI" in name_upper:
            data["branch_id"] = 1
        elif "CS" in name_upper:
            data["branch_id"] = 2

        if "IV " in name_upper or "4TH" in name_upper:
            data["year_level"] = 4
        elif "III " in name_upper or "3RD" in name_upper:
            data["year_level"] = 3
        elif "II " in name_upper or "2ND" in name_upper:
            data["year_level"] = 2
        elif "I " in name_upper or "1ST" in name_upper:
            data["year_level"] = 1

        created = await self.section_repo.create(data)
        return SectionResponse.model_validate(created)

    async def update_section(self, section_id: int, payload: SectionUpdate) -> SectionResponse:
        updated = await self.section_repo.update(section_id, payload.model_dump(exclude_unset=True))
        if not updated:
            raise ResourceNotFoundException("Section", section_id)
        return SectionResponse.model_validate(updated)

    async def delete_section(self, section_id: int) -> None:
        deleted = await self.section_repo.delete(section_id)
        if not deleted:
            raise ResourceNotFoundException("Section", section_id)

    # ---------------------------------------------------------
    # SECTION-SUBJECT TEAM MAPPING
    # ---------------------------------------------------------
    async def batch_assign_section_subject(self, payload: SectionSubjectMapRequest) -> SectionSubjectMapResponse:
        stmt = select(SectionSubject).where(
            SectionSubject.section_id == payload.section_id,
            SectionSubject.subject_id != payload.subject_id
        )
        res = await self.db.execute(stmt)
        existing_maps = res.scalars().all()
        existing_slots = sum(m.lecture_slots_needed + m.tutorial_slots_needed + m.lab_slots_needed for m in existing_maps)
        new_slots = payload.lecture_slots_needed + payload.tutorial_slots_needed + payload.lab_slots_needed

        if (existing_slots + new_slots) > 48:
            raise CapacityExceededException(f"Total weekly slots ({existing_slots + new_slots}) exceeds maximum weekly timetable capacity of 48 slots/week.")

        stmt = select(SectionSubject).where(
            SectionSubject.section_id == payload.section_id,
            SectionSubject.subject_id == payload.subject_id
        )
        res = await self.db.execute(stmt)
        sec_sub = res.scalar_one_or_none()

        if sec_sub:
            sec_sub.lecture_faculty_id = payload.lecture_faculty_id
            sec_sub.tutorial_faculty_id = payload.tutorial_faculty_id
            sec_sub.lab_lead_faculty_id = payload.lab_lead_faculty_id
            sec_sub.lab_co_faculty_ids = payload.lab_co_faculty_ids
            sec_sub.lecture_slots_needed = payload.lecture_slots_needed
            sec_sub.tutorial_slots_needed = payload.tutorial_slots_needed
            sec_sub.lab_slots_needed = payload.lab_slots_needed
        else:
            sec_sub = SectionSubject(**payload.model_dump())
            self.db.add(sec_sub)

        await self.db.commit()
        await self.db.refresh(sec_sub)
        total_slots = sec_sub.lecture_slots_needed + sec_sub.tutorial_slots_needed + sec_sub.lab_slots_needed
        return SectionSubjectMapResponse(
            id=sec_sub.id,
            section_id=sec_sub.section_id,
            subject_id=sec_sub.subject_id,
            lecture_faculty_id=sec_sub.lecture_faculty_id,
            tutorial_faculty_id=sec_sub.tutorial_faculty_id,
            lab_lead_faculty_id=sec_sub.lab_lead_faculty_id,
            lab_co_faculty_ids=sec_sub.lab_co_faculty_ids,
            lecture_slots_needed=sec_sub.lecture_slots_needed,
            tutorial_slots_needed=sec_sub.tutorial_slots_needed,
            lab_slots_needed=sec_sub.lab_slots_needed,
            total_slots=total_slots
        )

    async def list_assignments(
        self,
        section_id: Optional[int] = None,
        subject_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        from sqlalchemy.orm import selectinload
        try:
            stmt = select(SectionSubject).options(
                selectinload(SectionSubject.section),
                selectinload(SectionSubject.subject)
            )
            if section_id:
                stmt = stmt.where(SectionSubject.section_id == section_id)
            if subject_id:
                stmt = stmt.where(SectionSubject.subject_id == subject_id)
            res = await self.db.execute(stmt)
            items = res.scalars().all()
            if items:
                return [
                    {
                        "id": m.id,
                        "section_id": m.section_id,
                        "section_name": m.section.name if m.section else "",
                        "subject_id": m.subject_id,
                        "subject_code": m.subject.code if m.subject else "",
                        "subject_name": m.subject.full_name if m.subject else "",
                        "lecture_faculty_id": m.lecture_faculty_id,
                        "lecture_slots_needed": m.lecture_slots_needed,
                        "tutorial_slots_needed": m.tutorial_slots_needed,
                        "lab_slots_needed": m.lab_slots_needed,
                        "total_slots": m.lecture_slots_needed + m.tutorial_slots_needed + m.lab_slots_needed
                    }
                    for m in items
                ]
        except Exception as ex:
            import logging
            logging.getLogger(__name__).warning("[Assignments DB Query Warning] %s", ex)

        from app.core.seed_cache import get_seed_data
        seed = get_seed_data()
        return seed.get("assignments", [])

    # ---------------------------------------------------------
    # BULK CSV IMPORT
    # ---------------------------------------------------------
    async def import_csv_data(self, entity_type: str, content: bytes) -> CSVImportResult:
        decoded = content.decode("utf-8")
        reader = csv.DictReader(io.StringIO(decoded))
        imported_count = 0
        errors = []
        existing_room_codes: set[str] = set()
        if entity_type == "rooms":
            existing_room_codes = {
                str(code).strip().upper()
                for code in (await self.db.execute(select(Room.code))).scalars().all()
                if code
            }

        for row_idx, row in enumerate(reader, start=2):
            try:
                if entity_type == "faculty":
                    fac = Faculty(
                        name=row["name"].strip(),
                        employee_id=row.get("employee_id", "").strip() or None,
                        designation=row.get("designation", "Assistant Professor").strip(),
                        max_hours_per_week=int(row.get("max_hours_per_week", 16)),
                        max_daily_classes=int(row.get("max_daily_classes", 5)),
                        is_external=row.get("is_external", "").lower() in ["true", "1", "yes"]
                    )
                    self.db.add(fac)
                    imported_count += 1
                elif entity_type == "rooms":
                    aliases_raw = row.get("aliases", "")
                    aliases = [value.strip() for value in aliases_raw.replace(";", "|").split("|") if value.strip()]
                    room_payload = RoomCreate(
                        code=row["code"],
                        room_type=row.get("room_type", "classroom"),
                        capacity=int(row.get("capacity", 60)),
                        floor=row.get("floor", "6") or None,
                        block=row.get("block", "U-Block"),
                        gpu_capable=row.get("gpu_capable", "").lower() in ["true", "1", "yes"],
                        is_available=row.get("is_available", "true").lower() in ["true", "1", "yes"],
                        aliases=aliases,
                    )
                    if room_payload.code in existing_room_codes:
                        raise ValueError(f"Room code '{room_payload.code}' already exists")
                    room = Room(**room_payload.model_dump(exclude={"occupied_slots", "session_count", "utilization_pct"}))
                    self.db.add(room)
                    existing_room_codes.add(room_payload.code)
                    imported_count += 1
                elif entity_type == "subjects":
                    sub = Subject(
                        code=row["code"].strip(),
                        full_name=row["full_name"].strip(),
                        lecture_hours=int(row.get("lecture_hours", 3)),
                        tutorial_hours=int(row.get("tutorial_hours", 0)),
                        lab_hours=int(row.get("lab_hours", 0)),
                        is_lab=row.get("is_lab", "").lower() in ["true", "1", "yes"],
                        gpu_required=row.get("gpu_required", "").lower() in ["true", "1", "yes"],
                        slot_type=row.get("slot_type", "L").strip()
                    )
                    self.db.add(sub)
                    imported_count += 1
                elif entity_type == "sections":
                    sec = Section(
                        name=row["name"].strip(),
                        label=row.get("label", "A").strip(),
                        year_level=int(row.get("year_level", 2)),
                        strength=int(row.get("strength", 60)),
                        branch_id=int(row.get("branch_id", 1)),
                        academic_year_id=int(row.get("academic_year_id", 1))
                    )
                    self.db.add(sec)
                    imported_count += 1
            except Exception as e:
                errors.append(f"Row {row_idx}: {str(e)}")

        try:
            await self.db.commit()
        except Exception as ex:
            await self.db.rollback()
            errors.append(f"Import transaction failed: {ex}")
            imported_count = 0
        if entity_type == "rooms" and imported_count:
            from app.services.constraint_context_service import ConstraintContextService
            ConstraintContextService.invalidate_cache()
        return CSVImportResult(
            success=imported_count > 0,
            imported_count=imported_count,
            errors=errors,
            message=f"Successfully imported {imported_count} {entity_type} records from CSV."
        )

    # ---------------------------------------------------------
    # SYSTEM SETTINGS & PARAMETERS SERVICE
    # ---------------------------------------------------------
    _SETTINGS_CACHE: Dict[str, Any] = {
        "profile": {
            "name": os.getenv("COORDINATOR_NAME", "Timetable Coordinator"),
            "employee_id": "VF-ACSE-001",
            "designation": "Lead Timetable Coordinator",
            "department": "Department of ACSE",
            "email": "coordinator.acse@vignan.ac.in",
            "phone": "+91 98765 43210",
            "office_location": "Aryabhatta Bhavan, Room 615",
            "role": "COORDINATOR",
        },
        "academic_policies": {
            "academic_year": "AY 2026-27 (Semester I)",
            "max_prof_hours": 12,
            "max_assoc_prof_hours": 14,
            "max_asst_prof_hours": 16,
            "max_daily_classes": 5,
            "max_section_slots": 40,
        },
        "solver_config": {
            "algorithm": "CP-SAT",
            "timeout_seconds": 120,
            "num_search_workers": 8,
            "enable_preflight_barrier": True,
            "hard_penalty_weight": 10000,
            "laya_confidence_threshold": 0.70,
            "preset": "balanced",
        },
        "soft_constraint_weights": {
            "SC-01 Workload Equity": 50,
            "SC-02 Daily Faculty Fatigue": 30,
            "SC-04 Theory Day Spreading": 20,
            "SC-06 GPU Lab Match": 35,
            "SC-07 Campus Block Locality": 40,
            "SC-11 Student Compactness": 20,
        },
        "webhooks": {
            "enabled": True,
            "slack_webhook_url": "https://hooks.slack.com/services/VFSTR/ACSE/SCHEDULER",
            "erp_endpoint": "https://erp.vignan.ac.in/api/v1/schedule-sync",
            "events": ["SCHEDULE_MUTATION", "HARD_VIOLATION_DETECTED", "FACULTY_ABSENCE_LOGGED", "SOLVER_COMPLETED"],
        },
        "whatsapp": {
            "enabled": True,
            "account_sid": "AC_VFSTR_TWILIO_SECRET",
            "sender_phone": "+14155238886",
            "auto_cascade_timeout_mins": 15,
            "max_substitute_duties_per_week": 2,
        },
        "exam": {
            "morning_shift": "09:30 - 12:30",
            "afternoon_shift": "14:00 - 17:00",
            "seating_density_ratio": 50,
            "max_exam_per_cohort_per_day": 1,
            "max_invigilation_duties_per_fac": 4,
        },
        "maintenance": {
            "gpu_lab_maintenance_window": "WED_P7_P8",
        },
        "theme": {
            "theme_mode": "slate",
            "watermark_text": "VFSTR ACSE OFFICIAL TIMETABLE 2026-27",
        }
    }

    async def get_system_settings(self) -> Dict[str, Any]:
        try:
            stmt = select(SystemSetting).where(SystemSetting.key == "global_settings")
            res = await self.db.execute(stmt)
            db_setting = res.scalar_one_or_none()
            if db_setting and isinstance(db_setting.value, dict):
                for k, v in db_setting.value.items():
                    if isinstance(v, dict) and k in self._SETTINGS_CACHE and isinstance(self._SETTINGS_CACHE[k], dict):
                        self._SETTINGS_CACHE[k].update(v)
                    else:
                        self._SETTINGS_CACHE[k] = v
        except Exception as ex:
            import logging
            logging.getLogger(__name__).warning("[SystemSettings DB Fetch Warning] %s", ex)
        return self._SETTINGS_CACHE

    async def save_system_settings(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        for key in ["profile", "academic_policies", "solver_config", "soft_constraint_weights", "webhooks", "whatsapp", "exam", "maintenance", "theme"]:
            if key in payload and payload[key] is not None:
                if isinstance(payload[key], dict) and key in self._SETTINGS_CACHE:
                    self._SETTINGS_CACHE[key].update(payload[key])
                else:
                    self._SETTINGS_CACHE[key] = payload[key]

        try:
            stmt = select(SystemSetting).where(SystemSetting.key == "global_settings")
            res = await self.db.execute(stmt)
            db_setting = res.scalar_one_or_none()
            if db_setting:
                db_setting.value = self._SETTINGS_CACHE
            else:
                db_setting = SystemSetting(key="global_settings", value=self._SETTINGS_CACHE)
                self.db.add(db_setting)
            await self.db.commit()
        except Exception as ex:
            import logging
            logging.getLogger(__name__).warning("[SystemSettings DB Save Warning] %s", ex)
            await self.db.rollback()

        return self._SETTINGS_CACHE


