"""CRUD and referential-safety rules for institutional master data."""

from typing import Any, Dict, List, Type
from datetime import time

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.core.tenant_context import current_institution_id
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import CalendarShift
from app.models.combined_cohort import CombinedCohort
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution_config import InstitutionPeriodConfig
from app.models.institutional_slot_lock import InstitutionalSlotLock
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.section_subject import SectionSubject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.services.configure_service import ConfigureService
from app.services.period_config_scope_lock import lock_period_config_scope
from app.schemas.institutional_configure import (
    AcademicYearCreate,
    AcademicYearResponse,
    AcademicYearUpdate,
    BranchCreate,
    BranchResponse,
    BranchUpdate,
    CombinedCohortCreate,
    CombinedCohortResponse,
    CombinedCohortUpdate,
    DepartmentCreate,
    DepartmentResponse,
    DepartmentUpdate,
    InstitutionalSlotLockCreate,
    InstitutionalSlotLockResponse,
    InstitutionalSlotLockUpdate,
    TimeSlotCreate,
    TimeSlotResponse,
    TimeSlotUpdate,
)


class InstitutionalConfigureService:
    """Persist reference masters without deleting records still used by schedules."""

    HARD_SLOT_LOCK_TYPES = {"MINORS_HONORS", "COUNSELLING", "LIBRARY", "SELF_LEARNING", "SL_EL"}

    def __init__(self, db: AsyncSession):
        self.db = db

    def _tenant_id(self) -> int:
        """Return the authenticated tenant for calendar reads and mutations."""
        info = getattr(self.db, "info", None)
        session_tenant = info.get("institution_id") if isinstance(info, dict) else None
        context_tenant = current_institution_id()
        if session_tenant is not None and context_tenant is not None and session_tenant != context_tenant:
            raise ConflictException("Authenticated institution context does not match the database session.")
        tenant_id = session_tenant if session_tenant is not None else context_tenant
        if type(tenant_id) is not int or tenant_id < 1:
            raise ConflictException("An authenticated institution is required to manage time slots.")
        return tenant_id

    async def _commit(self, entity_type: str, extra_caches: tuple[str, ...] = ()) -> None:
        try:
            await self.db.commit()
        except IntegrityError as error:
            await self.db.rollback()
            raise ConflictException("The record conflicts with an existing master-data value or reference.") from error
        tenant_id = self._tenant_id()
        await ConfigureService._invalidate_entity_caches(entity_type, institution_id=tenant_id)
        for extra in extra_caches:
            await ConfigureService._invalidate_entity_caches(extra, institution_id=tenant_id)

    def _scope_model(self, query, model: Type[Any]):
        if hasattr(model, "institution_id"):
            return query.where(model.institution_id == self._tenant_id())
        return query

    async def _list(self, model: Type[Any]) -> List[Any]:
        stmt = self._scope_model(select(model), model).order_by(model.id.asc())
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def _get(self, model: Type[Any], row_id: int, label: str) -> Any:
        if not hasattr(self.db, "execute") and hasattr(self.db, "get"):
            row = await self.db.get(model, row_id, with_for_update=True)
        else:
            stmt = self._scope_model(select(model).where(model.id == row_id), model).with_for_update()
            row = (await self.db.execute(stmt)).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException(label, row_id)
        return row

    async def _delete_if_unreferenced(self, model: Type[Any], row_id: int, label: str, checks: List[tuple]):
        row = await self._get(model, row_id, label)
        impacts = []
        for description, statement in checks:
            count = (await self.db.execute(statement)).scalar() or 0
            if count:
                impacts.append(f"{count} {description}")
        if impacts:
            raise ConflictException(f"{label} cannot be deleted while referenced by {', '.join(impacts)}. Deactivate it or reassign those records first.")
        await self.db.delete(row)
        cache_name_map = {
            "Department": "departments",
            "Branch": "branches",
            "Academic year": "academic_years",
            "Combined cohort": "combined_cohorts",
            "Institutional slot lock": "institutional_slot_locks",
        }
        await self._commit(cache_name_map.get(label, label.lower().replace(" ", "_") + "s"))

    async def list_departments(self) -> List[DepartmentResponse]:
        return [DepartmentResponse.model_validate(row) for row in await self._list(Department)]

    async def create_department(self, payload: DepartmentCreate) -> DepartmentResponse:
        tenant_id = self._tenant_id()
        if payload.head_faculty_id is not None:
            fac = (await self.db.execute(select(Faculty).where(Faculty.id == payload.head_faculty_id, Faculty.institution_id == tenant_id))).scalar_one_or_none()
            if fac is None:
                raise ResourceNotFoundException("Department head faculty", payload.head_faculty_id)
        data = payload.model_dump()
        data["institution_id"] = tenant_id
        row = Department(**data)
        self.db.add(row)
        await self._commit("departments")
        await self.db.refresh(row)
        return DepartmentResponse.model_validate(row)

    async def update_department(self, row_id: int, payload: DepartmentUpdate) -> DepartmentResponse:
        tenant_id = self._tenant_id()
        row = await self._get(Department, row_id, "Department")
        changes = payload.model_dump(exclude_unset=True)
        if changes.get("head_faculty_id") is not None:
            fac = (await self.db.execute(select(Faculty).where(Faculty.id == changes["head_faculty_id"], Faculty.institution_id == tenant_id))).scalar_one_or_none()
            if fac is None:
                raise ResourceNotFoundException("Department head faculty", changes["head_faculty_id"])
        for key, value in changes.items():
            setattr(row, key, value)
        await self._commit("departments")
        await self.db.refresh(row)
        return DepartmentResponse.model_validate(row)

    async def delete_department(self, row_id: int) -> None:
        tenant_id = self._tenant_id()
        await self._delete_if_unreferenced(Department, row_id, "Department", [
            ("branches", select(func.count()).select_from(Branch).where(Branch.dept_id == row_id, Branch.institution_id == tenant_id)),
            ("faculty records", select(func.count()).select_from(Faculty).where(Faculty.dept_id == row_id, Faculty.institution_id == tenant_id)),
            ("course records", select(func.count()).select_from(Subject).where(Subject.dept_id == row_id, Subject.institution_id == tenant_id)),
            ("venue records", select(func.count()).select_from(Room).where(Room.dept_id == row_id, Room.institution_id == tenant_id)),
        ])

    async def list_branches(self) -> List[BranchResponse]:
        return [BranchResponse.model_validate(row) for row in await self._list(Branch)]

    async def create_branch(self, payload: BranchCreate) -> BranchResponse:
        tenant_id = self._tenant_id()
        dept = (await self.db.execute(select(Department).where(Department.id == payload.dept_id, Department.institution_id == tenant_id))).scalar_one_or_none()
        if dept is None:
            raise ResourceNotFoundException("Department", payload.dept_id)
        duplicate = await self.db.execute(select(Branch.id).where(Branch.institution_id == tenant_id, func.upper(Branch.code) == payload.code.upper()))
        if duplicate.scalar_one_or_none() is not None:
            raise ConflictException(f"Branch code '{payload.code}' is already in use.")
        data = payload.model_dump()
        data["institution_id"] = tenant_id
        row = Branch(**data)
        self.db.add(row)
        await self._commit("branches")
        await self.db.refresh(row)
        return BranchResponse.model_validate(row)

    async def update_branch(self, row_id: int, payload: BranchUpdate) -> BranchResponse:
        tenant_id = self._tenant_id()
        row = await self._get(Branch, row_id, "Branch")
        changes = payload.model_dump(exclude_unset=True)
        if changes.get("dept_id") is not None:
            dept = (await self.db.execute(select(Department).where(Department.id == changes["dept_id"], Department.institution_id == tenant_id))).scalar_one_or_none()
            if dept is None:
                raise ResourceNotFoundException("Department", changes["dept_id"])
        code = changes.get("code", row.code)
        duplicate = await self.db.execute(select(Branch.id).where(Branch.institution_id == tenant_id, func.upper(Branch.code) == code.upper(), Branch.id != row_id))
        if duplicate.scalar_one_or_none() is not None:
            raise ConflictException(f"Branch code '{code}' is already in use.")
        for key, value in changes.items():
            setattr(row, key, value)
        await self._commit("branches", extra_caches=("sections",))
        await self.db.refresh(row)
        return BranchResponse.model_validate(row)

    async def delete_branch(self, row_id: int) -> None:
        tenant_id = self._tenant_id()
        await self._delete_if_unreferenced(Branch, row_id, "Branch", [
            ("student sections", select(func.count()).select_from(Section).where(Section.branch_id == row_id, Section.institution_id == tenant_id)),
        ])

    async def list_academic_years(self) -> List[AcademicYearResponse]:
        return [AcademicYearResponse.model_validate(row) for row in await self._list(AcademicYear)]

    async def create_academic_year(self, payload: AcademicYearCreate) -> AcademicYearResponse:
        tenant_id = self._tenant_id()
        await self._ensure_academic_year_unique(payload.year, payload.semester)
        data = payload.model_dump()
        data["institution_id"] = tenant_id
        row = AcademicYear(**data)
        if row.is_current:
            await self._clear_current_academic_year()
        self.db.add(row)
        await self._commit("academic_years")
        await self.db.refresh(row)
        return AcademicYearResponse.model_validate(row)

    async def update_academic_year(self, row_id: int, payload: AcademicYearUpdate) -> AcademicYearResponse:
        row = await self._get(AcademicYear, row_id, "Academic year")
        changes = payload.model_dump(exclude_unset=True)
        await self._ensure_academic_year_unique(changes.get("year", row.year), changes.get("semester", row.semester), except_id=row_id)
        merged_start = changes.get("start_date", row.start_date)
        merged_end = changes.get("end_date", row.end_date)
        if merged_start and merged_end and merged_end < merged_start:
            raise ConflictException("Academic year end date must be on or after the start date.")
        if changes.get("is_current") is True:
            await self._clear_current_academic_year(except_id=row_id)
        for key, value in changes.items():
            setattr(row, key, value)
        await self._commit("academic_years")
        await self.db.refresh(row)
        return AcademicYearResponse.model_validate(row)

    async def _ensure_academic_year_unique(self, year: int, semester: int, except_id: int = -1) -> None:
        tenant_id = self._tenant_id()
        result = await self.db.execute(select(AcademicYear.id).where(
            AcademicYear.institution_id == tenant_id,
            AcademicYear.year == year,
            AcademicYear.semester == semester,
            AcademicYear.id != except_id,
        ))
        if result.scalar_one_or_none() is not None:
            raise ConflictException(f"Academic year {year}, semester {semester} already exists.")

    async def _clear_current_academic_year(self, except_id: int = -1) -> None:
        tenant_id = self._tenant_id()
        result = await self.db.execute(
            select(AcademicYear).where(
                AcademicYear.institution_id == tenant_id,
                AcademicYear.is_current.is_(True),
                AcademicYear.id != except_id,
            ).order_by(AcademicYear.id.asc()).with_for_update()
        )
        for row in result.scalars().all():
            row.is_current = False
        await self.db.flush()

    async def delete_academic_year(self, row_id: int) -> None:
        tenant_id = self._tenant_id()
        row = await self._get(AcademicYear, row_id, "Academic year")
        if row.is_current:
            raise ConflictException("Set another academic year as current before deleting this one.")
        await self._delete_if_unreferenced(AcademicYear, row_id, "Academic year", [
            ("student sections", select(func.count()).select_from(Section).where(Section.academic_year_id == row_id, Section.institution_id == tenant_id)),
            ("timetable versions", select(func.count()).select_from(TimetableVersion).where(TimetableVersion.academic_year_id == row_id, TimetableVersion.institution_id == tenant_id)),
            ("calendar shifts", select(func.count()).select_from(CalendarShift).where(CalendarShift.academic_year_id == row_id, CalendarShift.institution_id == tenant_id)),
            ("period configurations", select(func.count()).select_from(InstitutionPeriodConfig).where(InstitutionPeriodConfig.academic_year_id == row_id, InstitutionPeriodConfig.institution_id == tenant_id)),
            ("time slots", select(func.count()).select_from(TimeSlot).where(TimeSlot.academic_year_id == row_id, TimeSlot.institution_id == tenant_id)),
        ])

    async def list_combined_cohorts(self) -> List[CombinedCohortResponse]:
        return [CombinedCohortResponse.model_validate(row) for row in await self._list(CombinedCohort)]

    async def _validate_cohort(self, values: Dict[str, Any], row_id: int | None = None) -> Dict[str, Any]:
        tenant_id = self._tenant_id()
        primary = None
        if values.get("primary_section_id") is not None:
            primary = (await self.db.execute(select(Section).where(Section.id == values["primary_section_id"], Section.institution_id == tenant_id))).scalar_one_or_none()
            if primary is None:
                raise ResourceNotFoundException("Primary section", values["primary_section_id"])
        else:
            result = await self.db.execute(
                select(Section).where(
                    Section.institution_id == tenant_id,
                    Section.name == values["primary_section_name"],
                ).with_for_update()
            )
            primary_matches = result.scalars().all()
            if len(primary_matches) > 1:
                raise ConflictException(
                    f"Primary section name '{values['primary_section_name']}' is ambiguous. "
                    "Choose a section name that identifies one section uniquely."
                )
            primary = primary_matches[0] if primary_matches else None
        if primary is not None:
            values["primary_section_id"] = primary.id
            values["primary_section_name"] = primary.name

        member_names = [values["primary_section_name"], *values.get("secondary_section_names", [])]
        if len(member_names) < 2:
            raise ConflictException("A combined cohort requires a primary section and at least one secondary section.")
        if len(member_names) != len(set(member_names)):
            raise ConflictException("A section cannot appear more than once in the same combined cohort.")
        known_result = await self.db.execute(select(Section.name).where(Section.institution_id == tenant_id, Section.name.in_(member_names)))
        resolved_names = known_result.scalars().all()
        known_names = set(resolved_names)
        missing = sorted(set(member_names) - known_names)
        if missing:
            raise ConflictException(f"Combined cohort references unknown section(s): {', '.join(missing)}.")
        ambiguous = sorted(name for name in set(member_names) if resolved_names.count(name) > 1)
        if ambiguous:
            raise ConflictException(
                f"Combined cohort section name(s) are ambiguous: {', '.join(ambiguous)}. "
                "Rename the sections so each member can be identified uniquely."
            )

        subject = (await self.db.execute(select(Subject).where(Subject.institution_id == tenant_id, func.upper(Subject.code) == values["subject_code"].upper()))).scalar_one_or_none()
        if subject is None:
            raise ConflictException(f"Course '{values['subject_code']}' does not exist in the curriculum catalog.")
        values["subject_code"] = subject.code
        values["subject_name"] = subject.full_name
        members = (await self.db.execute(select(Section).where(Section.institution_id == tenant_id, Section.name.in_(member_names)).order_by(Section.id.asc()).with_for_update())).scalars().all()
        if values.get("is_active", True) and any(not section.is_active for section in members):
            raise ConflictException("Combined cohort members must all be active sections.")
        enrollment = sum(section.strength for section in members)
        if values["room_capacity_needed"] < enrollment:
            raise ConflictException(f"Cohort capacity must cover all {enrollment} enrolled students.")
        if len({section.academic_year_id for section in members}) != 1:
            raise ConflictException("Combined cohort members must share an academic period.")

        room_id = values.get("designated_room_id")
        if room_id is None and values.get("designated_room_code"):
            room = (await self.db.execute(select(Room).where(Room.institution_id == tenant_id, func.upper(Room.code) == values["designated_room_code"].upper()))).scalar_one_or_none()
            if room is None:
                raise ConflictException("The designated venue code does not exist.")
            room_id = room.id
            values["designated_room_id"] = room_id
        if room_id is not None:
            room = (await self.db.execute(select(Room).where(Room.id == room_id, Room.institution_id == tenant_id))).scalar_one_or_none()
            if room is None:
                raise ResourceNotFoundException("Designated room", room_id)
            if not room.is_available:
                raise ConflictException(f"Designated room {room.code} is unavailable.")
            if room.capacity < values["room_capacity_needed"]:
                raise ConflictException(f"Designated room {room.code} capacity ({room.capacity}) is below the cohort requirement ({values['room_capacity_needed']}).")
            values["designated_room_code"] = room.code

        if values.get("is_active", True):
            candidates = await self.db.execute(select(CombinedCohort).where(CombinedCohort.institution_id == tenant_id, CombinedCohort.is_active.is_(True)))
            member_set = set(member_names)
            for candidate in candidates.scalars().all():
                if candidate.id == row_id or not candidate.is_active or candidate.subject_code.upper() != values["subject_code"].upper():
                    continue
                raw_sec_names = getattr(candidate, "secondary_section_names", None)
                sec_names: list[Any] = list(raw_sec_names) if isinstance(raw_sec_names, list) else []
                candidate_members = {candidate.primary_section_name, *sec_names}
                overlap = member_set & candidate_members
                if overlap:
                    raise ConflictException(f"Active combined cohort {candidate.code} already groups {', '.join(sorted(overlap))} for {values['subject_code']}.")
        return values

    async def create_combined_cohort(self, payload: CombinedCohortCreate) -> CombinedCohortResponse:
        values = await self._validate_cohort(payload.model_dump())
        values["institution_id"] = self._tenant_id()
        row = CombinedCohort(**values)
        self.db.add(row)
        await self._commit("combined_cohorts")
        await self.db.refresh(row)
        return CombinedCohortResponse.model_validate(row)

    async def update_combined_cohort(self, row_id: int, payload: CombinedCohortUpdate) -> CombinedCohortResponse:
        row = await self._get(CombinedCohort, row_id, "Combined cohort")
        values = {key: value for key, value in row.__dict__.items() if not key.startswith("_")}
        patch = payload.model_dump(exclude_unset=True)
        if "designated_room_id" in patch and patch["designated_room_id"] is None and "designated_room_code" not in patch:
            values["designated_room_code"] = None
        if "designated_room_code" in patch and "designated_room_id" not in patch:
            values["designated_room_id"] = None
        if "primary_section_name" in patch and "primary_section_id" not in patch:
            values["primary_section_id"] = None
        values.update(patch)
        values = await self._validate_cohort(values, row_id=row_id)
        for key in CombinedCohortCreate.model_fields:
            setattr(row, key, values[key])
        await self._commit("combined_cohorts")
        await self.db.refresh(row)
        return CombinedCohortResponse.model_validate(row)

    async def delete_combined_cohort(self, row_id: int) -> None:
        row = await self._get(CombinedCohort, row_id, "Combined cohort")
        await self.db.delete(row)
        await self._commit("combined_cohorts")

    async def list_slot_locks(self) -> List[InstitutionalSlotLockResponse]:
        return [InstitutionalSlotLockResponse.model_validate(row) for row in await self._list(InstitutionalSlotLock)]

    async def create_slot_lock(self, payload: InstitutionalSlotLockCreate) -> InstitutionalSlotLockResponse:
        values = payload.model_dump()
        values["lock_type"] = str(values["lock_type"]).strip().upper()
        values["day"] = str(values["day"]).strip().upper()
        values["institution_id"] = self._tenant_id()
        self._validate_slot_lock_policy(values)
        await self._ensure_unique_slot_lock(values)
        row = InstitutionalSlotLock(**values)
        self.db.add(row)
        await self._commit("institutional_slot_locks")
        await self.db.refresh(row)
        return InstitutionalSlotLockResponse.model_validate(row)

    async def update_slot_lock(self, row_id: int, payload: InstitutionalSlotLockUpdate) -> InstitutionalSlotLockResponse:
        row = await self._get(InstitutionalSlotLock, row_id, "Institutional slot lock")
        values = {key: getattr(row, key) for key in InstitutionalSlotLockCreate.model_fields}
        values.update(payload.model_dump(exclude_unset=True))
        values["lock_type"] = str(values["lock_type"]).strip().upper()
        values["day"] = str(values["day"]).strip().upper()
        original_type = str(row.lock_type).strip().upper()
        if original_type in self.HARD_SLOT_LOCK_TYPES and any(values[key] != (str(getattr(row, key)).strip().upper() if key in ("lock_type", "day") else getattr(row, key)) for key in ("lock_type", "day", "period", "target_year_level", "is_active")):
            raise ConflictException("Protected institutional rule coordinates, scope and active state cannot be changed; only its description is editable.")
        if original_type in self.HARD_SLOT_LOCK_TYPES and values["lock_type"] != original_type:
            raise ConflictException(f"The {original_type.replace('_', ' ')} institutional lock cannot be reclassified.")
        self._validate_slot_lock_policy(values)
        await self._ensure_unique_slot_lock(values, except_id=row_id)
        for key, value in values.items():
            setattr(row, key, value)
        await self._commit("institutional_slot_locks")
        await self.db.refresh(row)
        return InstitutionalSlotLockResponse.model_validate(row)

    @classmethod
    def _validate_slot_lock_policy(cls, values: Dict[str, Any]) -> None:
        lock_type = str(values["lock_type"]).strip().upper()
        day = str(values["day"]).strip().upper()
        period = values["period"]
        year = values.get("target_year_level")
        if lock_type in cls.HARD_SLOT_LOCK_TYPES and not values.get("is_active", True):
            raise ConflictException(f"The {lock_type.replace('_', ' ')} institutional lock is a protected hard constraint and cannot be deactivated.")
        if lock_type == "MINORS_HONORS" and (day not in {"WED", "THU"} or period not in {7, 8}):
            raise ConflictException("Minors/Honors locks are protected to Wednesday and Thursday periods 7-8.")
        if lock_type == "COUNSELLING" and (day != "WED" or period != 5 or year is not None):
            raise ConflictException("Student Mentoring & Counselling is a universal Wednesday period 5 lock.")
        if lock_type == "LIBRARY" and (day != "WED" or period not in {3, 4, 5} or year != 2):
            raise ConflictException("The second-year Library lock must be Wednesday period 3, 4, or 5.")
        if lock_type in {"SELF_LEARNING", "SL_EL"} and (
            year != 4 or day not in {"MON", "TUE", "WED", "THU", "FRI", "SAT"} or period not in {1, 2}
        ):
            raise ConflictException(
                "Fourth-year Self-Learning / Experiential Learning is protected to periods 1-2 Monday-Saturday."
            )

    async def _ensure_unique_slot_lock(self, values: Dict[str, Any], except_id: int = -1) -> None:
        tenant_id = self._tenant_id()
        statement = select(InstitutionalSlotLock.id).where(
            InstitutionalSlotLock.institution_id == tenant_id,
            func.upper(InstitutionalSlotLock.lock_type) == str(values["lock_type"]).strip().upper(),
            func.upper(InstitutionalSlotLock.day) == str(values["day"]).strip().upper(),
            InstitutionalSlotLock.period == values["period"],
            InstitutionalSlotLock.target_year_level == values["target_year_level"],
            InstitutionalSlotLock.id != except_id,
        )
        if (await self.db.execute(statement)).scalar_one_or_none() is not None:
            raise ConflictException("An institutional lock with the same type, day, period, and year scope already exists.")

    async def delete_slot_lock(self, row_id: int) -> None:
        row = await self._get(InstitutionalSlotLock, row_id, "Institutional slot lock")
        if str(row.lock_type).strip().upper() in self.HARD_SLOT_LOCK_TYPES:
            raise ConflictException(f"The {str(row.lock_type).replace('_', ' ')} institutional lock is a protected hard constraint and cannot be deleted.")
        await self.db.delete(row)
        await self._commit("institutional_slot_locks")

    async def list_time_slots(self, academic_year_id: int | None = None, shift_code: str | None = None) -> List[TimeSlotResponse]:
        tenant_id = self._tenant_id()
        stmt = select(TimeSlot).where(
            TimeSlot.institution_id == tenant_id,
        )
        if academic_year_id is not None:
            stmt = stmt.where(TimeSlot.academic_year_id == academic_year_id)
        if shift_code:
            stmt = stmt.where(TimeSlot.shift_code == shift_code.strip().upper())
        rows = (await self.db.execute(stmt.order_by(TimeSlot.academic_year_id, TimeSlot.shift_code, TimeSlot.day, TimeSlot.period, TimeSlot.id.asc()))).scalars().all()
        return [TimeSlotResponse.model_validate(row) for row in rows]

    async def export_master_data(self) -> Dict[str, List[Dict[str, Any]]]:
        tenant_id = self._tenant_id()
        models = {
            "departments": Department,
            "branches": Branch,
            "academic_years": AcademicYear,
            "faculty": Faculty,
            "rooms": Room,
            "subjects": Subject,
            "sections": Section,
            "section_subjects": SectionSubject,
            "combined_cohorts": CombinedCohort,
            "institutional_slot_locks": InstitutionalSlotLock,
            "time_slots": TimeSlot,
        }
        export: Dict[str, List[Dict[str, Any]]] = {}
        for key, model in models.items():
            stmt = select(model).order_by(model.id.asc())
            if hasattr(model, "institution_id"):
                stmt = stmt.where(model.institution_id == tenant_id)
            result = await self.db.execute(stmt)
            export[key] = [
                {column.name: getattr(row, column.name) for column in model.__table__.columns}
                for row in result.scalars().all()
            ]
        return export

    async def _validate_time_slot(self, values: Dict[str, Any], row_id: int | None = None) -> Dict[str, Any]:
        tenant_id = self._tenant_id()
        values["shift_code"] = str(values.get("shift_code") or "REGULAR").strip().upper()
        if values.get("academic_year_id") is not None:
            year = await self.db.scalar(select(AcademicYear.id).where(
                AcademicYear.id == values["academic_year_id"],
                AcademicYear.institution_id == tenant_id,
            ))
            if year is None:
                raise ConflictException("Academic year does not belong to the authenticated institution.")
        scope_conditions = [TimeSlot.shift_code == values["shift_code"]]
        if values.get("academic_year_id") is None:
            scope_conditions.append(TimeSlot.academic_year_id.is_(None))
        else:
            scope_conditions.append(TimeSlot.academic_year_id == values["academic_year_id"])
        start = values.get("start_time")
        end = values.get("end_time")
        if start is None or end is None or end <= start:
            raise ConflictException("Time slot end must be later than its start.")
        period = values.get("period")
        if period in (None, 0) and (not values.get("is_blocked") or not values.get("slot_label")):
            raise ConflictException("Break rows (period 0 or no period) require a label and must be marked blocked.")
        coordinate_span = int(values.get("coordinate_span", 1) or 1)
        if not 1 <= coordinate_span <= 16:
            raise ConflictException("Coordinate span must be between 1 and 16.")
        if values.get("is_blocked") and coordinate_span != 1:
            raise ConflictException("Coordinate spans apply only to teaching intervals.")
        if period not in (None, 0):
            duplicate = await self.db.execute(select(TimeSlot.id).where(
                TimeSlot.institution_id == tenant_id,
                *scope_conditions,
                TimeSlot.day == values["day"], TimeSlot.period == period, TimeSlot.id != (row_id or -1)
            ))
            if duplicate.scalar_one_or_none() is not None:
                raise ConflictException(f"A time slot already exists for {values['day']} period {period}.")
        elif period == 0:
            duplicate = await self.db.execute(select(TimeSlot.id).where(
                TimeSlot.institution_id == tenant_id,
                *scope_conditions,
                TimeSlot.day == values["day"], TimeSlot.period == 0, TimeSlot.id != (row_id or -1)
            ))
            if duplicate.scalar_one_or_none() is not None:
                raise ConflictException(f"A blocked interval row already exists for {values['day']}.")
        else:
            duplicate_break = await self.db.execute(select(TimeSlot.id).where(
                TimeSlot.institution_id == tenant_id,
                *scope_conditions,
                TimeSlot.day == values["day"], TimeSlot.period.is_(None),
                TimeSlot.slot_label == values.get("slot_label"), TimeSlot.id != (row_id or -1)
            ))
            if duplicate_break.scalar_one_or_none() is not None:
                raise ConflictException(f"A {values.get('slot_label') or 'break'} row already exists for {values['day']}.")
        neighboring_slots = (await self.db.execute(select(TimeSlot).where(
            TimeSlot.institution_id == tenant_id,
            *scope_conditions,
            TimeSlot.day == values["day"], TimeSlot.id != (row_id or -1)
        ))).scalars().all()
        for neighbor in neighboring_slots:
            if start < neighbor.end_time and end > neighbor.start_time:
                raise ConflictException(f"Time interval overlaps {neighbor.slot_label or f'period {neighbor.period}'} on {values['day']}.")
        return values

    async def _lock_time_slot_write_scopes(
        self,
        scopes: List[tuple[int | None, str | None]],
    ) -> None:
        """Serialize all time-slot writers before their duplicate/overlap reads.

        Updates may move a row between scopes. Lock both the old and new scope
        in a stable order so inserts or other updates cannot race the checks and
        concurrent scope moves cannot acquire the same locks in opposite order.
        """
        normalized = {
            (year_id, str(shift_code or "REGULAR").strip().upper())
            for year_id, shift_code in scopes
        }
        for year_id, shift_code in sorted(
            normalized,
            key=lambda scope: (-1 if scope[0] is None else scope[0], scope[1]),
        ):
            await lock_period_config_scope(
                self.db, self._tenant_id(), year_id, shift_code,
            )

    async def create_time_slot(self, payload: TimeSlotCreate) -> TimeSlotResponse:
        await self._lock_time_slot_write_scopes([
            (payload.academic_year_id, payload.shift_code),
        ])
        values = await self._validate_time_slot(payload.model_dump())
        values["institution_id"] = self._tenant_id()
        row = TimeSlot(**values)
        self.db.add(row)
        await self._commit("time_slots")
        await self.db.refresh(row)
        return TimeSlotResponse.model_validate(row)

    async def update_time_slot(self, row_id: int, payload: TimeSlotUpdate) -> TimeSlotResponse:
        tenant_id = self._tenant_id()
        row = (await self.db.execute(select(TimeSlot).where(
            TimeSlot.id == row_id,
            TimeSlot.institution_id == tenant_id,
        ).with_for_update())).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Time slot", row_id)
        values = {
            key: getattr(row, key, None if key == "academic_year_id" else "REGULAR" if key == "shift_code" else None)
            for key in TimeSlotCreate.model_fields
        }
        values.update(payload.model_dump(exclude_unset=True))
        new_scope_year_id = (
            payload.academic_year_id
            if "academic_year_id" in payload.model_fields_set
            else row.academic_year_id
        )
        new_scope_shift_code = (
            payload.shift_code
            if "shift_code" in payload.model_fields_set
            else row.shift_code
        )
        await self._lock_time_slot_write_scopes([
            (row.academic_year_id, row.shift_code),
            (new_scope_year_id, new_scope_shift_code),
        ])
        timetable_count = (await self.db.execute(select(func.count()).select_from(TimetableEntry).where(
            TimetableEntry.institution_id == tenant_id, TimetableEntry.time_slot_id == row_id,
        ))).scalar() or 0
        schedule_changed = any(
            values[key] != getattr(row, key, None if key == "academic_year_id" else "REGULAR" if key == "shift_code" else None)
            for key in ("academic_year_id", "shift_code", "day", "period", "start_time", "end_time", "coordinate_span", "is_blocked")
        )
        if timetable_count and schedule_changed:
            raise ConflictException(f"Time slot is used by {timetable_count} timetable entr{'y' if timetable_count == 1 else 'ies'}; schedule it for a later version before changing its day, time, period, or availability.")
        values = await self._validate_time_slot(values, row_id=row_id)
        for key, value in values.items():
            setattr(row, key, value)
        await self._commit("time_slots")
        await self.db.refresh(row)
        return TimeSlotResponse.model_validate(row)

    async def delete_time_slot(self, row_id: int) -> None:
        tenant_id = self._tenant_id()
        row = (await self.db.execute(select(TimeSlot).where(
            TimeSlot.id == row_id,
            TimeSlot.institution_id == tenant_id,
        ).with_for_update())).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Time slot", row_id)
        # Deletion is also a calendar write. Share the same scope lock as
        # create/update so it cannot race a concurrent break-overlap check or
        # another writer changing this calendar scope.
        await self._lock_time_slot_write_scopes([
            (row.academic_year_id, row.shift_code),
        ])
        timetable_count = (await self.db.execute(select(func.count()).select_from(TimetableEntry).where(
            TimetableEntry.institution_id == tenant_id, TimetableEntry.time_slot_id == row_id,
        ))).scalar() or 0
        lock_count = (await self.db.execute(select(func.count()).select_from(InstitutionalSlotLock).where(
            InstitutionalSlotLock.institution_id == tenant_id,
            InstitutionalSlotLock.day == row.day, InstitutionalSlotLock.period == row.period
        ))).scalar() or 0
        if timetable_count or lock_count:
            raise ConflictException(f"Time slot cannot be deleted while referenced by {timetable_count} timetable entries and {lock_count} institutional locks.")
        await self.db.delete(row)
        await self._commit("time_slots")
