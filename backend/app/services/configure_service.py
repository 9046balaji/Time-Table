import os
import io
import csv
import json
import hashlib
import logging
from copy import deepcopy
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
from app.models.branch import Branch
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.academic_year import AcademicYear
from app.models.multi_faculty_assignment import MultiFacultyAssignment
from app.core.redis_cache import RedisCacheManager
from app.core.tenant_context import current_institution_id
from app.schemas.configure import (
    FacultyCreate, FacultyUpdate, FacultyResponse,
    RoomCreate, RoomUpdate, RoomResponse,
    SubjectCreate, SubjectUpdate, SubjectResponse,
    SectionCreate, SectionUpdate, SectionResponse,
    SectionSubjectMapRequest, SectionSubjectMapResponse,
    SectionSubjectCloneRequest, SectionSubjectCloneResponse,
    CSVImportResult, CSVImportPreview,
    FacultyCreate, SubjectCreate, SectionCreate,
)


from app.models.system_setting import SystemSetting
from app.models.system_setting_revision import SystemSettingRevision
from app.models.institution import Institution


class ConfigureService:
    """Service layer orchestrating business logic and transaction boundaries for entity configuration."""
    def __init__(self, db: AsyncSession):
        self.db = db
        self.faculty_repo = FacultyRepository(db)
        self.room_repo = RoomRepository(db)
        self.subject_repo = SubjectRepository(db)
        self.section_repo = SectionRepository(db)

    def _tenant_id(self) -> Optional[int]:
        return self._settings_tenant_id(self.db)

    def _scope_inst(self, stmt, model):
        inst_id = self._tenant_id()
        if inst_id is not None and hasattr(model, "institution_id"):
            return stmt.where(model.institution_id == inst_id)
        return stmt

    @staticmethod
    def _validate_lab_consecutive_override(value: Any) -> None:
        """Reject override values outside the hard two-period practical limit."""
        if value is not None and (type(value) is not int or value < 1 or value > 2):
            raise ConflictException(
                "Practical consecutive-period override (lab_consecutive_override) must be 1 or 2 periods."
            )

    @staticmethod
    def _validate_subject_consecutive(value: Any) -> None:
        """Keep course-level practical defaults within the HC-08 limit."""
        if value is not None and (type(value) is not int or value < 1 or value > 2):
            raise ConflictException(
                "Subject practical consecutive-period default must be 1 or 2 periods."
            )

    @staticmethod
    async def _invalidate_entity_caches(entity_type: str, institution_id: Optional[int] = None) -> None:
        """Invalidate both solver context and API entity caches across workers after mutations."""
        from app.services.constraint_context_service import ConstraintContextService
        await ConstraintContextService.invalidate_cache_shared(institution_id=institution_id)
        await RedisCacheManager.invalidate_entities_cache(entity_type, institution_id=institution_id)

    async def _resolve_version_id(self, version_id: Optional[int] = None) -> Optional[int]:
        if version_id:
            return version_id
        inst_id = self._tenant_id()
        try:
            async with self.db.begin_nested():
                v_stmt = select(TimetableVersion.id).where(TimetableVersion.is_current == True)
                if inst_id is not None:
                    v_stmt = v_stmt.where(TimetableVersion.institution_id == inst_id)
                vid = (await self.db.execute(v_stmt.order_by(TimetableVersion.id.desc()).limit(1))).scalar()
                if vid:
                    return vid
                v_stmt2 = select(TimetableEntry.timetable_version_id)
                if inst_id is not None:
                    v_stmt2 = v_stmt2.where(TimetableEntry.institution_id == inst_id)
                vid2 = (await self.db.execute(
                    v_stmt2.group_by(TimetableEntry.timetable_version_id)
                    .order_by(TimetableEntry.timetable_version_id.desc()).limit(1)
                )).scalar()
                if vid2:
                    return vid2
                v_stmt3 = select(TimetableVersion.id)
                if inst_id is not None:
                    v_stmt3 = v_stmt3.where(TimetableVersion.institution_id == inst_id)
                return (await self.db.execute(v_stmt3.order_by(TimetableVersion.id.desc()).limit(1))).scalar()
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
    async def _normalize_faculty_subject_preferences(
        self, values: Optional[List[str]],
    ) -> Optional[List[str]]:
        if values is None:
            return None
        ordered_codes = [str(code).strip().upper() for code in values]
        if not ordered_codes:
            return []
        tenant_id = self._tenant_id()
        result = await self.db.execute(
            select(Subject.code).where(
                Subject.institution_id == tenant_id,
                func.upper(Subject.code).in_(ordered_codes),
            )
        )
        canonical_by_upper = {str(code).strip().upper(): str(code).strip() for code in result.scalars()}
        missing = [code for code in ordered_codes if code not in canonical_by_upper]
        if missing:
            raise ConflictException(
                "Faculty subject preferences must reference subjects in the current institution: "
                + ", ".join(missing)
            )
        return [canonical_by_upper[code] for code in ordered_codes]

    async def list_faculty(
        self,
        dept_id: Optional[int] = None,
        designation: Optional[str] = None,
        search: Optional[str] = None,
        version_id: Optional[int] = None
    ) -> List[FacultyResponse]:
        total_count = await self.faculty_repo.count()
        if total_count == 0:
            return []
        if total_count > 0:
            items = await self.faculty_repo.find_by_filters(dept_id=dept_id, designation=designation, search=search)
            target_vid = await self._resolve_version_id(version_id)
            fac_stats: Dict[int, Dict[str, Any]] = {}
            if target_vid:
                inst_id = self._tenant_id()
                dialect_name = getattr(getattr(self.db.get_bind(), "dialect", None), "name", "")
                try:
                    async with self.db.begin_nested():
                        if dialect_name == "postgresql":
                            tenant_clause = " AND te.institution_id = :inst_id" if inst_id is not None else ""
                            agg_stmt = text(f"""
                                SELECT subq.f_id::int AS faculty_id,
                                       SUM(COALESCE(te.span_periods, 1)) AS current_weekly_hours,
                                       ARRAY_REMOVE(ARRAY_AGG(DISTINCT COALESCE(sub.code, te.raw_subject_text)), NULL) AS subjects_taught,
                                       ARRAY_REMOVE(ARRAY_AGG(DISTINCT sec.name), NULL) AS assigned_sections
                                FROM (
                                    SELECT tef.timetable_entry_id, tef.faculty_id::text AS f_id
                                    FROM timetable_entry_faculty tef
                                    JOIN timetable_entries te ON te.id = tef.timetable_entry_id
                                    WHERE te.timetable_version_id = :vid{tenant_clause}
                                    UNION
                                    SELECT te.id AS timetable_entry_id, jsonb_array_elements_text(te.faculty_ids) AS f_id
                                    FROM timetable_entries te
                                    WHERE te.timetable_version_id = :vid{tenant_clause}
                                      AND te.faculty_ids IS NOT NULL
                                      AND jsonb_typeof(te.faculty_ids) = 'array'
                                ) subq
                                JOIN timetable_entries te ON te.id = subq.timetable_entry_id
                                LEFT JOIN subjects sub ON sub.id = te.subject_id
                                LEFT JOIN sections sec ON sec.id = te.section_id
                                WHERE subq.f_id ~ '^[0-9]+$'
                                GROUP BY subq.f_id::int
                            """)
                            params: Dict[str, Any] = {"vid": target_vid}
                            if inst_id is not None:
                                params["inst_id"] = inst_id
                            agg_data = await self.db.execute(agg_stmt, params)
                            for r in agg_data:
                                fac_stats[r.faculty_id] = {
                                    "current_weekly_hours": r.current_weekly_hours,
                                    "subjects_taught": [s for s in (r.subjects_taught or []) if s and str(s).strip()],
                                    "assigned_sections": [s for s in (r.assigned_sections or []) if s and str(s).strip()],
                                }
                        else:
                            from app.models.timetable_entry_faculty import TimetableEntryFaculty
                            from collections import defaultdict
                            ent_stmt = select(TimetableEntry).where(TimetableEntry.timetable_version_id == target_vid)
                            if inst_id is not None:
                                ent_stmt = ent_stmt.where(TimetableEntry.institution_id == inst_id)
                            entries = (await self.db.execute(ent_stmt)).scalars().all()
                            tef_stmt = select(TimetableEntryFaculty).join(
                                TimetableEntry, TimetableEntry.id == TimetableEntryFaculty.timetable_entry_id
                            ).where(TimetableEntry.timetable_version_id == target_vid)
                            if inst_id is not None:
                                tef_stmt = tef_stmt.where(TimetableEntry.institution_id == inst_id)
                            tefs = (await self.db.execute(tef_stmt)).scalars().all()
                            entry_facs: Dict[int, set[int]] = defaultdict(set)
                            for tef in tefs:
                                entry_facs[int(tef.timetable_entry_id)].add(int(tef.faculty_id))
                            hours_by_f: Dict[int, int] = defaultdict(int)
                            subjs_by_f: Dict[int, set[str]] = defaultdict(set)
                            secs_by_f: Dict[int, set[str]] = defaultdict(set)
                            for e in entries:
                                fids = set(entry_facs.get(e.id, set()))
                                if isinstance(e.faculty_ids, list):
                                    for v in e.faculty_ids:
                                        if str(v).isdigit():
                                            fids.add(int(v))
                                for fid in fids:
                                    hours_by_f[fid] += int(getattr(e, "span_periods", 1) or 1)
                                    if getattr(e, "raw_subject_text", None):
                                        subjs_by_f[fid].add(str(e.raw_subject_text).strip())
                            for fid, hrs in hours_by_f.items():
                                fac_stats[fid] = {
                                    "current_weekly_hours": hrs,
                                    "subjects_taught": sorted(subjs_by_f.get(fid, set())),
                                    "assigned_sections": sorted(secs_by_f.get(fid, set())),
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


        return []

    async def create_faculty(self, payload: FacultyCreate) -> FacultyResponse:
        if payload.employee_id:
            existing = await self.faculty_repo.get_by_employee_id(payload.employee_id)
            if existing:
                raise ConflictException(f"Faculty with Employee ID '{payload.employee_id}' already exists.")

        values = payload.model_dump()
        values["subject_preferences"] = await self._normalize_faculty_subject_preferences(
            values.get("subject_preferences")
        )
        created = await self.faculty_repo.create(values)
        await self._invalidate_entity_caches("faculty", institution_id=self._tenant_id())
        return FacultyResponse.model_validate(created)

    async def update_faculty(self, faculty_id: int, payload: FacultyUpdate) -> FacultyResponse:
        if payload.employee_id:
            existing = await self.faculty_repo.get_by_employee_id(payload.employee_id)
            if existing and existing.id != faculty_id:
                raise ConflictException(f"Faculty with Employee ID '{payload.employee_id}' already exists.")
        values = payload.model_dump(exclude_unset=True)
        if "subject_preferences" in values:
            values["subject_preferences"] = await self._normalize_faculty_subject_preferences(
                values["subject_preferences"]
            )
        updated = await self.faculty_repo.update(faculty_id, values)
        if not updated:
            raise ResourceNotFoundException("Faculty member", faculty_id)
        await self._invalidate_entity_caches("faculty", institution_id=self._tenant_id())
        return FacultyResponse.model_validate(updated)

    async def delete_faculty(self, faculty_id: int) -> None:
        inst_id = self._tenant_id()
        curriculum_refs = (
            await self.db.execute(
                self._scope_inst(
                    select(func.count()).select_from(SectionSubject).where(
                        or_(
                            SectionSubject.lecture_faculty_id == faculty_id,
                            SectionSubject.tutorial_faculty_id == faculty_id,
                            SectionSubject.lab_lead_faculty_id == faculty_id,
                        )
                    ),
                    SectionSubject,
                )
            )
        ).scalar() or 0
        tef_stmt = select(func.count()).select_from(TimetableEntryFaculty).where(
            TimetableEntryFaculty.faculty_id == faculty_id
        )
        if inst_id is not None:
            tef_stmt = tef_stmt.join(TimetableEntry, TimetableEntry.id == TimetableEntryFaculty.timetable_entry_id).where(
                TimetableEntry.institution_id == inst_id
            )
        timetable_refs = (await self.db.execute(tef_stmt)).scalar() or 0
        legacy_faculty_ids = (
            await self.db.execute(
                self._scope_inst(
                    select(TimetableEntry.faculty_ids).where(TimetableEntry.faculty_ids.is_not(None)),
                    TimetableEntry,
                )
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
                self._scope_inst(
                    select(SectionSubject.lab_co_faculty_ids).where(SectionSubject.lab_co_faculty_ids.is_not(None)),
                    SectionSubject,
                )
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
                self._scope_inst(
                    select(func.count()).select_from(Department).where(Department.head_faculty_id == faculty_id),
                    Department,
                )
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
        await self._invalidate_entity_caches("faculty", institution_id=self._tenant_id())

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
        if total_count == 0:
            return []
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
                               COUNT(DISTINCT time_slot_id) AS occupied_periods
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


        return []

    async def create_room(self, payload: RoomCreate) -> RoomResponse:
        existing = await self.room_repo.get_by_code(payload.code)
        if existing:
            raise ConflictException(f"Room code '{payload.code}' already exists.")

        created = await self.room_repo.create(payload.model_dump())
        await self._invalidate_entity_caches("rooms", institution_id=self._tenant_id())
        return self._room_response(created)

    async def update_room(self, room_id: int, payload: RoomUpdate) -> RoomResponse:
        current_room = await self.room_repo.get_by_id(room_id, lock_for_update=True)
        if current_room is None:
            raise ResourceNotFoundException("Room venue", room_id)
        inst_id = self._tenant_id()
        patch = payload.model_dump(exclude_unset=True)
        new_code = patch.get("code") or current_room.code
        new_available = patch.get("is_available", current_room.is_available)
        new_capacity = patch.get("capacity", current_room.capacity)

        if payload.code and payload.code != current_room.code:
            existing = await self.room_repo.get_by_code(payload.code)
            if existing and existing.id != room_id:
                raise ConflictException(f"Room code '{payload.code}' already exists.")

        # Validate dependent active sections & combined cohorts before deactivating or downsizing
        cohort_q = select(CombinedCohort).where(or_(
            CombinedCohort.designated_room_id == room_id,
            func.upper(CombinedCohort.designated_room_code) == current_room.code.upper(),
        ))
        section_q = select(Section).where(or_(
            Section.anchor_room_id == room_id,
            func.upper(Section.anchor_room_code) == current_room.code.upper(),
        ))
        if inst_id is not None:
            cohort_q = cohort_q.where(CombinedCohort.institution_id == inst_id)
            section_q = section_q.where(Section.institution_id == inst_id)
        cohorts = (await self.db.execute(cohort_q.order_by(CombinedCohort.id).with_for_update())).scalars().all()
        anchors = (await self.db.execute(section_q.order_by(Section.id).with_for_update())).scalars().all()

        for section in anchors:
            if section.is_active and (not new_available or int(new_capacity or 0) < int(section.strength or 0)):
                raise ConflictException(
                    f"Cannot modify venue {current_room.code}: active section {section.name} requires an available venue with capacity >= {section.strength}."
                )
        for cohort in cohorts:
            if cohort.is_active and (not new_available or int(new_capacity or 0) < int(cohort.room_capacity_needed or 0)):
                raise ConflictException(
                    f"Cannot modify venue {current_room.code}: active combined cohort {cohort.code} requires an available venue with capacity >= {cohort.room_capacity_needed}."
                )

        if payload.code:
            for cohort in cohorts:
                cohort.designated_room_code = new_code
            for section in anchors:
                section.anchor_room_code = new_code

        updated = await self.room_repo.update(room_id, patch)
        if not updated:
            raise ResourceNotFoundException("Room venue", room_id)
        await self._invalidate_entity_caches("rooms", institution_id=inst_id)
        if cohorts:
            await self._invalidate_entity_caches("combined_cohorts", institution_id=inst_id)
        if anchors:
            await self._invalidate_entity_caches("sections", institution_id=inst_id)
        return self._room_response(updated)

    async def delete_room(self, room_id: int) -> None:
        room = await self.room_repo.get_by_id(room_id, lock_for_update=True)
        if room is None:
            raise ResourceNotFoundException("Room venue", room_id)
        references = {
            "timetable assignments": (
                await self.db.execute(
                    self._scope_inst(
                        select(func.count()).select_from(TimetableEntry).where(TimetableEntry.room_id == room_id),
                        TimetableEntry,
                    )
                )
            ).scalar() or 0,
            "section anchors": (
                await self.db.execute(
                    self._scope_inst(
                        select(func.count()).select_from(Section).where(or_(Section.anchor_room_id == room_id, func.upper(Section.anchor_room_code) == room.code.upper())),
                        Section,
                    )
                )
            ).scalar() or 0,
            "combined cohorts": (
                await self.db.execute(
                    self._scope_inst(
                        select(func.count()).select_from(CombinedCohort).where(or_(CombinedCohort.designated_room_id == room_id, func.upper(CombinedCohort.designated_room_code) == room.code.upper())),
                        CombinedCohort,
                    )
                )
            ).scalar() or 0,
            "clash reports": (
                await self.db.execute(
                    self._scope_inst(
                        select(func.count()).select_from(ClashReport).where(ClashReport.room_id == room_id),
                        ClashReport,
                    )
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
        await self._invalidate_entity_caches("rooms", institution_id=self._tenant_id())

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
        if total_count == 0:
            return []
        if total_count > 0:
            items = await self.subject_repo.find_by_filters(slot_type=slot_type, is_lab=is_lab, search=search)
            return [SubjectResponse.model_validate(s) for s in items]

        return []

    async def create_subject(self, payload: SubjectCreate) -> SubjectResponse:
        self._validate_subject_consecutive(getattr(payload, "requires_consecutive", None))
        existing = await self.db.execute(
            self._scope_inst(
                select(Subject.id).where(func.upper(Subject.code) == payload.code.strip().upper()),
                Subject,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise ConflictException(f"Subject code '{payload.code}' already exists.")

        created = await self.subject_repo.create(payload.model_dump())
        await self._invalidate_entity_caches("subjects", institution_id=self._tenant_id())
        return SubjectResponse.model_validate(created)

    async def update_subject(self, subject_id: int, payload: SubjectUpdate) -> SubjectResponse:
        self._validate_subject_consecutive(getattr(payload, "requires_consecutive", None))
        current = await self.subject_repo.get_by_id(subject_id, lock_for_update=True)
        if current is None:
            raise ResourceNotFoundException("Subject curriculum", subject_id)
        inst_id = self._tenant_id()
        changes = payload.model_dump(exclude_unset=True)
        code = changes.get("code")
        if code:
            existing = await self.db.execute(
                self._scope_inst(
                    select(Subject.id).where(func.upper(Subject.code) == code.strip().upper(), Subject.id != subject_id),
                    Subject,
                )
            )
            if existing.scalar_one_or_none() is not None:
                raise ConflictException(f"Subject code '{code}' already exists.")
        cohorts = []
        if "code" in changes or "full_name" in changes:
            cohorts = (await self.db.execute(
                self._scope_inst(
                    select(CombinedCohort).where(func.upper(CombinedCohort.subject_code) == current.code.upper()).order_by(CombinedCohort.id),
                    CombinedCohort,
                ).with_for_update()
            )).scalars().all()
            for cohort in cohorts:
                cohort.subject_code = code or current.code
                cohort.subject_name = changes.get("full_name", current.full_name)
        if "requires_consecutive" in changes and changes["requires_consecutive"] is None:
            current.requires_consecutive = None
        updated = await self.subject_repo.update(subject_id, changes)
        if not updated:
            raise ResourceNotFoundException("Subject curriculum", subject_id)
        await self._invalidate_entity_caches("subjects", institution_id=inst_id)
        if cohorts:
            await self._invalidate_entity_caches("combined_cohorts", institution_id=inst_id)
        return SubjectResponse.model_validate(updated)

    async def delete_subject(self, subject_id: int) -> None:
        subject = await self.subject_repo.get_by_id(subject_id, lock_for_update=True)
        if not subject:
            raise ResourceNotFoundException("Subject curriculum", subject_id)

        section_refs = (
            await self.db.execute(
                self._scope_inst(
                    select(func.count()).select_from(SectionSubject).where(
                        SectionSubject.subject_id == subject_id
                    ),
                    SectionSubject,
                )
            )
        ).scalar() or 0
        timetable_refs = (
            await self.db.execute(
                self._scope_inst(
                    select(func.count()).select_from(TimetableEntry).where(
                        TimetableEntry.subject_id == subject_id
                    ),
                    TimetableEntry,
                )
            )
        ).scalar() or 0
        cohort_refs = 0
        if not section_refs and not timetable_refs:
            cohort_refs = (await self.db.execute(
                self._scope_inst(
                    select(func.count()).select_from(CombinedCohort).where(func.upper(CombinedCohort.subject_code) == subject.code.upper()),
                    CombinedCohort,
                )
            )).scalar() or 0
        if section_refs or timetable_refs or cohort_refs:
            timetable_label = "entry" if timetable_refs == 1 else "entries"
            raise ConflictException(
                f"Course cannot be deleted while referenced by {section_refs} section curriculum assignment(s) "
                f"and {timetable_refs} timetable {timetable_label}, and {cohort_refs} combined cohort(s). "
                "Remove or replace those references first."
            )

        deleted = await self.subject_repo.delete(subject_id)
        if not deleted:
            raise ResourceNotFoundException("Subject curriculum", subject_id)
        await self._invalidate_entity_caches("subjects", institution_id=self._tenant_id())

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
        if total_count == 0:
            return []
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


        return []

    async def _validated_section_anchor(self, changes: Dict[str, Any], current=None) -> Dict[str, Any]:
        inst_id = self._tenant_id()
        if "anchor_room_id" in changes:
            room_id, code = changes["anchor_room_id"], changes.get("anchor_room_code")
        elif "anchor_room_code" in changes:
            room_id, code = None, changes["anchor_room_code"]
        else:
            room_id = getattr(current, "anchor_room_id", None)
            code = getattr(current, "anchor_room_code", None)
        if room_id is not None:
            room_stmt = select(Room).where(Room.id == room_id)
            if inst_id is not None:
                room_stmt = room_stmt.where(Room.institution_id == inst_id)
            room = (await self.db.execute(room_stmt)).scalar_one_or_none()
        elif code:
            room = await self.room_repo.get_by_code(code)
        else:
            room = None
        if (room_id is not None or code) and room is None:
            raise ConflictException("Choose an anchor venue that exists in the venue master.")
        active = changes.get("is_active", getattr(current, "is_active", True))
        strength = changes.get("strength", getattr(current, "strength", 60))
        if room is not None and active and (not room.is_available or room.capacity < strength):
            raise ConflictException(f"Anchor venue {room.code} must be available and seat all {strength} students before activating the section.")
        return {**changes, "anchor_room_id": room.id if room else None, "anchor_room_code": room.code if room else None}

    async def create_section(self, payload: SectionCreate) -> SectionResponse:
        inst_id = self._tenant_id()
        dup_stmt = select(Section.id).where(func.lower(Section.name) == (payload.name or "").strip().lower())
        if inst_id is not None:
            dup_stmt = dup_stmt.where(Section.institution_id == inst_id)
        if (await self.db.execute(dup_stmt)).scalar_one_or_none() is not None:
            raise ConflictException(f"Section name '{payload.name}' already exists.")

        data = payload.model_dump()
        name_upper = (payload.name or "").upper()
        # Preserve explicit form/API selections. Infer from legacy section names
        # only when callers omitted these fields entirely.
        if "branch_id" not in payload.model_fields_set:
            import re as _re
            inferred_code = None
            if _re.search(r"\bCSBS\b", name_upper):
                inferred_code = "CSBS"
            elif _re.search(r"\bIOT\b", name_upper):
                inferred_code = "IOT"
            elif _re.search(r"\bDS\b|\bDATA\b", name_upper):
                inferred_code = "DS"
            elif _re.search(r"\bAIML\b|\bAI\b", name_upper):
                inferred_code = "AIML"
            elif _re.search(r"\bCS\b", name_upper):
                inferred_code = "CS"
            if inferred_code:
                br_stmt = select(Branch.id).where(func.upper(Branch.code) == inferred_code)
                if inst_id is not None:
                    br_stmt = br_stmt.where(Branch.institution_id == inst_id)
                found_br = (await self.db.execute(br_stmt)).scalar_one_or_none()
                if found_br is not None:
                    data["branch_id"] = found_br

        if "year_level" not in payload.model_fields_set:
            import re as _re
            if _re.search(r"\b(?:IV|4TH)\b", name_upper):
                data["year_level"] = 4
            elif _re.search(r"\b(?:III|3RD)\b", name_upper):
                data["year_level"] = 3
            elif _re.search(r"\b(?:II|2ND)\b", name_upper):
                data["year_level"] = 2
            elif _re.search(r"\b(?:I|1ST)\b", name_upper):
                data["year_level"] = 1

        branch = await self.db.get(Branch, data["branch_id"])
        if branch is None or (inst_id is not None and getattr(branch, "institution_id", inst_id) != inst_id):
            raise ResourceNotFoundException("Branch", data["branch_id"])
        academic_year = await self.db.get(AcademicYear, data["academic_year_id"])
        if academic_year is None or (inst_id is not None and getattr(academic_year, "institution_id", inst_id) != inst_id):
            raise ResourceNotFoundException("Academic year", data["academic_year_id"])
        dup_key_stmt = select(Section.id).where(
            Section.branch_id == data["branch_id"],
            Section.year_level == data["year_level"],
            Section.label == data["label"],
            Section.academic_year_id == data["academic_year_id"],
        )
        if inst_id is not None:
            dup_key_stmt = dup_key_stmt.where(Section.institution_id == inst_id)
        duplicate_key = await self.db.execute(dup_key_stmt)
        if duplicate_key.scalar_one_or_none() is not None:
            raise ConflictException("A section with the same branch, year, label, and academic period already exists.")

        data = await self._validated_section_anchor(data)
        created = await self.section_repo.create(data)
        await self._invalidate_entity_caches("sections", institution_id=inst_id)
        return SectionResponse.model_validate(created)

    async def update_section(self, section_id: int, payload: SectionUpdate) -> SectionResponse:
        inst_id = self._tenant_id()
        current = await self.section_repo.get_by_id(section_id, lock_for_update=True)
        if not current:
            raise ResourceNotFoundException("Section", section_id)
        changes = payload.model_dump(exclude_unset=True)
        branch_id = changes.get("branch_id", current.branch_id)
        academic_year_id = changes.get("academic_year_id", current.academic_year_id)
        year_level = changes.get("year_level", current.year_level)
        label = changes.get("label", current.label)
        name = changes.get("name", current.name)
        if branch_id is not None:
            branch = await self.db.get(Branch, branch_id)
            if branch is None or (inst_id is not None and getattr(branch, "institution_id", inst_id) != inst_id):
                raise ResourceNotFoundException("Branch", branch_id)
        if academic_year_id is not None:
            academic_year = await self.db.get(AcademicYear, academic_year_id)
            if academic_year is None or (inst_id is not None and getattr(academic_year, "institution_id", inst_id) != inst_id):
                raise ResourceNotFoundException("Academic year", academic_year_id)
        duplicate_key = await self.db.execute(self._scope_inst(select(Section.id).where(
            Section.branch_id == branch_id,
            Section.year_level == year_level,
            Section.label == label,
            Section.academic_year_id == academic_year_id,
            Section.id != section_id,
        ), Section))
        if duplicate_key.scalar_one_or_none() is not None:
            raise ConflictException("A section with the same branch, year, label, and academic period already exists.")
        if name and name.strip().lower() != current.name.strip().lower():
            duplicate_name = await self.db.execute(self._scope_inst(select(Section.id).where(func.lower(Section.name) == name.strip().lower(), Section.id != section_id), Section))
            if duplicate_name.scalar_one_or_none() is not None:
                raise ConflictException(f"Section name '{name}' already exists.")
            cohorts = (await self.db.execute(self._scope_inst(select(CombinedCohort).order_by(CombinedCohort.id).with_for_update(), CombinedCohort))).scalars().all()
            for cohort in cohorts:
                if cohort.primary_section_id == section_id or cohort.primary_section_name == current.name:
                    cohort.primary_section_name = name
                if current.name in (cohort.secondary_section_names or []):
                    cohort.secondary_section_names = [name if member == current.name else member for member in cohort.secondary_section_names]
        if any(key in changes for key in ("anchor_room_id", "anchor_room_code", "strength", "is_active")):
            changes = await self._validated_section_anchor(changes, current)
            if changes["anchor_room_id"] is None:
                current.anchor_room_id = None
                current.anchor_room_code = None
        updated = await self.section_repo.update(section_id, changes)
        if not updated:
            raise ResourceNotFoundException("Section", section_id)
        inst_id = self._tenant_id()
        await self._invalidate_entity_caches("sections", institution_id=inst_id)
        if name and name.strip().lower() != current.name.strip().lower():
            await self._invalidate_entity_caches("combined_cohorts", institution_id=inst_id)
        return SectionResponse.model_validate(updated)

    async def delete_section(self, section_id: int) -> None:
        section = await self.section_repo.get_by_id(section_id, lock_for_update=True)
        if not section:
            raise ResourceNotFoundException("Section", section_id)

        curriculum_refs = (
            await self.db.execute(
                self._scope_inst(
                    select(func.count()).select_from(SectionSubject).where(
                        SectionSubject.section_id == section_id
                    ),
                    SectionSubject,
                )
            )
        ).scalar() or 0
        timetable_refs = (
            await self.db.execute(
                self._scope_inst(
                    select(func.count()).select_from(TimetableEntry).where(
                        TimetableEntry.section_id == section_id
                    ),
                    TimetableEntry,
                )
            )
        ).scalar() or 0
        primary_cohort_refs = (
            await self.db.execute(
                self._scope_inst(
                    select(func.count()).select_from(CombinedCohort).where(
                        or_(CombinedCohort.primary_section_id == section_id, CombinedCohort.primary_section_name == section.name)
                    ),
                    CombinedCohort,
                )
            )
        ).scalar() or 0
        secondary_cohort_rows = (
            await self.db.execute(
                self._scope_inst(
                    select(CombinedCohort.secondary_section_names).where(
                        CombinedCohort.secondary_section_names.is_not(None)
                    ),
                    CombinedCohort,
                )
            )
        ).scalars().all()
        secondary_cohort_refs = sum(
            1 for names in secondary_cohort_rows
            if isinstance(names, list) and section.name in names
        )
        cohort_refs = primary_cohort_refs + secondary_cohort_refs

        if curriculum_refs or timetable_refs or cohort_refs:
            timetable_label = "entry" if timetable_refs == 1 else "entries"
            raise ConflictException(
                f"Section cannot be deleted while referenced by {curriculum_refs} curriculum assignment(s), "
                f"{timetable_refs} timetable {timetable_label}, "
                f"and {cohort_refs} combined cohort(s). Deactivate the section or remove/reassign these references first."
            )

        deleted = await self.section_repo.delete(section_id)
        if not deleted:
            raise ResourceNotFoundException("Section", section_id)
        await self._invalidate_entity_caches("sections", institution_id=self._tenant_id())

    # ---------------------------------------------------------
    # SECTION-SUBJECT TEAM MAPPING
    # ---------------------------------------------------------
    async def batch_assign_section_subject(self, payload: SectionSubjectMapRequest) -> SectionSubjectMapResponse:
        requested_override = getattr(payload, "lab_consecutive_override", None)
        if requested_override is not None and (type(requested_override) is not int or requested_override < 1 or requested_override > 3):
            self._validate_lab_consecutive_override(requested_override)
        section = await self.section_repo.get_by_id(payload.section_id, lock_for_update=True)
        if not section:
            raise ResourceNotFoundException("Section", payload.section_id)
        inst_id = self._tenant_id()
        subject = await self.db.get(Subject, payload.subject_id)
        if subject is None or (inst_id is not None and getattr(subject, "institution_id", inst_id) != inst_id):
            raise ResourceNotFoundException("Course curriculum", payload.subject_id)

        requested_faculty_ids = {
            faculty_id for faculty_id in (
                payload.lecture_faculty_id,
                payload.tutorial_faculty_id,
                payload.lab_lead_faculty_id,
                *(payload.lab_co_faculty_ids or []),
            ) if faculty_id is not None
        }
        if requested_faculty_ids:
            found_faculty_ids = set((await self.db.execute(
                self._scope_inst(select(Faculty.id).where(Faculty.id.in_(requested_faculty_ids)), Faculty)
            )).scalars().all())
            missing_faculty_ids = sorted(requested_faculty_ids - found_faculty_ids)
            if missing_faculty_ids:
                missing_text = ", ".join(str(faculty_id) for faculty_id in missing_faculty_ids)
                raise ConflictException(f"Assignment references unknown faculty ID(s): {missing_text}.")

        sec_sub = (await self.db.execute(
            self._scope_inst(
                select(SectionSubject).where(
                    SectionSubject.section_id == payload.section_id,
                    SectionSubject.subject_id == payload.subject_id,
                ),
                SectionSubject,
            )
        )).scalar_one_or_none()
        requested_override = getattr(payload, "lab_consecutive_override", None)
        if requested_override is not None and requested_override > 2:
            # Preserve legacy rows through read/edit/no-op workflows, while
            # preventing creation or mutation of an above-policy value.
            if sec_sub is None or sec_sub.lab_consecutive_override != requested_override:
                raise ConflictException(
                    "Practical overrides above 2 periods are legacy values and can only be retained unchanged. "
                    "Set the override to 1 or 2 periods to revise it."
                )
        else:
            self._validate_lab_consecutive_override(requested_override)
        if sec_sub:
            sec_sub.lecture_faculty_id = payload.lecture_faculty_id
            sec_sub.tutorial_faculty_id = payload.tutorial_faculty_id
            sec_sub.lab_lead_faculty_id = payload.lab_lead_faculty_id
            sec_sub.lab_co_faculty_ids = payload.lab_co_faculty_ids
            sec_sub.lecture_slots_needed = payload.lecture_slots_needed
            sec_sub.tutorial_slots_needed = payload.tutorial_slots_needed
            sec_sub.lab_slots_needed = payload.lab_slots_needed
            if "lab_consecutive_override" in payload.model_fields_set:
                sec_sub.lab_consecutive_override = payload.lab_consecutive_override
        else:
            sec_sub = SectionSubject(
                institution_id=getattr(section, "institution_id", None) or inst_id or 1,
                **payload.model_dump(),
            )
            self.db.add(sec_sub)

        await self.db.commit()
        await self.db.refresh(sec_sub)
        await self._invalidate_entity_caches("sections", institution_id=inst_id)
        await self._invalidate_entity_caches("subjects", institution_id=inst_id)
        total_slots = sec_sub.lecture_slots_needed + sec_sub.tutorial_slots_needed + sec_sub.lab_slots_needed
        return SectionSubjectMapResponse(
            id=sec_sub.id,
            updated_at=sec_sub.updated_at,
            section_id=sec_sub.section_id,
            subject_id=sec_sub.subject_id,
            lecture_faculty_id=sec_sub.lecture_faculty_id,
            tutorial_faculty_id=sec_sub.tutorial_faculty_id,
            lab_lead_faculty_id=sec_sub.lab_lead_faculty_id,
            lab_co_faculty_ids=sec_sub.lab_co_faculty_ids,
            lecture_slots_needed=sec_sub.lecture_slots_needed,
            tutorial_slots_needed=sec_sub.tutorial_slots_needed,
            lab_slots_needed=sec_sub.lab_slots_needed,
            lab_consecutive_override=sec_sub.lab_consecutive_override,
            total_slots=total_slots
        )

    async def clone_section_subject_assignments(self, payload: SectionSubjectCloneRequest) -> SectionSubjectCloneResponse:
        if payload.source_section_id == payload.target_section_id:
            raise ConflictException("Choose a different source section to use as the curriculum template.")
        source_section = await self.section_repo.get_by_id(payload.source_section_id)
        if not source_section:
            raise ResourceNotFoundException("Curriculum template section", payload.source_section_id)
        target_section = await self.section_repo.get_by_id(payload.target_section_id, lock_for_update=True)
        if not target_section:
            raise ResourceNotFoundException("Target section", payload.target_section_id)

        # Keep the API contract aligned with the template picker: curriculum
        # templates are only offered within the same branch and year level.
        # Enforce that rule here too so direct API callers cannot copy a
        # different program's curriculum into a target section.
        if (
            source_section.branch_id != target_section.branch_id
            or source_section.year_level != target_section.year_level
        ):
            raise ConflictException(
                "Curriculum templates can only be copied between sections in the same branch and year level."
            )

        source_result = await self.db.execute(
            self._scope_inst(select(SectionSubject).where(SectionSubject.section_id == payload.source_section_id), SectionSubject)
        )
        source_rows = source_result.scalars().all()
        if not source_rows:
            raise ConflictException("The selected template section has no curriculum assignments to copy.")
        invalid_overrides = [
            row.id for row in source_rows
            if getattr(row, "lab_consecutive_override", None) is not None
            and (
                type(row.lab_consecutive_override) is not int
                or row.lab_consecutive_override < 1
                or row.lab_consecutive_override > 2
            )
        ]
        if invalid_overrides:
            raise ConflictException(
                "The selected curriculum template contains practical overrides above the two-period limit "
                f"or otherwise invalid (assignment IDs: {', '.join(map(str, invalid_overrides))}). "
                "Correct those assignments before cloning the template."
            )

        target_count = (await self.db.execute(
            self._scope_inst(select(func.count()).select_from(SectionSubject).where(SectionSubject.section_id == payload.target_section_id), SectionSubject)
        )).scalar() or 0
        if target_count:
            raise ConflictException("The target section already has curriculum assignments. Remove or revise them before applying a template.")

        total_slots = sum(row.lecture_slots_needed + row.tutorial_slots_needed + row.lab_slots_needed for row in source_rows)
        weekly_cap = {2: 36, 3: 45, 4: 39}.get(target_section.year_level, 48)
        if total_slots > weekly_cap:
            raise CapacityExceededException(
                f"The template requires {total_slots} weekly slots, exceeding the target section's {weekly_cap}-slot limit."
            )

        inst_id = self._tenant_id()
        clones = [SectionSubject(
            institution_id=getattr(target_section, "institution_id", None) or inst_id or 1,
            section_id=payload.target_section_id,
            subject_id=row.subject_id,
            lecture_slots_needed=row.lecture_slots_needed,
            tutorial_slots_needed=row.tutorial_slots_needed,
            lab_slots_needed=row.lab_slots_needed,
            lecture_faculty_id=row.lecture_faculty_id,
            tutorial_faculty_id=row.tutorial_faculty_id,
            lab_lead_faculty_id=row.lab_lead_faculty_id,
            lab_co_faculty_ids=row.lab_co_faculty_ids,
            lab_consecutive_override=row.lab_consecutive_override,
        ) for row in source_rows]
        self.db.add_all(clones)
        await self.db.commit()
        await self._invalidate_entity_caches("sections", institution_id=inst_id)
        await self._invalidate_entity_caches("subjects", institution_id=inst_id)
        return SectionSubjectCloneResponse(copied_assignments=len(clones), total_slots=total_slots)

    async def delete_section_subject_assignment(self, assignment_id: int) -> None:
        inst_id = self._tenant_id()
        assignment = await self.db.get(SectionSubject, assignment_id, with_for_update=True)
        if assignment is None or (inst_id is not None and getattr(assignment, "institution_id", inst_id) != inst_id):
            raise ResourceNotFoundException("Section course assignment", assignment_id)
        timetable_refs = (await self.db.execute(
            self._scope_inst(
                select(func.count()).select_from(TimetableEntry).where(
                    TimetableEntry.section_id == assignment.section_id,
                    TimetableEntry.subject_id == assignment.subject_id,
                ),
                TimetableEntry,
            )
        )).scalar() or 0
        if timetable_refs:
            raise ConflictException(
                f"Course assignment cannot be removed while referenced by {timetable_refs} timetable entr{'y' if timetable_refs == 1 else 'ies'}. "
                "Regenerate or clear affected timetable versions first."
            )
        inst_id = self._tenant_id()
        await self.db.delete(assignment)
        await self.db.commit()
        await self._invalidate_entity_caches("sections", institution_id=inst_id)
        await self._invalidate_entity_caches("subjects", institution_id=inst_id)

    async def list_assignments(
        self,
        section_id: Optional[int] = None,
        subject_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        from sqlalchemy.orm import selectinload
        try:
            total_count = (
                await self.db.execute(
                    self._scope_inst(select(func.count()).select_from(SectionSubject), SectionSubject)
                )
            ).scalar() or 0
            if total_count == 0:
                return []
            if total_count > 0:
                stmt = self._scope_inst(
                    select(SectionSubject).options(
                        selectinload(SectionSubject.section),
                        selectinload(SectionSubject.subject)
                    ),
                    SectionSubject,
                )
                if section_id is not None:
                    stmt = stmt.where(SectionSubject.section_id == section_id)
                if subject_id is not None:
                    stmt = stmt.where(SectionSubject.subject_id == subject_id)
                res = await self.db.execute(stmt)
                items = res.scalars().all()
                return [
                    {
                        "id": m.id,
                        "section_id": m.section_id,
                        "section_name": m.section.name if m.section else "",
                        "updated_at": m.updated_at,
                        "subject_id": m.subject_id,
                        "subject_code": m.subject.code if m.subject else "",
                        "subject_name": m.subject.full_name if m.subject else "",
                        "lecture_faculty_id": m.lecture_faculty_id,
                        "tutorial_faculty_id": m.tutorial_faculty_id,
                        "lab_lead_faculty_id": m.lab_lead_faculty_id,
                        "lab_co_faculty_ids": m.lab_co_faculty_ids or [],
                        "lecture_slots_needed": m.lecture_slots_needed,
                        "tutorial_slots_needed": m.tutorial_slots_needed,
                        "lab_slots_needed": m.lab_slots_needed,
                        "lab_consecutive_override": m.lab_consecutive_override,
                        "total_slots": m.lecture_slots_needed + m.tutorial_slots_needed + m.lab_slots_needed
                    }
                    for m in items
                ]
        except Exception as ex:
            logger.exception("[Assignments DB Query Error]")
            raise

        return []

    # ---------------------------------------------------------
    # BULK CSV IMPORT
    # ---------------------------------------------------------
    @staticmethod
    def _csv_bool(value: Optional[str], default: bool = False) -> bool:
        if value is None or not value.strip():
            return default
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "y"}:
            return True
        if normalized in {"false", "0", "no", "n"}:
            return False
        raise ValueError(f"Expected true/false, got '{value}'.")

    async def _prepare_csv_import(self, entity_type: str, content: bytes, for_commit: bool = False):
        entity = entity_type.strip().lower()
        if entity == "assignments":
            return await self._prepare_assignment_csv_import(content, for_commit=for_commit)
        if entity not in {"faculty", "rooms", "subjects", "sections"}:
            return [], [], 0, ["Unsupported CSV entity. Choose faculty, rooms, subjects, sections, or assignments."]
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            return [], [], 0, [f"CSV must use UTF-8 encoding: {error}"]

        try:
            reader = csv.DictReader(io.StringIO(decoded), strict=True)
            fieldnames = {name.strip().lower() for name in (reader.fieldnames or []) if name}
            raw_rows = list(reader)
        except csv.Error as error:
            return [], [], 0, [f"Malformed CSV: {error}."]
        required_headers = {
            "faculty": {"name"},
            "rooms": {"code"},
            "subjects": {"code", "full_name"},
            "sections": {"name", "label", "year_level", "strength", "branch_id", "academic_year_id"},
        }[entity]
        missing_headers = sorted(required_headers - fieldnames)
        if missing_headers:
            return [], [], 0, [f"Missing required CSV column(s): {', '.join(missing_headers)}."]

        if not raw_rows:
            return [], [], 0, ["CSV contains a header but no data rows."]

        inst_id = self._tenant_id()

        def _tscope(stmt, cls):
            if inst_id is not None and hasattr(cls, "institution_id"):
                return stmt.where(cls.institution_id == inst_id)
            return stmt

        existing_codes: set[str] = set()
        existing_employee_ids: set[str] = set()
        existing_section_keys: set[tuple] = set()
        if entity == "rooms":
            existing_codes = {value.strip().upper() for value in (await self.db.execute(_tscope(select(Room.code), Room))).scalars().all() if value}
        elif entity == "subjects":
            existing_codes = {value.strip().upper() for value in (await self.db.execute(_tscope(select(Subject.code), Subject))).scalars().all() if value}
        elif entity == "faculty":
            existing_employee_ids = {value.strip().upper() for value in (await self.db.execute(_tscope(select(Faculty.employee_id), Faculty))).scalars().all() if value}
        elif entity == "sections":
            existing_section_keys = set((await self.db.execute(_tscope(select(Section.branch_id, Section.year_level, Section.label, Section.academic_year_id), Section))).all())
        existing_section_names = {value.strip().lower() for value in (await self.db.execute(_tscope(select(Section.name), Section))).scalars().all()} if entity == "sections" else set()

        department_ids = set((await self.db.execute(_tscope(select(Department.id), Department))).scalars().all())
        default_department_id = min(department_ids) if department_ids else None
        branch_ids = set((await self.db.execute(_tscope(select(Branch.id), Branch))).scalars().all())
        academic_year_ids = set((await self.db.execute(_tscope(select(AcademicYear.id), AcademicYear))).scalars().all())
        objects = []
        accepted_rows: List[int] = []
        errors: List[str] = []
        seen_codes: set[str] = set()
        seen_employee_ids: set[str] = set()
        seen_section_keys: set[tuple] = set()
        seen_section_names: set[str] = set()

        for row_index, raw_row in enumerate(raw_rows, start=2):
            try:
                if None in raw_row:
                    raise ValueError("Row contains more values than the CSV header.")
                row = {str(key).strip().lower(): (value or "").strip() for key, value in raw_row.items() if key}
                missing_values = sorted(name for name in required_headers if not row.get(name))
                if missing_values:
                    raise ValueError(f"Required value(s) missing: {', '.join(missing_values)}.")
                if entity == "faculty":
                    employee_id = row.get("employee_id", "").upper() or None
                    if employee_id and (employee_id in existing_employee_ids or employee_id in seen_employee_ids):
                        raise ValueError(f"Employee ID '{employee_id}' already exists in the database or this file.")
                    payload = FacultyCreate.model_validate({
                        "name": row.get("name"),
                        "employee_id": employee_id,
                        "dept_id": int(row["dept_id"]) if row.get("dept_id") else default_department_id,
                        "designation": row.get("designation") or "Assistant Professor",
                        "cadre": row.get("cadre") or None,
                        "admin_role": row.get("admin_role") or None,
                        "relief_hours": int(row.get("relief_hours") or 0),
                        "phone": row.get("phone") or "N/A",
                        "email": row.get("email") or None,
                        "max_hours_per_week": int(row.get("max_hours_per_week") or 16),
                        "max_daily_classes": int(row.get("max_daily_classes") or 5),
                        "is_external": self._csv_bool(row.get("is_external"), False),
                        "availability": json.loads(row["availability"]) if row.get("availability") else None,
                    })
                    if payload.dept_id is not None and payload.dept_id not in department_ids:
                        raise ValueError(f"Department ID {payload.dept_id} does not exist.")
                    obj = Faculty(
                        **({"institution_id": inst_id} if inst_id is not None else {}),
                        name=payload.name, employee_id=payload.employee_id, dept_id=payload.dept_id,
                        designation=payload.designation, cadre=payload.cadre, admin_role=payload.admin_role,
                        relief_hours=payload.relief_hours, phone=payload.phone, email=payload.email,
                        max_hours_per_week=payload.max_hours_per_week, max_daily_classes=payload.max_daily_classes,
                        is_external=payload.is_external, availability=payload.availability,
                    )
                    if employee_id:
                        seen_employee_ids.add(employee_id)
                elif entity == "rooms":
                    aliases = [value.strip() for value in row.get("aliases", "").replace(";", "|").split("|") if value.strip()]
                    payload = RoomCreate.model_validate({
                        "code": row.get("code"),
                        "dept_id": int(row["dept_id"]) if row.get("dept_id") else default_department_id,
                        "room_type": row.get("room_type") or "classroom",
                        "capacity": int(row.get("capacity") or 60),
                        "floor": row.get("floor") or None,
                        "block": row.get("block") or "U-Block",
                        "gpu_capable": self._csv_bool(row.get("gpu_capable"), False),
                        "is_available": self._csv_bool(row.get("is_available"), True),
                        "aliases": aliases,
                    })
                    room_code_key = payload.code.strip().upper()
                    if room_code_key in existing_codes or room_code_key in seen_codes:
                        raise ValueError(f"Room code '{payload.code}' already exists in the database or this file.")
                    if payload.dept_id is not None and payload.dept_id not in department_ids:
                        raise ValueError(f"Department ID {payload.dept_id} does not exist.")
                    room_data = payload.model_dump(exclude={"occupied_slots", "session_count", "utilization_pct"})
                    if inst_id is not None:
                        room_data["institution_id"] = inst_id
                    obj = Room(**room_data)
                    seen_codes.add(room_code_key)
                elif entity == "subjects":
                    payload = SubjectCreate.model_validate({
                        "code": (row.get("code") or "").upper(),
                        "full_name": row.get("full_name"),
                        "dept_id": int(row["dept_id"]) if row.get("dept_id") else default_department_id,
                        "lecture_hours": int(row.get("lecture_hours") or 3),
                        "tutorial_hours": int(row.get("tutorial_hours") or 0),
                        "lab_hours": int(row.get("lab_hours") or 0),
                        "is_lab": self._csv_bool(row.get("is_lab"), False),
                        "gpu_required": self._csv_bool(row.get("gpu_required"), False),
                        "slot_type": row.get("slot_type") or "L",
                        "requires_consecutive": int(row["requires_consecutive"]) if row.get("requires_consecutive") else None,
                    })
                    self._validate_subject_consecutive(payload.requires_consecutive)
                    if payload.code.upper() in existing_codes or payload.code.upper() in seen_codes:
                        raise ValueError(f"Course code '{payload.code}' already exists in the database or this file.")
                    if payload.dept_id is not None and payload.dept_id not in department_ids:
                        raise ValueError(f"Department ID {payload.dept_id} does not exist.")
                    subj_data = payload.model_dump()
                    if inst_id is not None:
                        subj_data["institution_id"] = inst_id
                    obj = Subject(**subj_data)
                    seen_codes.add(payload.code.upper())
                else:
                    payload = SectionCreate.model_validate({
                        "name": row.get("name"),
                        "label": row.get("label"),
                        "year_level": int(row["year_level"]),
                        "strength": int(row["strength"]),
                        "branch_id": int(row["branch_id"]),
                        "academic_year_id": int(row["academic_year_id"]),
                        "is_active": self._csv_bool(row.get("is_active"), True),
                    })
                    if payload.branch_id not in branch_ids:
                        raise ValueError(f"Branch ID {payload.branch_id} does not exist.")
                    if payload.academic_year_id not in academic_year_ids:
                        raise ValueError(f"Academic year ID {payload.academic_year_id} does not exist.")
                    key = (payload.branch_id, payload.year_level, payload.label, payload.academic_year_id)
                    normalized_name = payload.name.strip().lower()
                    if normalized_name in existing_section_names or normalized_name in seen_section_names:
                        raise ValueError(f"Section name '{payload.name}' already exists.")
                    if key in existing_section_keys or key in seen_section_keys:
                        raise ValueError("Branch, year, label, and academic-period combination already exists.")
                    sec_data = payload.model_dump(exclude={"scheduled_slots"})
                    if inst_id is not None:
                        sec_data["institution_id"] = inst_id
                    obj = Section(**sec_data)
                    seen_section_keys.add(key)
                    seen_section_names.add(normalized_name)
                objects.append(obj)
                accepted_rows.append(row_index)
            except Exception as error:
                errors.append(f"Row {row_index}: {error}")
        return objects, accepted_rows, len(raw_rows), errors

    async def _prepare_assignment_csv_import(self, content: bytes, for_commit: bool = False):
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            return [], [], 0, [f"CSV must use UTF-8 encoding: {error}"]
        try:
            reader = csv.DictReader(io.StringIO(decoded), strict=True)
            fieldnames = {name.strip().lower() for name in (reader.fieldnames or []) if name}
            raw_rows = list(reader)
        except csv.Error as error:
            return [], [], 0, [f"Malformed CSV: {error}."]
        required_headers = {
            "section_id", "subject_id", "lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed"
        }
        missing_headers = sorted(required_headers - fieldnames)
        if missing_headers:
            return [], [], 0, [f"Missing required CSV column(s): {', '.join(missing_headers)}."]
        if not raw_rows:
            return [], [], 0, ["CSV contains a header but no data rows."]

        inst_id = self._tenant_id()
        section_statement = self._scope_inst(select(Section.id, Section.year_level).order_by(Section.id.asc()), Section)
        if for_commit:
            section_statement = section_statement.with_for_update()
        sections = (await self.db.execute(section_statement)).all()
        section_years = {int(section_id): int(year_level) for section_id, year_level in sections}
        subject_ids = set((await self.db.execute(self._scope_inst(select(Subject.id), Subject))).scalars().all())
        faculty_ids = set((await self.db.execute(self._scope_inst(select(Faculty.id), Faculty))).scalars().all())
        existing_rows = (await self.db.execute(self._scope_inst(select(
            SectionSubject.section_id,
            SectionSubject.subject_id,
            SectionSubject.lecture_slots_needed,
            SectionSubject.tutorial_slots_needed,
            SectionSubject.lab_slots_needed,
        ), SectionSubject))).all()
        existing_pairs = {(int(row[0]), int(row[1])) for row in existing_rows}
        used_by_section: Dict[int, int] = {}
        for section_id, _subject_id, lecture, tutorial, lab in existing_rows:
            used_by_section[int(section_id)] = used_by_section.get(int(section_id), 0) + int(lecture or 0) + int(tutorial or 0) + int(lab or 0)

        objects = []
        accepted_rows: List[int] = []
        errors: List[str] = []
        seen_pairs = set(existing_pairs)
        caps = {2: 36, 3: 45, 4: 39}
        for row_index, raw_row in enumerate(raw_rows, start=2):
            try:
                if None in raw_row:
                    raise ValueError("Row contains more values than the CSV header.")
                row = {str(key).strip().lower(): (value or "").strip() for key, value in raw_row.items() if key}
                missing_values = sorted(name for name in required_headers if not row.get(name))
                if missing_values:
                    raise ValueError(f"Required value(s) missing: {', '.join(missing_values)}.")
                co_faculty_text = row.get("lab_co_faculty_ids", "").replace(";", "|")
                co_faculty_ids = [int(value.strip()) for value in co_faculty_text.split("|") if value.strip()]
                payload = SectionSubjectMapRequest.model_validate({
                    "section_id": int(row["section_id"]),
                    "subject_id": int(row["subject_id"]),
                    "lecture_slots_needed": int(row["lecture_slots_needed"]),
                    "tutorial_slots_needed": int(row["tutorial_slots_needed"]),
                    "lab_slots_needed": int(row["lab_slots_needed"]),
                    "lecture_faculty_id": int(row["lecture_faculty_id"]) if row.get("lecture_faculty_id") else None,
                    "tutorial_faculty_id": int(row["tutorial_faculty_id"]) if row.get("tutorial_faculty_id") else None,
                    "lab_lead_faculty_id": int(row["lab_lead_faculty_id"]) if row.get("lab_lead_faculty_id") else None,
                    "lab_co_faculty_ids": co_faculty_ids,
                    "lab_consecutive_override": int(row["lab_consecutive_override"]) if row.get("lab_consecutive_override") else None,
                })
                # CSV import creates ORM rows directly, so keep the service guard
                # even though the request schema also validates this field.
                self._validate_lab_consecutive_override(payload.lab_consecutive_override)
                if payload.section_id not in section_years:
                    raise ValueError(f"Section ID {payload.section_id} does not exist.")
                if payload.subject_id not in subject_ids:
                    raise ValueError(f"Course ID {payload.subject_id} does not exist.")
                pair = (payload.section_id, payload.subject_id)
                if pair in seen_pairs:
                    raise ValueError(f"Section ID {payload.section_id} already has a mapping for course ID {payload.subject_id}.")
                requested_faculty_ids = {
                    faculty_id for faculty_id in (
                        payload.lecture_faculty_id, payload.tutorial_faculty_id, payload.lab_lead_faculty_id,
                        *(payload.lab_co_faculty_ids or []),
                    ) if faculty_id is not None
                }
                missing_faculty = sorted(requested_faculty_ids - faculty_ids)
                if missing_faculty:
                    raise ValueError(f"Faculty ID(s) do not exist: {', '.join(str(value) for value in missing_faculty)}.")
                proposed = payload.lecture_slots_needed + payload.tutorial_slots_needed + payload.lab_slots_needed
                cap = caps.get(section_years[payload.section_id], 48)
                if used_by_section.get(payload.section_id, 0) + proposed > cap:
                    raise ValueError(f"Section ID {payload.section_id} would exceed its {cap}-slot weekly curriculum limit.")
                assign_data = payload.model_dump()
                if inst_id is not None:
                    assign_data["institution_id"] = inst_id
                obj = SectionSubject(**assign_data)
                objects.append(obj)
                accepted_rows.append(row_index)
                seen_pairs.add(pair)
                used_by_section[payload.section_id] = used_by_section.get(payload.section_id, 0) + proposed
            except Exception as error:
                errors.append(f"Row {row_index}: {error}")
        return objects, accepted_rows, len(raw_rows), errors

    async def preview_csv_data(self, entity_type: str, content: bytes) -> CSVImportPreview:
        _, accepted_rows, total_rows, errors = await self._prepare_csv_import(entity_type, content)
        normalized_type = entity_type.strip().lower()
        return CSVImportPreview(
            entity_type=normalized_type,
            valid_count=len(accepted_rows),
            total_rows=total_rows,
            accepted_rows=accepted_rows,
            errors=errors,
            can_commit=total_rows > 0 and not errors and len(accepted_rows) == total_rows,
        )

    async def import_csv_data(self, entity_type: str, content: bytes) -> CSVImportResult:
        objects, accepted_rows, total_rows, errors = await self._prepare_csv_import(entity_type, content, for_commit=True)
        normalized_type = entity_type.strip().lower()
        if errors or not objects:
            return CSVImportResult(
                success=False,
                imported_count=0,
                valid_count=len(accepted_rows),
                total_rows=total_rows,
                errors=errors or ["CSV contains no valid records."],
                message="Nothing was imported. Correct the reported rows and retry; imports are all-or-nothing.",
            )
        try:
            self.db.add_all(objects)
            await self.db.commit()
        except Exception as error:
            await self.db.rollback()
            logger.exception("CSV import transaction failed for %s", normalized_type)
            return CSVImportResult(
                success=False,
                imported_count=0,
                valid_count=len(accepted_rows),
                total_rows=total_rows,
                errors=["Import transaction failed. No records were imported; please retry or contact support."],
                message="Nothing was imported because the database transaction failed.",
            )
        inst_id = self._tenant_id()
        cache_targets = ("sections", "subjects") if normalized_type == "assignments" else (normalized_type,)
        warnings: List[str] = []
        for entity_cache in cache_targets:
            try:
                await self._invalidate_entity_caches(entity_cache, institution_id=inst_id)
            except Exception:
                # The transaction has already committed. Do not turn a durable
                # import into an apparent failure that callers may retry as if
                # no records were written; report cache freshness separately.
                logger.exception(
                    "CSV import committed but cache invalidation failed for %s",
                    entity_cache,
                )
                warnings.append(
                    "Import committed, but one or more cached views may be stale. Refresh if the new data is not visible."
                )
        return CSVImportResult(
            success=True,
            imported_count=len(objects),
            valid_count=len(objects),
            total_rows=total_rows,
            errors=[],
            message=f"Successfully imported {len(objects)} {normalized_type} records from CSV.",
            warnings=warnings,
        )

    # ---------------------------------------------------------
    # SYSTEM SETTINGS & PARAMETERS SERVICE
    # ---------------------------------------------------------
    _DEFAULT_SETTINGS: Dict[str, Any] = {
        "profile": {
            "name": os.getenv("COORDINATOR_NAME", "Timetable Coordinator"),
            "employee_id": "",
            "designation": "",
            "department": "",
            "email": "",
            "phone": "",
            "office_location": "",
            "role": "COORDINATOR",
        },
        "academic_policies": {},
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
            "enabled": False,
            "slack_webhook_url": "",
            "erp_endpoint": "",
            "events": [],
        },
        "whatsapp": {
            "enabled": True,
            "auto_cascade_timeout_mins": 15,
            "max_substitute_duties_per_week": 2,
        },
        "exam": {
            "morning_shift": "",
            "afternoon_shift": "",
        },
        "maintenance": {},
        "theme": {
            "theme_mode": "slate",
            "watermark_text": "",
        }
    }

    _SETTINGS_CACHE_BY_TENANT: Dict[int, Dict[str, Any]] = {}
    _PROFILE_HISTORY_KEY = "profile"
    _PROFILE_HISTORY_FIELDS = (
        "name",
        "employee_id",
        "designation",
        "department",
        "email",
        "phone",
        "office_location",
    )
    _EMPTY_SETTINGS_HISTORY_HASH = "0" * 64

    @staticmethod
    def _settings_tenant_id(db: AsyncSession) -> Optional[int]:
        info = getattr(db, "info", {})
        institution_id = info.get("institution_id") if isinstance(info, dict) else None
        if institution_id is None:
            institution_id = current_institution_id()
        return institution_id if type(institution_id) is int and institution_id > 0 else None

    @classmethod
    def _merge_settings(cls, base: Dict[str, Any], overlay: Dict[str, Any]) -> Dict[str, Any]:
        merged = deepcopy(base)
        for key, value in overlay.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key].update(value)
            else:
                merged[key] = deepcopy(value)
        return merged

    @classmethod
    def _profile_history_snapshot(cls, profile: Any) -> Dict[str, str]:
        """Return only supported, non-secret profile fields for durable history."""
        if not isinstance(profile, dict):
            profile = {}
        return {
            key: str(profile.get(key) or "").strip()
            for key in cls._PROFILE_HISTORY_FIELDS
        }

    @staticmethod
    def _settings_revision_digest(
        *,
        institution_id: int,
        setting_key: str,
        revision: int,
        action: str,
        actor_id: str,
        reason: str,
        snapshot: Dict[str, str],
        previous_hash: str,
        source_revision: Optional[int],
    ) -> str:
        payload = {
            "institution_id": institution_id,
            "setting_key": setting_key,
            "revision": revision,
            "action": action,
            "actor_id": actor_id,
            "reason": reason,
            "snapshot": snapshot,
            "previous_hash": previous_hash,
            "source_revision": source_revision,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    async def _lock_settings_tenant(self, institution_id: int) -> None:
        """Serialize current-row creation and revision appends for this tenant."""
        await self.db.execute(
            select(Institution.id)
            .where(Institution.id == institution_id)
            .with_for_update()
        )

    async def _settings_history_rows(self, institution_id: int) -> List[SystemSettingRevision]:
        result = await self.db.execute(
            select(SystemSettingRevision)
            .where(
                SystemSettingRevision.institution_id == institution_id,
                SystemSettingRevision.setting_key == self._PROFILE_HISTORY_KEY,
            )
            .order_by(SystemSettingRevision.revision.asc())
        )
        return list(result.scalars().all())

    @classmethod
    def _verify_settings_history_rows(
        cls,
        institution_id: int,
        rows: List[SystemSettingRevision],
    ) -> bool:
        previous_hash = cls._EMPTY_SETTINGS_HISTORY_HASH
        expected_revision = 0
        for row in rows:
            if int(row.revision) != expected_revision or row.previous_hash != previous_hash:
                return False
            snapshot = cls._profile_history_snapshot(row.snapshot)
            expected_hash = cls._settings_revision_digest(
                institution_id=institution_id,
                setting_key=row.setting_key,
                revision=int(row.revision),
                action=row.action,
                actor_id=row.actor_id,
                reason=row.reason,
                snapshot=snapshot,
                previous_hash=row.previous_hash,
                source_revision=row.source_revision,
            )
            if row.content_hash != expected_hash:
                return False
            previous_hash = row.content_hash
            expected_revision += 1
        return True

    def _new_settings_revision(
        self,
        *,
        institution_id: int,
        revision: int,
        action: str,
        actor_id: str,
        reason: str,
        snapshot: Dict[str, str],
        previous_hash: str,
        source_revision: Optional[int] = None,
    ) -> SystemSettingRevision:
        stored_actor = actor_id[:100]
        stored_reason = reason[:500]
        digest = self._settings_revision_digest(
            institution_id=institution_id,
            setting_key=self._PROFILE_HISTORY_KEY,
            revision=revision,
            action=action,
            actor_id=stored_actor,
            reason=stored_reason,
            snapshot=snapshot,
            previous_hash=previous_hash,
            source_revision=source_revision,
        )
        row = SystemSettingRevision(
            institution_id=institution_id,
            setting_key=self._PROFILE_HISTORY_KEY,
            revision=revision,
            action=action,
            actor_id=stored_actor,
            reason=stored_reason,
            snapshot=deepcopy(snapshot),
            previous_hash=previous_hash,
            content_hash=digest,
            source_revision=source_revision,
        )
        self.db.add(row)
        return row

    async def get_system_settings_history(self, limit: int = 50) -> Dict[str, Any]:
        institution_id = self._settings_tenant_id(self.db)
        if institution_id is None:
            raise ValueError("Reading system settings history requires an authenticated institution context")
        if type(limit) is not int or limit < 1 or limit > 100:
            raise ValueError("Settings history limit must be between 1 and 100")
        rows = await self._settings_history_rows(institution_id)
        integrity_verified = self._verify_settings_history_rows(institution_id, rows)
        latest_revision = int(rows[-1].revision) if rows else 0
        selected = rows[-limit:]
        entries = [
            {
                "revision": int(row.revision),
                "action": row.action,
                "actor_id": row.actor_id,
                "reason": row.reason,
                "snapshot": self._profile_history_snapshot(row.snapshot),
                "previous_hash": row.previous_hash,
                "content_hash": row.content_hash,
                "source_revision": row.source_revision,
                "created_at": row.created_at,
            }
            for row in reversed(selected)
        ]
        return {
            "current_revision": latest_revision,
            "integrity_verified": integrity_verified,
            "truncated": len(rows) > limit,
            "entries": entries,
        }

    async def rollback_system_settings(
        self,
        *,
        target_revision: int,
        expected_revision: int,
        reason: str,
        actor_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        institution_id = self._settings_tenant_id(self.db)
        if institution_id is None:
            raise ValueError("Rolling back system settings requires an authenticated institution context")
        if type(target_revision) is not int or target_revision < 0:
            raise ValueError("Target settings revision must be a non-negative integer")
        if type(expected_revision) is not int or expected_revision < 0:
            raise ValueError("Expected settings revision must be a non-negative integer")
        clean_reason = reason.strip()
        if len(clean_reason) < 5 or len(clean_reason) > 500:
            raise ValueError("Rollback reason must contain 5 to 500 characters")

        try:
            await self._lock_settings_tenant(institution_id)
            setting_result = await self.db.execute(
                select(SystemSetting)
                .where(
                    SystemSetting.institution_id == institution_id,
                    SystemSetting.key == "global_settings",
                )
                .with_for_update()
            )
            db_setting = setting_result.scalar_one_or_none()
            rows = await self._settings_history_rows(institution_id)
            if not rows or not self._verify_settings_history_rows(institution_id, rows):
                raise ConflictException("Settings history is missing or failed integrity verification.")
            latest = rows[-1]
            if int(latest.revision) != expected_revision:
                raise ConflictException(
                    f"Settings changed since this view was loaded (expected revision {expected_revision}, current revision {latest.revision})."
                )
            target = next((row for row in rows if int(row.revision) == target_revision), None)
            if target is None:
                raise ResourceNotFoundException("System settings revision", target_revision)

            candidate = deepcopy(type(self)._DEFAULT_SETTINGS)
            if db_setting and isinstance(db_setting.value, dict):
                candidate = self._merge_settings(candidate, db_setting.value)
            current_profile = self._profile_history_snapshot(candidate.get("profile"))
            if current_profile != self._profile_history_snapshot(latest.snapshot):
                raise ConflictException("Current profile differs from its latest revision; rollback is blocked until reconciled.")

            target_profile = self._profile_history_snapshot(target.snapshot)
            candidate["profile"].update(target_profile)
            new_revision = int(latest.revision) + 1
            actor = str(actor_id or (getattr(self.db, "info", {}) or {}).get("master_data_actor") or "system")
            self._new_settings_revision(
                institution_id=institution_id,
                revision=new_revision,
                action="ROLLBACK",
                actor_id=actor,
                reason=clean_reason,
                snapshot=target_profile,
                previous_hash=latest.content_hash,
                source_revision=target_revision,
            )
            if db_setting is None:
                db_setting = SystemSetting(
                    institution_id=institution_id,
                    key="global_settings",
                    value=candidate,
                )
                self.db.add(db_setting)
            else:
                db_setting.value = candidate
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        type(self)._SETTINGS_CACHE_BY_TENANT[institution_id] = deepcopy(candidate)
        return {
            "profile": deepcopy(target_profile),
            "revision": new_revision,
            "target_revision": target_revision,
            "source_revision": target_revision,
        }

    async def get_system_settings(self) -> Dict[str, Any]:
        institution_id = self._settings_tenant_id(self.db)
        if institution_id is None:
            raise ValueError("Reading system settings requires an authenticated institution context")
        try:
            stmt = select(SystemSetting).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "global_settings",
            )
            res = await self.db.execute(stmt)
            db_setting = res.scalar_one_or_none()
            settings = deepcopy(type(self)._DEFAULT_SETTINGS)
            if db_setting and isinstance(db_setting.value, dict):
                settings = self._merge_settings(settings, db_setting.value)
            type(self)._SETTINGS_CACHE_BY_TENANT[institution_id] = deepcopy(settings)
            return settings
        except Exception:
            await self.db.rollback()
            logger.exception("[SystemSettings DB Fetch Error]")
            raise

    async def save_system_settings(
        self, payload: Dict[str, Any], *, expected_revision: Optional[int] = None
    ) -> Dict[str, Any]:
        unsupported_keys = set(payload) - {"profile"}
        if unsupported_keys:
            raise ValueError(
                "Unsupported system settings categories: "
                + ", ".join(sorted(str(key) for key in unsupported_keys))
            )
        if "profile" in payload and payload["profile"] is not None and not isinstance(payload["profile"], dict):
            raise ValueError("System settings profile must be an object")
        institution_id = self._settings_tenant_id(self.db)
        if institution_id is None:
            raise ValueError("Saving system settings requires an authenticated institution context")
        try:
            await self._lock_settings_tenant(institution_id)
            stmt = select(SystemSetting).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "global_settings",
            ).with_for_update()
            res = await self.db.execute(stmt)
            db_setting = res.scalar_one_or_none()
            candidate = deepcopy(type(self)._DEFAULT_SETTINGS)
            if db_setting and isinstance(db_setting.value, dict):
                candidate = self._merge_settings(candidate, db_setting.value)
        except Exception:
            await self.db.rollback()
            logger.exception("[SystemSettings DB Read Before Write Error]")
            raise
        if "profile" in payload and payload["profile"] is not None:
            candidate["profile"].update(deepcopy(payload["profile"]))

        # Only the coordinator profile is in the public settings contract and history.
        # Keep legacy JSON settings out of snapshots because some may contain secrets.
        profile_changed = "profile" in payload and (
            self._profile_history_snapshot(candidate.get("profile"))
            != self._profile_history_snapshot(
                self._merge_settings(deepcopy(type(self)._DEFAULT_SETTINGS), db_setting.value).get("profile")
                if db_setting and isinstance(db_setting.value, dict)
                else type(self)._DEFAULT_SETTINGS.get("profile")
            )
        )

        try:
            if profile_changed:
                history_rows = await self._settings_history_rows(institution_id)
                if history_rows and not self._verify_settings_history_rows(institution_id, history_rows):
                    raise ConflictException("Settings history failed integrity verification; profile update is blocked.")
                current_revision = int(history_rows[-1].revision) if history_rows else 0
                if expected_revision is not None and expected_revision != current_revision:
                    raise ConflictException(
                        f"Settings changed since this view was loaded (expected revision {expected_revision}, current revision {current_revision})."
                    )
                actor = str((getattr(self.db, "info", {}) or {}).get("master_data_actor") or "system")
                if not history_rows:
                    baseline = self._profile_history_snapshot(
                        self._merge_settings(deepcopy(type(self)._DEFAULT_SETTINGS), db_setting.value).get("profile")
                        if db_setting and isinstance(db_setting.value, dict)
                        else type(self)._DEFAULT_SETTINGS.get("profile")
                    )
                    baseline_row = self._new_settings_revision(
                        institution_id=institution_id,
                        revision=0,
                        action="BASELINE",
                        actor_id=actor,
                        reason="Initial profile state captured before first audited update",
                        snapshot=baseline,
                        previous_hash=self._EMPTY_SETTINGS_HISTORY_HASH,
                    )
                    latest_hash = baseline_row.content_hash
                    next_revision = 1
                else:
                    latest_hash = history_rows[-1].content_hash
                    next_revision = int(history_rows[-1].revision) + 1
                    if self._profile_history_snapshot(history_rows[-1].snapshot) != self._profile_history_snapshot(
                        self._merge_settings(deepcopy(type(self)._DEFAULT_SETTINGS), db_setting.value).get("profile")
                        if db_setting and isinstance(db_setting.value, dict)
                        else type(self)._DEFAULT_SETTINGS.get("profile")
                    ):
                        raise ConflictException("Current profile differs from its latest revision; update is blocked until reconciled.")
                self._new_settings_revision(
                    institution_id=institution_id,
                    revision=next_revision,
                    action="UPDATE",
                    actor_id=actor,
                    reason="Coordinator profile updated",
                    snapshot=self._profile_history_snapshot(candidate.get("profile")),
                    previous_hash=latest_hash,
                )
            if db_setting:
                db_setting.value = candidate
            else:
                db_setting = SystemSetting(
                    institution_id=institution_id,
                    key="global_settings",
                    value=candidate,
                )
                self.db.add(db_setting)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            logger.exception("[SystemSettings DB Save Error]")
            raise

        type(self)._SETTINGS_CACHE_BY_TENANT[institution_id] = deepcopy(candidate)
        await self._invalidate_entity_caches("constraints", institution_id=institution_id)
        return deepcopy(candidate)


