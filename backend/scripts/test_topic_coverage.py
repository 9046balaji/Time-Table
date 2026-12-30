import asyncio
import datetime
from sqlalchemy import select, text
from app.models.section import Section
from app.models.section_subject import SectionSubject
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.time_slot import TimeSlot
from app.services.academic_policy_compiler import (
    compile_approved_policy_snapshot,
    resolve_policy_scope_dimensions,
)
from app.services.academic_policy_solver_bridge import policy_topic_execution_coverage
from app.core.database import async_session_factory


async def check():
    async with async_session_factory() as db:
        await db.execute(text("SET app.current_institution_id = '1'"))
        secs = (await db.execute(select(Section).where(Section.institution_id == 1))).scalars().all()
        if not secs:
            print("No sections found for institution 1")
            return
        sec_names = [s.name for s in secs]
        sec_ids = [int(s.id) for s in secs]
        section_ids_by_name = {s.name: int(s.id) for s in secs}
        progs, comps = await resolve_policy_scope_dimensions(db, secs, [])
        snapshot = await compile_approved_policy_snapshot(
            db,
            institution_id=1,
            academic_year_id=int(secs[0].academic_year_id),
            as_of=datetime.date.today(),
            section_ids=set(sec_ids),
            year_levels={int(s.year_level) for s in secs if s.year_level},
            program_codes=progs,
            components=comps,
        )
        print("SNAPSHOT COUNSELLING:", snapshot.get("COUNSELLING"))
        print("SNAPSHOT CREDITS:", snapshot.get("CREDITS"))

        ss_rows = (
            await db.execute(select(SectionSubject).where(SectionSubject.institution_id == 1))
        ).scalars().all()
        room_rows = (
            await db.execute(select(Room).where(Room.institution_id == 1))
        ).scalars().all()
        fac_rows = (
            await db.execute(select(Faculty).where(Faculty.institution_id == 1))
        ).scalars().all()
        slot_rows = (
            await db.execute(select(TimeSlot).where(TimeSlot.institution_id == 1))
        ).scalars().all()

        section_subjects = [
            {"section_id": int(ss.section_id), "subject_id": int(ss.subject_id)}
            for ss in ss_rows
        ]
        rooms = [{"id": int(r.id), "name": r.name, "capacity": r.capacity} for r in room_rows]
        eligible_faculty_by_id = {
            int(f.id): {"id": str(f.id), "name": str(f.name)}
            for f in fac_rows
        }
        calendar_coordinates = {
            (str(slot.day or "").strip().upper()[:3], int(slot.period))
            for slot in slot_rows
            if slot.period is not None
        }

        coverage = policy_topic_execution_coverage(
            snapshot,
            section_ids=set(sec_ids),
            section_names=set(sec_names),
            section_ids_by_name=section_ids_by_name,
            section_years_by_id={int(s.id): int(s.year_level) for s in secs if s.year_level},
            section_subjects=section_subjects,
            rooms=rooms,
            section_enrollments_by_id={int(s.id): int(s.strength or 60) for s in secs},
            eligible_faculty_by_id=eligible_faculty_by_id,
            calendar_coordinates=calendar_coordinates,
        )
        print("COVERAGE BLOCKERS:", coverage.get("blockers"))

if __name__ == "__main__":
    asyncio.run(check())
