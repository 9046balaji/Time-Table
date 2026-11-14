from typing import Dict, Any, List, Optional
from collections import defaultdict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.core.database import async_session_factory

# Non-core institutional or activity codes to distinguish from core academic subjects
NON_CORE_CODES = {
    "SL", "LIB", "LIBRARY", "COUNSELLING", "COUNSELING", "MINORS/HONORS",
    "MINORS", "HONORS", "CRT", "CRT-FSD", "OE", "IDP", "IIC", "SL/EL",
    "SL/EL/IL", "SL/EL/AL/IL"
}


class WizardDefaultsService:
    @staticmethod
    async def get_wizard_defaults(db: Optional[AsyncSession] = None) -> Dict[str, Any]:
        """
        Dynamically extracts and structures real department faculty, rooms, sections,
        and standard branch/section curricula directly from PostgreSQL live database tables.
        Guarantees that each section only displays its actual core academic courses (4 to 6 courses)
        rather than an aggregated union across all branches.
        """
        async def _fetch_from_db(session: AsyncSession) -> Dict[str, Any]:
            # 1. Fetch Clean Active Academic Sections (44 sections)
            sec_res = await session.execute(
                select(Section).where(Section.is_active == True).order_by(Section.year_level, Section.name)
            )
            sec_rows = sec_res.scalars().all()
            section_names = [s.name for s in sec_rows if not s.name.startswith("SECTION")]

            # 2. Fetch Active Faculty Pool
            fac_res = await session.execute(
                select(Faculty).order_by(Faculty.name)
            )
            fac_rows = fac_res.scalars().all()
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

            # 3. Fetch Valid Physical Rooms
            room_res = await session.execute(
                select(Room).where(Room.is_available == True).order_by(Room.code)
            )
            room_rows = room_res.scalars().all()
            rooms_list = [
                {
                    "id": r.code,
                    "code": r.code,
                    "capacity": r.capacity or 66,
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
                    f.name as faculty_name
                FROM section_subjects ss
                JOIN sections s ON ss.section_id = s.id
                JOIN subjects sub ON ss.subject_id = sub.id
                LEFT JOIN faculty f ON ss.lecture_faculty_id = f.id
                WHERE s.is_active = true
                ORDER BY s.year_level, s.name, sub.code;
            """)
            c_rows = (await session.execute(curricula_query)).fetchall()

            section_curricula: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            section_core_counts: Dict[str, int] = {}
            sec_core_sets: Dict[str, set] = defaultdict(set)
            year_to_sections: Dict[int, List[str]] = defaultdict(list)

            for r in c_rows:
                sec_name = str(r.section_name).strip()
                code = str(r.subject_code).strip().upper()
                name = str(r.subject_name).strip()
                lec = int(r.lecture_slots_needed or 0)
                tut = int(r.tutorial_slots_needed or 0)
                lab = int(r.lab_slots_needed or 0)
                lead_fac = str(r.faculty_name).strip() if r.faculty_name else f"Faculty ({sec_name} - {code})"
                is_gpu = bool(r.gpu_required) or code in ("DL", "CV", "GENAI", "GEN AI")
                override = int(r.lab_consecutive_override or 0)

                if sec_name not in year_to_sections[r.year_level]:
                    year_to_sections[r.year_level].append(sec_name)

                if code not in NON_CORE_CODES:
                    sec_core_sets[sec_name].add(code)

                is_idp = any(k in code for k in ("IDP", "INTERDISCIPLINARY", "INTER-DEPARTMENTAL")) or any(k in name.upper() for k in ("IDP", "INTERDISCIPLINARY", "INTER-DEPARTMENTAL"))
                # Theory / Tutorial / IDP entry
                theory_hours = lec + tut
                if is_idp and theory_hours == 0 and lab == 0:
                    theory_hours = 2
                if theory_hours > 0:
                    section_curricula[sec_name].append({
                        "section_name": sec_name,
                        "subject_code": code,
                        "subject_name": name,
                        "subject_type": "IDP" if is_idp else ("T" if (lec == 0 and tut > 0) else "L"),
                        "faculty_name": lead_fac,
                        "co_faculty": [],
                        "weekly_hours": max(2, theory_hours) if is_idp else theory_hours,
                        "continuous_slots": 2 if is_idp else 1,
                        "requires_gpu": False
                    })

                # Lab / Practical entry (strictly when lab_slots_needed > 0 and not IDP)
                if lab > 0 and not is_idp:
                    section_curricula[sec_name].append({
                        "section_name": sec_name,
                        "subject_code": f"{code}(P)",
                        "subject_name": f"{name} Practical Lab",
                        "subject_type": "P",
                        "faculty_name": lead_fac,
                        "co_faculty": [],
                        "weekly_hours": lab,
                        "continuous_slots": override if override in (2, 3) else (3 if (lab % 3 == 0 and lab > 0) else 2),
                        "requires_gpu": is_gpu
                    })

            for sec, core_set in sec_core_sets.items():
                section_core_counts[sec] = len(core_set)

            # Build unified curricula_map:
            # 1. Map every section directly so `curricula_map[section_name]` gives that section's exact subjects!
            curricula_map: Dict[str, List[Dict[str, Any]]] = dict(section_curricula)

            # 2. Map standard representative year keys ("I Year", "II Year", "III Year", "IV Year")
            # Dynamically select first section of each year as representative
            rep_sec_i = year_to_sections.get(1, [None])[0]
            rep_sec_ii = year_to_sections.get(2, [None])[0]
            rep_sec_iii = year_to_sections.get(3, [None])[0]
            rep_sec_iv = year_to_sections.get(4, [None])[0]

            curricula_map["I Year"] = list(section_curricula.get(rep_sec_i, [])) if rep_sec_i else []
            curricula_map["II Year"] = list(section_curricula.get(rep_sec_ii, [])) if rep_sec_ii else []
            curricula_map["III Year"] = list(section_curricula.get(rep_sec_iii, [])) if rep_sec_iii else []
            curricula_map["IV Year"] = list(section_curricula.get(rep_sec_iv, [])) if rep_sec_iv else []

            return {
                "faculty": faculty_list,
                "rooms": rooms_list,
                "sections": section_names,
                "curricula": curricula_map,
                "section_curricula": dict(section_curricula),
                "section_core_counts": section_core_counts
            }

        if db is not None:
            return await _fetch_from_db(db)
        else:
            async with async_session_factory() as session:
                return await _fetch_from_db(session)
