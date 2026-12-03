import asyncio
import datetime
from sqlalchemy import select, text
from app.models.section import Section
from app.models.room import Room
from app.models.faculty import Faculty
from app.services.academic_policy_compiler import (
    compile_approved_policy_snapshot,
    resolve_policy_scope_dimensions,
)
from app.services.academic_policy_solver_bridge import policy_topic_execution_coverage
from app.core.database import async_session_factory
from app.api.v1.wizard_solve import _load_canonical_tenant_inputs, GenerateTimetableRequest

async def check():
    async with async_session_factory() as db:
        await db.execute(text("SET app.current_institution_id = '1'"))
        secs = (await db.execute(select(Section).where(Section.institution_id == 1))).scalars().all()
        sec_names = [s.name for s in secs]
        req = GenerateTimetableRequest(sections=sec_names, assignments=[])
        # Let's inspect topic coverage by running the exact same flow as wizard_solve.py
        sec_ids = [int(s.id) for s in secs]
        sec_db_map = {s.name: s for s in secs}
        section_ids_by_name = {s.name: int(s.id) for s in secs}
        progs, comps = await resolve_policy_scope_dimensions(db, secs, [])
        snapshot = await compile_approved_policy_snapshot(
            db,
            institution_id=1,
            academic_year_id=secs[0].academic_year_id,
            as_of=datetime.date.today(),
            section_ids=set(sec_ids),
            year_levels={int(s.year_level) for s in secs if s.year_level},
            program_codes=progs,
            components=comps,
        )
        print("SNAPSHOT COUNSELLING:", snapshot.get("COUNSELLING"))
        print("SNAPSHOT CREDITS:", snapshot.get("CREDITS"))
        
        inputs = await _load_canonical_tenant_inputs(req, 1, db)
        coverage = policy_topic_execution_coverage(
            snapshot,
            section_ids=set(sec_ids),
            section_names=set(sec_names),
            section_ids_by_name=section_ids_by_name,
            section_years_by_id={int(s.id): int(s.year_level) for s in secs if s.year_level},
            section_subjects=inputs.section_subjects,
            rooms=inputs.rooms,
            section_enrollments_by_id={int(s.id): int(s.strength or 60) for s in secs},
            eligible_faculty_by_id=inputs.eligible_faculty_by_id,
            calendar_coordinates={
                (str(slot.get("day", "")).strip().upper()[:3], int(slot.get("period")))
                for slot in inputs.time_slots if slot.get("period") is not None
            },
        )
        print("COVERAGE BLOCKERS:", coverage.get("blockers"))

if __name__ == "__main__":
    asyncio.run(check())
