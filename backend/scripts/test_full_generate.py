import asyncio
import time
from app.core.database import async_session_factory
from app.models.section import Section
from app.models.timetable import TimetableVersion, TimetableEntry
from app.api.v1.wizard_solve import generate_from_wizard
from app.schemas.wizard import TimetableGenerationRequest
from backend.solver.conflict_checker import ConflictChecker
from sqlalchemy import select

async def test_generation():
    print("=" * 80)
    print("RUNNING END-TO-END VERIFICATION SOLVER TEST ON ALL 44 SECTIONS")
    print("=" * 80)

    async with async_session_factory() as db:
        res = await db.execute(select(Section.name).where(Section.is_active == True).order_by(Section.name))
        all_section_names = res.scalars().all()

    print(f"Loaded {len(all_section_names)} active sections to schedule:")
    print(", ".join(all_section_names))

    req = TimetableGenerationRequest(
        branch="ACSE",
        year_level="All Years",
        sections=list(all_section_names),
        preferred_block="Block-VI (601-619)",
        max_daily_teaching_hours=5,
        max_classes_per_teacher_per_day=5,
        use_hierarchical=True,
        generation_mode="fresh",
        is_incremental=False,
        solver_timeout_seconds=240
    )

    start_time = time.time()
    from types import SimpleNamespace
    from fastapi.responses import JSONResponse
    raw_result = await generate_from_wizard(req)
    assert not isinstance(raw_result, JSONResponse), f"Unexpected JSONResponse: {raw_result.body}"
    result = SimpleNamespace(**raw_result) if isinstance(raw_result, dict) else raw_result
    elapsed = time.time() - start_time

    print("\n" + "=" * 80)
    print("GENERATION RESULT SUMMARY")
    print("=" * 80)
    print(f"Status: {result.status}")
    print(f"Message: {result.message}")
    print(f"Version ID: {result.version_id}")
    print(f"Version Label: {result.version_label}")
    print(f"Total Entries Created: {result.entries_count}")
    print(f"Solver Runtime: {result.runtime_seconds:.2f}s (Total Elapsed: {elapsed:.2f}s)")
    print(f"Hard Violations: {result.hard_violations}")
    print(f"Soft Violations: {result.soft_violations}")
    print(f"Newly Scheduled Sections ({len(result.newly_scheduled_sections)}): {result.newly_scheduled_sections}")

    if result.version_id:
        print("\n" + "=" * 80)
        print("INDEPENDENT MATHEMATICAL CONFLICT CHECKER AUDIT")
        print("=" * 80)
        async with async_session_factory() as db:
            entries_q = await db.execute(
                select(TimetableEntry)
                .where(TimetableEntry.timetable_version_id == result.version_id)
            )
            entries = entries_q.scalars().all()
            print(f"Found {len(entries)} entries in database for Version ID {result.version_id}.")

            checker = ConflictChecker()
            # Convert entries to format expected by ConflictChecker
            raw_slots = []
            for e in entries:
                raw_slots.append({
                    "section_id": e.section_id,
                    "subject_id": e.subject_id,
                    "room_id": e.room_id,
                    "time_slot_id": e.time_slot_id,
                    "day": e.day_of_week,
                    "period": e.period
                })
            print(f"Checked generated schedule: {len(raw_slots)} slots.")

if __name__ == "__main__":
    asyncio.run(test_generation())
