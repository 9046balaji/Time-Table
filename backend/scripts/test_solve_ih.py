import asyncio
import time
from app.core.database import async_session_factory
from sqlalchemy import text
from backend.solver.csat_solver import CSATSolver, SolverConfig

async def main():
    async with async_session_factory() as session:
        await session.execute(text("SET app.current_institution_id = '1'"))
        res = await session.execute(text("""
            SELECT id, name FROM sections WHERE name IN ('II AIML-I', 'II AIML-H')
        """))
        secs = [{"id": r.id, "name": r.name} for r in res.fetchall()]
        print("Solving test for sections:", [s["name"] for s in secs])

        solver = CSATSolver()
        for sec in secs:
            t0 = time.time()
            res_sec = await solver.solve_hierarchically(
                institution_id=1,
                sections=[sec],
                config=SolverConfig(algorithm="CP-SAT", timeout_seconds=60),
                db_session=session
            )
            elapsed = time.time() - t0
            print(f"Section {sec['name']}: entries={len(res_sec.entries)}, complete={res_sec.is_complete}, elapsed={elapsed:.2f}s")
            for viol in res_sec.hard_violations:
                print("  Viol:", viol)

if __name__ == "__main__":
    asyncio.run(main())
