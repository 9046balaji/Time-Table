import asyncio
from typing import Any
from app.core.database import async_session_factory
from app.models.timetable import TimetableEntry
from app.models.room import Room
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.subject import Subject
from app.models.faculty import Faculty
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from itertools import combinations

async def check():
    async with async_session_factory() as db:
        res = await db.execute(
            select(TimetableEntry)
            .options(
                selectinload(TimetableEntry.time_slot),
                selectinload(TimetableEntry.faculty_assignments).selectinload(TimetableEntryFaculty.faculty)
            )
            .where(TimetableEntry.timetable_version_id == 113)
        )
        entries = res.scalars().all()
        blocked_facs = set()
        for e in entries:
            t = e.time_slot
            if not t:
                continue
            day_p = f"{t.day}_{t.period}".upper()
            for fa in e.faculty_assignments:
                if fa.faculty and fa.faculty.name:
                    blocked_facs.add((fa.faculty.name.strip().upper(), day_p))

        sec_q = await db.execute(select(Section).where(Section.name == 'IV AIML-C'))
        sec = sec_q.scalar_one()

        ss_q = await db.execute(
            select(SectionSubject, Subject, Faculty)
            .join(Subject, SectionSubject.subject_id == Subject.id)
            .outerjoin(Faculty, SectionSubject.lecture_faculty_id == Faculty.id)
            .where(SectionSubject.section_id == sec.id)
        )

        section_subjects: list[dict[str, Any]] = []
        for ss, sub, fac in ss_q.all():
            stype = sub.slot_type or 'L'
            sub_code = sub.code.strip().upper()
            is_self = any(k in sub_code for k in ('SL', 'LIB', 'MINORS', 'HONORS', 'COUNSELLING', 'CRT'))
            fn = f"MENTOR ({sec.name})" if is_self else (fac.name if fac else None)
            if (ss.lecture_slots_needed or 0) > 0:
                section_subjects.append({
                    'section_id': sec.name, 'subject_id': f"{sec.name}_{sub.code}_L", 'subject_code': sub.code,
                    'subject_type': 'L' if not is_self else stype, 'total_slots_needed': ss.lecture_slots_needed,
                    'faculty_name': fn, 'continuous_slots': 1
                })
            if (ss.lab_slots_needed or 0) > 0:
                section_subjects.append({
                    'section_id': sec.name, 'subject_id': f"{sec.name}_{sub.code}_P", 'subject_code': f"{sub.code}(P)",
                    'subject_type': 'P', 'total_slots_needed': ss.lab_slots_needed,
                    'faculty_name': fn, 'continuous_slots': 2
                })

        rq = await db.execute(select(Room).where(Room.is_available == True))
        rooms = [{'id': str(r.code), 'code': str(r.code), 'capacity': r.capacity or 66, 'room_type': r.room_type or 'classroom'}
                 for r in rq.scalars().all() if str(r.code) not in ('--', '/AL/IL', 'VIRTUAL_LIBRARY')]
        time_slots = [{'id': f"{d}_{p}", 'day': d, 'period': p, 'is_blocked': False}
                      for d in ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'] for p in range(1, 9)]
        sections = [{'id': sec.name, 'name': sec.name, 'year_level': 4, 'student_count': 60}]

        cfg = SolverConfig(algorithm='CP-SAT', timeout_seconds=5, use_hierarchical=False)

        real_facs: list[str] = [str(f) for f in {ss['faculty_name'] for ss in section_subjects if ss['faculty_name']} if not str(f).startswith('MENTOR')]
        print(f"Testing combinations of real faculty: {real_facs}")

        for pair in combinations(real_facs, 2):
            f1, f2 = pair
            subset_blocked = {(f, t) for (f, t) in blocked_facs if f in (f1.upper(), f2.upper())}
            s = CPSATSolver(cfg).solve(
                sections=sections, section_subjects=section_subjects, rooms=rooms, time_slots=time_slots,
                blocked_room_slots=set(), blocked_faculty_slots=subset_blocked
            )
            st = s.get('status')
            if st != 'OPTIMAL':
                print(f"CONFLICT PAIR: {f1} + {f2} -> {st}")
            else:
                print(f"OK: {f1} + {f2} -> OPTIMAL")

if __name__ == "__main__":
    asyncio.run(check())
