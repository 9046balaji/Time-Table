import asyncio
import time
from backend.solver.dispatch_outcome import measured
from backend.solver.repair_pipeline import RepairInputs


def test_physical_room_swap_under_immediate_unique_index():
    from sqlalchemy import Column, Integer, Index, create_engine
    from sqlalchemy.orm import Session, declarative_base
    from app.services.write_tools import _park_repair_rooms

    Base = declarative_base()
    class Entry(Base):
        __tablename__ = "entries"
        id = Column(Integer, primary_key=True)
        time_slot_id = Column(Integer, nullable=False)
        room_id = Column(Integer)
        __table_args__ = (Index("uq_physical_room_slot_per_version", "room_id", "time_slot_id", unique=True),)

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        class Flush:
            async def flush(self):
                db.flush()
        rows = [Entry(id=i, room_id=i, time_slot_id=1) for i in (1, 2, 3)]
        db.add_all(rows)
        db.flush()
        asyncio.run(_park_repair_rooms(Flush(), rows, {1:(1,2), 2:(1,1), 3:(1,3)}))
        db.commit()
        assert [(r.id, r.room_id) for r in db.query(Entry).order_by(Entry.id)] == [(1,2),(2,1),(3,3)]


def test_restart_telemetry():
    @measured("TWO_STAGE")
    def run():
        return dict(status="FEASIBLE",solver_diagnostics={"fallback_reason":"PARTIAL_NEIGHBORHOOD_RESTART"})
    result=run()
    assert result["fallback_reason"]=="PARTIAL_NEIGHBORHOOD_RESTART"
    assert result["actual_executed_solver"]==result["requested_solver"]=="TWO_STAGE"
    assert result["elapsed_seconds"]>=0 and result["soft_penalty"]=="NOT_EVALUATED"
    assert result["solver_diagnostics"]["dispatch"]["optimality_scope"]=="NONE"


def test_outage_refuses_partial_authority_and_locked_rows():
    rows=[dict(id=9,room="X")]
    ctx=dict(unavailable_rooms=["X"],deadline_monotonic=time.monotonic()+5)
    assert RepairInputs([],{},ctx).outage(rows,[])["status"]=="NOT_EVALUATED"
    ctx.update(locked_entry_ids={"9"},approved_policy_snapshot=object())
    assert RepairInputs([{}],{("1","2","L"):1},ctx).outage(rows,[])["status"]=="REJECTED"


def test_alternate_engine_gate():
    from backend.tests.test_p2_portability import pipeline
    from backend.app.services.graph_of_thoughts_arbiter import GraphOfThoughtsArbiter
    from backend.solver.adaptive_lns_rl import RLAdaptiveLNS
    inp,rows,rooms,checker,bad=asyncio.run(pipeline(False))
    agent=GraphOfThoughtsArbiter()
    agent.checker=checker
    got=agent.search_optimal_got_schedule(rows,rows,rooms,**inp.kwargs())
    adaptive=RLAdaptiveLNS(checker=checker).optimize_schedule(rows,rooms,**inp.kwargs())
    for result in [got.model_dump(),adaptive]:
        assert result["accepted"] and result["validation_status"]=="VALIDATED"
        assert result["actual_executed_solver"] in ("DIRECT_REPLACEMENT","LEARNED_LNS")
        assert all(e["room"]!=bad for e in result["repaired_schedule"])
        assert result["fallback_reason"]=="ROOM_OUTAGE"
