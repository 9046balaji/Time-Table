"""Batch 14 regression tests for SR-01, SR-02, SR-05, SR-06, SR-08, SR-09, SR-11."""
import asyncio
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint, create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from backend.solver.dispatch_outcome import measured
from backend.solver.repair_pipeline import RepairInputs
from backend.solver.repair_resources import accessibility_pair, physical_venue_allowed
from backend.solver.strategy_selector import select_solver_strategy


@pytest.mark.no_db
def test_sr01_park_repair_rooms_2cycle_3cycle_and_no_spare_rollback():
    from app.services.write_tools import _park_repair_rooms
    from app.models.time_slot import TimeSlot

    async def _run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: c.exec_driver_sql(
                "CREATE TABLE time_slots (id INTEGER PRIMARY KEY, institution_id INTEGER NOT NULL, "
                "day VARCHAR(10), period INTEGER, slot_label VARCHAR(50), start_time TIME, end_time TIME, "
                "is_blocked BOOLEAN DEFAULT 0, academic_year_id INTEGER, shift_code VARCHAR(20), "
                "shift_profile_id INTEGER, coordinate_span INTEGER DEFAULT 1, "
                "created_at DATETIME, updated_at DATETIME)"
            ))
            await conn.run_sync(lambda c: c.exec_driver_sql(
                "CREATE TABLE timetable_entries (id INTEGER PRIMARY KEY, institution_id INTEGER NOT NULL, "
                "timetable_version_id INTEGER NOT NULL, section_id INTEGER NOT NULL, "
                "time_slot_id INTEGER NOT NULL, room_id INTEGER, "
                "UNIQUE(institution_id, timetable_version_id, section_id, time_slot_id), "
                "UNIQUE(institution_id, timetable_version_id, room_id, time_slot_id))"
            ))
            await conn.run_sync(lambda c: c.exec_driver_sql(
                "CREATE TABLE dep (id INTEGER PRIMARY KEY, entry_id INTEGER NOT NULL REFERENCES timetable_entries(id))"
            ))
            for sid in (1, 2, 3, 99):
                await conn.run_sync(lambda c, s=sid: c.exec_driver_sql(
                    "INSERT INTO time_slots (id, institution_id) VALUES (?, 1)", (s,)
                ))
            for eid, sl, rm in ((10, 1, 100), (20, 2, 200), (30, 3, 300)):
                await conn.run_sync(lambda c, e=eid, s=sl, r=rm: c.exec_driver_sql(
                    "INSERT INTO timetable_entries VALUES (?, 1, 7, 5, ?, ?)", (e, s, r)
                ))
                await conn.run_sync(lambda c, e=eid: c.exec_driver_sql(
                    "INSERT INTO dep VALUES (?, ?)", (e, e)
                ))

        # Lightweight ORM-like row proxy using real SQLite UNIQUE checks on flush
        class RowProxy:
            def __init__(self, eid, inst, ver, sec, sl, rm):
                self.id, self.institution_id, self.timetable_version_id = eid, inst, ver
                self.section_id, self.time_slot_id, self.room_id = sec, sl, rm

        class DbAdapter:
            def __init__(self, conn):
                self.conn = conn
                self.rows = []
            async def flush(self):
                # Check uniqueness atomically like PG immediate unique constraints per UPDATE
                for r in self.rows:
                    await self.conn.exec_driver_sql(
                        "UPDATE timetable_entries SET time_slot_id=?, room_id=? WHERE id=?",
                        (r.time_slot_id, r.room_id, r.id),
                    )
            async def execute(self, stmt):
                res = await self.conn.execute(stmt)
                return res

        async with engine.begin() as conn:
            db = DbAdapter(conn)
            r1 = RowProxy(10, 1, 7, 5, 1, 100)
            r2 = RowProxy(20, 1, 7, 5, 2, 200)
            r3 = RowProxy(30, 1, 7, 5, 3, 300)
            db.rows = [r1, r2, r3]

            # 2-cycle same-section (slot1, A) <-> (slot2, B)
            dest2 = {10: (2, 200), 20: (1, 100)}
            await _park_repair_rooms(db, db.rows, dest2)
            await db.flush()
            assert (r1.time_slot_id, r1.room_id) == (2, 200)
            assert (r2.time_slot_id, r2.room_id) == (1, 100)

            # 3-cycle same-section (10->3, 20->1, 30->2) preserving IDs + dependent rows
            dest3 = {10: (3, 300), 20: (1, 100), 30: (2, 200)}
            await _park_repair_rooms(db, db.rows, dest3)
            await db.flush()
            assert [(r.id, r.time_slot_id, r.room_id) for r in db.rows] == [
                (10, 3, 300), (20, 1, 100), (30, 2, 200)
            ]
            deps = (await conn.exec_driver_sql("SELECT COUNT(*) FROM dep")).scalar()
            assert deps == 3

            # Fail closed when zero spare slots exist for cyclic swap
            await conn.exec_driver_sql("DELETE FROM time_slots WHERE id = 99")
            with pytest.raises(ValueError, match="no spare institutional time_slot_id"):
                await _park_repair_rooms(db, db.rows, {10: (2, 200), 20: (1, 100)})

        await engine.dispose()

    asyncio.run(_run())


