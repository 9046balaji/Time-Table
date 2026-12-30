import json
from typing import Dict, Any, List, Optional
from collections import defaultdict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from fastapi import HTTPException
from app.schemas.wizard import MAX_WIZARD_CONTINUOUS_SLOTS
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.branch import Branch
from app.models.academic_year import AcademicYear
from app.core.database import async_session_factory

# Non-core institutional or activity codes to distinguish from core academic subjects
NON_CORE_CODES = {
    "SL", "LIB", "LIBRARY", "COUNSELLING", "COUNSELING", "MINORS/HONORS",
    "MINORS", "HONORS", "CRT", "CRT-FSD", "OE", "IDP", "IIC", "SL/EL",
    "SL/EL/IL", "SL/EL/AL/IL"
}


class PracticalPolicies:
    """Batch-load the same approved duration rules for preview and generation."""

    def __init__(self, regulations, profiles):
        self.by_id = {}
        self.by_program = defaultdict(set)
        self.profiles = {sid: (rid, pid) for sid, rid, pid in profiles}
        for rid, pid, default, maximum in regulations:
            limits = (default, maximum if maximum is not None else default)
            self.by_id[rid] = (pid, limits)
            self.by_program[pid].add(limits)

    @classmethod
    async def load(cls, session: AsyncSession, institution_id: int, section_ids):
        from app.models.campus import AcademicRegulation, SectionProfile

        if not section_ids:
            return cls([], [])
        if not institution_id:
            raise HTTPException(403, "An authenticated institution is required.")
        regulations = (await session.execute(
            select(AcademicRegulation.id, AcademicRegulation.program_id,
                   AcademicRegulation.default_lab_block_size, AcademicRegulation.max_lab_block_size)
            .where(AcademicRegulation.institution_id == institution_id,
                   AcademicRegulation.is_active.is_(True))
        )).all()
        profiles = (await session.execute(
            select(SectionProfile.section_id, SectionProfile.regulation_id, SectionProfile.program_id)
            .where(SectionProfile.institution_id == institution_id,
                   SectionProfile.section_id.in_(section_ids))
        )).all()
        return cls(regulations, profiles)

    def duration(self, section_id: int, subject: str, demand: int, override: Optional[int]) -> int:
        rid, pid = self.profiles.get(section_id, (None, None))
        label = f"section {section_id} ({subject})"
        if rid is not None:
            selected = self.by_id.get(rid)
            if not selected or (pid is not None and selected[0] not in (None, pid)):
                raise HTTPException(422, f"Missing or inconsistent active regulation for {label}.")
            limits = selected[1]
        else:
            candidates = self.by_program.get(pid) or self.by_program.get(None, set())
            if len(candidates) > 1:
                raise HTTPException(422, f"Conflicting practical-duration policies for {label}.")
            limits = next(iter(candidates), None)

        if limits is None:
            if override is None:
                raise HTTPException(422, f"Practical-session policy is not configured for {label}.")
            maximum = MAX_WIZARD_CONTINUOUS_SLOTS
        else:
            default, maximum = limits
            if (type(default) is not int or type(maximum) is not int
                    or not 1 <= default <= maximum <= MAX_WIZARD_CONTINUOUS_SLOTS):
                raise HTTPException(422, f"Invalid practical-duration policy for {label}.")
            if override is None:
                # A default describes the preferred block, not additional demand.
                return min(demand, default)
        if type(override) is not int or not 1 <= override <= maximum:
            raise HTTPException(422, f"Practical duration for {label} must be between 1 and {maximum}.")
        if override > demand:
            raise HTTPException(422, f"Mandatory practical duration for {label} exceeds component demand ({demand}).")
        return override


