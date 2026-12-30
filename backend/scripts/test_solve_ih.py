import asyncio
import time
from sqlalchemy import text
from app.api.v1.wizard_solve import execute_wizard_generation
from app.core.database import async_session_factory
from app.core.tenant_context import set_current_institution_id
from app.schemas.wizard import TimetableGenerationRequest


async def main():
    set_current_institution_id(1)
    async with async_session_factory() as session:
        await session.execute(text("SET app.current_institution_id = '1'"))
        res = await session.execute(text("""
            SELECT id, name FROM sections WHERE name IN ('II AIML-I', 'II AIML-H')
        """))
        secs = [{"id": r.id, "name": r.name} for r in res.fetchall()]
        print("Solving test for sections:", [s["name"] for s in secs])

    for sec in secs:
        t0 = time.time()
        req = TimetableGenerationRequest(
            sections=[str(sec["name"])],
            generation_mode="fresh",
            is_incremental=False,
            publish_if_complete=False,
            defer_room_assignment=False,
            provisional_class_coverage=False,
            use_hierarchical=True,
            solver_timeout_seconds=60,
            institution_id=1,
        )
        res_sec = await execute_wizard_generation(req)
        elapsed = time.time() - t0
        print(
            f"Section {sec['name']}: entries={res_sec.entries_count}, "
            f"complete={res_sec.is_complete}, hard_violations={res_sec.hard_violations}, "
            f"elapsed={elapsed:.2f}s"
        )

if __name__ == "__main__":
    asyncio.run(main())
