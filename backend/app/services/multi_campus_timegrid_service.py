"""Phase 3 service: Multi-campus hierarchy, dynamic TimeGrid presets, shifts, baskets & sub-batches."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictException, ResourceNotFoundException
from app.models.academic_year import AcademicYear
from app.models.campus import (
    AcademicRegulation,
    Building,
    CalendarShift,
    Campus,
    Program,
    RoomProfile,
    SectionProfile,
    SubjectProfile,
)
from app.models.department import Department
from app.models.institution import Institution
from app.models.institution_config import (
    ElectiveBasket,
    ElectiveBasketSubject,
    InstitutionPeriodConfig,
    SectionBatch,
)
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.schemas.multi_campus import (
    AcademicRegulationCreate,
    BreakWindowInput,
    BuildingCreate,
    CalendarShiftCreate,
    CampusCreate,
    ElectiveBasketCreate,
    PeriodConfigResponse,
    PeriodConfigSlotInput,
    ProgramCreate,
    RoomProfileUpsert,
    SectionBatchCreate,
    SectionProfileUpsert,
    SubjectProfileUpsert,
    TimeGridPresetRequest,
)


def _add_minutes(start_t: time, minutes: int) -> time:
    base = datetime(2000, 1, 1, start_t.hour, start_t.minute, 0) + timedelta(minutes=minutes)
    if base.day > 1:
        raise ConflictException("Generated schedule extends past 23:59.")
    return base.time()


def _encode_block_reason(interval_type: str, block_reason: Optional[str]) -> Optional[str]:
    clean_reason = (block_reason or "").strip()
    if interval_type == "TEACHING_PERIOD" and not clean_reason:
        return None
    if clean_reason.upper().startswith(f"{interval_type}:"):
        return clean_reason[:50]
    return (f"{interval_type}:{clean_reason}" if clean_reason else interval_type)[:50]


def _decode_interval_and_reason(raw_reason: Optional[str], is_blocked: bool) -> tuple[str, Optional[str]]:
    if not raw_reason:
        return ("INSTITUTIONAL_BREAK" if is_blocked else "TEACHING_PERIOD"), None
    if ":" in raw_reason:
        prefix, rest = raw_reason.split(":", 1)
        if prefix in {"TEACHING_PERIOD", "INSTITUTIONAL_BREAK", "MEAL_INTERVAL", "PRAYER_INTERVAL", "ASSEMBLY_INTERVAL"}:
            return prefix, (rest or None)
    if raw_reason in {"TEACHING_PERIOD", "INSTITUTIONAL_BREAK", "MEAL_INTERVAL", "PRAYER_INTERVAL", "ASSEMBLY_INTERVAL"}:
        return raw_reason, None
    return ("INSTITUTIONAL_BREAK" if is_blocked else "TEACHING_PERIOD"), raw_reason


_PRESET_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "INDIAN_AICTE_6X8": {
        "working_days": ["MON", "TUE", "WED", "THU", "FRI", "SAT"],
        "daily_periods": 8,
        "period_duration_minutes": 50,
        "morning_start": time(8, 15),
        "breaks": [
            BreakWindowInput(label="TEA BREAK", interval_type="INSTITUTIONAL_BREAK", after_period=2, duration_minutes=15),
            BreakWindowInput(label="LUNCH", interval_type="MEAL_INTERVAL", after_period=5, duration_minutes=60),
        ],
    },
    "INTERNATIONAL_5X7_MWF": {
        "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
        "daily_periods": 7,
        "period_duration_minutes": 55,
        "morning_start": time(9, 0),
        "breaks": [
            BreakWindowInput(label="LUNCH BREAK", interval_type="MEAL_INTERVAL", after_period=4, duration_minutes=50),
        ],
    },
    "MIDDLE_EAST_SUN_THU": {
        "working_days": ["SUN", "MON", "TUE", "WED", "THU"],
        "daily_periods": 7,
        "period_duration_minutes": 50,
        "morning_start": time(8, 0),
        "breaks": [
            BreakWindowInput(label="DHUHR PRAYER", interval_type="PRAYER_INTERVAL", after_period=4, duration_minutes=45),
        ],
    },
    "DUAL_SHIFT_MORNING_EVENING": {
        "working_days": ["MON", "TUE", "WED", "THU", "FRI", "SAT"],
        "daily_periods": 12,
        "period_duration_minutes": 50,
        "morning_start": time(8, 0),
        "breaks": [
            BreakWindowInput(label="SHORT BREAK", interval_type="INSTITUTIONAL_BREAK", after_period=3, duration_minutes=15),
            BreakWindowInput(label="SHIFT GAP", interval_type="MEAL_INTERVAL", after_period=6, duration_minutes=45),
            BreakWindowInput(label="EVENING BREAK", interval_type="INSTITUTIONAL_BREAK", after_period=9, duration_minutes=15),
        ],
    },
}


class MultiCampusTimeGridService:
    """Tenant-scoped CRUD and dynamic TimeGrid compiler service."""

    def __init__(self, db: AsyncSession, institution_id: Optional[int] = None):
        self.db = db
        self.institution_id = institution_id or db.info.get("institution_id")
        if type(self.institution_id) is not int or self.institution_id < 1:
            raise ConflictException("Authenticated institution context is required.")

    # ------------------------------------------------------------------
    # Campuses & Buildings
    # ------------------------------------------------------------------
    async def list_campuses(self) -> List[Campus]:
        stmt = select(Campus).where(Campus.institution_id == self.institution_id).order_by(Campus.id.asc())
        return list((await self.db.execute(stmt)).scalars().all())

    async def create_campus(self, payload: CampusCreate) -> Campus:
        dup = (await self.db.execute(select(Campus.id).where(
            Campus.institution_id == self.institution_id,
            Campus.code == payload.code,
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Campus code '{payload.code}' already exists in this institution.")
        row = Campus(institution_id=self.institution_id, **payload.model_dump())
        self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def update_campus(self, campus_id: int, payload: CampusCreate) -> Campus:
        row = (await self.db.execute(select(Campus).where(
            Campus.id == campus_id, Campus.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Campus", campus_id)
        if payload.code != row.code:
            dup = (await self.db.execute(select(Campus.id).where(
                Campus.institution_id == self.institution_id,
                Campus.code == payload.code,
                Campus.id != campus_id,
            ))).scalar_one_or_none()
            if dup is not None:
                raise ConflictException(f"Campus code '{payload.code}' already exists in this institution.")
        for k, v in payload.model_dump().items():
            setattr(row, k, v)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def delete_campus(self, campus_id: int) -> None:
        row = (await self.db.execute(select(Campus).where(
            Campus.id == campus_id, Campus.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Campus", campus_id)
        has_buildings = (await self.db.execute(select(func.count(Building.id)).where(
            Building.institution_id == self.institution_id,
            Building.campus_id == campus_id,
        ))).scalar() or 0
        if has_buildings:
            raise ConflictException(
                f"Cannot delete campus '{row.code}' while {has_buildings} building(s) still belong to it."
            )
        await self.db.delete(row)
        await self.db.commit()

    async def list_buildings(self, campus_id: Optional[int] = None) -> List[Building]:
        stmt = select(Building).where(Building.institution_id == self.institution_id)
        if campus_id is not None:
            stmt = stmt.where(Building.campus_id == campus_id)
        return list((await self.db.execute(stmt.order_by(Building.id.asc()))).scalars().all())

    async def create_building(self, payload: BuildingCreate) -> Building:
        campus = (await self.db.execute(select(Campus.id).where(
            Campus.id == payload.campus_id, Campus.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if campus is None:
            raise ConflictException(f"Campus #{payload.campus_id} does not exist in this institution.")
        dup = (await self.db.execute(select(Building.id).where(
            Building.institution_id == self.institution_id,
            Building.code == payload.code,
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Building code '{payload.code}' already exists in this institution.")
        row = Building(institution_id=self.institution_id, **payload.model_dump())
        self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def update_building(self, building_id: int, payload: BuildingCreate) -> Building:
        row = (await self.db.execute(select(Building).where(
            Building.id == building_id, Building.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Building", building_id)
        campus = (await self.db.execute(select(Campus.id).where(
            Campus.id == payload.campus_id, Campus.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if campus is None:
            raise ConflictException(f"Campus #{payload.campus_id} does not exist in this institution.")
        if payload.code != row.code:
            dup = (await self.db.execute(select(Building.id).where(
                Building.institution_id == self.institution_id,
                Building.code == payload.code,
                Building.id != building_id,
            ))).scalar_one_or_none()
            if dup is not None:
                raise ConflictException(f"Building code '{payload.code}' already exists in this institution.")
        for k, v in payload.model_dump().items():
            setattr(row, k, v)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def delete_building(self, building_id: int) -> None:
        row = (await self.db.execute(select(Building).where(
            Building.id == building_id, Building.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Building", building_id)
        linked_rooms = (await self.db.execute(select(func.count(RoomProfile.id)).where(
            RoomProfile.institution_id == self.institution_id,
            RoomProfile.building_id == building_id,
        ))).scalar() or 0
        if linked_rooms:
            raise ConflictException(
                f"Cannot delete building '{row.code}' while {linked_rooms} room profile(s) still reference it."
            )
        await self.db.delete(row)
        await self.db.commit()

    # ------------------------------------------------------------------
    # Programs & Academic Regulations
    # ------------------------------------------------------------------
    async def list_programs(self) -> List[Program]:
        return list((await self.db.execute(select(Program).where(
            Program.institution_id == self.institution_id
        ).order_by(Program.id.asc()))).scalars().all())

    async def create_program(self, payload: ProgramCreate) -> Program:
        if payload.dept_id is not None:
            dept = (await self.db.execute(select(Department.id).where(
                Department.id == payload.dept_id, Department.institution_id == self.institution_id
            ))).scalar_one_or_none()
            if dept is None:
                raise ConflictException(f"Department #{payload.dept_id} does not exist in this institution.")
        dup = (await self.db.execute(select(Program.id).where(
            Program.institution_id == self.institution_id, Program.code == payload.code
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Program code '{payload.code}' already exists in this institution.")
        row = Program(institution_id=self.institution_id, **payload.model_dump())
        self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def update_program(self, program_id: int, payload: ProgramCreate) -> Program:
        row = (await self.db.execute(select(Program).where(
            Program.id == program_id, Program.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Program", program_id)
        if payload.dept_id is not None:
            dept = (await self.db.execute(select(Department.id).where(
                Department.id == payload.dept_id, Department.institution_id == self.institution_id
            ))).scalar_one_or_none()
            if dept is None:
                raise ConflictException(f"Department #{payload.dept_id} does not exist in this institution.")
        if payload.code != row.code:
            dup = (await self.db.execute(select(Program.id).where(
                Program.institution_id == self.institution_id, Program.code == payload.code, Program.id != program_id
            ))).scalar_one_or_none()
            if dup is not None:
                raise ConflictException(f"Program code '{payload.code}' already exists in this institution.")
        for k, v in payload.model_dump().items():
            setattr(row, k, v)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def delete_program(self, program_id: int) -> None:
        row = (await self.db.execute(select(Program).where(
            Program.id == program_id, Program.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Program", program_id)
        await self.db.delete(row)
        await self.db.commit()

    async def list_regulations(self) -> List[AcademicRegulation]:
        return list((await self.db.execute(select(AcademicRegulation).where(
            AcademicRegulation.institution_id == self.institution_id
        ).order_by(AcademicRegulation.id.asc()))).scalars().all())

    async def create_regulation(self, payload: AcademicRegulationCreate) -> AcademicRegulation:
        if payload.program_id is not None:
            prog = (await self.db.execute(select(Program.id).where(
                Program.id == payload.program_id, Program.institution_id == self.institution_id
            ))).scalar_one_or_none()
            if prog is None:
                raise ConflictException(f"Program #{payload.program_id} does not exist in this institution.")
        dup = (await self.db.execute(select(AcademicRegulation.id).where(
            AcademicRegulation.institution_id == self.institution_id, AcademicRegulation.code == payload.code
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Regulation code '{payload.code}' already exists in this institution.")
        row = AcademicRegulation(institution_id=self.institution_id, **payload.model_dump())
        self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def update_regulation(self, regulation_id: int, payload: AcademicRegulationCreate) -> AcademicRegulation:
        row = (await self.db.execute(select(AcademicRegulation).where(
            AcademicRegulation.id == regulation_id, AcademicRegulation.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Academic regulation", regulation_id)
        if payload.program_id is not None:
            prog = (await self.db.execute(select(Program.id).where(
                Program.id == payload.program_id, Program.institution_id == self.institution_id
            ))).scalar_one_or_none()
            if prog is None:
                raise ConflictException(f"Program #{payload.program_id} does not exist in this institution.")
        if payload.code != row.code:
            dup = (await self.db.execute(select(AcademicRegulation.id).where(
                AcademicRegulation.institution_id == self.institution_id,
                AcademicRegulation.code == payload.code,
                AcademicRegulation.id != regulation_id,
            ))).scalar_one_or_none()
            if dup is not None:
                raise ConflictException(f"Regulation code '{payload.code}' already exists in this institution.")
        for k, v in payload.model_dump().items():
            setattr(row, k, v)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def delete_regulation(self, regulation_id: int) -> None:
        row = (await self.db.execute(select(AcademicRegulation).where(
            AcademicRegulation.id == regulation_id, AcademicRegulation.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Academic regulation", regulation_id)
        await self.db.delete(row)
        await self.db.commit()

    # ------------------------------------------------------------------
    # Calendar Shifts & Dynamic Period Configs
    # ------------------------------------------------------------------
    async def list_shifts(self) -> List[CalendarShift]:
        return list((await self.db.execute(select(CalendarShift).where(
            CalendarShift.institution_id == self.institution_id
        ).order_by(CalendarShift.id.asc()))).scalars().all())

    async def create_shift(self, payload: CalendarShiftCreate) -> CalendarShift:
        dup = (await self.db.execute(select(CalendarShift.id).where(
            CalendarShift.institution_id == self.institution_id, CalendarShift.code == payload.code
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Shift code '{payload.code}' already exists in this institution.")
        row = CalendarShift(institution_id=self.institution_id, **payload.model_dump())
        self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def delete_shift(self, shift_code: str) -> None:
        norm_code = shift_code.strip().upper()
        if norm_code == "REGULAR":
            raise ConflictException("The default REGULAR calendar shift cannot be deleted.")
        row = (await self.db.execute(select(CalendarShift).where(
            CalendarShift.institution_id == self.institution_id,
            CalendarShift.code == norm_code,
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Calendar shift", norm_code)
        if row.is_default:
            raise ConflictException(f"Shift '{norm_code}' is marked default and cannot be deleted.")
        assigned_sections = (await self.db.execute(select(func.count(SectionProfile.id)).where(
            SectionProfile.institution_id == self.institution_id,
            SectionProfile.shift_code == norm_code,
        ))).scalar() or 0
        if assigned_sections:
            raise ConflictException(
                f"Cannot delete shift '{norm_code}' while {assigned_sections} section profile(s) use it."
            )
        await self.db.execute(delete(InstitutionPeriodConfig).where(
            InstitutionPeriodConfig.institution_id == self.institution_id,
            InstitutionPeriodConfig.shift_id == norm_code,
        ))
        await self.db.delete(row)
        await self.db.commit()

    async def list_period_configs(self, shift_id: Optional[str] = None) -> List[PeriodConfigResponse]:
        stmt = select(InstitutionPeriodConfig).where(InstitutionPeriodConfig.institution_id == self.institution_id)
        if shift_id:
            stmt = stmt.where(InstitutionPeriodConfig.shift_id == shift_id.strip().upper())
        rows = (await self.db.execute(
            stmt.order_by(InstitutionPeriodConfig.shift_id.asc(), InstitutionPeriodConfig.day.asc(), InstitutionPeriodConfig.period.asc(), InstitutionPeriodConfig.start_time.asc())
        )).scalars().all()
        out: List[PeriodConfigResponse] = []
        for row in rows:
            itype, clean_reason = _decode_interval_and_reason(row.block_reason, bool(row.is_blocked))
            out.append(PeriodConfigResponse(
                id=row.id,
                shift_id=row.shift_id,
                day=row.day,
                period=row.period,
                slot_label=row.slot_label,
                start_time=row.start_time,
                end_time=row.end_time,
                duration_minutes=row.duration_minutes,
                is_blocked=bool(row.is_blocked),
                block_reason=clean_reason,
                interval_type=itype,
            ))
        return out

    async def upsert_period_slot(self, payload: PeriodConfigSlotInput) -> PeriodConfigResponse:
        # Check clock collisions on the same (shift_id, day)
        neighbors = (await self.db.execute(select(InstitutionPeriodConfig).where(
            InstitutionPeriodConfig.institution_id == self.institution_id,
            InstitutionPeriodConfig.shift_id == payload.shift_id,
            InstitutionPeriodConfig.day == payload.day,
        ))).scalars().all()

        existing = next((n for n in neighbors if n.period == payload.period), None)
        for neighbor in neighbors:
            if existing is not None and neighbor.id == existing.id:
                continue
            if payload.start_time < neighbor.end_time and payload.end_time > neighbor.start_time:
                raise ConflictException(
                    f"Period interval overlaps existing slot '{neighbor.slot_label or neighbor.period}' on {payload.day} ({payload.shift_id})."
                )

        start_min = payload.start_time.hour * 60 + payload.start_time.minute
        end_min = payload.end_time.hour * 60 + payload.end_time.minute
        duration = end_min - start_min
        encoded_reason = _encode_block_reason(payload.interval_type, payload.block_reason)

        if existing is not None:
            existing.slot_label = payload.slot_label
            existing.start_time = payload.start_time
            existing.end_time = payload.end_time
            existing.duration_minutes = duration
            existing.is_blocked = payload.is_blocked
            existing.block_reason = encoded_reason
            row = existing
        else:
            row = InstitutionPeriodConfig(
                institution_id=self.institution_id,
                shift_id=payload.shift_id,
                day=payload.day,
                period=payload.period,
                slot_label=payload.slot_label,
                start_time=payload.start_time,
                end_time=payload.end_time,
                duration_minutes=duration,
                is_blocked=payload.is_blocked,
                block_reason=encoded_reason,
            )
            self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        itype, clean_reason = _decode_interval_and_reason(row.block_reason, bool(row.is_blocked))
        return PeriodConfigResponse(
            id=row.id,
            shift_id=row.shift_id,
            day=row.day,
            period=row.period,
            slot_label=row.slot_label,
            start_time=row.start_time,
            end_time=row.end_time,
            duration_minutes=row.duration_minutes,
            is_blocked=bool(row.is_blocked),
            block_reason=clean_reason,
            interval_type=itype,
        )

    async def generate_timegrid_from_preset(self, payload: TimeGridPresetRequest) -> Dict[str, Any]:
        """Generate an entire institution shift TimeGrid atomically from a preset or custom parameters."""
        defaults = _PRESET_DEFAULTS.get(payload.preset_key, _PRESET_DEFAULTS["INDIAN_AICTE_6X8"])
        shift_code = (
            payload.shift_code
            if "shift_code" in payload.model_fields_set
            else ("EVENING" if payload.preset_key == "DUAL_SHIFT_MORNING_EVENING" else payload.shift_code)
        )
        working_days = payload.working_days or list(defaults["working_days"])
        daily_periods = int(payload.daily_periods or defaults["daily_periods"])
        period_dur = int(payload.period_duration_minutes or defaults["period_duration_minutes"])
        morning_start = payload.morning_start or defaults["morning_start"]
        breaks = payload.breaks if payload.breaks is not None else list(defaults["breaks"])
        per_day_caps = {k.strip().upper(): v for k, v in (payload.per_day_period_caps or {}).items()}

        if payload.replace_existing_shift:
            await self.db.execute(delete(InstitutionPeriodConfig).where(
                InstitutionPeriodConfig.institution_id == self.institution_id,
                InstitutionPeriodConfig.shift_id == shift_code,
            ))

        # Ensure shift record exists
        shift_row = (await self.db.execute(select(CalendarShift).where(
            CalendarShift.institution_id == self.institution_id,
            CalendarShift.code == shift_code,
        ))).scalar_one_or_none()

        created_rows: List[InstitutionPeriodConfig] = []
        latest_end: time = morning_start
        break_neg_period = 0  # unique negative periods for multiple blocked breaks under uq_period_config(inst, shift, day, period)

        for day in working_days:
            cap = max(1, min(daily_periods, int(per_day_caps.get(day, daily_periods))))
            cursor = morning_start
            neg_idx = -1
            for p_num in range(1, cap + 1):
                end_t = _add_minutes(cursor, period_dur)
                created_rows.append(InstitutionPeriodConfig(
                    institution_id=self.institution_id,
                    shift_id=shift_code,
                    day=day,
                    period=p_num,
                    slot_label=f"P{p_num}",
                    start_time=cursor,
                    end_time=end_t,
                    duration_minutes=period_dur,
                    is_blocked=False,
                    block_reason="TEACHING_PERIOD",
                ))
                cursor = end_t
                if cursor > latest_end:
                    latest_end = cursor

                for brk in breaks:
                    if brk.days is not None and day not in brk.days:
                        continue
                    if brk.after_period == p_num:
                        brk_end = _add_minutes(cursor, brk.duration_minutes)
                        created_rows.append(InstitutionPeriodConfig(
                            institution_id=self.institution_id,
                            shift_id=shift_code,
                            day=day,
                            period=neg_idx,
                            slot_label=brk.label,
                            start_time=cursor,
                            end_time=brk_end,
                            duration_minutes=brk.duration_minutes,
                            is_blocked=True,
                            block_reason=_encode_block_reason(brk.interval_type, brk.label),
                        ))
                        neg_idx -= 1
                        cursor = brk_end
                        if cursor > latest_end:
                            latest_end = cursor
            break_neg_period = min(break_neg_period, neg_idx)

        self.db.add_all(created_rows)
        if shift_row is None:
            self.db.add(CalendarShift(
                institution_id=self.institution_id,
                code=shift_code,
                name=f"{shift_code.title()} Shift",
                start_time=morning_start,
                end_time=latest_end,
                is_default=(shift_code == "REGULAR"),
                is_active=True,
            ))
        else:
            shift_row.start_time = morning_start
            shift_row.end_time = latest_end

        inst = (await self.db.execute(select(Institution).where(Institution.id == self.institution_id))).scalar_one_or_none()
        if inst is not None and shift_code in {"REGULAR", "MORNING"}:
            inst.working_days = working_days
            inst.daily_periods = daily_periods
            inst.period_duration_minutes = period_dur
            inst.morning_start = morning_start

        synced_legacy_slots = 0
        if payload.sync_legacy_time_slots and shift_code == "REGULAR":
            existing_slots = (await self.db.execute(select(TimeSlot).where(
                TimeSlot.institution_id == self.institution_id
            ))).scalars().all()
            if not existing_slots:
                for row in created_rows:
                    self.db.add(TimeSlot(
                        institution_id=self.institution_id,
                        day=row.day,
                        period=(row.period if row.period > 0 else None),
                        slot_label=row.slot_label,
                        start_time=row.start_time,
                        end_time=row.end_time,
                        is_blocked=row.is_blocked,
                    ))
                    synced_legacy_slots += 1

        await self.db.commit()
        return {
            "status": "GENERATED",
            "preset_key": payload.preset_key,
            "shift_code": shift_code,
            "working_days": working_days,
            "daily_periods": daily_periods,
            "slots_created": len(created_rows),
            "created_period_configs": len(created_rows),
            "synced_legacy_slots": synced_legacy_slots,
            "teaching_slots_created": sum(1 for r in created_rows if not r.is_blocked),
            "blocked_intervals_created": sum(1 for r in created_rows if r.is_blocked),
        }

    # ------------------------------------------------------------------
    # Elective Baskets & Lab Sub-Batches
    # ------------------------------------------------------------------
    async def list_elective_baskets(self) -> List[Dict[str, Any]]:
        baskets = (await self.db.execute(select(ElectiveBasket).where(
            ElectiveBasket.institution_id == self.institution_id
        ).order_by(ElectiveBasket.id.asc()))).scalars().all()
        if not baskets:
            return []
        basket_ids = [b.id for b in baskets]
        subs = (await self.db.execute(select(ElectiveBasketSubject).where(
            ElectiveBasketSubject.institution_id == self.institution_id,
            ElectiveBasketSubject.basket_id.in_(basket_ids),
        ))).scalars().all()
        sub_map: Dict[int, List[int]] = {}
        for item in subs:
            sub_map.setdefault(item.basket_id, []).append(item.subject_id)
        return [
            {
                "id": b.id,
                "academic_year_id": b.academic_year_id,
                "code": b.code,
                "name": b.name,
                "year_level": b.year_level,
                "slots_per_week": b.slots_per_week,
                "subject_ids": sub_map.get(b.id, []),
                "is_active": b.is_active,
            }
            for b in baskets
        ]

    async def create_elective_basket(self, payload: ElectiveBasketCreate) -> Dict[str, Any]:
        ay = (await self.db.execute(select(AcademicYear.id).where(
            AcademicYear.id == payload.academic_year_id,
            AcademicYear.institution_id == self.institution_id,
        ))).scalar_one_or_none()
        if ay is None:
            raise ConflictException(f"Academic year #{payload.academic_year_id} does not exist in this institution.")
        if payload.subject_ids:
            found_ids = set((await self.db.execute(select(Subject.id).where(
                Subject.institution_id == self.institution_id,
                Subject.id.in_(payload.subject_ids),
            ))).scalars().all())
            missing = set(payload.subject_ids) - found_ids
            if missing:
                raise ConflictException(f"Subject IDs not found in institution: {sorted(missing)}")
        dup = (await self.db.execute(select(ElectiveBasket.id).where(
            ElectiveBasket.institution_id == self.institution_id,
            ElectiveBasket.academic_year_id == payload.academic_year_id,
            ElectiveBasket.code == payload.code,
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Elective basket '{payload.code}' already exists for this academic period.")

        basket = ElectiveBasket(
            institution_id=self.institution_id,
            academic_year_id=payload.academic_year_id,
            code=payload.code,
            name=payload.name,
            year_level=payload.year_level,
            slots_per_week=payload.slots_per_week,
            is_active=payload.is_active,
        )
        self.db.add(basket)
        await self.db.flush()
        for sid in dict.fromkeys(payload.subject_ids):
            self.db.add(ElectiveBasketSubject(
                institution_id=self.institution_id,
                basket_id=basket.id,
                subject_id=sid,
            ))
        await self.db.commit()
        await self.db.refresh(basket)
        return {
            "id": basket.id,
            "academic_year_id": basket.academic_year_id,
            "code": basket.code,
            "name": basket.name,
            "year_level": basket.year_level,
            "slots_per_week": basket.slots_per_week,
            "subject_ids": list(dict.fromkeys(payload.subject_ids)),
            "is_active": basket.is_active,
        }

    async def delete_elective_basket(self, basket_id: int) -> None:
        row = (await self.db.execute(select(ElectiveBasket).where(
            ElectiveBasket.id == basket_id, ElectiveBasket.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Elective basket", basket_id)
        await self.db.delete(row)
        await self.db.commit()

    async def list_section_batches(self, section_id: Optional[int] = None) -> List[SectionBatch]:
        stmt = select(SectionBatch).where(SectionBatch.institution_id == self.institution_id)
        if section_id is not None:
            stmt = stmt.where(SectionBatch.section_id == section_id)
        return list((await self.db.execute(stmt.order_by(SectionBatch.id.asc()))).scalars().all())

    async def create_section_batch(self, payload: SectionBatchCreate) -> SectionBatch:
        sec = (await self.db.execute(select(Section).where(
            Section.id == payload.section_id, Section.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if sec is None:
            raise ConflictException(f"Section #{payload.section_id} does not exist in this institution.")
        dup = (await self.db.execute(select(SectionBatch.id).where(
            SectionBatch.institution_id == self.institution_id,
            SectionBatch.section_id == payload.section_id,
            SectionBatch.batch_name == payload.batch_name,
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Batch '{payload.batch_name}' already exists for section #{payload.section_id}.")
        row = SectionBatch(institution_id=self.institution_id, **payload.model_dump())
        self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def delete_section_batch(self, batch_id: int) -> None:
        row = (await self.db.execute(select(SectionBatch).where(
            SectionBatch.id == batch_id, SectionBatch.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Section batch", batch_id)
        await self.db.delete(row)
        await self.db.commit()

    # ------------------------------------------------------------------
    # Companion Entity Capability & Hierarchy Profiles
    # ------------------------------------------------------------------
    async def upsert_room_profile(self, payload: RoomProfileUpsert) -> Dict[str, Any]:
        room = (await self.db.execute(select(Room.id).where(
            Room.id == payload.room_id, Room.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if room is None:
            raise ConflictException(f"Room #{payload.room_id} does not exist in this institution.")
        if payload.campus_id is not None:
            c = (await self.db.execute(select(Campus.id).where(
                Campus.id == payload.campus_id, Campus.institution_id == self.institution_id
            ))).scalar_one_or_none()
            if c is None:
                raise ConflictException(f"Campus #{payload.campus_id} does not exist in this institution.")
        if payload.building_id is not None:
            b = (await self.db.execute(select(Building.id).where(
                Building.id == payload.building_id, Building.institution_id == self.institution_id
            ))).scalar_one_or_none()
            if b is None:
                raise ConflictException(f"Building #{payload.building_id} does not exist in this institution.")
        prof = (await self.db.execute(select(RoomProfile).where(
            RoomProfile.institution_id == self.institution_id, RoomProfile.room_id == payload.room_id
        ))).scalar_one_or_none()
        if prof is None:
            prof = RoomProfile(institution_id=self.institution_id, **payload.model_dump())
            self.db.add(prof)
        else:
            for k, v in payload.model_dump().items():
                setattr(prof, k, v)
        await self.db.commit()
        await self.db.refresh(prof)
        return {
            "id": prof.id,
            "room_id": prof.room_id,
            "campus_id": prof.campus_id,
            "building_id": prof.building_id,
            "equipment_tags": prof.equipment_tags or [],
            "is_ada_accessible": prof.is_ada_accessible,
            "allowed_shift_codes": prof.allowed_shift_codes,
        }

    async def upsert_section_profile(self, payload: SectionProfileUpsert) -> Dict[str, Any]:
        sec = (await self.db.execute(select(Section.id).where(
            Section.id == payload.section_id, Section.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if sec is None:
            raise ConflictException(f"Section #{payload.section_id} does not exist in this institution.")
        if payload.campus_id is not None:
            if (await self.db.execute(select(Campus.id).where(
                Campus.id == payload.campus_id, Campus.institution_id == self.institution_id
            ))).scalar_one_or_none() is None:
                raise ConflictException(f"Campus #{payload.campus_id} does not exist in this institution.")
        if payload.program_id is not None:
            if (await self.db.execute(select(Program.id).where(
                Program.id == payload.program_id, Program.institution_id == self.institution_id
            ))).scalar_one_or_none() is None:
                raise ConflictException(f"Program #{payload.program_id} does not exist in this institution.")
        if payload.regulation_id is not None:
            if (await self.db.execute(select(AcademicRegulation.id).where(
                AcademicRegulation.id == payload.regulation_id, AcademicRegulation.institution_id == self.institution_id
            ))).scalar_one_or_none() is None:
                raise ConflictException(f"Academic regulation #{payload.regulation_id} does not exist in this institution.")

        prof = (await self.db.execute(select(SectionProfile).where(
            SectionProfile.institution_id == self.institution_id, SectionProfile.section_id == payload.section_id
        ))).scalar_one_or_none()
        if prof is None:
            prof = SectionProfile(institution_id=self.institution_id, **payload.model_dump())
            self.db.add(prof)
        else:
            for k, v in payload.model_dump().items():
                setattr(prof, k, v)
        await self.db.commit()
        await self.db.refresh(prof)
        return {
            "id": prof.id,
            "section_id": prof.section_id,
            "campus_id": prof.campus_id,
            "program_id": prof.program_id,
            "regulation_id": prof.regulation_id,
            "shift_code": prof.shift_code,
        }

    async def list_room_profiles(self) -> List[Dict[str, Any]]:
        rows = (await self.db.execute(select(RoomProfile).where(
            RoomProfile.institution_id == self.institution_id
        ).order_by(RoomProfile.id.asc()))).scalars().all()
        return [
            {
                "id": p.id,
                "room_id": p.room_id,
                "campus_id": p.campus_id,
                "building_id": p.building_id,
                "equipment_tags": p.equipment_tags or [],
                "is_ada_accessible": p.is_ada_accessible,
                "allowed_shift_codes": p.allowed_shift_codes,
            }
            for p in rows
        ]

    async def get_room_profile(self, room_id: int) -> Dict[str, Any]:
        p = (await self.db.execute(select(RoomProfile).where(
            RoomProfile.institution_id == self.institution_id, RoomProfile.room_id == room_id
        ))).scalar_one_or_none()
        if p is None:
            raise ResourceNotFoundException("Room profile", room_id)
        return {
            "id": p.id,
            "room_id": p.room_id,
            "campus_id": p.campus_id,
            "building_id": p.building_id,
            "equipment_tags": p.equipment_tags or [],
            "is_ada_accessible": p.is_ada_accessible,
            "allowed_shift_codes": p.allowed_shift_codes,
        }

    async def list_section_profiles(self) -> List[Dict[str, Any]]:
        rows = (await self.db.execute(select(SectionProfile).where(
            SectionProfile.institution_id == self.institution_id
        ).order_by(SectionProfile.id.asc()))).scalars().all()
        return [
            {
                "id": p.id,
                "section_id": p.section_id,
                "campus_id": p.campus_id,
                "program_id": p.program_id,
                "regulation_id": p.regulation_id,
                "shift_code": p.shift_code,
            }
            for p in rows
        ]

    async def get_section_profile(self, section_id: int) -> Dict[str, Any]:
        p = (await self.db.execute(select(SectionProfile).where(
            SectionProfile.institution_id == self.institution_id, SectionProfile.section_id == section_id
        ))).scalar_one_or_none()
        if p is None:
            raise ResourceNotFoundException("Section profile", section_id)
        return {
            "id": p.id,
            "section_id": p.section_id,
            "campus_id": p.campus_id,
            "program_id": p.program_id,
            "regulation_id": p.regulation_id,
            "shift_code": p.shift_code,
        }

    async def list_subject_profiles(self) -> List[Dict[str, Any]]:
        rows = (await self.db.execute(select(SubjectProfile).where(
            SubjectProfile.institution_id == self.institution_id
        ).order_by(SubjectProfile.id.asc()))).scalars().all()
        return [
            {
                "id": p.id,
                "subject_id": p.subject_id,
                "delivery_modality": p.delivery_modality,
                "required_equipment_tags": p.required_equipment_tags or [],
                "lab_batch_required": p.lab_batch_required,
            }
            for p in rows
        ]

    async def get_subject_profile(self, subject_id: int) -> Dict[str, Any]:
        p = (await self.db.execute(select(SubjectProfile).where(
            SubjectProfile.institution_id == self.institution_id, SubjectProfile.subject_id == subject_id
        ))).scalar_one_or_none()
        if p is None:
            raise ResourceNotFoundException("Subject profile", subject_id)
        return {
            "id": p.id,
            "subject_id": p.subject_id,
            "delivery_modality": p.delivery_modality,
            "required_equipment_tags": p.required_equipment_tags or [],
            "lab_batch_required": p.lab_batch_required,
        }

    async def upsert_subject_profile(self, payload: SubjectProfileUpsert) -> Dict[str, Any]:
        sub = (await self.db.execute(select(Subject.id).where(
            Subject.id == payload.subject_id, Subject.institution_id == self.institution_id
        ))).scalar_one_or_none()
        if sub is None:
            raise ConflictException(f"Subject #{payload.subject_id} does not exist in this institution.")
        prof = (await self.db.execute(select(SubjectProfile).where(
            SubjectProfile.institution_id == self.institution_id, SubjectProfile.subject_id == payload.subject_id
        ))).scalar_one_or_none()
        if prof is None:
            prof = SubjectProfile(institution_id=self.institution_id, **payload.model_dump())
            self.db.add(prof)
        else:
            for k, v in payload.model_dump().items():
                setattr(prof, k, v)
        await self.db.commit()
        await self.db.refresh(prof)
        return {
            "id": prof.id,
            "subject_id": prof.subject_id,
            "delivery_modality": prof.delivery_modality,
            "required_equipment_tags": prof.required_equipment_tags or [],
            "lab_batch_required": prof.lab_batch_required,
        }
