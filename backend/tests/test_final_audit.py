import asyncio
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_login_commits_outer_transaction(tmp_path):
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
    from app.api.v1 import auth
    engine = create_async_engine("sqlite+aiosqlite:///" + (tmp_path/"login.db").as_posix())
    try:
        async with engine.begin() as conn:
            await conn.execute(text("create table users(last_login_at integer)"))
            await conn.execute(text("insert into users values(null)"))

        async def authenticated(db, *args):
            # Force an outer SQLite write transaction before the savepoint.
            await db.execute(text("update users set last_login_at=null"))
            async with db.begin_nested():
                await db.execute(text("update users set last_login_at=1"))
            return {"id":1}

        with patch.object(auth,"authenticate_membership",authenticated), patch.object(auth,"_issue_authenticated_token"):
            async with AsyncSession(engine) as db:
                await auth.login(auth.LoginRequest(username="fixture",password="fixture"),db)
        async with engine.connect() as reader:
            assert await reader.scalar(text("select last_login_at from users")) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_cancel_interrupts_native_search_and_wins_terminal_race():
    from backend.solver.cooperative_stop import solve_interruptibly
    from app.services import durable_solve_jobs as jobs
    started, signal, stopped = Event(), Event(), Event()
    class Search:
        def solve(self, model):
            started.set()
            return stopped.wait(3)
        def stop_search(self):
            stopped.set()
    pending = asyncio.create_task(asyncio.to_thread(solve_interruptibly, Search(), None, signal.is_set))
    assert await asyncio.to_thread(started.wait, 2)
    signal.set()
    assert await pending
    row = SimpleNamespace(status="running",cancel_requested=True,completed_at=None)
    with patch.object(jobs,"get_job",AsyncMock(return_value=row)), patch.object(jobs,"_event"):
        await jobs.transition_job(AsyncMock(),2,"run","failed",commit=False)
        assert row.status=="cancelled"
        await jobs.transition_job(AsyncMock(),2,"run","draft",commit=False)
        assert row.status=="cancelled"


def test_sunday_to_thursday_hybrid():
    from backend.solver.hybrid_cpsat_solver import HybridCPSATSolver
    from backend.solver.conflict_checker import ConflictChecker
    days="SUN MON TUE WED THU".split()
    slots=[dict(id=f"{d}_3",day=d,period=3,shift_id="B",start_time="10:00",
                end_time="10:50",is_blocked=d!="SUN") for d in days]
    sections=[dict(id=1,name="Group A",section_record_id=1,year_level=2,student_count=22,strength=22,shift_id="B",shift_code="B")]
    subjects=[dict(section_id=1,section_name="Group A",subject_id=101,subject_code="XYZ121",subject_name="Logic",
                   subject_type="L",activity_type="L",total_slots_needed=1,weekly_hours=1,faculty_name="Test Instructor",continuous_slots=1)]
    rooms=[dict(id=11,code="HallA",room_type="classroom",capacity=32,is_available=True)]
    data=dict(sections=sections,section_subjects=subjects,rooms=rooms,time_slots=slots)
    raw=HybridCPSATSolver(timeout_seconds=3,num_search_workers=1,random_seed=1).solve(**data)
    entries=raw.get("entries") or raw.get("schedule")
    assert [(e["day"],e["period"]) for e in entries]==[("SUN",3)]
    report=ConflictChecker(time_slots=slots,allow_dynamic_calendar=True,operating_days=days,max_period=3).detect(
        entries,check_extended_rules=True,context=data)
    assert report.total_hard_violations==0
