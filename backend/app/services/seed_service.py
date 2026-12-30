import re
import os
import json
from datetime import time, date
from typing import Dict, List, Tuple, Optional, Any
from collections import defaultdict

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete, update

from app.models.department import Department
from app.models.academic_year import AcademicYear
from app.models.branch import Branch
from app.models.section import Section
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.subject import Subject
from app.models.section_subject import SectionSubject
from app.models.time_slot import TimeSlot
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from app.models.clash_report import ClashReport
from app.models.combined_cohort import CombinedCohort
from app.models.block_transit_cost import BlockTransitCost
from app.models.institutional_slot_lock import InstitutionalSlotLock

from parser.excel_parser import ExcelTimetableParser, resolve_version_path
from backend.solver.conflict_checker import faculty_identity_key
from backend.solver.combined_cohorts import OFFICIAL_COMBINED_COHORT_DIRECTIVES, get_section_anchor_room
from backend.solver.campus_spatial_matrix import _TRANSIT_COST
from backend.parser.normalizer import _load_master_subject_catalog, extract_individual_faculty_names
from app.services.constraint_context_service import ConstraintContextService
from app.services.period_config_scope_lock import lock_period_config_scope
from app.core.seed_safety import (
    DISPOSABLE_TARGET_ALLOWLIST_ENV,
    authorize_forced_seed,
)
from app.core.seed_cache import get_seed_data
from app.core.seed_loader import (
    load_json_seed,
    load_physical_venues_seed,
    load_master_subject_catalog_seed,
)




def _resolve_faculty_ids(names, faculty_map, faculty_by_identity):
    """Map legend faculty names to seeded ids, falling back to canonical identity."""
    resolved = []
    for name in names or []:
        fid = faculty_map.get(name)
        if fid is None:
            fid = faculty_by_identity.get(faculty_identity_key(name))
        if fid is not None and fid not in resolved:
            resolved.append(fid)
    return resolved


def _section_anchor_room_update(section_id: int, room_id: int, institution_id: int):
    return update(Section).where(
        Section.id == section_id,
        Section.institution_id == institution_id,
    ).values(anchor_room_id=room_id)


def _unset_current_timetable_versions(academic_year_id: int, institution_id: int):
    return update(TimetableVersion).where(
        TimetableVersion.academic_year_id == academic_year_id,
        TimetableVersion.institution_id == institution_id,
    ).values(is_current=False)


async def _lock_tenant_timetable_outputs(db: AsyncSession, institution_id: int) -> None:
    """Lock all existing version outputs before a tenant seed/reset changes them."""
    version_ids = (await db.execute(
        select(TimetableVersion.id)
        .where(TimetableVersion.institution_id == institution_id)
        .order_by(TimetableVersion.id)
    )).scalars().all()
    from app.services.timetable_output_integrity import lock_timetable_output_version
    for version_id in sorted(int(value) for value in version_ids):
        await lock_timetable_output_version(
            db,
            institution_id=int(institution_id),
            version_id=version_id,
        )

_SEED_RESET_MODELS = (
    TimetableEntryFaculty,
    TimetableEntry,
    TimetableVersion,
    SectionSubject,
    ClashReport,
    CombinedCohort,
    BlockTransitCost,
    InstitutionalSlotLock,
    Section,
    Faculty,
    Room,
    Subject,
)


