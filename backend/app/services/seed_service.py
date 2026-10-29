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

from parser.excel_parser import ExcelTimetableParser, resolve_v5_path, resolve_version_path
from backend.solver.conflict_checker import faculty_identity_key
from backend.solver.combined_cohorts import OFFICIAL_COMBINED_COHORT_DIRECTIVES, get_section_anchor_room
from backend.solver.campus_spatial_matrix import _TRANSIT_COST
from backend.parser.normalizer import SUBJECT_TITLE_TO_CODE, extract_individual_faculty_names
from app.services.constraint_context_service import ConstraintContextService
from app.core.seed_cache import get_seed_data

V5_FILE_PATH = "time_table/ACSE TIMETABLE (V5)  - W.e.f 15-7-2026.xlsx"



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

class SeedService:
    CUSTOM_SEED_ALIASES: Dict[str, List[str]] = {
        "AFTF-7E": ["ATF-07", "AFTF-7E (U-BLOCK)", "AFTF-07E", "AFTF7E", "ATF07"],
        "AFTF-13": ["AFTF-13 (U-BLOCK)", "AFTF13"],
        "AFTF-14": ["AFTF14"],
        "AFTF-12": ["AFTF12"],
        "AFF-09": ["AFF09", "AFF-9"],
        "AFF-10": ["AFF10"],
        "LAB 1": ["LAB-1", "LIB-LAB-1", "Library Lab-1", "LIBRARY LAB-1", "LIBLAB1"],
        "LAB 2": ["LAB-2", "LIB-LAB-2", "Library Lab-2", "LIBRARY LAB-2", "LIBLAB2"],
        "514-A": ["514A", "NB514-A", "NB514A"],
        "514-B": ["514B", "NB514-B", "NB514B"],
        "501-A": ["501A", "NB501-A", "NB501A"],
        "619-A": ["619A", "NB619-A", "NB619A"],
    }

    @staticmethod
    async def auto_seed_if_empty(db: AsyncSession, force: bool = False) -> bool:
        if not force:
            # Check if sections, faculty, rooms, subjects, and section_subjects tables have full records
            res_sec = await db.execute(select(func.count(Section.id)))
            sec_count = res_sec.scalar() or 0

            res_fac = await db.execute(select(func.count(Faculty.id)))
            fac_count = res_fac.scalar() or 0

            res_rm = await db.execute(select(func.count(Room.id)))
            room_count = res_rm.scalar() or 0

            res_sub = await db.execute(select(func.count(Subject.id)))
            sub_count = res_sub.scalar() or 0

            res_ss = await db.execute(select(func.count(SectionSubject.id)))
            ss_count = res_ss.scalar() or 0

            res_v7 = await db.execute(select(TimetableVersion).where(TimetableVersion.version_label == "V7"))
            v7_version = res_v7.scalar_one_or_none()

            if sec_count >= 40 and fac_count >= 80 and room_count >= 30 and sub_count >= 50 and ss_count >= 200 and v7_version:
                print(f"[Auto-Seed] Database fully seeded with V7 baseline ({sec_count} sections, {fac_count} faculty, {room_count} rooms, {sub_count} subjects, {ss_count} curricula). Skipping.")
                return False

            print(f"[Auto-Seed] Incomplete or outdated database detected ({sec_count} sections, {fac_count} faculty, {room_count} rooms, {sub_count} subjects, {ss_count} curricula, V7={bool(v7_version)}). Re-seeding full V7 master dataset...")
        
        await db.execute(delete(TimetableEntryFaculty))
        await db.execute(delete(TimetableEntry))
        await db.execute(delete(TimetableVersion))
        await db.execute(delete(SectionSubject))
        await db.execute(delete(ClashReport))
        await db.execute(delete(CombinedCohort))
        await db.execute(delete(BlockTransitCost))
        await db.execute(delete(InstitutionalSlotLock))
        await db.execute(delete(Section))
        await db.execute(delete(Faculty))
        await db.execute(delete(Room))
        await db.execute(delete(Subject))
        await db.commit()


        # 1. Seed Department
        dept_stmt = select(Department).where(Department.code == "ACSE")
        res = await db.execute(dept_stmt)
        dept = res.scalar_one_or_none()
        if not dept:
            dept = Department(
                code="ACSE",
                name="Department of Advanced Computer Science & Engineering",
                program_type="UG"
            )
            db.add(dept)
            await db.commit()
            await db.refresh(dept)

        # 2. Seed Academic Year
        ay_stmt = select(AcademicYear).where(AcademicYear.label == "2026-27 Sem I")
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
            await db.commit()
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
            stmt = select(Branch).where(Branch.code == code)
            res = await db.execute(stmt)
            br = res.scalar_one_or_none()
            if not br:
                br = Branch(code=code, name=bname, dept_id=dept.id)
                db.add(br)
                await db.commit()
                await db.refresh(br)
            branch_map[code] = br.id

        # 4. Parse V5 Excel file using resolve_v5_path
        excel_path = resolve_v5_path()
        parser: Optional[ExcelTimetableParser] = None
        parsed_result = None
        if os.path.exists(excel_path):
            try:
                parser = ExcelTimetableParser()
                parsed_result = parser.parse_file(excel_path)
            except Exception as ex:
                print(f"[Auto-Seed] Excel parsing failed ({ex}). Falling back to git-tracked master JSON seed.")
                parsed_result = None

        if not parsed_result or parser is None:
            print(f"[Auto-Seed] Baseline Excel file not found or unparseable. Falling back to git-tracked master JSON seed.")
            return await SeedService._seed_from_json(db, dept, ay, branch_map)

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
            await db.commit()
            await db.refresh(sec)
            section_map[sname] = sec.id

        # Parse 4th Year Excel if available (19 sections sec1..sec19)
        yr4_path = os.path.join(os.path.dirname(excel_path), "4th yr TT 17TH JULY.xlsx")
        if parser is not None and os.path.exists(yr4_path):
            try:
                yr4_parsed = parser.parse_file(yr4_path)
                for sname in yr4_parsed.sections.keys():
                    if sname not in section_map:
                        anchor_code = get_section_anchor_room(sname)
                        sec = Section(
                            name=sname,
                            label=sname[:10],
                            year_level=4,
                            strength=60,
                            branch_id=branch_map.get("CS", list(branch_map.values())[0]),
                            academic_year_id=ay.id,
                            anchor_room_code=anchor_code,
                            is_active=True
                        )
                        db.add(sec)
                        await db.commit()
                        await db.refresh(sec)
                        section_map[sname] = sec.id
            except Exception as ex:
                print(f"[Auto-Seed Warning] Could not parse 4th Year Excel: {ex}")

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
        seed_dir = os.path.abspath("data/seed")
        for sname_json in ["original_v5_faculty.json", "original_v4_faculty.json"]:
            spath = os.path.join(seed_dir, sname_json)
            if os.path.exists(spath):
                try:
                    with open(spath, "r", encoding="utf-8") as f:
                        f_data = json.load(f)
                        if isinstance(f_data, dict):
                            raw_faculty_names.update(f_data.keys())
                        elif isinstance(f_data, list):
                            for fitem in f_data:
                                fn = fitem.get("name") if isinstance(fitem, dict) else str(fitem)
                                if fn:
                                    raw_faculty_names.add(fn)
                except Exception as ex:
                    print(f"[Auto-Seed Warning] Could not load faculty seed {sname_json}: {ex}")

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
            await db.commit()
            await db.refresh(fac)
            faculty_map[fname] = int(fac.id)
            faculty_by_identity[faculty_identity_key(fname)] = int(fac.id)


        # 7. Seed All 40 Rooms & Building Blocks
        room_map = {}
        all_rooms = [
            ("601", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("602", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("604", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("605", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("606", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("607", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("608", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("611", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("612", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("613", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("614", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("615", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("616", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("617", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("618", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("619", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("619-A", "classroom", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("215", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("216", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("217", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("218", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("219", "classroom", 66, "2", "Divisional Bhavan / H-Block", False),
            ("402", "classroom", 60, "4", "Aryabhatta Bhavan / U-Block", False),
            ("418", "classroom", 60, "4", "Aryabhatta Bhavan / U-Block", False),
            ("501", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("501-A", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("502", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("514", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("514-A", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("514-B", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("518", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("519-A", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("AFTF-12", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFTF-13", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFTF-14", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFTF-7E", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFF-09", "project_room", 35, "AFF", "Aryabhatta Bhavan / U-Block", False),
            ("AFF-10", "project_room", 35, "AFF", "Aryabhatta Bhavan / U-Block", False),
            ("LAB 1", "computer_lab", 60, "2", "Central Library", False),
            ("LAB 2", "computer_lab", 60, "2", "Central Library", False),
            ("/AL/IL", "activity_room", 50, "1", "A-Block", False),
            ("A-Block First Floor", "activity_room", 60, "1", "A-Block", False),
            ("VIRTUAL_LIBRARY", "virtual_room", 100, "1", "Central Library", False),
        ]

        custom_seed_aliases = SeedService.CUSTOM_SEED_ALIASES

        for rcode, rtype, rcap, rfloor, rblock, rgpu in all_rooms:
            r_aliases = set()
            if rcode.isdigit():
                r_aliases.add(f"NB{rcode}")
                r_aliases.add(f"NB-{rcode}")
            elif rcode.startswith("NB") and rcode[2:].isdigit():
                r_aliases.add(rcode[2:])
                r_aliases.add(f"NB-{rcode[2:]}")
            elif "-" in rcode:
                r_aliases.add(rcode.replace("-", ""))

            if rcode in custom_seed_aliases:
                r_aliases.update(custom_seed_aliases[rcode])

            room = Room(
                dept_id=dept.id,
                code=rcode,
                room_type=rtype,
                capacity=rcap,
                floor=rfloor,
                block=rblock,
                gpu_capable=rgpu,
                aliases=sorted(list(r_aliases)),
                is_available=True
            )
            db.add(room)
            await db.commit()
            await db.refresh(room)
            room_map[rcode] = room.id

        # Link Section.anchor_room_id now that rooms are committed
        for sname, sec_id in section_map.items():
            anchor_c = get_section_anchor_room(sname)
            if anchor_c and anchor_c in room_map:
                await db.execute(
                    update(Section)
                    .where(Section.id == sec_id)
                    .values(anchor_room_id=room_map[anchor_c])
                )
        await db.commit()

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
        await db.commit()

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
        await db.commit()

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
        await db.commit()

        # Invalidate constraint context cache so it refreshes with freshly seeded data
        try:
            ConstraintContextService.invalidate_cache()
        except Exception:
            pass

        # 8. Seed Default Time Slots (MON-SAT, Periods 1-8 + Breaks)
        slot_map: Dict[Tuple[str, int], int] = {}
        res_ts = await db.execute(select(TimeSlot))
        existing_slots = res_ts.scalars().all()

        if existing_slots:
            for ts in existing_slots:
                if ts.period is not None:
                    slot_map[(str(ts.day), int(ts.period))] = int(ts.id)
        else:
            days = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
            times = [
                (1, time(8, 15), time(9, 5), False),
                (2, time(9, 5), time(9, 55), False),
                (None, time(9, 55), time(10, 10), True), # Tea Break
                (3, time(10, 10), time(11, 0), False),
                (4, time(11, 0), time(11, 50), False),
                (5, time(11, 50), time(12, 40), False),
                (None, time(12, 40), time(13, 40), True), # Lunch Break
                (6, time(13, 40), time(14, 30), False),
                (7, time(14, 30), time(15, 20), False),
                (8, time(15, 20), time(16, 5), False),
            ]
            for d in days:
                for p, st, et, is_b in times:
                    ts = TimeSlot(
                        day=d,
                        period=p,
                        start_time=st,
                        end_time=et,
                        is_blocked=is_b,
                        slot_label="TEA BREAK" if p is None and st == time(9, 55) else ("LUNCH BREAK" if is_b else f"Period {p}")
                    )
                    db.add(ts)
                    await db.commit()
                    await db.refresh(ts)
                    if p is not None:
                        slot_map[(d, p)] = int(ts.id)


        # 9. Seed Subjects from Master Subject Catalog & Curriculum
        subject_map: Dict[str, int] = {}
        
        # Seed all 103 canonical curriculum courses first
        seed_paths = [
            "data/seed/master_subject_catalog.json",
            "/app/data/seed/master_subject_catalog.json",
            os.path.join(os.path.dirname(__file__), "../../../data/seed/master_subject_catalog.json"),
        ]
        cat_data = []
        for sp in seed_paths:
            if os.path.isfile(sp):
                try:
                    with open(sp, "r", encoding="utf-8") as f:
                        cat_data = json.load(f)
                    break
                except Exception:
                    pass

        for c in cat_data:
            c_code = (c.get("code") or "").strip()
            if not c_code:
                continue
            sub_res = await db.execute(select(Subject).where(Subject.code == c_code))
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

        # Map any remaining raw slots to canonical subject ID
        for slot in parsed_result.raw_entries:
            code = (slot.subject_code or "UNKNOWN").strip()
            if not code or code in subject_map:
                continue
            norm_code = SUBJECT_TITLE_TO_CODE.get(code, code)
            if norm_code in subject_map:
                subject_map[code] = subject_map[norm_code]
                continue
            stype = slot.subject_type or "L"
            is_lab = (stype in ("P", "LAB")) or "LAB" in code or "(P)" in code
            gpu = "AFTF" in (slot.room or "")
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

        await db.commit()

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

            for c, s_list in slots_by_sub.items():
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
        await db.commit()

        # 10. Create Timetable Versions (V7 Current Baseline, V5 and V3 Historical)
        # Unset any current active version before setting V7 as current
        await db.execute(
            update(TimetableVersion)
            .where(TimetableVersion.academic_year_id == ay.id)
            .values(is_current=False)
        )
        await db.commit()

        # Seed V7 (Active Baseline)
        tv7 = TimetableVersion(
            academic_year_id=ay.id,
            version_label="V7",
            valid_from=date(2026, 8, 17),
            is_current=True,
            source="IMPORTED",
            notes="Official baseline imported from V7 Excel dataset (ACSE_TIMETABLE_V7.xlsx)"
        )
        db.add(tv7)
        await db.commit()
        await db.refresh(tv7)

        # Seed V5 (Historical)
        tv5 = TimetableVersion(
            academic_year_id=ay.id,
            version_label="V5",
            valid_from=date(2026, 7, 15),
            is_current=False,
            source="IMPORTED",
            notes="Historical baseline imported from V5 Excel dataset"
        )
        db.add(tv5)
        await db.commit()
        await db.refresh(tv5)

        # Seed V3 (Historical)
        tv3 = TimetableVersion(
            academic_year_id=ay.id,
            version_label="V3",
            valid_from=date(2026, 7, 13),
            is_current=False,
            source="IMPORTED",
            notes="Previous revision imported from V3 Excel dataset"
        )
        db.add(tv3)
        await db.commit()
        await db.refresh(tv3)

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
        await db.commit()

        # 11. Seed Timetable Entries for V3
        v3_path = resolve_version_path("V3")
        if os.path.exists(v3_path):
            parsed_v3 = parser.parse_file(v3_path)
            for slot in parsed_v3.raw_entries:
                sec_id = section_map.get(slot.section)
                ts_id = slot_map.get((slot.day, slot.period))
                rm_id = room_map.get(slot.room) if slot.room else None

                if sec_id and ts_id:
                    entry = TimetableEntry(
                        timetable_version_id=tv3.id,
                        section_id=sec_id,
                        time_slot_id=ts_id,
                        room_id=rm_id,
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


        await db.commit()
        print(f"[Auto-Seed Complete] Loaded {entries_count} timetable entries across V5 and V3 versions into PostgreSQL.")
        return True

    @classmethod
    async def _seed_from_json(
        cls,
        db: AsyncSession,
        dept: Department,
        ay: AcademicYear,
        branch_map: Dict[str, int]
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

            ylevel = s_info.get("year_level") or (2 if "II " in sname else (3 if "III " in sname else (4 if "IV " in sname else 1)))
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

        # 2. Seed All 40 Rooms
        room_map: Dict[str, int] = {}
        all_rooms_list = [
            ("601", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("602", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("604", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("605", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("606", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("607", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("608", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("611", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("612", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("613", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("614", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("615", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("616", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("617", "computer_lab", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("618", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("619", "classroom", 66, "6", "Aryabhatta Bhavan / U-Block", False),
            ("619-A", "classroom", 60, "6", "Aryabhatta Bhavan / U-Block", False),
            ("215", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("216", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("217", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("218", "classroom", 60, "2", "Divisional Bhavan / H-Block", False),
            ("219", "classroom", 66, "2", "Divisional Bhavan / H-Block", False),
            ("402", "classroom", 60, "4", "Aryabhatta Bhavan / U-Block", False),
            ("418", "classroom", 60, "4", "Aryabhatta Bhavan / U-Block", False),
            ("501", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("501-A", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("502", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("514", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("514-A", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("514-B", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("518", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("519-A", "classroom", 60, "5", "Aryabhatta Bhavan / U-Block", False),
            ("AFTF-12", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFTF-13", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFTF-14", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFTF-7E", "gpu_lab", 72, "AFTF", "Aryabhatta Bhavan / U-Block", True),
            ("AFF-09", "project_room", 35, "AFF", "Aryabhatta Bhavan / U-Block", False),
            ("AFF-10", "project_room", 35, "AFF", "Aryabhatta Bhavan / U-Block", False),
            ("LAB 1", "computer_lab", 60, "2", "Central Library", False),
            ("LAB 2", "computer_lab", 60, "2", "Central Library", False),
            ("/AL/IL", "activity_room", 50, "1", "A-Block", False),
            ("A-Block First Floor", "activity_room", 60, "1", "A-Block", False),
            ("VIRTUAL_LIBRARY", "virtual_room", 100, "1", "Central Library", False),
        ]

        for rcode, rtype, rcap, rfloor, rblock, rgpu in all_rooms_list:
            r_aliases = set()
            if rcode.isdigit():
                r_aliases.add(f"NB{rcode}")
                r_aliases.add(f"NB-{rcode}")
            elif rcode.startswith("NB") and rcode[2:].isdigit():
                r_aliases.add(rcode[2:])
                r_aliases.add(f"NB-{rcode[2:]}")
            elif "-" in rcode:
                r_aliases.add(rcode.replace("-", ""))

            if rcode in SeedService.CUSTOM_SEED_ALIASES:
                r_aliases.update(SeedService.CUSTOM_SEED_ALIASES[rcode])

            room = Room(
                dept_id=dept.id,
                code=rcode,
                room_type=rtype,
                capacity=rcap,
                floor=rfloor,
                block=rblock,
                gpu_capable=rgpu,
                aliases=sorted(list(r_aliases)),
                is_available=True
            )
            db.add(room)
            await db.flush()
            room_map[rcode] = int(room.id)

        # Link Section.anchor_room_id
        for sname, sec_id in section_map.items():
            anchor_c = get_section_anchor_room(sname)
            if anchor_c and anchor_c in room_map:
                await db.execute(
                    update(Section)
                    .where(Section.id == sec_id)
                    .values(anchor_room_id=room_map[anchor_c])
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
            emp_id = fac_data.get("employee_id") or f"VF-ACSE-{len(faculty_map) + 1}"
            if emp_id in seen_emp_ids:
                emp_id = f"VF-ACSE-{len(faculty_map) + 1}"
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
        slot_map: Dict[Tuple[str, int], int] = {}
        res_ts = await db.execute(select(TimeSlot))
        existing_slots = res_ts.scalars().all()
        if existing_slots:
            for ts in existing_slots:
                if ts.period is not None:
                    slot_map[(str(ts.day), int(ts.period))] = int(ts.id)
        else:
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
            for d in days:
                for p, st, et, is_b in times:
                    ts = TimeSlot(
                        day=d,
                        period=p,
                        start_time=st,
                        end_time=et,
                        is_blocked=is_b,
                        slot_label="TEA BREAK" if p is None and st == time(9, 55) else ("LUNCH BREAK" if is_b else f"Period {p}")
                    )
                    db.add(ts)
                    await db.flush()
                    if p is not None:
                        slot_map[(d, p)] = int(ts.id)

        # 9. Timetable Version V5
        tv5 = TimetableVersion(
            academic_year_id=ay.id,
            version_label="V5",
            valid_from=date(2026, 7, 15),
            is_current=True,
            source="IMPORTED",
            notes="Baseline imported from git-tracked master JSON seed"
        )
        db.add(tv5)
        await db.flush()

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
                    timetable_version_id=tv5.id,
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

        await db.commit()
        print(f"[Auto-Seed Complete] Loaded {entries_count} timetable entries from master JSON seed into PostgreSQL.")

        try:
            ConstraintContextService.invalidate_cache()
        except Exception:
            pass

        return True
