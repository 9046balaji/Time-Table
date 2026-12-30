"""Phase 3 service: Multi-campus hierarchy, dynamic TimeGrid presets, shifts, baskets & sub-batches."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any, Dict, List, Optional

from sqlalchemy import and_, delete, func, or_, select, update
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
from app.services.period_config_scope_lock import lock_period_config_scope
from app.schemas.multi_campus import (
    ALL_WEEKDAYS,
    AcademicRegulationCreate,
    BreakWindowInput,
    BuildingCreate,
    CalendarShiftCreate,
    CalendarShiftUpdate,
    CampusCreate,
    ElectiveBasketCreate,
    ElectiveBasketUpdate,
    PeriodConfigCalendarReplace,
    PeriodConfigResponse,
    PeriodConfigSlotInput,
    ProgramCreate,
    RoomProfileUpsert,
    SectionBatchCreate,
    SectionBatchUpdate,
    SectionProfileUpsert,
    SubjectProfileUpsert,
    TimeGridPresetRequest,
)


def _add_minutes(start_t: time, minutes: int) -> time:
    base = datetime(2000, 1, 1, start_t.hour, start_t.minute, 0) + timedelta(minutes=minutes)
    if base.day > 1:
        raise ConflictException("Generated schedule extends past 23:59.")
    return base.time()


def _validate_generated_calendar(
    *,
    working_days: List[str],
    daily_periods: int,
    per_day_period_caps: Dict[str, int],
    breaks: List[BreakWindowInput],
) -> None:
    """Reject preset combinations that would silently omit configured breaks or caps."""
    allowed_days = set(working_days)
    for day, cap in per_day_period_caps.items():
        if day not in allowed_days:
            raise ConflictException(f"Per-day period cap for {day} requires that day to be a working day.")
        if cap < 1 or cap > daily_periods:
            raise ConflictException(
                f"Per-day period cap for {day} must be between 1 and daily_periods ({daily_periods})."
            )

    for item in breaks:
        days = set(item.days) if item.days is not None else allowed_days
        if not days:
            raise ConflictException(f"Break '{item.label}' must apply to at least one working day.")
        not_working = days - allowed_days
        if not_working:
            raise ConflictException(
                f"Break '{item.label}' includes non-working day(s): {', '.join(sorted(not_working))}."
            )
        for day in days:
            cap = per_day_period_caps.get(day, daily_periods)
            if item.after_period > cap:
                raise ConflictException(
                    f"Break '{item.label}' is after period {item.after_period}, but {day} has only {cap} teaching periods."
                )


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
        if prefix in {"TEACHING_PERIOD", "TRANSITION", "INSTITUTIONAL_BREAK", "MEAL_INTERVAL", "PRAYER_INTERVAL", "ASSEMBLY_INTERVAL"}:
            return prefix, (rest or None)
    if raw_reason in {"TEACHING_PERIOD", "TRANSITION", "INSTITUTIONAL_BREAK", "MEAL_INTERVAL", "PRAYER_INTERVAL", "ASSEMBLY_INTERVAL"}:
        return raw_reason, None
    return ("INSTITUTIONAL_BREAK" if is_blocked else "TEACHING_PERIOD"), raw_reason


def _validate_calendar_expectations_match_rows(
    rows: List[Any],
    expected_working_days: Optional[List[str]],
    expected_periods_by_day: Optional[Dict[str, List[int]]],
) -> None:
    """Reject a scope manifest that disagrees with its submitted teaching rows."""
    if expected_working_days is None and expected_periods_by_day is None:
        return
    teaching_rows = [row for row in rows if not bool(row.is_blocked) and int(row.period) > 0]
    actual_periods: Dict[str, List[int]] = {}
    for row in teaching_rows:
        day = str(row.day or "").strip().upper()
        actual_periods.setdefault(day, []).append(int(row.period))
    actual_days = sorted(actual_periods, key=ALL_WEEKDAYS.index)
    actual_periods = {day: sorted(actual_periods[day]) for day in actual_days}
    if actual_days != expected_working_days or actual_periods != expected_periods_by_day:
        raise ConflictException(
            "Calendar expectation manifest must exactly match submitted teaching weekdays and period coordinates."
        )


_PRESET_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "INDIAN_AICTE_6X8": {
        "label": "Indian University AICTE (MON–SAT × 8 Periods)",
        "working_days": ["MON", "TUE", "WED", "THU", "FRI", "SAT"],
        "daily_periods": 8,
        "period_duration_minutes": 50,
        "morning_start": time(8, 15),
        "shift_codes": ["REGULAR"],
        "breaks": [
            BreakWindowInput(label="TEA BREAK", interval_type="INSTITUTIONAL_BREAK", after_period=2, duration_minutes=15),
            BreakWindowInput(label="LUNCH", interval_type="MEAL_INTERVAL", after_period=5, duration_minutes=60),
        ],
    },
    "INTERNATIONAL_5X7_MWF": {
        "label": "NEP / International (MON–FRI × 7 Periods)",
        "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
        "daily_periods": 7,
        "period_duration_minutes": 55,
        "morning_start": time(9, 0),
        "shift_codes": ["REGULAR"],
        "breaks": [
            BreakWindowInput(label="LUNCH BREAK", interval_type="MEAL_INTERVAL", after_period=4, duration_minutes=50),
        ],
    },
    "MIDDLE_EAST_SUN_THU": {
        "label": "Gulf Sun–Thu (SUN–THU × 7 Periods + Prayer)",
        "working_days": ["SUN", "MON", "TUE", "WED", "THU"],
        "daily_periods": 7,
        "period_duration_minutes": 50,
        "morning_start": time(8, 0),
        "shift_codes": ["REGULAR"],
        "breaks": [
            BreakWindowInput(label="DHUHR PRAYER", interval_type="PRAYER_INTERVAL", after_period=4, duration_minutes=45),
        ],
    },
    "DUAL_SHIFT_MORNING_EVENING": {
        "label": "Extended / Dual-Shift (MON–SAT × 12 Periods)",
        "working_days": ["MON", "TUE", "WED", "THU", "FRI", "SAT"],
        "daily_periods": 12,
        "period_duration_minutes": 50,
        "morning_start": time(8, 0),
        "shift_codes": ["REGULAR", "EVENING"],
        "breaks": [
            BreakWindowInput(label="SHORT BREAK", interval_type="INSTITUTIONAL_BREAK", after_period=3, duration_minutes=15),
            BreakWindowInput(label="SHIFT GAP", interval_type="MEAL_INTERVAL", after_period=6, duration_minutes=45),
            BreakWindowInput(label="EVENING BREAK", interval_type="INSTITUTIONAL_BREAK", after_period=9, duration_minutes=15),
        ],
    },
    "CUSTOM": {
        "label": "Custom Institution Calendar (Up to 7×16)",
        "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
        "daily_periods": 7,
        "period_duration_minutes": 50,
        "morning_start": time(9, 0),
        "shift_codes": ["REGULAR"],
        "breaks": [
            BreakWindowInput(
                label="LUNCH",
                interval_type="MEAL_INTERVAL",
                after_period=4,
                duration_minutes=45,
            ),
        ],
    },
}

_PRESET_ALIASES: Dict[str, str] = {
    "NEP_5X7": "INTERNATIONAL_5X7_MWF",
    "GULF_SUN_THU_PRAYER": "MIDDLE_EAST_SUN_THU",
}


def resolve_preset_defaults(preset_key: str) -> Dict[str, Any]:
    canonical = _PRESET_ALIASES.get(preset_key, preset_key)
    if canonical in _PRESET_DEFAULTS:
        return _PRESET_DEFAULTS[canonical]
    raise ValueError(f"Unsupported time-grid preset key: {preset_key!r}")


def get_preset_catalog() -> List[Dict[str, Any]]:
    catalog: List[Dict[str, Any]] = []
    for key in ("INTERNATIONAL_5X7_MWF", "MIDDLE_EAST_SUN_THU", "INDIAN_AICTE_6X8", "DUAL_SHIFT_MORNING_EVENING", "CUSTOM"):
        meta = resolve_preset_defaults(key)
        catalog.append({
            "key": key,
            "label": meta["label"],
            "working_days": list(meta["working_days"]),
            "daily_periods": int(meta["daily_periods"]),
            "period_duration_minutes": int(meta["period_duration_minutes"]),
            "morning_start": meta["morning_start"].strftime("%H:%M"),
            "shift_codes": list(meta.get("shift_codes") or ["REGULAR"]),
            "breaks": [b.model_dump() for b in meta["breaks"]],
        })
    return catalog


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
    async def _validate_academic_year(self, academic_year_id: Optional[int]) -> None:
        if academic_year_id is None:
            return
        found = (await self.db.execute(select(AcademicYear.id).where(
            AcademicYear.id == academic_year_id,
            AcademicYear.institution_id == self.institution_id,
        ))).scalar_one_or_none()
        if found is None:
            raise ConflictException(f"Academic year #{academic_year_id} does not exist in this institution.")

    async def list_shifts(self, academic_year_id: Optional[int] = None) -> List[CalendarShift]:
        stmt = select(CalendarShift).where(CalendarShift.institution_id == self.institution_id)
        if academic_year_id is None:
            rows = (await self.db.execute(stmt.order_by(CalendarShift.academic_year_id, CalendarShift.id))).scalars().all()
            return list(rows)
        await self._validate_academic_year(academic_year_id)
        rows = (await self.db.execute(stmt.where(
            (CalendarShift.academic_year_id == academic_year_id) | CalendarShift.academic_year_id.is_(None)
        ).order_by(CalendarShift.id.asc()))).scalars().all()
        by_code: Dict[str, CalendarShift] = {}
        for row in rows:
            code = str(row.code)
            current = by_code.get(code)
            if current is None or row.academic_year_id == academic_year_id:
                by_code[code] = row
        return list(by_code.values())

    async def create_shift(self, payload: CalendarShiftCreate) -> CalendarShift:
        await self._validate_academic_year(payload.academic_year_id)
        await lock_period_config_scope(
            self.db, self.institution_id, payload.academic_year_id, payload.code,
        )
        dup = (await self.db.execute(select(CalendarShift.id).where(
            CalendarShift.institution_id == self.institution_id,
            CalendarShift.code == payload.code,
            CalendarShift.academic_year_id == payload.academic_year_id,
        ))).scalar_one_or_none()
        if dup is not None:
            raise ConflictException(f"Shift code '{payload.code}' already exists in this calendar scope.")
        row = CalendarShift(institution_id=self.institution_id, **payload.model_dump())
        self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def update_shift(self, shift_id: int, payload: CalendarShiftUpdate) -> CalendarShift:
        row = (await self.db.execute(select(CalendarShift).where(
            CalendarShift.id == shift_id,
            CalendarShift.institution_id == self.institution_id,
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Calendar shift", shift_id)

        # The id lookup identifies the calendar scope. Re-read under the same
        # scope lock used by period-row writers and shift deletion, so metadata
        # updates cannot race an empty-scope calendar create or deletion.
        await lock_period_config_scope(
            self.db, self.institution_id, row.academic_year_id, row.code,
        )
        row = (await self.db.execute(select(CalendarShift).where(
            CalendarShift.id == shift_id,
            CalendarShift.institution_id == self.institution_id,
        ).with_for_update())).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Calendar shift", shift_id)

        changes = payload.model_dump(exclude_unset=True)
        if changes.get("is_default") is True:
            if changes.get("is_active", row.is_active) is not True:
                raise ConflictException("An inactive shift cannot be the default shift.")
            await self.db.execute(update(CalendarShift).where(
                CalendarShift.institution_id == self.institution_id,
                CalendarShift.academic_year_id == row.academic_year_id,
                CalendarShift.id != row.id,
            ).values(is_default=False))
        elif changes.get("is_default") is False and row.is_default:
            raise ConflictException("Assign another shift as default before clearing the current default.")

        if changes.get("is_active") is False:
            if row.is_default:
                raise ConflictException("Assign another shift as default before deactivating this shift.")
            assigned_stmt = select(func.count(SectionProfile.id)).select_from(SectionProfile).join(
                Section,
                (Section.institution_id == SectionProfile.institution_id)
                & (Section.id == SectionProfile.section_id),
            ).where(
                SectionProfile.institution_id == self.institution_id,
                SectionProfile.shift_code == row.code,
            )
            if row.academic_year_id is not None:
                assigned_stmt = assigned_stmt.where(Section.academic_year_id == row.academic_year_id)
            assigned_sections = (await self.db.execute(assigned_stmt)).scalar() or 0
            if assigned_sections:
                raise ConflictException(
                    f"Cannot deactivate shift '{row.code}' while {assigned_sections} section profile(s) use it."
                )
            if row.is_active and not await self._has_other_active_shift_scope(row):
                if await self._room_profiles_reference_shift(row.code):
                    raise ConflictException(
                        f"Cannot deactivate shift '{row.code}' while room profiles allow it; "
                        "update those room profiles or keep an active scope for the shift."
                    )

        for key, value in changes.items():
            setattr(row, key, value)
        await self.db.commit()
        await self.db.refresh(row)
        return row

    async def delete_shift(self, shift_code: str, academic_year_id: Optional[int] = None) -> None:
        norm_code = shift_code.strip().upper()
        await lock_period_config_scope(
            self.db, self.institution_id, academic_year_id, norm_code,
        )
        await self._validate_academic_year(academic_year_id)
        row = (await self.db.execute(select(CalendarShift).where(
            CalendarShift.institution_id == self.institution_id,
            CalendarShift.code == norm_code,
            CalendarShift.academic_year_id == academic_year_id,
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Calendar shift", norm_code)
        if row.is_default:
            raise ConflictException(f"Shift '{norm_code}' is marked default and cannot be deleted.")
        assigned_stmt = select(func.count(SectionProfile.id)).select_from(SectionProfile).join(
            Section,
            (Section.institution_id == SectionProfile.institution_id)
            & (Section.id == SectionProfile.section_id),
        ).where(
            SectionProfile.institution_id == self.institution_id,
            SectionProfile.shift_code == norm_code,
        )
        if academic_year_id is not None:
            assigned_stmt = assigned_stmt.where(Section.academic_year_id == academic_year_id)
        assigned_sections = (await self.db.execute(assigned_stmt)).scalar() or 0
        if assigned_sections:
            raise ConflictException(
                f"Cannot delete shift '{norm_code}' while {assigned_sections} section profile(s) use it."
            )
        if not await self._has_other_active_shift_scope(row):
            if await self._room_profiles_reference_shift(norm_code):
                raise ConflictException(
                    f"Cannot delete shift '{norm_code}' while room profiles allow it; "
                    "update those room profiles or keep an active scope for the shift."
                )
        await self.db.execute(delete(InstitutionPeriodConfig).where(
            InstitutionPeriodConfig.institution_id == self.institution_id,
            InstitutionPeriodConfig.shift_id == norm_code,
            InstitutionPeriodConfig.academic_year_id == academic_year_id,
        ))
        await self.db.delete(row)
        await self.db.commit()

    async def list_period_configs(
        self,
        shift_id: Optional[str] = None,
        academic_year_id: Optional[int] = None,
        *,
        institution_wide_only: bool = False,
    ) -> List[PeriodConfigResponse]:
        stmt = select(InstitutionPeriodConfig).where(InstitutionPeriodConfig.institution_id == self.institution_id)
        await self._validate_academic_year(academic_year_id)
        if academic_year_id is not None:
            stmt = stmt.where(
                (InstitutionPeriodConfig.academic_year_id == academic_year_id)
                | InstitutionPeriodConfig.academic_year_id.is_(None)
            )
        elif institution_wide_only:
            # Explicit blank-year preview/edit scopes must not merge overrides
            # owned by unrelated academic periods. The default remains the
            # legacy unfiltered admin list for callers that need all years.
            stmt = stmt.where(InstitutionPeriodConfig.academic_year_id.is_(None))
        if shift_id:
            stmt = stmt.where(InstitutionPeriodConfig.shift_id == shift_id.strip().upper())
        rows = (await self.db.execute(
            stmt.order_by(InstitutionPeriodConfig.shift_id.asc(), InstitutionPeriodConfig.day.asc(), InstitutionPeriodConfig.period.asc(), InstitutionPeriodConfig.start_time.asc())
        )).scalars().all()
        if academic_year_id is not None:
            # A configured academic-year shift is a complete calendar. Falling
            # back coordinate-by-coordinate would resurrect default weekdays
            # or breaks that the selected year intentionally removed.
            configured_year_shifts = {
                row.shift_id for row in rows if row.academic_year_id == academic_year_id
            }
            rows = [
                row for row in rows
                if row.academic_year_id == academic_year_id
                or row.shift_id not in configured_year_shifts
            ]
        out: List[PeriodConfigResponse] = []
        for row in rows:
            itype, clean_reason = _decode_interval_and_reason(row.block_reason, bool(row.is_blocked))
            out.append(PeriodConfigResponse(
                id=row.id,
                academic_year_id=row.academic_year_id,
                shift_id=row.shift_id,
                day=row.day,
                period=row.period,
                slot_label=row.slot_label,
                start_time=row.start_time,
                end_time=row.end_time,
                duration_minutes=row.duration_minutes,
                coordinate_span=getattr(row, "coordinate_span", 1) or 1,
                is_blocked=bool(row.is_blocked),
                block_reason=clean_reason,
                interval_type=itype,
            ))
        return out

    async def _validate_period_config_shift(
        self,
        *,
        shift_code: str,
        academic_year_id: Optional[int],
    ) -> CalendarShift:
        """Require a selectable active shift before persisting period rows."""
        stmt = select(CalendarShift).where(
            CalendarShift.institution_id == self.institution_id,
            CalendarShift.code == shift_code,
        )
        if academic_year_id is None:
            stmt = stmt.where(CalendarShift.academic_year_id.is_(None))
        else:
            stmt = stmt.where(
                (CalendarShift.academic_year_id == academic_year_id)
                | CalendarShift.academic_year_id.is_(None)
            )
        rows = list((await self.db.execute(stmt)).scalars().all())
        # Match list_shifts(): a year-owned row overrides the inherited
        # institution-wide row, including when the override is inactive.
        shift = next(
            (row for row in rows if row.academic_year_id == academic_year_id),
            None,
        ) if academic_year_id is not None else None
        shift = shift or next((row for row in rows if row.academic_year_id is None), None)
        if shift is None:
            scope = f"academic year #{academic_year_id}" if academic_year_id is not None else "institution-wide"
            raise ConflictException(
                f"Shift '{shift_code}' is not configured for the {scope} calendar. Create the shift before saving period rows."
            )
        if not shift.is_active:
            raise ConflictException(
                f"Shift '{shift_code}' is inactive for this calendar and cannot receive period rows."
            )
        return shift

    async def _lock_shift_code_scopes(
        self,
        scopes: List[tuple[Optional[int], str]],
    ) -> None:
        """Serialize configuration writes with shift activation/deletion in every referenced scope."""
        normalized = {
            (year_id, str(code).strip().upper())
            for year_id, code in scopes
        }
        for year_id, code in sorted(
            normalized,
            key=lambda scope: (-1 if scope[0] is None else scope[0], scope[1]),
        ):
            await lock_period_config_scope(self.db, self.institution_id, year_id, code)

    async def _room_profiles_reference_shift(self, shift_code: str) -> bool:
        """Return whether a tenant room profile currently depends on a shift code."""
        rows = (await self.db.execute(select(RoomProfile.allowed_shift_codes).where(
            RoomProfile.institution_id == self.institution_id,
        ))).scalars().all()
        normalized_code = shift_code.strip().upper()
        return any(
            isinstance(codes, list)
            and normalized_code in {str(code).strip().upper() for code in codes if str(code).strip()}
            for codes in rows
        )

    async def _has_other_active_shift_scope(self, shift: CalendarShift) -> bool:
        other_id = await self.db.scalar(select(CalendarShift.id).where(
            CalendarShift.institution_id == self.institution_id,
            CalendarShift.code == shift.code,
            CalendarShift.is_active.is_(True),
            CalendarShift.id != shift.id,
        ).limit(1))
        return other_id is not None

    async def upsert_period_slot(self, payload: PeriodConfigSlotInput) -> PeriodConfigResponse:
        # Keep this invariant at the persistence boundary as well as in the
        # request schema; internal callers can construct or mutate Pydantic
        # models without going through FastAPI request validation.
        if payload.period <= 0 and (
            not payload.is_blocked or not (payload.slot_label or "").strip()
        ):
            raise ConflictException(
                "Non-teaching calendar intervals require a label and must be marked blocked"
            )
        await self._validate_academic_year(payload.academic_year_id)
        await lock_period_config_scope(
            self.db, self.institution_id, payload.academic_year_id, payload.shift_id,
        )
        shift_row = await self._validate_period_config_shift(
            shift_code=payload.shift_id,
            academic_year_id=payload.academic_year_id,
        )
        # Check clock collisions on the same (shift_id, day)
        neighbors = (await self.db.execute(select(InstitutionPeriodConfig).where(
            InstitutionPeriodConfig.institution_id == self.institution_id,
            InstitutionPeriodConfig.shift_id == payload.shift_id,
            InstitutionPeriodConfig.day == payload.day,
            InstitutionPeriodConfig.academic_year_id == payload.academic_year_id,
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
            existing.shift_profile_id = shift_row.id
            existing.slot_label = payload.slot_label
            existing.start_time = payload.start_time
            existing.end_time = payload.end_time
            existing.duration_minutes = duration
            existing.coordinate_span = payload.coordinate_span
            existing.is_blocked = payload.is_blocked
            existing.block_reason = encoded_reason
            row = existing
        else:
            row = InstitutionPeriodConfig(
                institution_id=self.institution_id,
                academic_year_id=payload.academic_year_id,
                shift_id=payload.shift_id,
                shift_profile_id=shift_row.id,
                day=payload.day,
                period=payload.period,
                slot_label=payload.slot_label,
                start_time=payload.start_time,
                end_time=payload.end_time,
                duration_minutes=duration,
                coordinate_span=payload.coordinate_span,
                is_blocked=payload.is_blocked,
                block_reason=encoded_reason,
            )
            self.db.add(row)
        await self.db.commit()
        await self.db.refresh(row)
        itype, clean_reason = _decode_interval_and_reason(row.block_reason, bool(row.is_blocked))
        return PeriodConfigResponse(
            id=row.id,
            academic_year_id=row.academic_year_id,
            shift_id=row.shift_id,
            day=row.day,
            period=row.period,
            slot_label=row.slot_label,
            start_time=row.start_time,
            end_time=row.end_time,
            duration_minutes=row.duration_minutes,
            coordinate_span=getattr(row, "coordinate_span", 1) or 1,
            is_blocked=bool(row.is_blocked),
            block_reason=clean_reason,
            interval_type=itype,
        )

    async def replace_period_calendar(
        self,
        payload: PeriodConfigCalendarReplace,
    ) -> List[PeriodConfigResponse]:
        """Atomically replace one complete calendar scope without transient gaps."""
        await self._validate_academic_year(payload.academic_year_id)
        await lock_period_config_scope(
            self.db, self.institution_id, payload.academic_year_id, payload.shift_id,
        )
        if payload.create_shift:
            scope_shift_exists = (await self.db.execute(select(CalendarShift.id).where(
                CalendarShift.institution_id == self.institution_id,
                CalendarShift.code == payload.shift_id,
                CalendarShift.academic_year_id == payload.academic_year_id,
            ))).scalar_one_or_none()
            inherited_shift_exists = None
            if payload.academic_year_id is not None:
                inherited_shift_exists = (await self.db.execute(select(CalendarShift.id).where(
                    CalendarShift.institution_id == self.institution_id,
                    CalendarShift.code == payload.shift_id,
                    CalendarShift.academic_year_id.is_(None),
                ))).scalar_one_or_none()
            if scope_shift_exists is not None or inherited_shift_exists is not None:
                raise ConflictException(
                    f"Shift '{payload.shift_id}' already exists in this calendar scope; select it instead of creating a duplicate."
                )
            shift_row = None
        else:
            shift_row = await self._validate_period_config_shift(
                shift_code=payload.shift_id,
                academic_year_id=payload.academic_year_id,
            )

        normalized_rows: List[PeriodConfigSlotInput] = []
        by_coordinate: Dict[tuple[str, int], PeriodConfigSlotInput] = {}
        by_day: Dict[str, List[PeriodConfigSlotInput]] = {}
        for row in payload.rows:
            fields_set = row.model_fields_set
            if "academic_year_id" in fields_set and row.academic_year_id != payload.academic_year_id:
                raise ConflictException("Every calendar row must use the selected academic year.")
            if "shift_id" in fields_set and row.shift_id != payload.shift_id:
                raise ConflictException("Every calendar row must use the selected shift.")
            normalized = PeriodConfigSlotInput.model_validate({
                **row.model_dump(),
                "academic_year_id": payload.academic_year_id,
                "shift_id": payload.shift_id,
            })
            if normalized.is_blocked and not (
                (normalized.slot_label or "").strip()
                or (normalized.block_reason or "").strip()
            ):
                raise ConflictException("Blocked calendar intervals must have a label or reason.")
            coordinate = (normalized.day, normalized.period)
            if coordinate in by_coordinate:
                raise ConflictException(
                    f"Calendar coordinate {normalized.day} P{normalized.period} is duplicated."
                )
            by_coordinate[coordinate] = normalized
            by_day.setdefault(normalized.day, []).append(normalized)
            normalized_rows.append(normalized)

        _validate_calendar_expectations_match_rows(
            normalized_rows,
            payload.expected_working_days,
            payload.expected_periods_by_day,
        )

        for day, day_rows in by_day.items():
            ordered = sorted(day_rows, key=lambda row: (row.start_time, row.end_time, row.period))
            previous: Optional[PeriodConfigSlotInput] = None
            for row in ordered:
                if previous is not None and row.start_time < previous.end_time:
                    raise ConflictException(
                        f"Calendar intervals overlap on {day}: "
                        f"'{previous.slot_label or previous.period}' and '{row.slot_label or row.period}'."
                    )
                previous = row

        existing_rows = list((await self.db.execute(
            select(InstitutionPeriodConfig).where(
                InstitutionPeriodConfig.institution_id == self.institution_id,
                InstitutionPeriodConfig.academic_year_id == payload.academic_year_id,
                InstitutionPeriodConfig.shift_id == payload.shift_id,
            ).order_by(InstitutionPeriodConfig.id.asc()).with_for_update()
        )).scalars().all())
        existing_by_coordinate = {
            (row.day, row.period): row for row in existing_rows
        }
        if len(existing_by_coordinate) != len(existing_rows):
            raise ConflictException(
                "Saved calendar has duplicate day/period rows; resolve the existing records before editing it."
            )

        incoming_teaching = {
            (row.day, row.period): row
            for row in normalized_rows
            if row.period > 0 and not row.is_blocked
        }
        if not incoming_teaching:
            raise ConflictException("A shift calendar must include at least one teaching period.")
        slot_scope = [
            TimeSlot.institution_id == self.institution_id,
            TimeSlot.shift_code == payload.shift_id,
            TimeSlot.period.is_not(None),
            TimeSlot.period > 0,
        ]
        if payload.academic_year_id is not None:
            slot_scope.append(TimeSlot.academic_year_id == payload.academic_year_id)
        saved_slots = (await self.db.execute(
            select(TimeSlot.day, TimeSlot.period, TimeSlot.start_time, TimeSlot.end_time, TimeSlot.coordinate_span)
            .where(*slot_scope)
        )).all()
        for slot in saved_slots:
            configured = incoming_teaching.get((slot.day, slot.period))
            if (
                configured is None
                or configured.start_time != slot.start_time
                or configured.end_time != slot.end_time
                or configured.coordinate_span != slot.coordinate_span
            ):
                raise ConflictException(
                    "Calendar changes cannot remove or change teaching clocks or spans for coordinates "
                    f"already materialized as timetable time slots ({slot.day} P{slot.period}). "
                    "Create a new academic-year or shift calendar to preserve existing version history."
                )

        rows_by_coordinate = {
            coordinate: row for coordinate, row in by_coordinate.items()
        }
        try:
            scope_shift = (await self.db.execute(select(CalendarShift).where(
                CalendarShift.institution_id == self.institution_id,
                CalendarShift.code == payload.shift_id,
                CalendarShift.academic_year_id == payload.academic_year_id,
            ))).scalar_one_or_none()
            if scope_shift is None:
                if shift_row is None:
                    # New shift plus its full period calendar is one
                    # transaction; do not leave a metadata-only shift behind
                    # if row validation or persistence fails.
                    if payload.shift_id == "REGULAR":
                        await self.db.execute(update(CalendarShift).where(
                            CalendarShift.institution_id == self.institution_id,
                            CalendarShift.academic_year_id == payload.academic_year_id,
                        ).values(is_default=False))
                    scope_shift = CalendarShift(
                        institution_id=self.institution_id,
                        academic_year_id=payload.academic_year_id,
                        code=payload.shift_id,
                        name=payload.shift_name or f"{payload.shift_id.title()} Shift",
                        start_time=min(row.start_time for row in normalized_rows),
                        end_time=max(row.end_time for row in normalized_rows),
                        expected_working_days=payload.expected_working_days,
                        expected_periods_by_day=payload.expected_periods_by_day,
                        is_default=(payload.shift_id == "REGULAR"),
                        is_active=True,
                    )
                else:
                    # Saving an inherited calendar to an academic year creates
                    # an explicit year-owned shift override; it must never
                    # mutate institution-wide metadata as a side effect.
                    scope_shift = CalendarShift(
                        institution_id=self.institution_id,
                        academic_year_id=payload.academic_year_id,
                        code=shift_row.code,
                        name=shift_row.name,
                        start_time=shift_row.start_time,
                        end_time=shift_row.end_time,
                        expected_working_days=payload.expected_working_days,
                        expected_periods_by_day=payload.expected_periods_by_day,
                        is_default=shift_row.is_default,
                        is_active=shift_row.is_active,
                    )
                self.db.add(scope_shift)
                await self.db.flush()

            for coordinate, existing in existing_by_coordinate.items():
                if coordinate not in rows_by_coordinate:
                    await self.db.delete(existing)
                    continue
                incoming = rows_by_coordinate[coordinate]
                existing.shift_profile_id = scope_shift.id
                existing.slot_label = incoming.slot_label
                existing.start_time = incoming.start_time
                existing.end_time = incoming.end_time
                existing.duration_minutes = (
                    (incoming.end_time.hour * 60 + incoming.end_time.minute)
                    - (incoming.start_time.hour * 60 + incoming.start_time.minute)
                )
                existing.coordinate_span = incoming.coordinate_span
                existing.is_blocked = incoming.is_blocked
                existing.block_reason = _encode_block_reason(
                    incoming.interval_type, incoming.block_reason,
                )

            for coordinate, incoming in rows_by_coordinate.items():
                if coordinate in existing_by_coordinate:
                    continue
                self.db.add(InstitutionPeriodConfig(
                    institution_id=self.institution_id,
                    academic_year_id=payload.academic_year_id,
                    shift_id=payload.shift_id,
                    shift_profile_id=scope_shift.id,
                    day=incoming.day,
                    period=incoming.period,
                    slot_label=incoming.slot_label,
                    start_time=incoming.start_time,
                    end_time=incoming.end_time,
                    duration_minutes=(
                        (incoming.end_time.hour * 60 + incoming.end_time.minute)
                        - (incoming.start_time.hour * 60 + incoming.start_time.minute)
                    ),
                    coordinate_span=incoming.coordinate_span,
                    is_blocked=incoming.is_blocked,
                    block_reason=_encode_block_reason(
                        incoming.interval_type, incoming.block_reason,
                    ),
                ))

            scope_shift.start_time = min(row.start_time for row in normalized_rows)
            scope_shift.end_time = max(row.end_time for row in normalized_rows)
            # Omitted manifest fields are intentionally cleared so legacy clients
            # cannot leave stale expectations attached to a changed calendar.
            scope_shift.expected_working_days = payload.expected_working_days
            scope_shift.expected_periods_by_day = payload.expected_periods_by_day
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return await self.list_period_configs(
            shift_id=payload.shift_id,
            academic_year_id=payload.academic_year_id,
            institution_wide_only=payload.academic_year_id is None,
        )

    async def generate_timegrid_from_preset(
        self,
        payload: TimeGridPresetRequest,
        *,
        commit: bool = True,
    ) -> Dict[str, Any]:
        """Generate an entire institution shift TimeGrid atomically from a preset or custom parameters."""
        defaults = resolve_preset_defaults(payload.preset_key)
        shift_code = (
            payload.shift_code
            if "shift_code" in payload.model_fields_set
            else ("EVENING" if payload.preset_key == "DUAL_SHIFT_MORNING_EVENING" else payload.shift_code)
        )
        await self._validate_academic_year(payload.academic_year_id)
        await lock_period_config_scope(
            self.db, self.institution_id, payload.academic_year_id, shift_code,
        )
        working_days = payload.working_days or list(defaults["working_days"])
        daily_periods = int(payload.daily_periods or defaults["daily_periods"])
        period_dur = int(payload.period_duration_minutes or defaults["period_duration_minutes"])
        morning_start = payload.morning_start or defaults["morning_start"]
        breaks = payload.breaks if payload.breaks is not None else list(defaults["breaks"])
        per_day_caps: Dict[str, int] = {}
        for raw_day, cap in (payload.per_day_period_caps or {}).items():
            day = raw_day.strip().upper()
            if day in per_day_caps:
                raise ConflictException(f"Per-day period cap for {day} is configured more than once.")
            per_day_caps[day] = cap
        _validate_generated_calendar(
            working_days=working_days,
            daily_periods=daily_periods,
            per_day_period_caps=per_day_caps,
            breaks=breaks,
        )

        existing_configs = (await self.db.execute(select(InstitutionPeriodConfig).where(
            InstitutionPeriodConfig.institution_id == self.institution_id,
            InstitutionPeriodConfig.shift_id == shift_code,
            InstitutionPeriodConfig.academic_year_id == payload.academic_year_id,
        ).order_by(InstitutionPeriodConfig.id.asc()).with_for_update())).scalars().all()
        existing_by_coordinate: Dict[tuple[str, int], InstitutionPeriodConfig] = {}
        for existing_config in existing_configs:
            coordinate = (str(existing_config.day), int(existing_config.period))
            if coordinate in existing_by_coordinate:
                raise ConflictException(
                    "Saved calendar has duplicate day/period rows; resolve the existing records before editing it."
                )
            existing_by_coordinate[coordinate] = existing_config

        # Ensure shift record exists
        shift_row = (await self.db.execute(select(CalendarShift).where(
            CalendarShift.institution_id == self.institution_id,
            CalendarShift.code == shift_code,
            CalendarShift.academic_year_id == payload.academic_year_id,
        ))).scalar_one_or_none()
        effective_shift = shift_row
        if effective_shift is None and payload.academic_year_id is not None:
            effective_shift = (await self.db.execute(select(CalendarShift).where(
                CalendarShift.institution_id == self.institution_id,
                CalendarShift.code == shift_code,
                CalendarShift.academic_year_id.is_(None),
            ))).scalar_one_or_none()
        if effective_shift is not None and not effective_shift.is_active:
            raise ConflictException(
                f"Shift '{shift_code}' is inactive for this calendar and cannot receive period rows."
            )
        if payload.shift_name is not None and effective_shift is not None:
            raise ConflictException(
                "A shift name can only be supplied when creating a new shift."
            )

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
                    academic_year_id=payload.academic_year_id,
                    shift_id=shift_code,
                    day=day,
                    period=p_num,
                    slot_label=f"P{p_num}",
                    start_time=cursor,
                    end_time=end_t,
                    duration_minutes=period_dur,
                    coordinate_span=1,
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
                            academic_year_id=payload.academic_year_id,
                            shift_id=shift_code,
                            day=day,
                            period=neg_idx,
                            slot_label=brk.label,
                            start_time=cursor,
                            end_time=brk_end,
                            duration_minutes=brk.duration_minutes,
                            coordinate_span=1,
                            is_blocked=True,
                            block_reason=_encode_block_reason(brk.interval_type, brk.label),
                        ))
                        neg_idx -= 1
                        cursor = brk_end
                        if cursor > latest_end:
                            latest_end = cursor
            break_neg_period = min(break_neg_period, neg_idx)

        _validate_calendar_expectations_match_rows(
            created_rows,
            payload.expected_working_days,
            payload.expected_periods_by_day,
        )

        generated_by_coordinate = {(row.day, row.period): row for row in created_rows}
        removed_coordinates = sorted(set(existing_by_coordinate) - set(generated_by_coordinate))
        if removed_coordinates and not payload.replace_existing_shift:
            sample = ", ".join(f"{day} P{period}" for day, period in removed_coordinates[:5])
            more = " and additional coordinates" if len(removed_coordinates) > 5 else ""
            raise ConflictException(
                "Calendar save cannot remove existing period configuration rows. "
                f"Enable whole-shift replacement to remove omitted coordinates ({sample}{more})."
            )
        removed_rows = [existing_by_coordinate[coordinate] for coordinate in removed_coordinates]

        # Once a teaching coordinate has a persisted TimeSlot, one or more
        # timetable versions may bind their immutable calendar snapshot to
        # that row, even when no class is scheduled in that period. Preserve
        # the clock identity for history; an edit needs a new year/shift scope
        # until the calendar model supports multiple revisions per coordinate.
        protected_coordinates = {
            coordinate for coordinate in removed_coordinates if coordinate[1] > 0
        }
        for coordinate, candidate in generated_by_coordinate.items():
            existing_config = existing_by_coordinate.get(coordinate)
            if (
                coordinate[1] > 0
                and existing_config is not None
                and (existing_config.start_time != candidate.start_time
                     or existing_config.end_time != candidate.end_time
                     or getattr(existing_config, "coordinate_span", 1) != getattr(candidate, "coordinate_span", 1))
            ):
                protected_coordinates.add(coordinate)
        if protected_coordinates:
            coordinate_filter = or_(*[
                and_(TimeSlot.day == day, TimeSlot.period == period)
                for day, period in sorted(protected_coordinates)
            ])
            time_slot_scope = [
                TimeSlot.institution_id == self.institution_id,
                TimeSlot.shift_code == shift_code,
                coordinate_filter,
            ]
            if payload.academic_year_id is not None:
                time_slot_scope.append(TimeSlot.academic_year_id == payload.academic_year_id)
            persisted_coordinates = set((await self.db.execute(
            select(TimeSlot.day, TimeSlot.period).where(*time_slot_scope).distinct()
            )).all())
            blocked_coordinates = sorted(
                (str(day), int(period)) for day, period in persisted_coordinates
            )
            if blocked_coordinates:
                sample = ", ".join(f"{day} P{period}" for day, period in blocked_coordinates[:5])
                more = " and additional coordinates" if len(blocked_coordinates) > 5 else ""
                raise ConflictException(
                    "Calendar changes cannot remove or change teaching clocks for coordinates "
                    f"already materialized as timetable time slots ({sample}{more}). "
                    "Create a new academic-year or shift calendar to preserve existing version history."
                )

        rows_to_add: List[InstitutionPeriodConfig] = []
        fields = ("slot_label", "start_time", "end_time", "duration_minutes", "coordinate_span", "is_blocked", "block_reason")
        for coordinate, candidate in generated_by_coordinate.items():
            existing_config = existing_by_coordinate.get(coordinate)
            if existing_config is None:
                rows_to_add.append(candidate)
                continue
            differences = [
                field for field in fields
                if getattr(existing_config, field) != getattr(candidate, field)
            ]
            if differences and not payload.replace_existing_shift:
                day, period = coordinate
                raise ConflictException(
                    f"Calendar coordinate {day} P{period} already exists with different values; "
                    "enable in-place updates to preserve its existing record."
                )
            if payload.replace_existing_shift:
                for field in fields:
                    setattr(existing_config, field, getattr(candidate, field))
        if shift_row is None:
            shift_row = CalendarShift(
                institution_id=self.institution_id,
                academic_year_id=payload.academic_year_id,
                code=shift_code,
                # Preserve inherited metadata when materializing a year-owned
                # override. A user-provided name is only accepted for a truly
                # new shift with no global or year-scoped owner.
                name=(effective_shift.name if effective_shift is not None else payload.shift_name or f"{shift_code.title()} Shift"),
                start_time=morning_start,
                end_time=latest_end,
                expected_working_days=payload.expected_working_days,
                expected_periods_by_day=payload.expected_periods_by_day,
                is_default=(shift_code == "REGULAR"),
                is_active=True,
            )
            self.db.add(shift_row)
            # The PostgreSQL period-config insert guard requires the calendar
            # shift owner to exist before its period rows are inserted.
            await self.db.flush()
        else:
            shift_row.start_time = morning_start
            shift_row.end_time = latest_end
            shift_row.expected_working_days = payload.expected_working_days
            shift_row.expected_periods_by_day = payload.expected_periods_by_day
        if payload.replace_existing_shift:
            for coordinate in generated_by_coordinate:
                existing_config = existing_by_coordinate.get(coordinate)
                if existing_config is not None:
                    existing_config.shift_profile_id = shift_row.id
        for row in rows_to_add:
            row.shift_profile_id = shift_row.id
        if rows_to_add:
            self.db.add_all(rows_to_add)
        for row in removed_rows:
            await self.db.delete(row)

        inst = (await self.db.execute(select(Institution).where(Institution.id == self.institution_id))).scalar_one_or_none()
        if inst is not None and payload.academic_year_id is None and shift_code in {"REGULAR", "MORNING"}:
            # Restricted runtime roles (`timetable_app`) may have read-only access
            # on the root `institutions` catalog; persist the tenant's generated
            # calendar_shifts/institution_period_configs unconditionally and only
            # mirror root catalog defaults when the active DB role permits UPDATE.
            from sqlalchemy.exc import ProgrammingError
            try:
                async with self.db.begin_nested():
                    inst.working_days = working_days
                    inst.daily_periods = daily_periods
                    inst.period_duration_minutes = period_dur
                    inst.morning_start = morning_start
                    await self.db.flush()
            except ProgrammingError as exc:
                orig = getattr(exc, "orig", None)
                cause = getattr(orig, "__cause__", None) if orig is not None else None
                if "InsufficientPrivilege" not in type(orig).__name__ and "InsufficientPrivilege" not in type(cause).__name__ and "permission denied" not in str(exc).lower():
                    raise
                self.db.expire(inst)

        synced_legacy_slots = 0
        if payload.sync_legacy_time_slots and shift_code == "REGULAR":
            existing_slots = (await self.db.execute(select(TimeSlot).where(
                TimeSlot.institution_id == self.institution_id,
                TimeSlot.academic_year_id.is_(None),
                TimeSlot.shift_code == "REGULAR",
            ))).scalars().all()
            if not existing_slots:
                for row in created_rows:
                    self.db.add(TimeSlot(
                        institution_id=self.institution_id,
                        shift_code=shift_code,
                        shift_profile_id=shift_row.id,
                        day=row.day,
                        period=(row.period if row.period > 0 else None),
                        slot_label=row.slot_label,
                        start_time=row.start_time,
                        end_time=row.end_time,
                        coordinate_span=getattr(row, "coordinate_span", 1) or 1,
                        is_blocked=row.is_blocked,
                    ))
                    synced_legacy_slots += 1

        if commit:
            await self.db.commit()
        else:
            # Allow callers composing multiple scoped calendars and related
            # tenant records to commit them as one transaction.
            await self.db.flush()
        return {
            "status": "GENERATED",
            "preset_key": payload.preset_key,
            "shift_code": shift_code,
            "academic_year_id": payload.academic_year_id,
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

    async def update_elective_basket(self, basket_id: int, payload: ElectiveBasketUpdate) -> Dict[str, Any]:
        row = (await self.db.execute(select(ElectiveBasket).where(
            ElectiveBasket.id == basket_id,
            ElectiveBasket.institution_id == self.institution_id,
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Elective basket", basket_id)

        changes = payload.model_dump(exclude_unset=True)
        subject_ids = changes.pop("subject_ids", None)
        target_year_id = changes.get("academic_year_id", row.academic_year_id)
        ay = (await self.db.execute(select(AcademicYear.id).where(
            AcademicYear.id == target_year_id,
            AcademicYear.institution_id == self.institution_id,
        ))).scalar_one_or_none()
        if ay is None:
            raise ConflictException(f"Academic year #{target_year_id} does not exist in this institution.")

        if "code" in changes or "academic_year_id" in changes:
            duplicate = (await self.db.execute(select(ElectiveBasket.id).where(
                ElectiveBasket.institution_id == self.institution_id,
                ElectiveBasket.academic_year_id == target_year_id,
                ElectiveBasket.code == changes.get("code", row.code),
                ElectiveBasket.id != basket_id,
            ))).scalar_one_or_none()
            if duplicate is not None:
                raise ConflictException("An elective basket with this code already exists for this academic period.")

        if subject_ids is not None:
            normalized_ids = list(dict.fromkeys(subject_ids))
            if normalized_ids:
                found_ids = set((await self.db.execute(select(Subject.id).where(
                    Subject.institution_id == self.institution_id,
                    Subject.id.in_(normalized_ids),
                ))).scalars().all())
                missing = set(normalized_ids) - found_ids
                if missing:
                    raise ConflictException(f"Subject IDs not found in institution: {sorted(missing)}")
            await self.db.execute(delete(ElectiveBasketSubject).where(
                ElectiveBasketSubject.institution_id == self.institution_id,
                ElectiveBasketSubject.basket_id == basket_id,
            ))
            for subject_id in normalized_ids:
                self.db.add(ElectiveBasketSubject(
                    institution_id=self.institution_id,
                    basket_id=basket_id,
                    subject_id=subject_id,
                ))

        for key, value in changes.items():
            setattr(row, key, value)
        await self.db.commit()
        await self.db.refresh(row)
        subjects = (await self.db.execute(select(ElectiveBasketSubject.subject_id).where(
            ElectiveBasketSubject.institution_id == self.institution_id,
            ElectiveBasketSubject.basket_id == basket_id,
        ).order_by(ElectiveBasketSubject.subject_id.asc()))).scalars().all()
        return {
            "id": row.id,
            "academic_year_id": row.academic_year_id,
            "code": row.code,
            "name": row.name,
            "year_level": row.year_level,
            "slots_per_week": row.slots_per_week,
            "subject_ids": list(subjects),
            "is_active": row.is_active,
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

    async def update_section_batch(self, batch_id: int, payload: SectionBatchUpdate) -> SectionBatch:
        row = (await self.db.execute(select(SectionBatch).where(
            SectionBatch.id == batch_id,
            SectionBatch.institution_id == self.institution_id,
        ))).scalar_one_or_none()
        if row is None:
            raise ResourceNotFoundException("Section batch", batch_id)
        changes = payload.model_dump(exclude_unset=True)
        target_section_id = changes.get("section_id", row.section_id)
        section = (await self.db.execute(select(Section.id).where(
            Section.id == target_section_id,
            Section.institution_id == self.institution_id,
        ))).scalar_one_or_none()
        if section is None:
            raise ConflictException(f"Section #{target_section_id} does not exist in this institution.")
        if "section_id" in changes or "batch_name" in changes:
            duplicate = (await self.db.execute(select(SectionBatch.id).where(
                SectionBatch.institution_id == self.institution_id,
                SectionBatch.section_id == target_section_id,
                SectionBatch.batch_name == changes.get("batch_name", row.batch_name),
                SectionBatch.id != batch_id,
            ))).scalar_one_or_none()
            if duplicate is not None:
                raise ConflictException(f"Batch '{changes.get('batch_name', row.batch_name)}' already exists for section #{target_section_id}.")
        for key, value in changes.items():
            setattr(row, key, value)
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
        if payload.allowed_shift_codes:
            shift_scopes = (await self.db.execute(select(
                CalendarShift.academic_year_id, CalendarShift.code,
            ).where(
                CalendarShift.institution_id == self.institution_id,
                CalendarShift.code.in_(payload.allowed_shift_codes),
            ))).all()
            await self._lock_shift_code_scopes([
                (year_id, code) for year_id, code in shift_scopes
            ])
            configured_codes = set((await self.db.execute(select(CalendarShift.code).where(
                CalendarShift.institution_id == self.institution_id,
                CalendarShift.code.in_(payload.allowed_shift_codes),
                CalendarShift.is_active.is_(True),
            ))).scalars().all())
            unknown_codes = sorted(set(payload.allowed_shift_codes) - configured_codes)
            if unknown_codes:
                raise ConflictException(
                    "Room shift eligibility references shift code(s) that are not active in this institution: "
                    + ", ".join(unknown_codes)
                    + ". Configure the shift before assigning it to a room."
                )
        if payload.campus_id is not None:
            c = (await self.db.execute(select(Campus.id).where(
                Campus.id == payload.campus_id, Campus.institution_id == self.institution_id
            ))).scalar_one_or_none()
            if c is None:
                raise ConflictException(f"Campus #{payload.campus_id} does not exist in this institution.")
        if payload.building_id is not None:
            building = (await self.db.execute(select(Building.id, Building.campus_id).where(
                Building.id == payload.building_id, Building.institution_id == self.institution_id
            ))).one_or_none()
            if building is None:
                raise ConflictException(f"Building #{payload.building_id} does not exist in this institution.")
            if payload.campus_id is None:
                raise ConflictException("A room building cannot be assigned without its campus.")
            if int(building.campus_id) != payload.campus_id:
                raise ConflictException(
                    f"Building #{payload.building_id} does not belong to campus #{payload.campus_id}."
                )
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
        sec = (await self.db.execute(select(Section.id, Section.academic_year_id).where(
            Section.id == payload.section_id, Section.institution_id == self.institution_id
        ))).one_or_none()
        if sec is None:
            raise ConflictException(f"Section #{payload.section_id} does not exist in this institution.")
        shift_scopes = [(None, payload.shift_code)]
        if sec.academic_year_id is not None:
            shift_scopes.append((int(sec.academic_year_id), payload.shift_code))
        await self._lock_shift_code_scopes(shift_scopes)
        shift_row = await self._validate_period_config_shift(
            shift_code=payload.shift_code,
            academic_year_id=int(sec.academic_year_id) if sec.academic_year_id is not None else None,
        )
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
            prof = SectionProfile(
                institution_id=self.institution_id,
                shift_profile_id=shift_row.id,
                **payload.model_dump(),
            )
            self.db.add(prof)
        else:
            for k, v in payload.model_dump().items():
                setattr(prof, k, v)
            prof.shift_profile_id = shift_row.id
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

    async def bulk_upsert_section_shifts(self, section_ids: List[int], shift_code: str) -> Dict[str, Any]:
        norm_shift = str(shift_code or "").strip().upper()
        if not norm_shift:
            raise ConflictException("A non-empty shift_code is required.")
        unique_ids = sorted({int(sid) for sid in section_ids if int(sid) > 0})
        if not unique_ids:
            raise ConflictException("Select at least one section to assign a shift.")

        sec_rows = (await self.db.execute(
            select(Section.id, Section.academic_year_id)
            .where(Section.institution_id == self.institution_id, Section.id.in_(unique_ids))
            .with_for_update()
        )).all()
        found_ids = {int(row.id) for row in sec_rows}
        missing_ids = sorted(set(unique_ids) - found_ids)
        if missing_ids:
            raise ConflictException(
                f"Section(s) {missing_ids} do not exist in this institution."
            )

        year_ids = {int(row.academic_year_id) for row in sec_rows if row.academic_year_id is not None}
        scopes = [(None, norm_shift)] + [(year_id, norm_shift) for year_id in sorted(year_ids)]
        await self._lock_shift_code_scopes(scopes)

        shift_by_year: Dict[Optional[int], Any] = {}
        distinct_years: List[Optional[int]] = [*sorted(year_ids)] if year_ids else [None]
        if any(row.academic_year_id is None for row in sec_rows) and None not in distinct_years:
            distinct_years.append(None)
        for year_id in distinct_years:
            shift_by_year[year_id] = await self._validate_period_config_shift(
                shift_code=norm_shift,
                academic_year_id=year_id,
            )

        existing_rows = (await self.db.execute(
            select(SectionProfile)
            .where(
                SectionProfile.institution_id == self.institution_id,
                SectionProfile.section_id.in_(unique_ids),
            )
            .with_for_update()
        )).scalars().all()
        existing_by_section = {int(prof.section_id): prof for prof in existing_rows}

        created_count = 0
        updated_count = 0
        result_profiles: List[SectionProfile] = []
        for row in sec_rows:
            sid = int(row.id)
            year_id = int(row.academic_year_id) if row.academic_year_id is not None else None
            shift_row = shift_by_year[year_id]
            prof = existing_by_section.get(sid)
            if prof is None:
                prof = SectionProfile(
                    institution_id=self.institution_id,
                    section_id=sid,
                    shift_code=norm_shift,
                    shift_profile_id=shift_row.id,
                )
                self.db.add(prof)
                created_count += 1
            else:
                prof.shift_code = norm_shift
                prof.shift_profile_id = shift_row.id
                updated_count += 1
            result_profiles.append(prof)

        await self.db.commit()
        return {
            "shift_code": norm_shift,
            "section_ids": unique_ids,
            "created_count": created_count,
            "updated_count": updated_count,
            "total_count": len(unique_ids),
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