class WizardDefaultsService:
    @staticmethod
    def _section_identity_record(
        section: Section,
        branch_code: Optional[str],
        branch_name: Optional[str],
        academic_year: Optional[int] = None,
        academic_semester: Optional[int] = None,
        academic_year_label: Optional[str] = None,
        academic_year_is_current: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Expose persisted cohort identity so clients submit section IDs, not labels."""
        return {
            "id": int(section.id),
            "name": str(section.name),
            "label": str(section.label),
            "branch_id": int(section.branch_id),
            "branch_code": str(branch_code).strip() if branch_code else None,
            "branch_name": str(branch_name).strip() if branch_name else None,
            "branch": str(branch_code).strip() if branch_code else None,
            "year": int(section.year_level) if section.year_level is not None else None,
            "year_level": int(section.year_level) if section.year_level is not None else None,
            "academic_year_id": int(section.academic_year_id),
            "academic_year": academic_year,
            "academic_semester": academic_semester,
            "academic_year_label": str(academic_year_label).strip() if academic_year_label else None,
            "academic_year_is_current": bool(academic_year_is_current),
            "strength": int(section.strength) if section.strength is not None else None,
            "is_active": bool(section.is_active),
        }

    @staticmethod
    async def _load_multi_faculty_rows(session: AsyncSession, institution_id: int):
        """Load lab co-teaching mappings through their owning section subject."""
        return await session.execute(text("""
            SELECT ss.section_id, ss.subject_id, 'P' AS component,
                   mfa.primary_faculty_id, mfa.co_faculty_ids
            FROM multi_faculty_assignments AS mfa
            JOIN section_subjects AS ss
              ON ss.id = mfa.section_subject_id
             AND ss.institution_id = mfa.institution_id
            WHERE mfa.institution_id = :inst_id
              AND mfa.role = 'LAB_CO_INSTRUCTORS'
        """), {"inst_id": institution_id})

    @staticmethod
    async def get_wizard_defaults(db: Optional[AsyncSession] = None) -> Dict[str, Any]:
        """
        Load tenant-owned faculty, rooms, and section-scoped curriculum from live tables.
        Section identity and curriculum records are returned by stable section ID;
        display-name compatibility maps include only unique names.
        """
        async def _fetch_from_db(session: AsyncSession) -> Dict[str, Any]:
            from app.core.tenant_context import current_institution_id
            inst_id = (getattr(session, "info", {}) or {}).get("institution_id") or current_institution_id()
            if type(inst_id) is not int or inst_id < 1:
                raise ValueError("Wizard defaults requires an authenticated institution context")

            # 1. Fetch Clean Active Academic Sections for this institution
            sec_res = await session.execute(
                select(
                    Section,
                    Branch.code,
                    Branch.name,
                    AcademicYear.year,
                    AcademicYear.semester,
                    AcademicYear.label,
                    AcademicYear.is_current,
                ).join(
                    Branch,
                    (Branch.id == Section.branch_id) & (Branch.institution_id == Section.institution_id),
                ).join(
                    AcademicYear,
                    (AcademicYear.id == Section.academic_year_id) & (AcademicYear.institution_id == Section.institution_id),
                ).where(
                    Section.institution_id == inst_id,
                    Section.is_active == True,
                ).order_by(Section.year_level, Section.name)
            )
            sec_rows = sec_res.all()
            section_records = [
                WizardDefaultsService._section_identity_record(
                    section,
                    branch_code,
                    branch_name,
                    int(year) if year is not None else None,
                    int(semester) if semester is not None else None,
                    str(year_label).strip() if year_label else (f"{year} Semester {semester}" if year is not None else None),
                    bool(is_current),
                )
                for section, branch_code, branch_name, year, semester, year_label, is_current in sec_rows
                if section.name and not section.name.startswith("SECTION")
            ]

            # 2. Fetch Active Faculty Pool for this institution
            fac_res = await session.execute(
                select(Faculty).where(Faculty.institution_id == inst_id).order_by(Faculty.name)
            )
            fac_rows = fac_res.scalars().all()
            faculty_by_id = {f.id: f.name for f in fac_rows}
            faculty_list = []
            seen_facs = set()
            for f in fac_rows:
                fname = (f.name or "").strip()
                # Exclude noisy OCR strings or dummy names
                if (
                    fname
                    and fname not in ["***", "-", "NONE", "NA", "N/A", "new faculty"]
                    and ":" not in fname
                    and not fname[0].isdigit()
                    and fname.lower() not in seen_facs
                ):
                    seen_facs.add(fname.lower())
                    faculty_list.append({
                        "id": f.id,
                        "name": fname,
                        "designation": f.designation or "Assistant Professor"
                    })

            # 3. Fetch Valid Physical Rooms for this institution
            room_res = await session.execute(
                select(Room).where(
                    Room.institution_id == inst_id,
                    Room.is_available == True,
                ).order_by(Room.code)
            )
            room_rows = room_res.scalars().all()
            rooms_list = [
                {
                    "id": r.code,
                    "code": r.code,
                    "capacity": r.capacity if r.capacity is not None else 66,
                    "room_type": r.room_type or "classroom",
                    "block": getattr(r, "block", "Aryabhatta Bhavan / U-Block"),
                    "gpu_capable": bool(getattr(r, "gpu_capable", False))
                }
                for r in room_rows
                if str(r.code) not in ("--", "/AL/IL", "VIRTUAL_LIBRARY")
            ]

            # 4. Dynamically generate Section-Specific Curricula from section_subjects
            curricula_query = text("""
                SELECT 
                    ss.section_id,
                    ss.subject_id,
                    s.name as section_name,
                    s.year_level,
                    sub.code as subject_code,
                    sub.full_name as subject_name,
                    sub.is_lab,
                    sub.gpu_required,
                    ss.lecture_slots_needed,
                    ss.tutorial_slots_needed,
                    ss.lab_slots_needed,
                    ss.lab_consecutive_override,
                    fl.name as lecture_faculty_name,
                    ft.name as tutorial_faculty_name,
                    fp.name as lab_faculty_name,
                    ss.lab_co_faculty_ids
                FROM section_subjects ss
                JOIN sections s ON ss.section_id = s.id AND s.institution_id = ss.institution_id
                JOIN subjects sub ON ss.subject_id = sub.id AND sub.institution_id = ss.institution_id
                LEFT JOIN faculty fl ON ss.lecture_faculty_id = fl.id AND ss.institution_id = fl.institution_id
                LEFT JOIN faculty ft ON ss.tutorial_faculty_id = ft.id AND ss.institution_id = ft.institution_id
                LEFT JOIN faculty fp ON ss.lab_lead_faculty_id = fp.id AND ss.institution_id = fp.institution_id
                WHERE ss.institution_id = :inst_id AND s.is_active = true
                ORDER BY s.year_level, s.name, sub.code;
            """)
            c_rows = (await session.execute(curricula_query, {"inst_id": inst_id})).fetchall()

            mfa_by_key: Dict[tuple[int, int, str], List[int]] = defaultdict(list)
            try:
                mfa_rows = (await WizardDefaultsService._load_multi_faculty_rows(
                    session, inst_id
                )).fetchall()
                for mrow in mfa_rows:
                    mkey = (int(mrow.section_id), int(mrow.subject_id), str(mrow.component or "P").strip().upper())
                    mco = mrow.co_faculty_ids or []
                    if isinstance(mco, str):
                        mco = json.loads(mco)
                    for cid in mco:
                        if isinstance(cid, int) and cid not in mfa_by_key[mkey]:
                            mfa_by_key[mkey].append(cid)
                    if isinstance(mrow.primary_faculty_id, int) and mrow.primary_faculty_id not in mfa_by_key[mkey]:
                        mfa_by_key[mkey].insert(0, mrow.primary_faculty_id)
            except Exception:
                # Backward-compatible fallback if multi_faculty_assignments is absent in slim test schemas
                pass

            section_curricula: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            section_curricula_by_id: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            section_core_counts: Dict[str, int] = {}
            section_core_counts_by_id: Dict[str, int] = {}
            sec_core_sets_by_id: Dict[str, set] = defaultdict(set)
            section_name_counts: Dict[str, int] = defaultdict(int)
            for section in section_records:
                section_name_counts[section["name"]] += 1

            def add_curriculum(section_id: int, section_name: str, item: Dict[str, Any]) -> None:
                row = {**item, "section_id": section_id}
                section_curricula_by_id[str(section_id)].append(row)
                if section_name_counts[section_name] == 1:
                    section_curricula[section_name].append(row)

            policies = await PracticalPolicies.load(
                session, inst_id, {r.section_id for r in c_rows if r.lab_slots_needed}
            )
            lab_policy_errors: List[str] = []
            for r in c_rows:
                sec_name = str(r.section_name).strip()
                code = str(r.subject_code).strip().upper()
                name = str(r.subject_name).strip()
                lec = int(r.lecture_slots_needed or 0)
                tut = int(r.tutorial_slots_needed or 0)
                lab = int(r.lab_slots_needed or 0)
                lead_fac = str(r.lecture_faculty_name).strip() if r.lecture_faculty_name else ""
                tutorial_fac = str(r.tutorial_faculty_name).strip() if r.tutorial_faculty_name else ""
                lab_fac = str(r.lab_faculty_name).strip() if r.lab_faculty_name else ""
                co_ids = list(r.lab_co_faculty_ids or [])
                if isinstance(r.lab_co_faculty_ids, str):
                    co_ids = list(json.loads(r.lab_co_faculty_ids))
                for cid in mfa_by_key.get((int(r.section_id), int(r.subject_id), "P"), []):
                    if cid not in co_ids:
                        co_ids.append(cid)
                co_faculty = [faculty_by_id[cid] for cid in co_ids if cid in faculty_by_id]
                lec_co_faculty = [
                    faculty_by_id[cid]
                    for cid in mfa_by_key.get((int(r.section_id), int(r.subject_id), "L"), [])
                    if cid in faculty_by_id and faculty_by_id[cid] != lead_fac
                ]
                tut_co_faculty = [
                    faculty_by_id[cid]
                    for cid in mfa_by_key.get((int(r.section_id), int(r.subject_id), "T"), [])
                    if cid in faculty_by_id and faculty_by_id[cid] != tutorial_fac
                ]
                is_gpu = bool(r.gpu_required)
                override = int(r.lab_consecutive_override or 0)
                section_id = int(r.section_id)

                if code not in NON_CORE_CODES:
                    sec_core_sets_by_id[str(section_id)].add(code)

                sub_type_meta = str(
                    getattr(r, "subject_type", None)
                    or getattr(r, "slot_type", None)
                    or ""
                ).strip().upper()
                is_idp = sub_type_meta == "IDP"
                # Theory / Tutorial / IDP entry strictly honors configured demand & duration
                theory_hours = lec + tut if is_idp else lec
                if theory_hours > 0:
                    add_curriculum(section_id, sec_name, {
                        "section_name": sec_name,
                        "subject_code": code,
                        "subject_name": name,
                        "subject_type": "IDP" if is_idp else "L",
                        "faculty_name": lead_fac,
                        "co_faculty": lec_co_faculty,
                        "weekly_hours": theory_hours,
                        "continuous_slots": override if (is_idp and override >= 1) else 1,
                        "requires_gpu": False
                    })

                if tut > 0 and not is_idp:
                    add_curriculum(section_id, sec_name, {
                        "section_name": sec_name,
                        "subject_code": f"{code}(T)",
                        "subject_name": f"{name} Tutorial",
                        "subject_type": "T",
                        "faculty_name": tutorial_fac,
                        "co_faculty": tut_co_faculty,
                        "weekly_hours": tut,
                        "continuous_slots": 1,
                        "requires_gpu": False,
                    })

                # Lab / Practical entry (strictly when lab_slots_needed > 0 and not IDP)
                if lab > 0 and not is_idp:
                    try:
                        lab_continuous = policies.duration(section_id, code, lab, r.lab_consecutive_override)
                    except HTTPException as exc:
                        lab_policy_errors.append(str(exc.detail))
                        continue
                    add_curriculum(section_id, sec_name, {
                        "section_name": sec_name,
                        "subject_code": f"{code}(P)",
                        "subject_name": f"{name} Practical Lab",
                        "subject_type": "P",
                        "faculty_name": lab_fac,
                        "co_faculty": co_faculty,
                        "weekly_hours": lab,
                        "continuous_slots": lab_continuous,
                        "requires_gpu": is_gpu
                    })

            if lab_policy_errors:
                summary = "; ".join(lab_policy_errors[:10])
                extra = f" (+{len(lab_policy_errors) - 10} more)" if len(lab_policy_errors) > 10 else ""
                raise HTTPException(
                    status_code=422,
                    detail=f"Found {len(lab_policy_errors)} practical-duration policy error(s): {summary}{extra}",
                )

            section_core_counts_by_id = {
                section_id: len(core_set)
                for section_id, core_set in sec_core_sets_by_id.items()
            }
            unique_section_names = {
                section["name"] for section in section_records if section_name_counts[section["name"]] == 1
            }
            for section in section_records:
                name_key = str(section["name"])
                id_key = str(section["id"])
                if name_key in unique_section_names and id_key in section_core_counts_by_id:
                    section_core_counts[name_key] = section_core_counts_by_id[id_key]

            # Build unified curricula_map:
            # Only names that uniquely identify a configured section remain in
            # the compatibility map. The canonical map is keyed by section ID.
            curricula_map: Dict[str, List[Dict[str, Any]]] = dict(section_curricula)

            return {
                "faculty": faculty_list,
                "rooms": rooms_list,
                "sections": section_records,
                "curricula": curricula_map,
                "section_curricula": dict(section_curricula),
                "section_curricula_by_id": dict(section_curricula_by_id),
                "section_core_counts": section_core_counts,
                "section_core_counts_by_id": section_core_counts_by_id,
            }

        if db is not None:
            return await _fetch_from_db(db)
        else:
            async with async_session_factory() as session:
                return await _fetch_from_db(session)