class SeedService:
    # Aliases are now maintained dynamically in physical_venues.json and Room.aliases
    CUSTOM_SEED_ALIASES: Dict[str, List[str]] = {}

    @staticmethod
    async def _ensure_default_time_slots(db: AsyncSession, institution_id: int) -> Dict[Tuple[str, int], int]:
        """Ensure the legacy global calendar while sharing its writer lock.

        Bootstrap can be invoked by the explicit seed CLI while the API is
        running. Use the same tenant/year/shift transaction lock as editor and
        calendar-generation writes before checking or inserting break rows.
        """
        await lock_period_config_scope(db, institution_id, None, "REGULAR")
        result = await db.execute(select(TimeSlot).where(
            TimeSlot.institution_id == institution_id,
            TimeSlot.academic_year_id.is_(None),
            TimeSlot.shift_code == "REGULAR",
        ))
        existing_slots = result.scalars().all()
        slot_map: Dict[Tuple[str, int], int] = {}
        if existing_slots:
            for slot in existing_slots:
                if slot.period is not None:
                    slot_map[(str(slot.day), int(slot.period))] = int(slot.id)
            return slot_map

        days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
        times = [
            (1, time(8, 15), time(9, 5), False),
            (2, time(9, 5), time(9, 55), False),
            (None, time(9, 55), time(10, 10), True),
            (3, time(10, 10), time(11, 0), False),
            (4, time(11, 0), time(11, 50), False),
            (5, time(11, 50), time(12, 40), False),
            (None, time(12, 40), time(13, 40), True),
            (6, time(13, 40), time(14, 30), False),
            (7, time(14, 30), time(15, 20), False),
            (8, time(15, 20), time(16, 5), False),
        ]
        for day in days:
            for period, start, end, is_blocked in times:
                slot = TimeSlot(
                    institution_id=institution_id,
                    academic_year_id=None,
                    shift_code="REGULAR",
                    day=day,
                    period=period,
                    start_time=start,
                    end_time=end,
                    is_blocked=is_blocked,
                    slot_label=(
                        "TEA BREAK" if period is None and start == time(9, 55)
                        else "LUNCH BREAK" if is_blocked
                        else f"Period {period}"
                    ),
                )
                db.add(slot)
                await db.flush()
                if period is not None:
                    slot_map[(day, period)] = int(slot.id)
        return slot_map

    @staticmethod
    async def _clear_seed_rows_if_forced(
        db: AsyncSession,
        *,
        force: bool,
        institution_id: int,
    ) -> bool:
        """Delete only this tenant's seed rows, and only after explicit force."""
        if not force:
            return False

        # Validate the entire reset set before issuing any statement. A newly
        # added shared/unscoped model must never silently become a global delete.
        unscoped_models = [
            model.__name__
            for model in _SEED_RESET_MODELS
            if not hasattr(model, "institution_id")
        ]
        if unscoped_models:
            raise RuntimeError(
                "Refusing forced seed reset for models without institution_id: "
                + ", ".join(sorted(unscoped_models))
            )

        # A force reset is explicitly authorized maintenance. Retire the
        # tenant's current timetable versions before deleting their entries;
        # output-integrity triggers correctly reject mutations to published
        # artifacts, including this controlled reset path.
        await _lock_tenant_timetable_outputs(db, institution_id)
        await db.execute(
            update(TimetableVersion)
            .where(TimetableVersion.institution_id == institution_id)
            .values(is_current=False)
        )
        await db.flush()

        for model in _SEED_RESET_MODELS:
            await db.execute(delete(model).where(model.institution_id == institution_id))
        return True


    @staticmethod
    async def auto_seed_if_empty(
        db: AsyncSession,
        force: bool = False,
        institution_id: int = 1,
        force_target_confirmation: Optional[str] = None,
    ) -> bool:
        """Seed atomically so a failed forced reset restores the prior tenant rows."""
        try:
            seeded = await SeedService._auto_seed_if_empty_impl(
                db,
                force=force,
                institution_id=institution_id,
                force_target_confirmation=force_target_confirmation,
            )
            if seeded:
                await db.commit()
            else:
                rollback = getattr(db, "rollback", None)
                if callable(rollback):
                    await rollback()
            return seeded
        except BaseException:
            rollback = getattr(db, "rollback", None)
            if callable(rollback):
                await rollback()
            raise

    @staticmethod
    async def _auto_seed_if_empty_impl(
        db: AsyncSession,
        force: bool = False,
        institution_id: int = 1,
        force_target_confirmation: Optional[str] = None,
    ) -> bool:
        if type(institution_id) is not int or institution_id < 1:
            raise ValueError("Seeding requires an explicit positive institution ID")
        if force:
            bind = db.bind
            database_url = getattr(bind, "url", None)
            if database_url is None:
                database_url = db.get_bind().engine.url
            authorize_forced_seed(
                database_url,
                confirmation=force_target_confirmation,
                allowlist=os.environ.get(DISPOSABLE_TARGET_ALLOWLIST_ENV),
            )
        # This seeder is an explicitly invoked trusted maintenance path. Bind
        # the chosen tenant before any query so PostgreSQL RLS and ORM write
        # guards use the same scope as the seed's explicit filters.
        session_info = getattr(db, "info", None)
        if isinstance(session_info, dict):
            session_info["institution_id"] = institution_id
        elif force:
            raise RuntimeError("Forced seed reset requires an AsyncSession with tenant context support")

        if not force:
            # Check if sections, faculty, rooms, subjects, and section_subjects tables have full records for this institution
            res_sec = await db.execute(select(func.count(Section.id)).where(Section.institution_id == institution_id))
            sec_count = res_sec.scalar() or 0

            res_fac = await db.execute(select(func.count(Faculty.id)).where(Faculty.institution_id == institution_id))
            fac_count = res_fac.scalar() or 0

            res_rm = await db.execute(select(func.count(Room.id)).where(Room.institution_id == institution_id))
            room_count = res_rm.scalar() or 0

            res_sub = await db.execute(select(func.count(Subject.id)).where(Subject.institution_id == institution_id))
            sub_count = res_sub.scalar() or 0

            res_ss = await db.execute(select(func.count(SectionSubject.id)).where(SectionSubject.institution_id == institution_id))
            ss_count = res_ss.scalar() or 0

            reference_counts = []
            for model in (Department, Branch, AcademicYear, TimetableVersion):
                if not hasattr(model, "institution_id"):
                    raise RuntimeError(
                        f"Refusing unscoped seed-state check for {model.__name__}"
                    )
                reference_counts.append((await db.execute(
                    select(func.count(model.id)).where(model.institution_id == institution_id)
                )).scalar() or 0)

            if any((sec_count, fac_count, room_count, sub_count, ss_count, *reference_counts)):
                print("[Auto-Seed] Existing institutional/master data found. Preserving records and timetable history.")
                return False

            if not isinstance(session_info, dict):
                raise RuntimeError("Seed writes require an AsyncSession with tenant context support")

            print("[Auto-Seed] Empty database detected. Initializing the baseline master dataset.")
        
        await SeedService._clear_seed_rows_if_forced(
            db,
            force=force,
            institution_id=institution_id,
        )


        # 1. Seed Department
        dept_stmt = select(Department).where(
            Department.institution_id == institution_id,
            Department.code == "ACSE",
        )
        res = await db.execute(dept_stmt)
        dept = res.scalar_one_or_none()
        if not dept:
            dept = Department(
                code="ACSE",
                name="Department of Advanced Computer Science & Engineering",
                program_type="UG"
            )
            db.add(dept)
            await db.flush()
            await db.refresh(dept)

        # 2. Seed Academic Year
        ay_stmt = select(AcademicYear).where(
            AcademicYear.institution_id == institution_id,
            AcademicYear.year == 2026,
            AcademicYear.semester == 1,
        )
        res = await db.execute(ay_stmt)
        ay = res.scalar_one_or_none()
        if not ay:
            ay = AcademicYear(
                year=2026,
                semester=1,
                label="2026-27 Sem I",
                is_current=True
            )
            db.add(ay)
            await db.flush()
            await db.refresh(ay)

        # 3. Seed Branches (Full 9 Programs)
        branches_data = [
            ("AIML", "Artificial Intelligence & Machine Learning"),
            ("CS", "Computer Science & Engineering"),
            ("DS", "Data Science"),
            ("CSBS", "Computer Science & Business Systems"),
            ("IOT", "Internet of Things"),
            ("BS(DS)", "Bachelor of Science in Data Science"),
            ("MSC(DS)", "Master of Science in Data Science"),
            ("M.TECH", "Master of Technology"),
            ("MINORHONORS", "Minors & Honors Program"),
        ]
        branch_map = {}
        for code, bname in branches_data:
            stmt = select(Branch).where(
                Branch.institution_id == institution_id,
                Branch.code == code,
            )
            res = await db.execute(stmt)
            br = res.scalar_one_or_none()
            if not br:
                br = Branch(code=code, name=bname, dept_id=dept.id)
                db.add(br)
                await db.flush()
                await db.refresh(br)
            branch_map[code] = br.id

        # 4. Parse the explicitly supported V7 baseline workbook.
        try:
            excel_path = resolve_version_path("V7")
        except FileNotFoundError as ex:
            print(f"[Auto-Seed] {ex}. Falling back to git-tracked master JSON seed.")
            return await SeedService._seed_from_json(
                db, dept, ay, branch_map, institution_id=institution_id
            )
        parser: Optional[ExcelTimetableParser] = None
        parsed_result = None
        try:
            parser = ExcelTimetableParser()
            parsed_result = parser.parse_file(excel_path)
        except Exception as ex:
            print(f"[Auto-Seed] V7 Excel parsing failed ({ex}). Falling back to git-tracked master JSON seed.")
            parsed_result = None

        if not parsed_result or parser is None:
            print(f"[Auto-Seed] Baseline Excel file not found or unparseable. Falling back to git-tracked master JSON seed.")
            return await SeedService._seed_from_json(
                db, dept, ay, branch_map, institution_id=institution_id
            )

        # 5. Seed Sections
        section_map = {}
        for sname in parsed_result.sections.keys():
            # Derive Branch code from sname string
            if "CSBS" in sname:
                bcode = "CSBS"
            elif "IOT" in sname:
                bcode = "IOT"
            elif "MSC" in sname:
                bcode = "MSC(DS)"
            elif "MTECH" in sname or "M.TECH" in sname:
                bcode = "M.TECH"
            elif "BS(DS)" in sname or "BS" in sname:
                bcode = "BS(DS)"
            elif "DS" in sname:
                bcode = "DS"
            elif "CS" in sname:
                bcode = "CS"
            else:
                bcode = "AIML"

            # Derive Year level from sname string
            if sname.startswith("IV ") or sname.startswith("IV-") or sname.startswith("IV_"):
                ylevel = 4
            elif sname.startswith("III ") or sname.startswith("III-") or sname.startswith("III_"):
                ylevel = 3
            elif sname.startswith("II ") or sname.startswith("II-") or sname.startswith("II_"):
                ylevel = 2
            elif sname.startswith("I ") or sname.startswith("I-") or sname.startswith("I_"):
                ylevel = 1
            else:
                ylevel = 2

            label = (sname.split("-")[-1].strip() if "-" in sname else sname)[:10]
            brid = branch_map.get(bcode, list(branch_map.values())[0])

            anchor_code = get_section_anchor_room(sname)

            sec = Section(
                name=sname,
                label=label,
                year_level=ylevel,
                strength=60,
                branch_id=brid,
                academic_year_id=ay.id,
                anchor_room_code=anchor_code,
                is_active=True
            )
            db.add(sec)
            await db.flush()
            await db.refresh(sec)
            section_map[sname] = sec.id

        # 6. Seed Faculty Mappings (All 116 Faculty Members & Workload Limits)
        # faculty_mappings is {section: {subject: [faculty names]}} - the keys are
        # SECTION names, not people. Seeding the keys put 45 sections ("II AIML-A",
        # "I MSC(DS)") into the faculty table, so the agent could offer a section as
        # a substitute instructor. The instructors are the nested values.
        raw_faculty_names = {
            name
            for subject_map in parsed_result.faculty_mappings.values()
            for names in subject_map.values()
            for name in names
            # Drop legend placeholders like "***" that name no real person.
            if name and re.search(r"[A-Za-z]{2}", name)
        }
        # CRITICAL: Always unpack multiline / composite strings into individual normalized faculty
        all_faculty_names = set()
        for raw_fn in raw_faculty_names:
            for ind_fn in extract_individual_faculty_names(raw_fn):
                all_faculty_names.add(ind_fn)


        faculty_map = {}
        # Legend spellings drift from seeded names, so resolve on identity too.
        faculty_by_identity: Dict[str, int] = {}
        for fname in sorted(all_faculty_names):
            upper_name = fname.upper()
            if "DR." in upper_name or "DR " in upper_name or "PROF" in upper_name:
                desig = "Professor"
                max_h = 12
            elif "ASSOC" in upper_name:
                desig = "Associate Professor"
                max_h = 14
            else:
                desig = "Assistant Professor"
                max_h = 16

            fac = Faculty(
                name=fname,
                dept_id=dept.id,
                designation=desig,
                max_hours_per_week=max_h,
                is_external=False
            )
            db.add(fac)
            await db.flush()
            await db.refresh(fac)
            faculty_map[fname] = int(fac.id)
            faculty_by_identity[faculty_identity_key(fname)] = int(fac.id)


        # 7. Seed All Rooms from Canonical Physical Venues Seed
        room_map = {}
        venues_seed = load_physical_venues_seed()

        # Deduplicate by canonical room code
        seen_codes = set()
        for vkey, vdata in venues_seed.items():
            rcode = str(vdata.get("code") or vkey).strip()
            if not rcode or rcode in seen_codes:
                continue
            seen_codes.add(rcode)

            rtype = vdata.get("room_type", "classroom")
            rcap = int(vdata.get("capacity", 60))
            rfloor = str(vdata.get("floor", "6"))
            rblock = vdata.get("block", "Aryabhatta Bhavan / U-Block")
            rgpu = bool(vdata.get("gpu_capable", False))
            r_aliases = list(set(vdata.get("aliases", [rcode])))

            res_existing = await db.execute(select(Room).where(
                Room.institution_id == institution_id,
                Room.code == rcode,
            ))
            existing_room = res_existing.scalar_one_or_none()
            if not existing_room:
                room = Room(
                    dept_id=dept.id,
                    code=rcode,
                    room_type=rtype,
                    capacity=rcap,
                    floor=rfloor,
                    block=rblock,
                    gpu_capable=rgpu,
                    aliases=sorted(r_aliases),
                    is_available=True
                )
                db.add(room)
                await db.flush()
                room_map[rcode] = room.id
            else:
                room_map[rcode] = existing_room.id

        await db.flush()

        # Link Section.anchor_room_id now that rooms are committed
        for sname, sec_id in section_map.items():
            anchor_c = get_section_anchor_room(sname)
            if anchor_c and anchor_c in room_map:
                await db.execute(
                    _section_anchor_room_update(
                        sec_id,
                        room_map[anchor_c],
                        institution_id,
                    )
                )
        await db.flush()

        # Seed Combined Cohorts (The 26 Directives)
        for d in OFFICIAL_COMBINED_COHORT_DIRECTIVES:
            p_sec_id = section_map.get(d["primary_section"])
            d_rm_id = room_map.get(d.get("designated_room"))
            cc = CombinedCohort(
                code=d["id"],
                primary_section_id=p_sec_id,
                primary_section_name=d["primary_section"],
                secondary_section_names=d["secondary_sections"],
                subject_code=d["subject_code"],
                subject_name=d.get("subject_name", ""),
                designated_room_id=d_rm_id,
                designated_room_code=d.get("designated_room"),
                room_capacity_needed=d.get("room_capacity_needed", 72),
                is_active=True
            )
            db.add(cc)
        await db.flush()

        # Seed Campus Block Transit Costs
        for (b_from, b_to), penalty in _TRANSIT_COST.items():
            walk_min = 8 if penalty >= 40 else 0
            tc = BlockTransitCost(
                from_block=b_from,
                to_block=b_to,
                penalty_cost=penalty,
                walking_minutes=walk_min
            )
            db.add(tc)
        await db.flush()

        # Seed Institutional Slot Locks
        locks_data: List[Tuple[str, str, int, Optional[int], str]] = [
            ("COUNSELLING", "WED", 5, None, "Wednesday Period 5 locked for Student Mentoring & Counselling"),
            ("MINORS_HONORS", "WED", 7, None, "Wednesday Period 7 locked for Minors & Honors"),
            ("MINORS_HONORS", "WED", 8, None, "Wednesday Period 8 locked for Minors & Honors"),
            ("MINORS_HONORS", "THU", 7, None, "Thursday Period 7 locked for Minors & Honors"),
            ("MINORS_HONORS", "THU", 8, None, "Thursday Period 8 locked for Minors & Honors"),
            ("MAINTENANCE", "SAT", 7, None, "Saturday Period 7 GPU Lab Maintenance Window"),
            ("MAINTENANCE", "SAT", 8, None, "Saturday Period 8 GPU Lab Maintenance Window"),
        ]
        for day_str in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
            locks_data.append(("SL_EL", day_str, 1, 4, f"Year 4 {day_str} Period 1 Self Learning / Experiential Learning"))
            locks_data.append(("SL_EL", day_str, 2, 4, f"Year 4 {day_str} Period 2 Self Learning / Experiential Learning"))

        for ltype, lday, lper, lyr, ldesc in locks_data:
            sl = InstitutionalSlotLock(
                lock_type=ltype,
                day=lday,
                period=lper,
                target_year_level=lyr,
                description=ldesc,
                is_active=True
            )
            db.add(sl)
        await db.flush()

        # Invalidate constraint context cache so it refreshes with freshly seeded data
        try:
            ConstraintContextService.invalidate_cache()
        except Exception:
            pass

        # 8. Seed Default Time Slots (MON-SAT, Periods 1-8 + Breaks).
        # The helper takes the same tenant/global/REGULAR scope lock used by
        # editor writes before it reads or inserts any break intervals.
        slot_map = await SeedService._ensure_default_time_slots(db, institution_id)


        # 9. Seed Subjects from Master Subject Catalog & Curriculum
        subject_map: Dict[str, int] = {}
        
        # Seed all 103 canonical curriculum courses first
        cat_data = load_master_subject_catalog_seed()

        for c in cat_data:
            c_code = (c.get("code") or "").strip()
            if not c_code:
                continue
            sub_res = await db.execute(select(Subject).where(
                Subject.institution_id == institution_id,
                Subject.code == c_code,
            ))
            existing_sub = sub_res.scalar_one_or_none()
            if not existing_sub:
                new_sub = Subject(
                    dept_id=dept.id,
                    code=c_code,
                    full_name=c.get("full_name", c_code),
                    lecture_hours=c.get("lecture_hours", 3),
                    tutorial_hours=c.get("tutorial_hours", 0),
                    lab_hours=c.get("lab_hours", 0),
                    is_lab=c.get("is_lab", False),
                    gpu_required=c.get("gpu_required", False),
                    slot_type=c.get("slot_type", "L"),
                    requires_consecutive=c.get("requires_consecutive", 1),
                )
                db.add(new_sub)
                await db.flush()
                subject_map[c_code] = int(new_sub.id)
            else:
                subject_map[c_code] = int(existing_sub.id)

        # Map any remaining raw slots to canonical subject ID (explicit legacy seed path)
        _legacy_title_to_code = _load_master_subject_catalog(allow_legacy_aliases=True)[1]
        for slot in parsed_result.raw_entries:
            code = (slot.subject_code or "UNKNOWN").strip()
            if not code or code in subject_map:
                continue
            norm_code = _legacy_title_to_code.get(code, code)
            if norm_code in subject_map:
                subject_map[code] = subject_map[norm_code]
                continue
            stype = slot.subject_type or "L"
            is_lab = (stype in ("P", "LAB")) or "LAB" in code or "(P)" in code
            gpu = "GPU" in (slot.room or "").upper()
            sub = Subject(
                dept_id=dept.id,
                code=code,
                full_name=norm_code,
                lecture_hours=2 if not is_lab and stype == "L" else 0,
                tutorial_hours=2 if not is_lab and stype == "T" else 0,
                lab_hours=2 if is_lab else 0,
                is_lab=is_lab,
                gpu_required=gpu,
                slot_type=stype,
                requires_consecutive=2 if is_lab else 1,
            )
            db.add(sub)
            await db.flush()
            subject_map[code] = int(sub.id)

        await db.flush()

        # Seed SectionSubject mappings per section
        for sname, sec_slots in parsed_result.sections.items():
            sec_id = section_map.get(sname)
            if not sec_id:
                continue

            slots_by_sub: Dict[str, List[Any]] = defaultdict(list)
            for sl in sec_slots:
                c = (sl.subject_code or "").strip()
                if c:
                    slots_by_sub[c].append(sl)

            is_4th_sec = any(sname.upper().startswith(p) for p in ("IV ", "IV-", "IV_")) or " IV" in sname.upper()
            for c, s_list in slots_by_sub.items():
                if is_4th_sec and "22AM201" in c.upper():
                    continue
                sub_id = subject_map.get(c)
                if not sub_id:
                    continue

                l_count = sum(1 for s in s_list if s.subject_type == "L")
                t_count = sum(1 for s in s_list if s.subject_type == "T")
                p_count = sum(1 for s in s_list if s.subject_type in ("P", "LAB"))

                f_names = []
                for s in s_list:
                    for fn in (s.faculty_list or s.faculty_candidates):
                        if fn and fn not in f_names:
                            f_names.append(fn)
                f_ids = _resolve_faculty_ids(f_names, faculty_map, faculty_by_identity)
                primary_fid = f_ids[0] if f_ids else None

                # Fallback: For academic courses without explicit legend names in the sheet,
                # resolve from other sections teaching the same course or active department faculty pool
                INSTITUTIONAL_BLOCKS = {
                    "COUNSELLING", "MINORS/HONORS", "MINORS", "HONORS", 
                    "SL", "LIB", "LIBRARY", "CRT-FSD", "IDP", "OE", "TM"
                }
                norm_c = c.replace("(P)", "").replace("(T)", "").strip().upper()
                if not primary_fid and (l_count > 0 or t_count > 0 or p_count > 0) and norm_c not in INSTITUTIONAL_BLOCKS:
                    for other_s in parsed_result.raw_entries:
                        other_code = (other_s.subject_code or "").replace("(P)", "").replace("(T)", "").strip().upper()
                        if other_code == norm_c and (other_s.faculty_list or other_s.faculty_candidates):
                            cand_fids = _resolve_faculty_ids(other_s.faculty_list or other_s.faculty_candidates, faculty_map, faculty_by_identity)
                            if cand_fids:
                                primary_fid = cand_fids[0]
                                f_ids = cand_fids
                                break
                    if not primary_fid and faculty_map:
                        primary_fid = next(iter(faculty_map.values()))
                        f_ids = [primary_fid]

                is_lab = p_count > 0 or "(P)" in c or "LAB" in c
                consec = 3 if p_count >= 3 else (2 if p_count >= 2 else 1)

                ss_obj = SectionSubject(
                    section_id=sec_id,
                    subject_id=sub_id,
                    lecture_slots_needed=l_count,
                    tutorial_slots_needed=t_count,
                    lab_slots_needed=p_count,
                    lecture_faculty_id=primary_fid if l_count > 0 else None,
                    tutorial_faculty_id=primary_fid if t_count > 0 else None,
                    lab_lead_faculty_id=primary_fid if p_count > 0 else None,
                    lab_co_faculty_ids=f_ids[1:] if len(f_ids) > 1 else [],
                    lab_consecutive_override=consec if is_lab else None
                )
                db.add(ss_obj)
        await db.flush()

        # 10. Create the sole supported V7 current baseline.
        # Unset any current active version before setting V7 as current
        await _lock_tenant_timetable_outputs(db, institution_id)
        await db.execute(
            _unset_current_timetable_versions(ay.id, institution_id)
        )
        await db.flush()

        # Seed V7 (Active Baseline)
        tv7 = TimetableVersion(
            academic_year_id=ay.id,
            version_label="V7",
            valid_from=date(2026, 8, 17),
            # Keep the version a draft while its entries/faculty links are
            # seeded. The output-integrity trigger rejects writes to a current
            # version; promotion happens only after the artifact is complete.
            is_current=False,
            source="IMPORTED",
            notes="Official baseline imported from V7 Excel dataset (ACSE_TIMETABLE_V7.xlsx)"
        )
        db.add(tv7)
        await db.flush()
        await db.refresh(tv7)
        from app.services.timetable_output_integrity import lock_timetable_output_version
        await lock_timetable_output_version(
            db,
            institution_id=int(institution_id),
            version_id=int(tv7.id),
        )

        # 11. Seed Timetable Entries for V7 (Current Baseline)
        entries_count = 0
        for slot in parsed_result.raw_entries:
            sec_id = section_map.get(slot.section)
            ts_id = slot_map.get((slot.day, slot.period))
            rm_id = room_map.get(slot.room) if slot.room else None
            sub_id = subject_map.get((slot.subject_code or "").strip())

            if sec_id and ts_id:
                entry = TimetableEntry(
                    timetable_version_id=tv7.id,
                    section_id=sec_id,
                    time_slot_id=ts_id,
                    room_id=rm_id,
                    subject_id=sub_id,
                    entry_type=slot.subject_type,
                    raw_subject_text=slot.subject_code,
                    raw_room_text=slot.room or "",
                    faculty_ids=_resolve_faculty_ids(
                        slot.faculty_list or (slot.faculty_candidates[:1] if slot.faculty_candidates else []),
                        faculty_map,
                        faculty_by_identity
                    ),
                    span_periods=1
                )
                db.add(entry)
                await db.flush()
                for idx, fid in enumerate(entry.faculty_ids or []):
                    tef = TimetableEntryFaculty(
                        timetable_entry_id=entry.id,
                        faculty_id=fid,
                        role_type="LEAD" if idx == 0 else "CO_INSTRUCTOR"
                    )
                    db.add(tef)
                entries_count += 1
        await db.flush()

        await db.flush()
        print(f"[Auto-Seed Complete] Loaded {entries_count} timetable entries from the V7 baseline into PostgreSQL.")
        tv7.is_current = True
        await db.flush()
        return True

    @classmethod
    async def _seed_from_json(
        cls,
        db: AsyncSession,
        dept: Department,
        ay: AcademicYear,
        branch_map: Dict[str, int],
        *,
        institution_id: int,
    ) -> bool:
        """
        Graceful fallback seeder: Uses git-tracked master JSON (data/seed/demo_timetable_seed.json)
        when baseline Excel files are absent (e.g. fresh clones, Docker environments, collaborator PCs).
        """
        seed_data = get_seed_data()
        if not seed_data or not seed_data.get("sections"):
            print("[Auto-Seed Error] Master seed JSON could not be loaded!")
            return False

        print(f"[Auto-Seed] Seeding from git-tracked master JSON ({len(seed_data.get('sections', []))} sections, {len(seed_data.get('rooms', []))} rooms, {len(seed_data.get('faculty', []))} faculty, {len(seed_data.get('entries', []))} entries)...")

        # 1. Seed Sections
        section_map: Dict[str, int] = {}
        for s_info in seed_data.get("sections", []):
            sname = str(s_info.get("name") or s_info.get("id"))
            if "CSBS" in sname:
                bcode = "CSBS"
            elif "IOT" in sname:
                bcode = "IOT"
            elif "MSC" in sname:
                bcode = "MSC(DS)"
            elif "MTECH" in sname or "M.TECH" in sname:
                bcode = "M.TECH"
            elif "BS(DS)" in sname or "BS" in sname:
                bcode = "BS(DS)"
            elif "DS" in sname:
                bcode = "DS"
            elif "CS" in sname:
                bcode = "CS"
            else:
                bcode = "AIML"

            import re as _re
            _ym = _re.search(r"(?:^|[^A-Z])(IV|III|II)(?:$|[^A-Z])", sname.upper())
            ylevel = s_info.get("year_level") or ({"II": 2, "III": 3, "IV": 4}.get(_ym.group(1), 1) if _ym else 1)
            label = s_info.get("label") or (sname.split("-")[-1].strip() if "-" in sname else sname[-1])
            strength = s_info.get("strength") or (66 if "501" not in sname else 30)
            brid = branch_map.get(bcode, list(branch_map.values())[0])
            anchor_code = get_section_anchor_room(sname)

            sec = Section(
                name=sname,
                label=label,
                year_level=ylevel,
                strength=strength,
                branch_id=brid,
                academic_year_id=ay.id,
                anchor_room_code=anchor_code,
                is_active=True
            )
            db.add(sec)
            await db.flush()
            section_map[sname] = int(sec.id)

        # 2. Seed All Rooms from Canonical Physical Venues Seed
        room_map: Dict[str, int] = {}
        venues_seed = load_physical_venues_seed()

        seen_codes = set()
        for vkey, vdata in venues_seed.items():
            rcode = str(vdata.get("code") or vkey).strip()
            if not rcode or rcode in seen_codes:
                continue
            seen_codes.add(rcode)

            rtype = vdata.get("room_type", "classroom")
            rcap = int(vdata.get("capacity", 60))
            rfloor = str(vdata.get("floor", "6"))
            rblock = vdata.get("block", "Aryabhatta Bhavan / U-Block")
            rgpu = bool(vdata.get("gpu_capable", False))
            r_aliases = list(set(vdata.get("aliases", [rcode])))

            res_existing = await db.execute(select(Room).where(
                Room.institution_id == institution_id,
                Room.code == rcode,
            ))
            existing_room = res_existing.scalar_one_or_none()
            if not existing_room:
                room = Room(
                    dept_id=dept.id,
                    code=rcode,
                    room_type=rtype,
                    capacity=rcap,
                    floor=rfloor,
                    block=rblock,
                    gpu_capable=rgpu,
                    aliases=sorted(r_aliases),
                    is_available=True
                )
                db.add(room)
                await db.flush()
                room_map[rcode] = int(room.id)
            else:
                room_map[rcode] = int(existing_room.id)

        # Link Section.anchor_room_id
        for sname, sec_id in section_map.items():
            anchor_c = get_section_anchor_room(sname)
            if anchor_c and anchor_c in room_map:
                await db.execute(
                    _section_anchor_room_update(
                        sec_id,
                        room_map[anchor_c],
                        institution_id,
                    )
                )
        await db.flush()

        # 3. Seed Faculty
        faculty_map: Dict[str, int] = {}
        faculty_by_identity: Dict[str, int] = {}
        seen_emp_ids = set()

        for fac_data in seed_data.get("faculty", []):
            raw_fname = str(fac_data.get("name") or "").strip()
            if not raw_fname or raw_fname in ["***", "-", "NONE", "NA", "N/A"]:
                continue
            clean_fname = re.sub(r"^\([PT]\):", "", raw_fname).strip()
            desig = fac_data.get("designation") or ("Associate Professor" if "DR" in clean_fname.upper() else "Assistant Professor")
            max_h = fac_data.get("max_hours_per_week") or (14 if "DR" in clean_fname.upper() else 16)
            emp_id = fac_data.get("employee_id") or f"FAC-{len(faculty_map) + 1}"
            if emp_id in seen_emp_ids:
                emp_id = f"FAC-{len(faculty_map) + 1}"
            seen_emp_ids.add(emp_id)

            fac = Faculty(
                name=clean_fname,
                dept_id=dept.id,
                designation=desig,
                employee_id=emp_id,
                max_hours_per_week=max_h,
                is_external=False
            )
            db.add(fac)
            await db.flush()
            faculty_map[clean_fname] = int(fac.id)
            faculty_map[raw_fname] = int(fac.id)
            faculty_by_identity[faculty_identity_key(clean_fname)] = int(fac.id)
            faculty_by_identity[faculty_identity_key(raw_fname)] = int(fac.id)

        # 4. Seed Subjects
        subject_map: Dict[str, int] = {}
        for sub_info in seed_data.get("subjects", []):
            code = str(sub_info.get("code") or "")
            fname = str(sub_info.get("full_name") or code)
            sub = Subject(
                dept_id=dept.id,
                code=code,
                full_name=fname,
                lecture_hours=sub_info.get("lecture_hours", 3),
                tutorial_hours=sub_info.get("tutorial_hours", 0),
                lab_hours=sub_info.get("lab_hours", 0),
                is_lab=sub_info.get("is_lab", False),
                gpu_required=sub_info.get("gpu_required", False),
                slot_type=sub_info.get("slot_type", "L"),
                requires_consecutive=sub_info.get("requires_consecutive", 1)
            )
            db.add(sub)
            await db.flush()
            subject_map[code] = int(sub.id)

        # 5. Combined Cohorts
        for d in OFFICIAL_COMBINED_COHORT_DIRECTIVES:
            p_sec_id = section_map.get(d["primary_section"])
            d_rm_code = d.get("designated_room")
            d_rm_id = room_map.get(d_rm_code) if d_rm_code else None
            cc = CombinedCohort(
                code=d["id"],
                primary_section_id=p_sec_id,
                primary_section_name=d["primary_section"],
                secondary_section_names=d["secondary_sections"],
                subject_code=d["subject_code"],
                subject_name=d.get("subject_name", ""),
                designated_room_id=d_rm_id,
                designated_room_code=d_rm_code,
                room_capacity_needed=d.get("room_capacity_needed", 72),
                is_active=True
            )
            db.add(cc)
        await db.flush()

        # 6. Block Transit Costs
        for (b_from, b_to), penalty in _TRANSIT_COST.items():
            walk_min = 8 if penalty >= 40 else 0
            tc = BlockTransitCost(
                from_block=b_from,
                to_block=b_to,
                penalty_cost=penalty,
                walking_minutes=walk_min
            )
            db.add(tc)
        await db.flush()

        # 7. Institutional Slot Locks
        locks_data: List[Tuple[str, str, int, Optional[int], str]] = [
            ("COUNSELLING", "WED", 5, None, "Wednesday Period 5 locked for Student Mentoring & Counselling"),
            ("MINORS_HONORS", "WED", 7, None, "Wednesday Period 7 locked for Minors & Honors"),
            ("MINORS_HONORS", "WED", 8, None, "Wednesday Period 8 locked for Minors & Honors"),
            ("MINORS_HONORS", "THU", 7, None, "Thursday Period 7 locked for Minors & Honors"),
            ("MINORS_HONORS", "THU", 8, None, "Thursday Period 8 locked for Minors & Honors"),
            ("MAINTENANCE", "SAT", 7, None, "Saturday Period 7 GPU Lab Maintenance Window"),
            ("MAINTENANCE", "SAT", 8, None, "Saturday Period 8 GPU Lab Maintenance Window"),
        ]
        for day_str in ["MON", "TUE", "WED", "THU", "FRI", "SAT"]:
            locks_data.append(("SL_EL", day_str, 1, 4, f"Year 4 {day_str} Period 1 Self Learning / Experiential Learning"))
            locks_data.append(("SL_EL", day_str, 2, 4, f"Year 4 {day_str} Period 2 Self Learning / Experiential Learning"))

        for ltype, lday, lper, lyr, ldesc in locks_data:
            sl = InstitutionalSlotLock(
                lock_type=ltype,
                day=lday,
                period=lper,
                target_year_level=lyr,
                description=ldesc,
                is_active=True
            )
            db.add(sl)
        await db.flush()

        # 8. Time Slots
        slot_map = await SeedService._ensure_default_time_slots(db, institution_id)

        # 9. Timetable Version V7 (development fallback data)
        tv7 = TimetableVersion(
            academic_year_id=ay.id,
            version_label="V7",
            valid_from=date(2026, 8, 17),
            # Seed all timetable rows while this version is still a draft;
            # promote after entries and faculty links have been flushed.
            is_current=False,
            source="IMPORTED",
            notes="Development V7 baseline fallback from git-tracked master JSON; not the official V7 workbook import"
        )
        db.add(tv7)
        await db.flush()
        await db.refresh(tv7)
        await _lock_tenant_timetable_outputs(db, int(dept.institution_id))

        # 10. Timetable Entries & TimetableEntryFaculty
        entries_count = 0
        for entry_info in seed_data.get("entries", []):
            sec_id = section_map.get(entry_info.get("section"))
            ts_id = slot_map.get((entry_info.get("day"), entry_info.get("period")))
            rm_id = room_map.get(entry_info.get("room")) if entry_info.get("room") else None
            sub_code = entry_info.get("subject", "")
            sub_id = subject_map.get(sub_code)

            if sec_id and ts_id:
                fac_names = entry_info.get("faculty") or []
                if isinstance(fac_names, str):
                    fac_names = [fac_names]
                fac_ids = _resolve_faculty_ids(fac_names, faculty_map, faculty_by_identity)

                entry = TimetableEntry(
                    timetable_version_id=tv7.id,
                    section_id=sec_id,
                    time_slot_id=ts_id,
                    room_id=rm_id,
                    subject_id=sub_id,
                    entry_type=entry_info.get("entry_type", "L"),
                    raw_subject_text=sub_code,
                    raw_room_text=entry_info.get("room") or "",
                    faculty_ids=fac_ids,
                    span_periods=entry_info.get("span_periods", 1),
                    version_token=1
                )
                db.add(entry)
                await db.flush()

                for idx, fid in enumerate(fac_ids):
                    tef = TimetableEntryFaculty(
                        timetable_entry_id=entry.id,
                        faculty_id=fid,
                        role_type="LEAD" if idx == 0 else "CO_INSTRUCTOR"
                    )
                    db.add(tef)

                entries_count += 1

        await db.flush()
        await db.execute(_unset_current_timetable_versions(ay.id, int(dept.institution_id)))
        tv7.is_current = True
        await db.flush()
        print(f"[Auto-Seed Complete] Loaded {entries_count} timetable entries from master JSON seed into PostgreSQL.")

        try:
            ConstraintContextService.invalidate_cache()
        except Exception:
            pass

        return True