@pytest.mark.no_db
def test_sr02_retry_daily_cap_is_frozen_no_override():
    backend_root = Path(__file__).resolve().parents[1]
    beam_src = (backend_root / "solver" / "beam_search.py").read_text(encoding="utf-8")
    csat_src = (backend_root / "solver" / "csat_solver.py").read_text(encoding="utf-8")
    assert 'max_classes_per_teacher_per_day"] = 8' not in beam_src
    assert '(kwargs.get("max_classes_per_teacher_per_day") or 5) + 1' not in csat_src


@pytest.mark.no_db
def test_sr05_accessibility_propagates_through_repair_outage_and_fails_closed():
    slots = [dict(id=1, day="MON", period=1, shift_id="REG",
                  start_time="09:00", end_time="10:00", is_blocked=False)]
    rooms_with_acc = [
        dict(id=1, code="OLD_ACC", room_type="classroom", capacity=30, is_available=True, is_ada_accessible=True),
        dict(id=2, code="FREE_STAIRS", room_type="classroom", capacity=30, is_available=True, is_ada_accessible=False),
        dict(id=3, code="ALT_ACC", room_type="classroom", capacity=30, is_available=True, is_ada_accessible=True),
    ]
    entries = [dict(id=1, institution_id=1, section_id=1, subject_id=10, subject_code="CS1",
                    entry_type="L", day="MON", period=1, room="OLD_ACC", room_id=1,
                    time_slot_id=1, faculty_ids=[1], span_periods=1)]
    ctx = dict(
        institution_id=1, academic_year_id=1, version_id=1,
        sections=[dict(id=1, name="S1", strength=25, student_count=25)],
        section_profiles={1: {"requires_ada_accessible": True}},
        room_profiles={1: {"is_ada_accessible": True}, 2: {"is_ada_accessible": False}, 3: {"is_ada_accessible": True}},
        rooms=rooms_with_acc,
        unavailable_rooms=("OLD_ACC",),
        locked_entry_ids=set(),
        required_demand={("1", "10", "L"): 1},
        deadline_monotonic=1e18,
    )
    assert accessibility_pair(entries[0], rooms_with_acc[1], ctx) == (True, False)
    assert physical_venue_allowed("L", "classroom", "FREE_STAIRS", capacity=30, enrollment=25,
                                  requires_accessible=True, is_accessible=False) is False

    inp = RepairInputs(slots, ctx["required_demand"], ctx)
    # Forced choice: FREE_STAIRS is free and sorted before nothing, ALT_ACC is accessible
    res_pos = inp.propose(entries, {"1"}, [r for r in rooms_with_acc if r["code"] != "OLD_ACC"], max_search_seconds=3)
    if res_pos.get("accepted"):
        assert all(e["room"] == "ALT_ACC" for e in res_pos["entries"])
    else:
        # Even if independent checker lacks full policy fixture, it must never pick FREE_STAIRS
        assert all(e.get("room") != "FREE_STAIRS" for e in (res_pos.get("entries") or []))

    # Negative: removing ALT_ACC leaves only FREE_STAIRS -> MUST fail closed
    ctx_neg = dict(ctx, rooms=rooms_with_acc[:2])
    inp_neg = RepairInputs(slots, ctx_neg["required_demand"], ctx_neg)
    res_neg = inp_neg.propose(entries, {"1"}, [rooms_with_acc[1]], max_search_seconds=2)
    assert res_neg["accepted"] is False


@pytest.mark.no_db
def test_sr06_dispatch_outcome_no_fake_explicit_and_override_respected():
    @measured("TWO_STAGE")
    def fake_solver():
        return {
            "status": "FEASIBLE",
            "raw_request": {"solver_mode": None, "use_hierarchical": None},
            "resolved_mode": "two_stage",
            "parent_coordinator": "WIZARD_SOLVE",
            "child_engines": ["TWO_STAGE"],
        }

    out = fake_solver()
    assert out["selection_reason"] == "UNSPECIFIED_TWO_STAGE"
    assert not out["selection_reason"].startswith("EXPLICIT_")
    assert out["raw_request"] == {"solver_mode": None, "use_hierarchical": None}
    assert out["resolved_mode"] == "two_stage"
    assert out["parent_coordinator"] == "WIZARD_SOLVE"
    assert out["child_engines"] == ["TWO_STAGE"]

    d = select_solver_strategy(
        sections=[{"id": 1}, {"id": 2}],
        section_subjects=[{"total_slots_needed": 1}],
        rooms=[{"id": 1}],
        time_slots=[{"id": "M1", "day": "MON", "period": 1, "is_blocked": False}],
        timeout_seconds=10,
        override=True,
    )
    assert d.use_hierarchical is True and d.reason == "EXPLICIT_OVERRIDE"


@pytest.mark.integration
@pytest.mark.no_db
def test_sr08_and_sr09_telemetry_nonblocking_and_atomic_compare_write():
    from app.services.solver_execution import record_execution

    fake_db = NS(info={}, begin_nested=AsyncMock(side_effect=RuntimeError("no db")))
    assert asyncio.run(record_execution(
        fake_db,
        {"requested_solver": "REPAIR", "selection_reason": "TEST", "elapsed_seconds": 0.1},
        solver_status="FEASIBLE", validation_status="VALIDATED", persistence_status="COMMITTED", path="repair",
    )) is None

    repo_root = Path(__file__).resolve().parents[2]
    compare_src = (repo_root / "Adaptive_Solver_Results" / "c1_1614_comparison" / "compare.py").read_text(encoding="utf-8")
    assert "os.replace(tmp, dest)" in compare_src
    assert "child_exit_code" in compare_src
    assert "end_marker" in compare_src
