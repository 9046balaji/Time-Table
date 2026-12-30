import asyncio
import datetime
from sqlalchemy import select, text
from app.core.database import async_session_factory
from app.models.section import Section
from app.services.academic_policy_compiler import (
    compile_approved_policy_snapshot,
    resolve_policy_scope_dimensions,
)

async def test_policy_compile():
    async with async_session_factory() as session:
        await session.execute(text("SET app.current_institution_id = '1'"))
        try:
            secs = (await session.execute(select(Section).where(Section.institution_id == 1))).scalars().all()
            if not secs:
                print("No sections found for institution 1")
                return
            progs, comps = await resolve_policy_scope_dimensions(session, secs, [])
            snapshot = await compile_approved_policy_snapshot(
                db=session,
                institution_id=1,
                academic_year_id=int(secs[0].academic_year_id),
                as_of=datetime.date.today(),
                section_ids={int(s.id) for s in secs},
                year_levels={int(s.year_level) for s in secs if s.year_level},
                program_codes=progs,
                components=comps,
            )
            print("Successfully compiled policy snapshot!")
            print(f"Snapshot digest: {snapshot.get('policy_digest') or 'N/A'}")
            topics = snapshot.get("topics") or {}
            print(f"Topics compiled: {len(topics)}")
            if isinstance(topics, dict):
                for k in list(topics.keys())[:5]:
                    print(f"  - {k}")
        except Exception as e:
            print("Policy compilation error:", type(e), e)

if __name__ == "__main__":
    asyncio.run(test_policy_compile())
