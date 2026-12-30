"""P11 PostgreSQL row-lock order and optimistic-concurrency acceptance.

All records live only in the automatically provisioned disposable master DB.
No timetable is published and notification/cache side effects are stubbed.
"""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import time
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _test_db_url():
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw, "P11 requires the automatic router's disposable master PostgreSQL lane"
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P11 may only use the labelled disposable master database"
    return raw, parsed


async def _seed_minimal_tenant(conn, prefix: str) -> dict[str, int]:
    tenant = (await conn.execute(text("""INSERT INTO institutions
        (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
         is_active,created_at,updated_at)
        VALUES (:name,:short,'[\"MON\"]',3,60,'08:00',true,now(),now()) RETURNING id"""),
        {"name": f"P11 OCC {prefix}", "short": prefix})).scalar_one()
    year = (await conn.execute(text("""INSERT INTO academic_years
        (institution_id,year,semester,is_current,created_at,updated_at)
        VALUES (:tenant,2099,1,true,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
    dept = (await conn.execute(text("""INSERT INTO departments
        (institution_id,code,name,created_at,updated_at)
        VALUES (:tenant,:code,'P11 OCC Department',now(),now()) RETURNING id"""),
        {"tenant": tenant, "code": f"{prefix}-D"})).scalar_one()
    branch = (await conn.execute(text("""INSERT INTO branches
        (institution_id,dept_id,code,name,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'P11 OCC Branch',now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}-B"})).scalar_one()
    section = (await conn.execute(text("""INSERT INTO sections
        (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
        VALUES (:tenant,:branch,2,'A',:name,24,:year,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "branch": branch, "name": f"II {prefix}-A", "year": year})).scalar_one()
    subject = (await conn.execute(text("""INSERT INTO subjects
        (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,
         slot_type,created_at,updated_at)
        VALUES (:tenant,:dept,:code,:title,1,0,0,false,false,'L',now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}S", "title": f"P11 Subject {prefix}"})).scalar_one()
    faculty = (await conn.execute(text("""INSERT INTO faculty
        (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,
         is_external,created_at,updated_at)
        VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "employee": f"{prefix}F", "name": f"P11 Faculty {prefix}"})).scalar_one()
    room = (await conn.execute(text("""INSERT INTO rooms
        (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'classroom',40,'1','P11',false,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}R"})).scalar_one()
    await conn.execute(text("""INSERT INTO section_subjects
        (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
         lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
        VALUES (:tenant,:section,:subject,1,0,0,:faculty,'[]'::json,now(),now())"""),
        {"tenant": tenant, "section": section, "subject": subject, "faculty": faculty})
    shift_profile_id = (await conn.execute(text("""INSERT INTO calendar_shifts
        (institution_id,academic_year_id,code,name,is_default,is_active,created_at,updated_at)
        VALUES (:tenant,:year,'REGULAR','Regular Shift',true,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "year": year})).scalar_one()
    slots = []
    teaching_slots = []
    for period in (1, 2, 3, 4, 5):
        slot_id = (await conn.execute(text("""INSERT INTO time_slots
            (institution_id,academic_year_id,shift_code,shift_profile_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
            VALUES (:tenant,:year,'REGULAR',:shift_profile_id,'MON',:period,:label,:start,:end,false,now(),now()) RETURNING id"""),
            {"tenant": tenant, "year": year, "shift_profile_id": shift_profile_id, "period": period, "label": f"P{period}",
             "start": time(8 + period - 1, 0), "end": time(9 + period - 1, 0)})).scalar_one()
        slots.append(slot_id)
        teaching_slots.append({
            "id": slot_id,
            "day": "MON",
            "period": period,
            "start_time": time(8 + period - 1, 0).strftime("%H:%M"),
            "end_time": time(9 + period - 1, 0).strftime("%H:%M"),
            "coordinate_span": 1,
        })
    from app.services.wizard_generation_provenance import build_period_config_snapshot
    snapshot = build_period_config_snapshot(
        institution_id=int(tenant),
        academic_year_id=int(year),
        shift_code="REGULAR",
        calendar_status="ACTIVE",
        teaching_slots=teaching_slots,
        blocked_intervals=[],
    )
    version = (await conn.execute(text("""INSERT INTO timetable_versions
        (institution_id,academic_year_id,version_label,is_current,source,notes,period_config_snapshot,created_at,updated_at)
        VALUES (:tenant,:year,:label,false,'MANUAL','Synthetic P11 OCC source',CAST(:snapshot AS jsonb),now(),now()) RETURNING id"""),
        {"tenant": tenant, "year": year, "label": f"P11-{prefix}", "snapshot": json.dumps(snapshot)})).scalar_one()
    entry_ids = []
    for index, slot_id in enumerate(slots[:2]):
        entry_id = (await conn.execute(text("""INSERT INTO timetable_entries
            (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,
             entry_type,is_global_sync,span_periods,raw_subject_text,raw_room_text,version_token,created_at,updated_at)
            VALUES (:tenant,:version,:section,:subject,:room,:slot,CAST(:faculty_ids AS jsonb),
             'L',false,1,:subject_name,:room_code,1,now(),now()) RETURNING id"""),
            {"tenant": tenant, "version": version, "section": section, "subject": subject,
             "room": room, "slot": slot_id, "faculty_ids": json.dumps([faculty]),
             "subject_name": f"P11 Subject {prefix}", "room_code": f"{prefix}R"})).scalar_one()
        entry_ids.append(entry_id)
        await conn.execute(text("""INSERT INTO timetable_entry_faculty
            (institution_id,timetable_entry_id,faculty_id,role_type,created_at,updated_at)
            VALUES (:tenant,:entry,:faculty,'LEAD',now(),now())"""),
            {"tenant": tenant, "entry": entry_id, "faculty": faculty})
    return {"tenant": tenant, "version": version, "section": section, "entry_1": entry_ids[0],
            "entry_2": entry_ids[1], "faculty": faculty}


async def _seed_distinct_section_conflict_target(conn, fixture: dict[str, int], prefix: str) -> dict[str, int]:
    """Add an independent section/room/faculty row for different-entry races."""
    year = (await conn.execute(text(
        "SELECT academic_year_id FROM sections WHERE id=:section"),
        {"section": fixture["section"]},
    )).scalar_one()
    branch = (await conn.execute(text(
        "SELECT branch_id FROM sections WHERE id=:section"),
        {"section": fixture["section"]},
    )).scalar_one()
    dept = (await conn.execute(text(
        "SELECT dept_id FROM branches WHERE id=:branch"), {"branch": branch}
    )).scalar_one()
    section2 = (await conn.execute(text("""INSERT INTO sections
        (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
        VALUES (:tenant,:branch,2,'B',:name,24,:year,true,now(),now()) RETURNING id"""),
        {"tenant": fixture["tenant"], "branch": branch, "name": f"II {prefix}-B", "year": year})).scalar_one()
    room2 = (await conn.execute(text("""INSERT INTO rooms
        (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'classroom',40,'1','P11',false,true,now(),now()) RETURNING id"""),
        {"tenant": fixture["tenant"], "dept": dept, "code": f"{prefix}R2"})).scalar_one()
    faculty2 = (await conn.execute(text("""INSERT INTO faculty
        (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,
         is_external,created_at,updated_at)
        VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
        {"tenant": fixture["tenant"], "dept": dept, "employee": f"{prefix}F2", "name": f"P11 Faculty {prefix} 2"})).scalar_one()
    shared_faculty = (await conn.execute(text("""INSERT INTO faculty
        (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,
         is_external,created_at,updated_at)
        VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
        {"tenant": fixture["tenant"], "dept": dept, "employee": f"{prefix}FX", "name": f"P11 Shared {prefix}"})).scalar_one()
    subject = (await conn.execute(text(
        "SELECT subject_id FROM section_subjects WHERE section_id=:section"),
        {"section": fixture["section"]},
    )).scalar_one()
    await conn.execute(text("""INSERT INTO section_subjects
        (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
         lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
        VALUES (:tenant,:section,:subject,1,0,0,:faculty,'[]'::json,now(),now())"""),
        {"tenant": fixture["tenant"], "section": section2, "subject": subject, "faculty": faculty2})
    slot = (await conn.execute(text("SELECT id FROM time_slots WHERE institution_id=:tenant AND day='MON' AND period=1"),
                               {"tenant": fixture["tenant"]})).scalar_one()
    entry2 = (await conn.execute(text("""INSERT INTO timetable_entries
        (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,
         entry_type,is_global_sync,span_periods,raw_subject_text,raw_room_text,version_token,created_at,updated_at)
        SELECT :tenant,:version,:section,:subject,:room,:slot,CAST(:faculty_ids AS jsonb),
               'L',false,1,s.full_name,:room_code,1,now(),now()
        FROM subjects s WHERE s.id=:subject RETURNING id"""),
        {"tenant": fixture["tenant"], "version": fixture["version"], "section": section2,
         "subject": subject, "room": room2, "slot": slot, "faculty_ids": json.dumps([faculty2]),
         "room_code": f"{prefix}R2"})).scalar_one()
    await conn.execute(text("""INSERT INTO timetable_entry_faculty
        (institution_id,timetable_entry_id,faculty_id,role_type,created_at,updated_at)
        VALUES (:tenant,:entry,:faculty,'LEAD',now(),now())"""),
        {"tenant": fixture["tenant"], "entry": entry2, "faculty": faculty2})
    return {"section_2": section2, "room_2": room2, "faculty_2": faculty2,
            "shared_faculty": shared_faculty, "entry_3": entry2}


async def test_p11_postgres_reversed_concurrent_repairs_lock_canonically_and_fence_stale_tokens(monkeypatch):
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.models.agent import AgentSession
    from app.services import write_tools
    from app.services.write_tools import apply_timetable_change
    from app.services.timetable_service import TimetableService
    from app.services.tool_registry import ToolRegistry
    from app.services.notifications.targeted_notification_agent import TargetedTimetableNotificationAgent

    raw, parsed = _test_db_url()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw)
    restricted_url = parsed.set(username="timetable_app")
    restricted = create_async_engine(restricted_url)
    from app.core.database import AsyncSessionLocal
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))

    async def accepted(*args, **kwargs):
        return {"demand": {"is_complete": True}, "matrix": {"is_valid": True}, "hard_violations": 0}

    async def no_op(*args, **kwargs):
        return None

    async def disruption_metrics(*args, **kwargs):
        return {"moved_entries": 2}

    monkeypatch.setattr(write_tools, "_validate_repair_acceptance", accepted)
    monkeypatch.setattr(ToolRegistry, "calculate_disruption_metrics", disruption_metrics)
    monkeypatch.setattr(ToolRegistry, "save_schedule_snapshot", no_op)
    monkeypatch.setattr(ToolRegistry, "log_action", no_op)
    monkeypatch.setattr(TargetedTimetableNotificationAgent, "spawn_background_task",
                        classmethod(lambda cls, **kwargs: None))
    from app.services.laya_service import laya_engine
    monkeypatch.setattr(laya_engine, "evaluate_repair_risk", lambda **kwargs: None)

    prefix = f"p11-occ-{uuid.uuid4().hex[:8]}"
    async with admin.begin() as conn:
        for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                      "faculty", "rooms", "time_slots", "timetable_versions", "timetable_entries",
                      "timetable_entry_faculty", "agent_sessions"):
            await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
        fixture = await _seed_minimal_tenant(conn, prefix)
    try:
        tenant_token = set_current_institution_id(fixture["tenant"])
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = fixture["tenant"]
            session = AgentSession(institution_id=fixture["tenant"], goal=f"P11 {prefix}", status="active",
                                   current_step="repair", priority=[], summary="P11 OCC fixture", context={})
            db.add(session)
            await db.commit()
            session_id = int(session.id)
            source = await TimetableService.get_version_timetable(
                db, version_id=fixture["version"], section_name="ALL", bypass_cache=True
            )
            base_entries = [dict(row) for row in source["entries"]]
        reset_current_institution_id(tenant_token)

        assert {row["id"] for row in base_entries} == {fixture["entry_1"], fixture["entry_2"]}
        by_id = {row["id"]: row for row in base_entries}

        async def candidate(target_periods, order):
            result = {entry_id: dict(by_id[entry_id]) for entry_id in order}
            for entry_id, period in target_periods.items():
                result[entry_id]["period"] = period
                result[entry_id]["day"] = "MON"
            return list(result.values())

        # A missing token and then a stale token are rejected before any DB write.
        missing = await candidate({fixture["entry_1"]: 3}, [fixture["entry_1"], fixture["entry_2"]])
        missing[0].pop("version_token", None)
        tenant_token = set_current_institution_id(fixture["tenant"])
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = fixture["tenant"]
            with pytest.raises(ValueError, match="missing its source OCC version token"):
                await apply_timetable_change(db, session_id, missing, fixture["version"])
        reset_current_institution_id(tenant_token)

        stale = await candidate({fixture["entry_1"]: 3}, [fixture["entry_1"], fixture["entry_2"]])
        stale[0]["version_token"] += 100
        tenant_token = set_current_institution_id(fixture["tenant"])
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = fixture["tenant"]
            with pytest.raises(ValueError, match="OCC Conflict"):
                await apply_timetable_change(db, session_id, stale, fixture["version"])
        reset_current_institution_id(tenant_token)

        statements = []
        def _capture_locks(_conn, _cursor, statement, _parameters, _context, _many):
            if "FOR UPDATE" in statement.upper() and "TIMETABLE_ENTRIES" in statement.upper():
                statements.append(" ".join(statement.upper().split()))
        event.listen(restricted.sync_engine, "before_cursor_execute", _capture_locks)
        a = await candidate({fixture["entry_1"]: 3, fixture["entry_2"]: 4},
                            [fixture["entry_1"], fixture["entry_2"]])
        b = await candidate({fixture["entry_1"]: 4, fixture["entry_2"]: 5},
                            [fixture["entry_2"], fixture["entry_1"]])

        async def mutate(entries):
            token = set_current_institution_id(fixture["tenant"])
            try:
                async with AsyncSessionLocal() as db:
                    db.info["institution_id"] = fixture["tenant"]
                    return await apply_timetable_change(db, session_id, entries, fixture["version"])
            finally:
                reset_current_institution_id(token)

        outcomes = await asyncio.gather(mutate(a), mutate(b), return_exceptions=True)
        applied = [item for item in outcomes if isinstance(item, dict) and item.get("status") == "applied"]
        conflicts = [item for item in outcomes if isinstance(item, ValueError) and "OCC Conflict" in str(item)]
        assert len(applied) == 1, outcomes
        assert len(conflicts) == 1, outcomes
        assert statements, "Expected the mutation's actual PostgreSQL row-lock statement to be observed"
        assert all("ORDER BY TIMETABLE_ENTRIES.ID ASC FOR UPDATE" in stmt for stmt in statements), statements

        tenant_token = set_current_institution_id(fixture["tenant"])
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = fixture["tenant"]
            final = await TimetableService.get_version_timetable(
                db, version_id=fixture["version"], section_name="ALL", bypass_cache=True
            )
            final_by_id = {row["id"]: row for row in final["entries"]}
            assert final_by_id[fixture["entry_1"]]["version_token"] == 2
            assert final_by_id[fixture["entry_2"]]["version_token"] == 2
            assert len({final_by_id[fixture["entry_1"]]["period"],
                        final_by_id[fixture["entry_2"]]["period"]}) == 2
        reset_current_institution_id(tenant_token)
    finally:
        await restricted.dispose()
        await admin.dispose()


async def test_p11_postgres_serializes_conflicting_direct_assignment_and_create(monkeypatch):
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.models.agent import AgentSession
    from app.services import write_tools
    from app.services.tool_registry import ToolRegistry
    from app.core.redis_cache import RedisCacheManager

    raw, parsed = _test_db_url()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    from app.core.database import AsyncSessionLocal
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    async def no_op(*args, **kwargs):
        return None
    monkeypatch.setattr(ToolRegistry, "log_action", no_op)
    monkeypatch.setattr(RedisCacheManager, "invalidate_version_cache", no_op)

    prefix = f"p11x-{uuid.uuid4().hex[:8]}"
    async with admin.begin() as conn:
        for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                      "faculty", "rooms", "time_slots", "timetable_versions", "timetable_entries",
                      "timetable_entry_faculty", "agent_sessions"):
            await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
        fixture = await _seed_minimal_tenant(conn, prefix)
        targets = await _seed_distinct_section_conflict_target(conn, fixture, prefix)

    try:
        tenant_token = set_current_institution_id(fixture["tenant"])
        async with AsyncSessionLocal() as db:
            db.info["institution_id"] = fixture["tenant"]
            session = AgentSession(institution_id=fixture["tenant"], goal=f"P11 race {prefix}", status="active",
                                   current_step="mutation", priority=[], summary="P11 concurrency fixture", context={})
            db.add(session)
            await db.commit()
            session_id = int(session.id)
        reset_current_institution_id(tenant_token)

        async def assign(entry_id: int):
            token = set_current_institution_id(fixture["tenant"])
            try:
                async with AsyncSessionLocal() as db:
                    db.info["institution_id"] = fixture["tenant"]
                    return await write_tools.assign_faculty_to_entry(
                        db, session_id, entry_id, [targets["shared_faculty"]], 1
                    )
            finally:
                reset_current_institution_id(token)

        outcomes = await asyncio.gather(assign(fixture["entry_1"]), assign(targets["entry_3"]),
                                        return_exceptions=True)
        assigned = [item for item in outcomes if isinstance(item, dict) and item.get("status") == "assigned"]
        rejected = [item for item in outcomes if isinstance(item, ValueError) and "double-booking" in str(item)]
        assert len(assigned) == 1, outcomes
        assert len(rejected) == 1, outcomes

        async def create(section_name: str, room_code: str):
            token = set_current_institution_id(fixture["tenant"])
            try:
                async with AsyncSessionLocal() as db:
                    db.info["institution_id"] = fixture["tenant"]
                    return await write_tools.create_timetable_entry(
                        db, session_id=session_id, section=section_name,
                        subject=f"P11 Subject {prefix}", day="MON", period=3,
                        room=room_code, faculty_ids=[targets["shared_faculty"]],
                        version_id=fixture["version"],
                    )
            finally:
                reset_current_institution_id(token)

        created = await asyncio.gather(
            create(f"II {prefix}-A", f"{prefix}R2"),
            create(f"II {prefix}-B", f"{prefix}R2"),
            return_exceptions=True,
        )
        committed = [item for item in created if isinstance(item, dict) and item.get("status") == "created"]
        rejected = [item for item in created if isinstance(item, ValueError) and "hard violations" in str(item)]
        assert len(committed) == 1, created
        assert len(rejected) == 1, created
    finally:
        await restricted.dispose()
        await admin.dispose()


async def test_p11_delete_entry_is_tenant_scoped_and_serialized_by_version(monkeypatch):
    """Deletion waits on the version lock and cannot target another tenant's row."""
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.models.agent import AgentSession
    from app.services.advisory_lock_manager import AdvisoryLockManager
    from app.core.redis_cache import RedisCacheManager
    from app.services.tool_registry import ToolRegistry
    from app.services.write_tools import delete_timetable_entry

    raw, parsed = _test_db_url()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    from app.core.database import AsyncSessionLocal
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))

    async def no_op(*args, **kwargs):
        return None

    monkeypatch.setattr(ToolRegistry, "log_action", no_op)
    monkeypatch.setattr(RedisCacheManager, "invalidate_version_cache", no_op)

    prefix = f"p11del-{uuid.uuid4().hex[:8]}"
    async with admin.begin() as conn:
        for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                      "faculty", "rooms", "time_slots", "timetable_versions", "timetable_entries",
                      "timetable_entry_faculty", "agent_sessions"):
            await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text(
                f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
            ))
        tenant_a = await _seed_minimal_tenant(conn, prefix)
        tenant_b = await _seed_minimal_tenant(conn, f"{prefix}b")

    async def add_agent_session(tenant_id: int) -> int:
        token = set_current_institution_id(tenant_id)
        try:
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = tenant_id
                session = AgentSession(institution_id=tenant_id, goal=f"P11 delete {prefix}",
                                       status="active", current_step="mutation", priority=[],
                                       summary="P11 delete serialization fixture", context={})
                db.add(session)
                await db.commit()
                return int(session.id)
        finally:
            reset_current_institution_id(token)

    try:
        session_a = await add_agent_session(tenant_a["tenant"])

        # An authenticated tenant cannot resolve or delete another tenant's ID.
        token = set_current_institution_id(tenant_b["tenant"])
        try:
            async with AsyncSessionLocal() as db:
                db.info["institution_id"] = tenant_b["tenant"]
                with pytest.raises(ValueError, match="not found"):
                    await delete_timetable_entry(db, session_a, tenant_a["entry_1"])
                await db.rollback()
        finally:
            reset_current_institution_id(token)
        async with admin.connect() as conn:
            assert await conn.scalar(text("SELECT count(*) FROM timetable_entries WHERE id=:id"),
                                     {"id": tenant_a["entry_1"]}) == 1

        lock_holder = AsyncSessionLocal()
        lock_holder.info["institution_id"] = tenant_a["tenant"]
        await lock_holder.begin()
        await AdvisoryLockManager.acquire_version_lock_now(lock_holder, tenant_a["version"])
        row_lock_statements: list[str] = []

        def capture_row_locks(_conn, _cursor, statement, _parameters, _context, _many):
            upper = " ".join(statement.upper().split())
            if "FOR UPDATE" in upper and "TIMETABLE_ENTRIES" in upper:
                row_lock_statements.append(upper)

        event.listen(restricted.sync_engine, "before_cursor_execute", capture_row_locks)
        deletion_started = asyncio.Event()

        async def delete_under_tenant_a():
            token_a = set_current_institution_id(tenant_a["tenant"])
            try:
                async with AsyncSessionLocal() as db:
                    db.info["institution_id"] = tenant_a["tenant"]
                    deletion_started.set()
                    return await delete_timetable_entry(db, session_a, tenant_a["entry_1"])
            finally:
                reset_current_institution_id(token_a)

        deletion = asyncio.create_task(delete_under_tenant_a())
        await deletion_started.wait()
        await asyncio.sleep(0.25)
        assert not deletion.done(), "Delete must wait for the existing version-scoped transaction lock"
        await lock_holder.commit()
        await lock_holder.close()
        result = await asyncio.wait_for(deletion, timeout=10)
        assert result == {"status": "deleted", "entry_id": tenant_a["entry_1"],
                          "version_id": tenant_a["version"], "warnings": []}
        assert row_lock_statements, "Expected a PostgreSQL row lock on the deleted timetable entry"
        assert all("ORDER BY TIMETABLE_ENTRIES.ID ASC FOR UPDATE" in stmt for stmt in row_lock_statements), \
            row_lock_statements

        async with admin.connect() as conn:
            assert await conn.scalar(text("SELECT count(*) FROM timetable_entries WHERE id=:id"),
                                     {"id": tenant_a["entry_1"]}) == 0
            assert await conn.scalar(text("SELECT count(*) FROM timetable_entry_faculty WHERE timetable_entry_id=:id"),
                                     {"id": tenant_a["entry_1"]}) == 0
            # The other entry in the same version and both entries for tenant B remain.
            assert await conn.scalar(text("SELECT count(*) FROM timetable_entries WHERE id=:id"),
                                     {"id": tenant_a["entry_2"]}) == 1
            assert await conn.scalar(text("SELECT count(*) FROM timetable_entries WHERE institution_id=:tenant"),
                                     {"tenant": tenant_b["tenant"]}) == 2
    finally:
        if "lock_holder" in locals():
            await lock_holder.rollback()
            await lock_holder.close()
        await restricted.dispose()
        await admin.dispose()
