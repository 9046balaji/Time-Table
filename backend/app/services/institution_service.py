"""Multi-tenant institution lifecycle, bootstrap, readiness scoring, and schedule provenance service."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.campus import (
    Building,
    Campus,
    RoomProfile,
    SectionProfile,
    SubjectProfile,
)
from app.models.constraint_definition import ConstraintDefinition
from app.models.department import Department
from app.models.faculty import Faculty
from app.models.institution import Institution
from app.models.institution_config import (
    ElectiveBasket,
    ElectiveBasketSubject,
    InstitutionConstraintConfig,
    InstitutionPeriodConfig,
    SectionBatch,
)
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableEntry, TimetableVersion
from app.schemas.institution import (
    InstitutionBootstrapRequest,
    InstitutionCreateRequest,
    InstitutionReadinessReport,
    InstitutionSummary,
    ReadinessDimension,
    ScheduleCertificateResponse,
)
from app.schemas.multi_campus import BreakWindowInput, TimeGridPresetRequest
from app.services.multi_campus_timegrid_service import MultiCampusTimeGridService


def _parse_hhmm(raw: str) -> time:
    parts = [int(p) for p in raw.strip().split(":")]
    if len(parts) == 2:
        return time(parts[0], parts[1], 0)
    return time(parts[0], parts[1], parts[2])


async def _activate_tenant_scope(db: AsyncSession, institution_id: int) -> None:
    """Bind session info and PostgreSQL transaction RLS setting cleanly to target institution_id."""
    db.info["institution_id"] = institution_id
    dialect = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    if dialect == "postgresql":
        await db.execute(
            text("SELECT set_config('app.current_institution_id', :tenant_id, true)"),
            {"tenant_id": str(institution_id)},
        )


def ensure_institution_access(user: Dict[str, Any], target_institution_id: int) -> None:
    """Allow SUPER_ADMIN cross-tenant orchestration; enforce strict membership boundary for all other roles."""
    role = str(user.get("role") or "").upper()
    if role == "SUPER_ADMIN":
        return
    user_inst = user.get("institution_id")
    if isinstance(user_inst, bool) or not isinstance(user_inst, int) or user_inst != target_institution_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-tenant institution access is forbidden.",
        )


def _to_summary(inst: Institution) -> InstitutionSummary:
    m_start = getattr(inst, "morning_start", None)
    return InstitutionSummary(
        id=int(inst.id),
        name=str(inst.name),
        short_name=str(inst.short_name),
        domain=getattr(inst, "domain", None),
        country=getattr(inst, "country", None),
        timezone=getattr(inst, "timezone", None),
        working_days=list(getattr(inst, "working_days", None) or []),
        daily_periods=int(getattr(inst, "daily_periods", 8) or 8),
        period_duration_minutes=int(getattr(inst, "period_duration_minutes", 50) or 50),
        morning_start=m_start.strftime("%H:%M") if m_start else "08:15",
        is_active=bool(getattr(inst, "is_active", True)),
    )


class InstitutionService:
    """Tenant lifecycle, readiness scoring, data-driven bootstrapping, and provenance verification."""

    @staticmethod
    async def list_institutions(db: AsyncSession, user: Dict[str, Any]) -> List[InstitutionSummary]:
        role = str(user.get("role") or "").upper()
        stmt = select(Institution).order_by(Institution.id.asc())
        if role != "SUPER_ADMIN":
            user_inst = user.get("institution_id")
            if isinstance(user_inst, bool) or not isinstance(user_inst, int) or user_inst < 1:
                raise HTTPException(status_code=403, detail="Authenticated institution membership required.")
            stmt = stmt.where(Institution.id == user_inst)
        rows = (await db.execute(stmt)).scalars().all()
        return [_to_summary(row) for row in rows]

    @staticmethod
    async def get_institution(db: AsyncSession, institution_id: int, user: Dict[str, Any]) -> InstitutionSummary:
        ensure_institution_access(user, institution_id)
        inst = (
            await db.execute(select(Institution).where(Institution.id == institution_id))
        ).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")
        return _to_summary(inst)

    @staticmethod
    async def create_institution(db: AsyncSession, payload: InstitutionCreateRequest) -> Dict[str, Any]:
        short_norm = payload.short_name.strip().upper()
        existing_short = (
            await db.execute(select(Institution).where(func.upper(Institution.short_name) == short_norm))
        ).scalar_one_or_none()
        if existing_short is not None:
            raise HTTPException(status_code=409, detail=f"Institution short_name '{short_norm}' already exists.")

        if payload.domain:
            dom_norm = payload.domain.strip().lower()
            existing_dom = (
                await db.execute(select(Institution).where(func.lower(Institution.domain) == dom_norm))
            ).scalar_one_or_none()
            if existing_dom is not None:
                raise HTTPException(status_code=409, detail=f"Institution domain '{dom_norm}' already exists.")

        morning_t = _parse_hhmm(payload.morning_start)
        working_days = [str(d).strip().upper()[:3] for d in payload.working_days]
        inst = Institution(
            name=payload.name.strip(),
            short_name=short_norm,
            domain=payload.domain.strip().lower() if payload.domain else None,
            country=payload.country,
            timezone=payload.timezone,
            academic_year_start_month=payload.academic_year_start_month,
            working_days=working_days,
            daily_periods=payload.daily_periods,
            period_duration_minutes=payload.period_duration_minutes,
            morning_start=morning_t,
            is_active=True,
        )
        db.add(inst)
        await db.flush()
        inst_id = int(inst.id)

        # Scope DB session to new tenant for RLS-protected child tables
        await _activate_tenant_scope(db, inst_id)

        breaks = payload.breaks
        if breaks is None and payload.preset_key == "CUSTOM":
            breaks = [
                BreakWindowInput(
                    after_period=max(1, payload.daily_periods // 2),
                    duration_minutes=45,
                    label="LUNCH",
                    interval_type="MEAL_INTERVAL",
                )
            ]

        tg_svc = MultiCampusTimeGridService(db, institution_id=inst_id)
        tg_result = await tg_svc.generate_timegrid_from_preset(
            TimeGridPresetRequest(
                preset_key=payload.preset_key,
                shift_code="REGULAR",
                working_days=working_days if payload.preset_key == "CUSTOM" else None,
                daily_periods=payload.daily_periods if payload.preset_key == "CUSTOM" else None,
                period_duration_minutes=payload.period_duration_minutes if payload.preset_key == "CUSTOM" else None,
                morning_start=morning_t if payload.preset_key == "CUSTOM" else None,
                breaks=breaks,
                per_day_period_caps=payload.per_day_period_caps,
                replace_existing_shift=True,
                sync_legacy_time_slots=True,
            )
        )

        # generate_timegrid_from_preset commits inside; reload inst & seed default constraints if requested
        constraints_seeded = 0
        if payload.seed_default_constraints:
            default_defs = [
                ("HC-01", "Room Exclusivity", "Physical rooms cannot host concurrent unrelated classes.", "HARD", True),
                ("HC-02", "Faculty Exclusivity", "Faculty cannot teach concurrent classes.", "HARD", True),
                ("HC-03", "Section Exclusivity", "Sections cannot attend concurrent regular classes.", "HARD", True),
                ("HC-07", "Break & Meal Guard", "Blocked intervals cannot be scheduled.", "HARD", True),
                ("HC-08", "Lab Consecutiveness", "Practical blocks must remain contiguous without crossing breaks.", "HARD", True),
                ("HC-12", "Section Weekly Quotas", "Schedule sessions proportionally across active operating days.", "HARD", True),
            ]
            for code, name, desc, severity, is_hard in default_defs:
                existing_def = (
                    await db.execute(
                        select(ConstraintDefinition).where(
                            ConstraintDefinition.institution_id == inst_id,
                            ConstraintDefinition.code == code,
                        )
                    )
                ).scalar_one_or_none()
                if existing_def is None:
                    db.add(
                        ConstraintDefinition(
                            institution_id=inst_id,
                            code=code,
                            name=name,
                            description=desc,
                            type=severity,
                            category="HARD" if is_hard else "SOFT",
                            default_weight=10000 if is_hard else 50,
                            weight=10000 if is_hard else 50,
                            is_active=True,
                            is_locked=True,
                            is_custom=False,
                            parameters="{}",
                        )
                    )
                    constraints_seeded += 1
            await db.flush()
            for code, _, _, _, is_hard in default_defs:
                existing_cfg = (
                    await db.execute(
                        select(InstitutionConstraintConfig).where(
                            InstitutionConstraintConfig.institution_id == inst_id,
                            InstitutionConstraintConfig.constraint_code == code,
                        )
                    )
                ).scalar_one_or_none()
                if existing_cfg is None:
                    db.add(
                        InstitutionConstraintConfig(
                            institution_id=inst_id,
                            constraint_code=code,
                            is_active=True,
                            weight=10000 if is_hard else 50,
                            parameters={},
                        )
                    )
            await db.commit()

        inst_refreshed = (
            await db.execute(select(Institution).where(Institution.id == inst_id))
        ).scalar_one()
        return {
            "institution": _to_summary(inst_refreshed).model_dump(),
            "timegrid": tg_result,
            "constraints_seeded": constraints_seeded,
        }

    @staticmethod
    async def bootstrap_institution(
        db: AsyncSession,
        institution_id: int,
        payload: InstitutionBootstrapRequest,
    ) -> Dict[str, Any]:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        await _activate_tenant_scope(db, institution_id)

        # 1. Academic Year
        ay = (
            await db.execute(
                select(AcademicYear).where(
                    AcademicYear.institution_id == institution_id,
                    AcademicYear.year == payload.academic_year,
                    AcademicYear.semester == payload.semester,
                )
            )
        ).scalar_one_or_none()
        if ay is None:
            ay = AcademicYear(
                institution_id=institution_id,
                year=payload.academic_year,
                semester=payload.semester,
                label=payload.academic_label,
                is_current=True,
            )
            db.add(ay)
            await db.flush()

        # 2. Department & Branch
        dept_code = payload.department_code.strip().upper()
        dept = (
            await db.execute(
                select(Department).where(
                    Department.institution_id == institution_id,
                    Department.code == dept_code,
                )
            )
        ).scalar_one_or_none()
        if dept is None:
            dept = Department(
                institution_id=institution_id,
                code=dept_code,
                name=payload.department_name.strip(),
            )
            db.add(dept)
            await db.flush()

        branch_code = payload.branch_code.strip().upper()
        branch = (
            await db.execute(
                select(Branch).where(
                    Branch.institution_id == institution_id,
                    func.upper(Branch.code) == branch_code,
                )
            )
        ).scalar_one_or_none()
        if branch is None:
            branch = Branch(
                institution_id=institution_id,
                dept_id=int(dept.id),
                code=branch_code,
                name=payload.branch_name.strip(),
            )
            db.add(branch)
            await db.flush()

        # 3. Campus & Building
        campus_code = payload.campus_code.strip().upper()
        campus = (
            await db.execute(
                select(Campus).where(
                    Campus.institution_id == institution_id,
                    func.upper(Campus.code) == campus_code,
                )
            )
        ).scalar_one_or_none()
        if campus is None:
            campus = Campus(
                institution_id=institution_id,
                code=campus_code,
                name=payload.campus_name.strip(),
                is_active=True,
            )
            db.add(campus)
            await db.flush()

        bldg_code = payload.building_code.strip().upper()
        bldg = (
            await db.execute(
                select(Building).where(
                    Building.institution_id == institution_id,
                    func.upper(Building.code) == bldg_code,
                )
            )
        ).scalar_one_or_none()
        if bldg is None:
            bldg = Building(
                institution_id=institution_id,
                campus_id=int(campus.id),
                code=bldg_code,
                name=payload.building_name.strip(),
                is_active=True,
            )
            db.add(bldg)
            await db.flush()

        # 4. Rooms + RoomProfile
        rooms_by_code: Dict[str, Room] = {}
        for r_item in payload.rooms:
            rc = r_item.code.strip().upper()
            room = (
                await db.execute(
                    select(Room).where(
                        Room.institution_id == institution_id,
                        func.upper(Room.code) == rc,
                    )
                )
            ).scalar_one_or_none()
            if room is None:
                room = Room(
                    institution_id=institution_id,
                    dept_id=int(dept.id),
                    code=rc,
                    room_type=r_item.room_type,
                    capacity=r_item.capacity,
                    block=r_item.block,
                    floor=r_item.floor,
                    gpu_capable=r_item.gpu_capable,
                    is_available=True,
                )
                db.add(room)
                await db.flush()
            rooms_by_code[rc] = room

            rp = (
                await db.execute(
                    select(RoomProfile).where(
                        RoomProfile.institution_id == institution_id,
                        RoomProfile.room_id == int(room.id),
                    )
                )
            ).scalar_one_or_none()
            if rp is None:
                db.add(
                    RoomProfile(
                        institution_id=institution_id,
                        room_id=int(room.id),
                        building_id=int(bldg.id),
                        equipment_tags=[t.strip().upper() for t in r_item.equipment_tags if t.strip()],
                        allowed_shift_codes=r_item.allowed_shift_codes or ["REGULAR"],
                        is_ada_accessible=r_item.is_ada_accessible,
                    )
                )

        # 5. Faculty (pre-load existing tenant faculty so incremental bootstrap works)
        existing_fac_rows = (
            await db.execute(select(Faculty).where(Faculty.institution_id == institution_id))
        ).scalars().all()
        fac_by_emp: Dict[str, Faculty] = {
            str(f.employee_id).strip(): f for f in existing_fac_rows if getattr(f, "employee_id", None)
        }
        for f_item in payload.faculty:
            emp = f_item.employee_id.strip()
            fac = (
                await db.execute(
                    select(Faculty).where(
                        Faculty.institution_id == institution_id,
                        Faculty.employee_id == emp,
                    )
                )
            ).scalar_one_or_none()
            if fac is None:
                fac = Faculty(
                    institution_id=institution_id,
                    dept_id=int(dept.id),
                    employee_id=emp,
                    name=f_item.name.strip(),
                    designation=f_item.designation,
                    max_hours_per_week=f_item.max_hours_per_week,
                    max_daily_classes=f_item.max_daily_classes,
                    email=f_item.email,
                )
                db.add(fac)
                await db.flush()
            fac_by_emp[emp] = fac

        # 6. Subjects + SubjectProfile (pre-load existing tenant subjects)
        existing_subj_rows = (
            await db.execute(select(Subject).where(Subject.institution_id == institution_id))
        ).scalars().all()
        subj_by_code: Dict[str, Subject] = {
            str(s.code).strip().upper(): s for s in existing_subj_rows if getattr(s, "code", None)
        }
        for s_item in payload.subjects:
            sc = s_item.code.strip().upper()
            subj = (
                await db.execute(
                    select(Subject).where(
                        Subject.institution_id == institution_id,
                        Subject.code == sc,
                    )
                )
            ).scalar_one_or_none()
            if subj is None:
                subj = Subject(
                    institution_id=institution_id,
                    dept_id=int(dept.id),
                    code=sc,
                    full_name=s_item.full_name.strip(),
                    lecture_hours=s_item.lecture_hours,
                    tutorial_hours=s_item.tutorial_hours,
                    lab_hours=s_item.lab_hours,
                    is_lab=s_item.is_lab or s_item.lab_hours > 0,
                    gpu_required=s_item.gpu_required,
                    slot_type=s_item.slot_type.upper(),
                )
                db.add(subj)
                await db.flush()
            subj_by_code[sc] = subj

            sp = (
                await db.execute(
                    select(SubjectProfile).where(
                        SubjectProfile.institution_id == institution_id,
                        SubjectProfile.subject_id == int(subj.id),
                    )
                )
            ).scalar_one_or_none()
            if sp is None:
                db.add(
                    SubjectProfile(
                        institution_id=institution_id,
                        subject_id=int(subj.id),
                        delivery_modality=s_item.delivery_modality,
                        required_equipment_tags=[t.strip().upper() for t in s_item.required_equipment_tags if t.strip()],
                        lab_batch_required=s_item.lab_batch_required,
                    )
                )

        # 7. Sections + SectionProfile + SectionBatches (pre-load existing tenant sections)
        existing_sec_rows = (
            await db.execute(select(Section).where(Section.institution_id == institution_id))
        ).scalars().all()
        sec_by_name: Dict[str, Section] = {
            str(sec.name).strip(): sec for sec in existing_sec_rows if getattr(sec, "name", None)
        }
        batches_created = 0
        for sec_item in payload.sections:
            sec = (
                await db.execute(
                    select(Section).where(
                        Section.institution_id == institution_id,
                        Section.name == sec_item.name.strip(),
                        Section.academic_year_id == int(ay.id),
                    )
                )
            ).scalar_one_or_none()
            if sec is None:
                sec = Section(
                    institution_id=institution_id,
                    branch_id=int(branch.id),
                    academic_year_id=int(ay.id),
                    year_level=sec_item.year_level,
                    label=sec_item.label.strip(),
                    name=sec_item.name.strip(),
                    strength=sec_item.strength,
                    is_active=True,
                )
                db.add(sec)
                await db.flush()
            sec_by_name[str(sec.name)] = sec

            sec_prof = (
                await db.execute(
                    select(SectionProfile).where(
                        SectionProfile.institution_id == institution_id,
                        SectionProfile.section_id == int(sec.id),
                    )
                )
            ).scalar_one_or_none()
            if sec_prof is None:
                db.add(
                    SectionProfile(
                        institution_id=institution_id,
                        section_id=int(sec.id),
                        campus_id=int(campus.id),
                        shift_code=sec_item.shift_code.strip().upper(),
                    )
                )

            for b_item in sec_item.batches:
                existing_batch = (
                    await db.execute(
                        select(SectionBatch).where(
                            SectionBatch.institution_id == institution_id,
                            SectionBatch.section_id == int(sec.id),
                            SectionBatch.batch_name == b_item.batch_name.strip(),
                        )
                    )
                ).scalar_one_or_none()
                if existing_batch is None:
                    db.add(
                        SectionBatch(
                            institution_id=institution_id,
                            section_id=int(sec.id),
                            batch_name=b_item.batch_name.strip(),
                            student_count=b_item.student_count,
                        )
                    )
                    batches_created += 1

        await db.flush()

        # 8. Elective Baskets
        baskets_created = 0
        for eb_item in payload.elective_baskets:
            eb_code = eb_item.code.strip().upper()
            eb = (
                await db.execute(
                    select(ElectiveBasket).where(
                        ElectiveBasket.institution_id == institution_id,
                        ElectiveBasket.academic_year_id == int(ay.id),
                        ElectiveBasket.code == eb_code,
                    )
                )
            ).scalar_one_or_none()
            if eb is None:
                eb = ElectiveBasket(
                    institution_id=institution_id,
                    academic_year_id=int(ay.id),
                    code=eb_code,
                    name=eb_item.name.strip(),
                    year_level=eb_item.year_level,
                    slots_per_week=eb_item.slots_per_week,
                    is_active=True,
                )
                db.add(eb)
                await db.flush()
                baskets_created += 1

            for sub_code in eb_item.subject_codes:
                sub_obj = subj_by_code.get(sub_code.strip().upper())
                if sub_obj is None:
                    raise HTTPException(
                        status_code=422,
                        detail=f"ElectiveBasket '{eb_code}' references unknown subject_code '{sub_code}'.",
                    )
                existing_ebs = (
                    await db.execute(
                        select(ElectiveBasketSubject).where(
                            ElectiveBasketSubject.institution_id == institution_id,
                            ElectiveBasketSubject.basket_id == int(eb.id),
                            ElectiveBasketSubject.subject_id == int(sub_obj.id),
                        )
                    )
                ).scalar_one_or_none()
                if existing_ebs is None:
                    db.add(
                        ElectiveBasketSubject(
                            institution_id=institution_id,
                            basket_id=int(eb.id),
                            subject_id=int(sub_obj.id),
                        )
                    )

        # 9. SectionSubject Curriculum Mappings
        assignments_created = 0
        for a_item in payload.assignments:
            sec_obj = sec_by_name.get(a_item.section_name.strip())
            if sec_obj is None:
                raise HTTPException(status_code=422, detail=f"Unknown section_name '{a_item.section_name}'.")
            sub_obj = subj_by_code.get(a_item.subject_code.strip().upper())
            if sub_obj is None:
                raise HTTPException(status_code=422, detail=f"Unknown subject_code '{a_item.subject_code}'.")

            lec_fid = int(fac_by_emp[a_item.lecture_faculty_emp_id].id) if a_item.lecture_faculty_emp_id and a_item.lecture_faculty_emp_id in fac_by_emp else None
            tut_fid = int(fac_by_emp[a_item.tutorial_faculty_emp_id].id) if a_item.tutorial_faculty_emp_id and a_item.tutorial_faculty_emp_id in fac_by_emp else None
            lab_fid = int(fac_by_emp[a_item.lab_faculty_emp_id].id) if a_item.lab_faculty_emp_id and a_item.lab_faculty_emp_id in fac_by_emp else None

            existing_ss = (
                await db.execute(
                    select(SectionSubject).where(
                        SectionSubject.institution_id == institution_id,
                        SectionSubject.section_id == int(sec_obj.id),
                        SectionSubject.subject_id == int(sub_obj.id),
                    )
                )
            ).scalar_one_or_none()
            if existing_ss is None:
                db.add(
                    SectionSubject(
                        institution_id=institution_id,
                        section_id=int(sec_obj.id),
                        subject_id=int(sub_obj.id),
                        lecture_slots_needed=a_item.lecture_slots,
                        tutorial_slots_needed=a_item.tutorial_slots,
                        lab_slots_needed=a_item.lab_slots,
                        lecture_faculty_id=lec_fid,
                        tutorial_faculty_id=tut_fid,
                        lab_lead_faculty_id=lab_fid,
                        lab_consecutive_override=a_item.lab_consecutive_override,
                    )
                )
                assignments_created += 1

        await db.commit()
        return {
            "status": "BOOTSTRAPPED",
            "institution_id": institution_id,
            "academic_year_id": int(ay.id),
            "department_id": int(dept.id),
            "branch_id": int(branch.id),
            "campus_id": int(campus.id),
            "building_id": int(bldg.id),
            "counts": {
                "rooms": len(rooms_by_code),
                "faculty": len(fac_by_emp),
                "subjects": len(subj_by_code),
                "sections": len(sec_by_name),
                "batches_created": batches_created,
                "elective_baskets_created": baskets_created,
                "assignments_created": assignments_created,
            },
        }

    @staticmethod
    async def evaluate_readiness(db: AsyncSession, institution_id: int) -> InstitutionReadinessReport:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        await _activate_tenant_scope(db, institution_id)
        pc_rows = (
            await db.execute(
                select(InstitutionPeriodConfig).where(InstitutionPeriodConfig.institution_id == institution_id)
            )
        ).scalars().all()
        ts_rows = (
            await db.execute(select(TimeSlot).where(TimeSlot.institution_id == institution_id))
        ).scalars().all()

        slot_dicts: List[Dict[str, Any]] = []
        if pc_rows:
            for row in pc_rows:
                slot_dicts.append({
                    "id": f"{row.day}_{row.period}_{row.shift_id}",
                    "day": str(row.day),
                    "period": int(row.period),
                    "shift_id": str(row.shift_id or "REGULAR"),
                    "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                    "end_time": row.end_time.strftime("%H:%M") if row.end_time else None,
                    "is_blocked": bool(row.is_blocked),
                    "slot_label": row.slot_label or f"P{row.period}",
                })
        else:
            for row in ts_rows:
                slot_dicts.append({
                    "id": int(row.id),
                    "day": str(row.day),
                    "period": int(row.period) if row.period is not None else None,
                    "start_time": row.start_time.strftime("%H:%M") if row.start_time else None,
                    "end_time": row.end_time.strftime("%H:%M") if row.end_time else None,
                    "is_blocked": bool(row.is_blocked),
                    "slot_label": row.slot_label or "",
                })

        usable_slots = [s for s in slot_dicts if not s.get("is_blocked") and (s.get("period") or 0) > 0]
        operating_days = list(getattr(inst, "working_days", None) or [])
        daily_periods = int(getattr(inst, "daily_periods", 8) or 8)

        rooms = (
            await db.execute(
                select(Room).where(Room.institution_id == institution_id, Room.is_available.is_(True))
            )
        ).scalars().all()
        faculty = (await db.execute(select(Faculty).where(Faculty.institution_id == institution_id))).scalars().all()
        subjects = (await db.execute(select(Subject).where(Subject.institution_id == institution_id))).scalars().all()
        sections = (
            await db.execute(select(Section).where(Section.institution_id == institution_id, Section.is_active.is_(True)))
        ).scalars().all()
        ss_rows = (
            await db.execute(select(SectionSubject).where(SectionSubject.institution_id == institution_id))
        ).scalars().all()

        room_profiles = {
            int(rp.room_id): {
                "equipment_tags": list(rp.equipment_tags or []),
                "allowed_shift_codes": list(rp.allowed_shift_codes or ["REGULAR"]),
            }
            for rp in (
                await db.execute(select(RoomProfile).where(RoomProfile.institution_id == institution_id))
            ).scalars().all()
        }
        section_profiles = {
            int(sp.section_id): {"shift_code": str(sp.shift_code or "REGULAR")}
            for sp in (
                await db.execute(select(SectionProfile).where(SectionProfile.institution_id == institution_id))
            ).scalars().all()
        }
        subject_profiles = {
            int(sp.subject_id): {
                "required_equipment_tags": list(sp.required_equipment_tags or []),
                "lab_batch_required": bool(sp.lab_batch_required),
            }
            for sp in (
                await db.execute(select(SubjectProfile).where(SubjectProfile.institution_id == institution_id))
            ).scalars().all()
        }
        batches_by_sec: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for sb in (
            await db.execute(select(SectionBatch).where(SectionBatch.institution_id == institution_id))
        ).scalars().all():
            batches_by_sec[int(sb.section_id)].append({"batch_name": sb.batch_name, "student_count": int(sb.student_count)})

        eb_rows = (
            await db.execute(select(ElectiveBasket).where(ElectiveBasket.institution_id == institution_id))
        ).scalars().all()
        ebs_rows = (
            await db.execute(select(ElectiveBasketSubject).where(ElectiveBasketSubject.institution_id == institution_id))
        ).scalars().all()
        eb_subs: Dict[int, List[int]] = defaultdict(list)
        for link in ebs_rows:
            eb_subs[int(link.basket_id)].append(int(link.subject_id))
        elective_baskets = [
            {
                "id": int(eb.id),
                "code": str(eb.code),
                "year_level": int(eb.year_level),
                "slots_per_week": int(eb.slots_per_week),
                "subject_ids": eb_subs.get(int(eb.id), []),
                "is_active": bool(eb.is_active),
            }
            for eb in eb_rows
        ]

        # Build normalized solver structures for mathematical preflight & clique checks
        fac_name_by_id = {int(f.id): str(f.name) for f in faculty}
        sub_by_id = {int(s.id): s for s in subjects}
        sec_dicts = [
            {"id": int(s.id), "name": str(s.name), "student_count": int(s.strength or 60), "year_level": int(s.year_level or 2)}
            for s in sections
        ]
        room_dicts = [
            {"id": int(r.id), "code": str(r.code), "capacity": int(r.capacity or 60), "room_type": str(r.room_type), "gpu_capable": bool(r.gpu_capable)}
            for r in rooms
        ]
        ss_dicts: List[Dict[str, Any]] = []
        for ss in ss_rows:
            sub = sub_by_id.get(int(ss.subject_id))
            if sub is None:
                continue
            for stype, needed, fid in (
                ("L", int(ss.lecture_slots_needed or 0), ss.lecture_faculty_id),
                ("T", int(ss.tutorial_slots_needed or 0), ss.tutorial_faculty_id),
                ("P", int(ss.lab_slots_needed or 0), ss.lab_lead_faculty_id),
            ):
                if needed <= 0:
                    continue
                ss_dicts.append({
                    "section_id": int(ss.section_id),
                    "subject_id": int(ss.subject_id),
                    "subject_code": str(sub.code),
                    "subject_type": stype,
                    "total_slots_needed": needed,
                    "faculty_name": fac_name_by_id.get(int(fid), "") if fid else "",
                })

        from backend.solver.dynamic_constraint_compiler import TimeGridTopology, preflight_pigeonhole_audit
        from backend.solver.graph_feasibility import TimetableConflictGraph

        blockers: List[str] = []
        topology = TimeGridTopology.from_time_slots(slot_dicts, working_days=operating_days) if slot_dicts else None
        preflight: Dict[str, Any] = {"feasible": True, "blockers": []}
        graph_audit: Dict[str, Any] = {"is_feasible": True, "max_clique_size": 0, "max_available_slots": len(usable_slots)}

        if topology and sec_dicts and ss_dicts and room_dicts:
            preflight = preflight_pigeonhole_audit(
                sections=sec_dicts,
                section_subjects=ss_dicts,
                rooms=room_dicts,
                time_slots=slot_dicts,
                room_profiles=room_profiles,
                section_profiles=section_profiles,
                subject_profiles=subject_profiles,
                section_batches=batches_by_sec,
            )
            graph_audit = TimetableConflictGraph(
                sections=sec_dicts,
                section_subjects=ss_dicts,
                time_slots=slot_dicts,
                elective_baskets=elective_baskets,
            ).audit_feasibility()

        # Score 5 Dimensions (0..100)
        d1_score = 20 if len(usable_slots) >= 10 and len(operating_days) >= 1 else (10 if usable_slots else 0)
        if not usable_slots:
            blockers.append("No active teaching time slots configured for institution.")

        d2_score = 20 if len(rooms) >= 1 else 0
        if not rooms:
            blockers.append("No active physical or virtual rooms registered.")

        d3_score = 15 if len(faculty) >= 1 else 0
        if not faculty:
            blockers.append("Faculty registry is empty.")

        d4_score = 25 if (len(sections) >= 1 and len(subjects) >= 1 and len(ss_dicts) >= 1) else (10 if sections or subjects else 0)
        if not ss_dicts:
            blockers.append("Section-subject curriculum demands are empty.")

        preflight_ok = bool(preflight.get("feasible", True))
        graph_ok = bool(graph_audit.get("is_feasible", True))
        if not preflight_ok:
            blockers.extend(
                str(b.get("message") or b) for b in (preflight.get("blockers") or [])
            )
        if not graph_ok:
            blockers.append(str(graph_audit.get("explanation") or "Graph clique exceeds usable weekly slots."))
        d5_score = 20 if (preflight_ok and graph_ok and ss_dicts and usable_slots) else 0

        dimensions = [
            ReadinessDimension(key="timegrid", label="TimeGrid & Intervals", score=d1_score, max_score=20, status="PASS" if d1_score == 20 else "INCOMPLETE", detail=f"{len(usable_slots)} usable slots across {operating_days}"),
            ReadinessDimension(key="infrastructure", label="Rooms & Hardware Profiles", score=d2_score, max_score=20, status="PASS" if d2_score == 20 else "INCOMPLETE", detail=f"{len(rooms)} active rooms, {len(room_profiles)} profiles"),
            ReadinessDimension(key="faculty", label="Faculty Registry & Caps", score=d3_score, max_score=15, status="PASS" if d3_score == 15 else "INCOMPLETE", detail=f"{len(faculty)} faculty members"),
            ReadinessDimension(key="curriculum", label="Curriculum & CBCS Baskets", score=d4_score, max_score=25, status="PASS" if d4_score == 25 else "INCOMPLETE", detail=f"{len(sections)} sections, {len(ss_dicts)} components, {len(elective_baskets)} baskets"),
            ReadinessDimension(key="feasibility", label="Mathematical Pre-Flight & Clique Gate", score=d5_score, max_score=20, status="PASS" if d5_score == 20 else "BLOCKED", detail=f"omega(G)={graph_audit.get('max_clique_size', 0)}/{graph_audit.get('max_available_slots', len(usable_slots))}"),
        ]
        total_score = sum(d.score for d in dimensions)

        if not preflight_ok or not graph_ok:
            gate_status = "BLOCKED_UNSAT"
        elif total_score >= 80 and not blockers:
            gate_status = "READY"
        else:
            gate_status = "NEEDS_CONFIGURATION"

        return InstitutionReadinessReport(
            institution_id=institution_id,
            institution_name=str(inst.name),
            short_name=str(inst.short_name),
            readiness_score=total_score,
            gate_status=gate_status,
            operating_days=operating_days,
            daily_periods=daily_periods,
            usable_weekly_slots=len(usable_slots),
            counts={
                "rooms": len(rooms),
                "faculty": len(faculty),
                "subjects": len(subjects),
                "sections": len(sections),
                "curriculum_components": len(ss_dicts),
                "elective_baskets": len(elective_baskets),
            },
            dimensions=dimensions,
            preflight_diagnostics=preflight,
            graph_audit=graph_audit,
            blockers=blockers,
        )

    @staticmethod
    async def generate_schedule_certificate(
        db: AsyncSession,
        institution_id: int,
        version_id: int,
    ) -> ScheduleCertificateResponse:
        inst = (await db.execute(select(Institution).where(Institution.id == institution_id))).scalar_one_or_none()
        if inst is None:
            raise HTTPException(status_code=404, detail="Institution not found.")

        await _activate_tenant_scope(db, institution_id)

        version = (
            await db.execute(
                select(TimetableVersion).where(
                    TimetableVersion.institution_id == institution_id,
                    TimetableVersion.id == version_id,
                )
            )
        ).scalar_one_or_none()
        if version is None:
            raise HTTPException(status_code=404, detail="Timetable version not found for this institution.")

        entries = (
            await db.execute(
                select(TimetableEntry).where(
                    TimetableEntry.institution_id == institution_id,
                    TimetableEntry.timetable_version_id == version_id,
                )
            )
        ).scalars().all()

        secs = {
            int(s.id): s
            for s in (await db.execute(select(Section).where(Section.institution_id == institution_id))).scalars().all()
        }
        subs = {
            int(s.id): s
            for s in (await db.execute(select(Subject).where(Subject.institution_id == institution_id))).scalars().all()
        }
        rms = {
            int(r.id): r
            for r in (await db.execute(select(Room).where(Room.institution_id == institution_id))).scalars().all()
        }
        ts_map = {
            int(t.id): t
            for t in (await db.execute(select(TimeSlot).where(TimeSlot.institution_id == institution_id))).scalars().all()
        }
        facs = {
            int(f.id): f
            for f in (await db.execute(select(Faculty).where(Faculty.institution_id == institution_id))).scalars().all()
        }

        operating_days = list(getattr(inst, "working_days", None) or ["MON", "TUE", "WED", "THU", "FRI", "SAT"])
        max_period = int(getattr(inst, "daily_periods", 8) or 8)

        slot_dicts: List[Dict[str, Any]] = []
        pc_rows = (
            await db.execute(
                select(InstitutionPeriodConfig).where(InstitutionPeriodConfig.institution_id == institution_id)
            )
        ).scalars().all()
        if pc_rows:
            for row in pc_rows:
                slot_dicts.append({
                    "day": str(row.day),
                    "period": int(row.period),
                    "is_blocked": bool(row.is_blocked),
                    "slot_label": row.slot_label or f"P{row.period}",
                })
        else:
            for row in ts_map.values():
                slot_dicts.append({
                    "day": str(row.day),
                    "period": int(row.period) if row.period is not None else None,
                    "is_blocked": bool(row.is_blocked),
                    "slot_label": row.slot_label or "",
                })

        canonical_entries: List[Dict[str, Any]] = []
        for entry in entries:
            sec = secs.get(int(entry.section_id))
            sub = subs.get(int(entry.subject_id))
            room = rms.get(int(entry.room_id)) if entry.room_id else None
            ts = ts_map.get(int(entry.time_slot_id))
            if ts is None:
                continue
            fac_ids = list(getattr(entry, "faculty_ids", None) or [])
            fac_names = [str(facs[int(fid)].name) for fid in fac_ids if int(fid) in facs]
            canonical_entries.append({
                "section": str(sec.name) if sec else str(entry.section_id),
                "section_id": int(entry.section_id),
                "section_strength": int(getattr(sec, "strength", 60) or 60) if sec else 60,
                "day": str(ts.day),
                "period": int(ts.period or 1),
                "span_periods": int(getattr(entry, "span_periods", 1) or 1),
                "subject": str(sub.code) if sub else str(entry.subject_id),
                "subject_id": int(entry.subject_id) if entry.subject_id else None,
                "subject_type": str(getattr(entry, "entry_type", "L") or "L"),
                "room": str(room.code) if room else "",
                "room_type": str(getattr(room, "room_type", "classroom") or "classroom") if room else "",
                "room_capacity": int(getattr(room, "capacity", 60) or 60) if room else 60,
                "faculty_list": fac_names,
                "faculty": ", ".join(fac_names),
            })

        canonical_entries.sort(key=lambda r: (r["section"], r["day"], r["period"], r["subject"], r["room"]))

        sub_profs_map = {
            int(sp.subject_id): {
                "required_equipment_tags": list(sp.required_equipment_tags or []),
                "lab_batch_required": bool(sp.lab_batch_required),
            }
            for sp in (
                await db.execute(select(SubjectProfile).where(SubjectProfile.institution_id == institution_id))
            ).scalars().all()
        }
        sec_batches_map: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for sb in (
            await db.execute(select(SectionBatch).where(SectionBatch.institution_id == institution_id))
        ).scalars().all():
            sec_batches_map[int(sb.section_id)].append({"batch_name": sb.batch_name, "student_count": int(sb.student_count)})

        from backend.solver.conflict_checker import ConflictChecker

        checker = ConflictChecker(
            operating_days=operating_days,
            max_period=max_period,
            time_slots=slot_dicts or None,
            allow_dynamic_calendar=True,
        )
        report = checker.detect(
            canonical_entries,
            context={"subject_profiles": sub_profs_map, "section_batches": sec_batches_map},
        )

        digest_payload = {
            "institution_id": institution_id,
            "short_name": str(inst.short_name),
            "version_id": int(version.id),
            "version_label": str(getattr(version, "version_label", None) or f"V{version.id}"),
            "operating_days": operating_days,
            "max_period": max_period,
            "hard_violations": int(report.total_hard_violations),
            "entries": canonical_entries,
        }
        cert_sha = hashlib.sha256(
            json.dumps(digest_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        return ScheduleCertificateResponse(
            institution_id=institution_id,
            institution_name=str(inst.name),
            short_name=str(inst.short_name),
            version_id=int(version.id),
            version_label=str(getattr(version, "version_label", None) or f"V{version.id}"),
            publication_status=("PUBLISHED" if bool(getattr(version, "is_current", False)) else "DRAFT"),
            entries_count=len(canonical_entries),
            operating_days=operating_days,
            max_period=max_period,
            hard_violations=int(report.total_hard_violations),
            soft_violations=int(getattr(report, "soft_violations", 0) or 0),
            is_verified_conflict_free=bool(report.is_valid and report.total_hard_violations == 0 and len(canonical_entries) > 0),
            conflict_breakdown={
                "room_clashes": int(report.physical_room_clashes),
                "faculty_clashes": int(report.faculty_clashes),
                "section_clashes": int(report.student_clashes),
                "span_clashes": int(getattr(report, "span_clashes", 0)),
            },
            certificate_sha256=cert_sha,
            verified_at=datetime.now(timezone.utc),
        )
