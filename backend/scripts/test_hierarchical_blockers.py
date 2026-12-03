import asyncio
from app.core.database import async_session_factory
from app.models.timetable import TimetableVersion, TimetableEntry
from app.models.room import Room
from app.models.faculty import Faculty
from app.models.section import Section
from app.models.time_slot import TimeSlot
from app.schemas.wizard import TimetableGenerationRequest
from app.api.v1.wizard_solve import generate_from_wizard
from sqlalchemy import select

async def diagnose_blockers():
    print("=" * 80)
    print("DIAGNOSING CUMULATIVE STAGE BLOCKERS FOR IV AIML-A")
    print("=" * 80)

    # Let's inspect Version 111 (which had the 20 scheduled sections)
    async with async_session_factory() as db:
        res = await db.execute(
            select(TimetableEntry, Room.code, Section.name)
            .join(Room, TimetableEntry.room_id == Room.id)
            .join(Section, TimetableEntry.section_id == Section.id)
            .where(TimetableEntry.timetable_version_id == 111)
        )
        entries = res.all()
        print(f"Total entries in Version 111: {len(entries)}")

        # Count how many slots are occupied per room
        room_usage = {}
        for entry, r_num, s_name in entries:
            ts_id = entry.time_slot_id
            room_usage.setdefault(r_num, set()).add(ts_id)

        print("\nRoom utilization across 20 scheduled sections (48 possible slots/wk):")
        for r, slots in sorted(room_usage.items(), key=lambda x: len(x[1]), reverse=True)[:15]:
            print(f"  Room {r}: {len(slots)}/48 slots occupied ({len(slots)/48*100:.1f}%)")

if __name__ == "__main__":
    asyncio.run(diagnose_blockers())
