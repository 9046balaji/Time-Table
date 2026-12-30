"""P04 canonical-session storage bridge checks on disposable PostgreSQL only.

The test-only matrix seam isolates persistence/readback mechanics while the real
ConflictChecker and exact curriculum-demand ledger still execute. It is not an
acceptance or publication certification; the public endpoint is separately
verified to retain the production fail-closed matrix.
"""
import asyncio
import json
import os
import uuid
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.auth import create_access_token
from app.core.config import settings
from app.core.redis_cache import RedisCacheManager
from app.schemas.session_contract import (
    CalendarBreak,
    CalendarDefinition,
    CalendarPeriod,
    FacultyAssignment,
    SessionRecurrence,
    TeachingSession,
)
from app.services.session_compatibility_bridge import (
    LegacyEntityBindings,
    LegacyFacultyBinding,
    LegacyPeriodBinding,
    LegacySectionBinding,
    LegacySubjectBinding,
    LegacyVenueBinding,
    build_session_contract_snapshot,
    publish_session_contract_schedule,
    restore_sessions_from_legacy_read,
)
from main import app

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


async def test_p04_canonical_snapshot_postgres_writer_reader_and_api_gates(monkeypatch):
    """Exercise one real draft writer->DB->reader path plus HTTP fail-closed gates."""
    url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert url, "Use the automatic router to provision disposable master PostgreSQL"
    parsed = make_url(url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), "Only disposable master PostgreSQL is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    await asyncio.to_thread(command.upgrade, config, "head")

    admin = create_async_engine(url)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER", async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)
    prefix = f"p04-{uuid.uuid4().hex[:10]}"
    fixture = {}
    try:
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "calendar_shifts", "users", "departments", "branches", "sections",
                          "subjects", "faculty", "rooms", "section_subjects", "time_slots", "timetable_versions"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            tenant = (await conn.execute(text("""INSERT INTO institutions
                (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
                VALUES (:name,:short,'[\"WED\"]',4,60,'08:00',true,now(),now()) RETURNING id"""),
                {"name": f"P04 Synthetic {prefix}", "short": prefix})).scalar_one()
            year = (await conn.execute(text("""INSERT INTO academic_years
                (institution_id,year,semester,is_current,created_at,updated_at)
                VALUES (:tenant,2099,1,false,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
            shift_id = (await conn.execute(text("""INSERT INTO calendar_shifts
                (institution_id,academic_year_id,code,name,start_time,end_time,is_default,is_active,created_at,updated_at)
                VALUES (:tenant,:year,'REGULAR','P04 Synthetic Regular','08:00','10:00',true,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "year": year})).scalar_one()
            department = (await conn.execute(text("""INSERT INTO departments
                (institution_id,code,name,created_at,updated_at) VALUES (:tenant,:code,'Synthetic P04',now(),now()) RETURNING id"""),
                {"tenant": tenant, "code": prefix})).scalar_one()
            branch = (await conn.execute(text("""INSERT INTO branches
                (institution_id,dept_id,code,name,created_at,updated_at) VALUES (:tenant,:dept,:code,'Synthetic',now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": department, "code": prefix})).scalar_one()
            section = (await conn.execute(text("""INSERT INTO sections
                (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
                VALUES (:tenant,:branch,3,'A',:name,30,:year,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "branch": branch, "name": f"III {prefix}-A", "year": year})).scalar_one()
            await conn.execute(text("""INSERT INTO section_profiles
                (institution_id,section_id,shift_code,shift_profile_id)
                VALUES (:tenant,:section,'REGULAR',:shift_id)"""),
                {"tenant": tenant, "section": section, "shift_id": shift_id})
            subject = (await conn.execute(text("""INSERT INTO subjects
                (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'P04 Synthetic Subject',2,0,0,false,false,'L',now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": department, "code": f"S{prefix}"})).scalar_one()
            faculty = (await conn.execute(text("""INSERT INTO faculty
                (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
                VALUES (:tenant,:dept,:employee,'P04 Faculty','Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": department, "employee": f"E{prefix}"})).scalar_one()
            room = (await conn.execute(text("""INSERT INTO rooms
                (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'classroom',70,'1','P04',false,true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "dept": department, "code": f"R{prefix}"})).scalar_one()
            await conn.execute(text("""INSERT INTO section_subjects
                (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
                 lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
                VALUES (:tenant,:section,:subject,2,0,0,:faculty,'[]'::json,now(),now())"""),
                {"tenant": tenant, "section": section, "subject": subject, "faculty": faculty})
            slot_ids = []
            for period, start, end in ((1, "08:00", "09:00"), (2, "09:00", "10:00")):
                slot_ids.append((await conn.execute(text("""INSERT INTO time_slots
                    (institution_id,academic_year_id,shift_code,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
                    VALUES (:tenant,:year,'REGULAR','WED',:period,:label,:start,:end,false,now(),now()) RETURNING id"""),
                    {"tenant": tenant, "year": year, "period": period, "label": f"P{period}",
                     "start": time.fromisoformat(start), "end": time.fromisoformat(end)})).scalar_one())
            from app.services.wizard_generation_provenance import build_period_config_snapshot
            source_period_snapshot = build_period_config_snapshot(
                institution_id=int(tenant),
                academic_year_id=int(year),
                shift_code="REGULAR",
                calendar_status="CONFIGURED",
                teaching_slots=[
                    {"id": int(slot_ids[0]), "day": "WED", "period": 1, "slot_name": "P1",
                     "shift_id": "REGULAR", "start_time": "08:00", "end_time": "09:00", "duration_minutes": 60},
                    {"id": int(slot_ids[1]), "day": "WED", "period": 2, "slot_name": "P2",
                     "shift_id": "REGULAR", "start_time": "09:00", "end_time": "10:00", "duration_minutes": 60},
                ],
                blocked_intervals=[],
            )
            source_version = (await conn.execute(text("""INSERT INTO timetable_versions
                (institution_id,academic_year_id,version_label,is_current,source,notes,period_config_snapshot,created_at,updated_at)
                VALUES (:tenant,:year,:label,false,'MANUAL','P04 test source',CAST(:period_snapshot AS jsonb),now(),now()) RETURNING id"""),
                {"tenant": tenant, "year": year, "label": f"S-{prefix[-8:]}",
                 "period_snapshot": json.dumps(source_period_snapshot)})).scalar_one()
            user = (await conn.execute(text("""INSERT INTO users
                (institution_id,email,password_hash,role,is_active,created_at,updated_at)
                VALUES (:tenant,:email,'synthetic-test-only','ADMIN',true,now(),now()) RETURNING id"""),
                {"tenant": tenant, "email": f"{prefix}@synthetic.test"})).scalar_one()
            fixture = {"tenant": tenant, "year": year, "department": department, "branch": branch,
                       "section": section, "subject": subject, "faculty": faculty, "room": room,
                       "slots": slot_ids, "source_version": source_version, "user": user,
                       "section_name": f"III {prefix}-A", "subject_code": f"S{prefix}",
                       "room_code": f"R{prefix}", "faculty_name": "P04 Faculty", "email": f"{prefix}@synthetic.test"}

        weekday = next(candidate for candidate in (date(2099, 11, day) for day in range(1, 29)) if candidate.isoweekday() == 3)
        calendar = CalendarDefinition(
            calendar_id=f"p04-{prefix}", calendar_version="2099-A", institution_id=fixture["tenant"],
            timezone="Asia/Kolkata", valid_from=date(2099, 1, 1), valid_to=date(2099, 12, 31),
            weekday_keys=("WED",), weekday_iso_numbers={"WED": 3},
            periods=(
                CalendarPeriod(period_id="p-a", weekday_key="WED", order_index=10, label="A", starts_at="08:00", ends_at="09:00"),
                CalendarPeriod(period_id="p-b", weekday_key="WED", order_index=20, label="B", starts_at="09:00", ends_at="10:00"),
            ), breaks=(CalendarBreak(break_id="lunch", weekday_key="WED", label="Lunch", starts_at="12:00", ends_at="13:00"),),
        )
        recurrence = SessionRecurrence(frequency="WEEKLY", weekday_keys=("WED",), starts_on=date(2099, 1, 1), ends_on=date(2099, 12, 31))
        sessions = (TeachingSession(
            teaching_session_id=f"{prefix}-multi-period-session", institution_id=fixture["tenant"], academic_year_id=fixture["year"],
            calendar_id=calendar.calendar_id, calendar_version=calendar.calendar_version,
            policy_version="synthetic-policy", data_version="synthetic-data", activity_kind="TEACHING", activity_type="L",
            subject_id=fixture["subject"], component_id=f"{fixture['subject']}:L", participating_section_ids=(fixture["section"],),
            faculty=(FacultyAssignment(faculty_id=fixture["faculty"], role="LEAD"),), venue_id=fixture["room"],
            weekday_key="WED", occupied_period_ids=("p-a", "p-b"),
            starts_at=datetime.combine(weekday, time(8, 0), tzinfo=ZoneInfo("Asia/Kolkata")),
            ends_at=datetime.combine(weekday, time(10, 0), tzinfo=ZoneInfo("Asia/Kolkata")),
            recurrence=recurrence,
        ),)
        bindings = (
            LegacyPeriodBinding(period_id="p-a", time_slot_id=fixture["slots"][0], day="WED", period=1, starts_at="08:00", ends_at="09:00"),
            LegacyPeriodBinding(period_id="p-b", time_slot_id=fixture["slots"][1], day="WED", period=2, starts_at="09:00", ends_at="10:00"),
        )
        entities = LegacyEntityBindings(
            sections=(LegacySectionBinding(section_id=fixture["section"], section_name=fixture["section_name"], year_level=3),),
            subjects=(LegacySubjectBinding(subject_id=fixture["subject"], subject_code=fixture["subject_code"], subject_name="P04 Synthetic Subject"),),
            venues=(LegacyVenueBinding(venue_id=fixture["room"], room_code=fixture["room_code"]),),
            faculty=(LegacyFacultyBinding(faculty_id=fixture["faculty"], faculty_name=fixture["faculty_name"]),),
            entry_type_by_activity={"L": "L"},
        )
        snapshot = build_session_contract_snapshot(calendar=calendar, sessions=sessions, period_bindings=bindings, entity_bindings=entities)

        # Exercise the public route's authentication/tenant checks and its normal
        # production gate (no test seam): no incomplete matrix may reach DB write.
        token = create_access_token({"sub": fixture["email"], "institution_id": fixture["tenant"], "role": "ADMIN"})
        headers = {"Authorization": f"Bearer {token}"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p04-test") as client:
            unauthenticated = await client.post("/api/v1/timetable/canonical-draft", json={})
            assert unauthenticated.status_code == 401
            spoofed = snapshot.model_dump(mode="json")
            spoofed["calendar"]["institution_id"] = fixture["tenant"] + 100
            mismatch = await client.post("/api/v1/timetable/canonical-draft", headers=headers,
                json={"version_label": f"X-{prefix[-8:]}", "source_version_id": fixture["source_version"], "session_contract_snapshot": spoofed})
            assert mismatch.status_code == 403, mismatch.text
            fail_closed = await client.post("/api/v1/timetable/canonical-draft", headers=headers,
                json={"version_label": f"G-{prefix[-8:]}", "source_version_id": fixture["source_version"],
                      "session_contract_snapshot": snapshot.model_dump(mode="json")})
            assert fail_closed.status_code == 422, fail_closed.text
            assert "independent hard-constraint matrix" in fail_closed.text

        # The production API remains fail-closed above. For the positive path,
        # create synthetic policy decisions through the same persisted P02
        # proposal/review/approval service, with a distinct coordinator and
        # administrator, scoped to this disposable tenant/year/section.
        from wizard_persistence_support import seed_approved_policy_bundle
        async with async_sessionmaker(restricted, expire_on_commit=False, autoflush=False)() as policy_db:
            policy_db.info["institution_id"] = fixture["tenant"]
            await policy_db.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"),
                                    {"tenant": str(fixture["tenant"])})
            await seed_approved_policy_bundle(
                policy_db,
                institution_id=fixture["tenant"],
                academic_year_id=fixture["year"],
                section_ids={fixture["section"]},
                year_levels={3},
                quota_by_section={fixture["section"]: 2},
                working_days=("WED",),
                daily_periods=4,
                policy_overrides={
                    "SAT_P8": {
                        "applicable": False,
                        "not_applicable_reason": "Synthetic Wednesday-only calendar has no Saturday Period 8 coordinate.",
                    },
                },
            )

        # Test-only matrix seam proves only that the established writer can
        # atomically store/read the typed contract. The real checker and demand
        # ledger are not mocked and execute in publish_schedule.
        from backend.solver.conflict_checker import ConflictChecker
        monkeypatch.setattr(ConflictChecker, "generate_constraint_satisfaction_matrix",
                            lambda *args, **kwargs: {"is_valid": True, "rules": {}})
        # Force the historical user-ID/agent-session-ID collision case. The API
        # uses sentinel 0 and must create a new tenant-owned audit session.
        async with admin.begin() as conn:
            await conn.execute(text("""INSERT INTO agent_sessions
                (id,institution_id,goal,status,current_step,priority,iteration,total_iterations,
                 approval_required,approval_status,completed_actions,failed_actions,created_at,updated_at)
                VALUES (:id,:tenant,'Unrelated pre-existing agent session','active','observe','[]'::json,1,1,
                 false,'none','[]'::json,'[]'::json,now(),now())
                ON CONFLICT (id) DO NOTHING"""), {"id": fixture["user"], "tenant": fixture["tenant"]})
            await conn.execute(text("SELECT setval(pg_get_serial_sequence('agent_sessions','id'), GREATEST(COALESCE((SELECT max(id) FROM agent_sessions),0),1),true)"))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p04-test") as client:
            api_success = await client.post("/api/v1/timetable/canonical-draft", headers=headers,
                json={"version_label": f"A-{prefix[-8:]}", "source_version_id": fixture["source_version"],
                      "session_contract_snapshot": snapshot.model_dump(mode="json")})
            assert api_success.status_code == 200, api_success.text
            assert api_success.json()["entries_written"] == 2
        async with admin.connect() as conn:
            action = (await conn.execute(text("""SELECT a.session_id,s.goal,s.institution_id FROM agent_actions a
                JOIN agent_sessions s ON s.id=a.session_id WHERE a.tool_name='publish_schedule'
                AND a.arguments->>'version_label'=:label ORDER BY a.id DESC LIMIT 1"""),
                {"label": f"A-{prefix[-8:]}"})).mappings().one()
            assert action["session_id"] != fixture["user"]
            assert action["goal"].startswith("Automated Tool Execution: publish_schedule")
            assert action["institution_id"] == fixture["tenant"]

        async with async_sessionmaker(restricted, expire_on_commit=False, autoflush=False)() as db:
            db.info["institution_id"] = fixture["tenant"]
            await db.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(fixture["tenant"])})
            from app.models.agent import AgentSession
            agent_session = AgentSession(institution_id=fixture["tenant"], goal="P04 storage test", status="active")
            db.add(agent_session)
            await db.flush()
            result = await publish_session_contract_schedule(
                db, session_id=agent_session.id, snapshot_data=snapshot,
                version_label=f"R-{prefix[-8:]}", source_version_id=fixture["source_version"], notes="Synthetic P04 storage test",
            )
            assert result["entries_written"] == 2
            version_id = result["version_id"]
            db.info["institution_id"] = fixture["tenant"]
            await db.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(fixture["tenant"])})
            from app.services.timetable_service import TimetableService
            read = await TimetableService.get_version_timetable(db, version_id=version_id, section_name="ALL", bypass_cache=True)
            assert read["session_contract_status"] == "VERIFIED"
            assert {item["teaching_session_id"] for item in read["canonical_sessions"]} == {item.teaching_session_id for item in sessions}
            restored = restore_sessions_from_legacy_read(read["session_contract_snapshot"], read["entries"])
            assert {item.teaching_session_id for item in restored} == {item.teaching_session_id for item in sessions}
            assert len(read["entries"]) == 2
            entry_to_link = {link["entry_id"]: link for link in read["session_contract_snapshot"]["row_links"]}
            assert {entry_to_link[row["id"]]["canonical_session_id"] for row in read["entries"]} == {sessions[0].teaching_session_id}
            assert len([link for link in entry_to_link.values() if link["canonical_session_id"] == sessions[0].teaching_session_id]) == 2
            row_ids = [row["id"] for row in read["entries"]]
            assert len(set(row_ids)) == 2
            from app.services.calendar_sync_service import CalendarSyncService
            ical = await CalendarSyncService.generate_master_ical(db, version_id=version_id)
            first_wednesday = date(2099, 1, 1) + timedelta(days=(3 - date(2099, 1, 1).isoweekday()) % 7)
            assert f"DTSTART;TZID=Asia/Kolkata:{first_wednesday:%Y%m%d}T080000" in ical
            assert f"DTEND;TZID=Asia/Kolkata:{first_wednesday:%Y%m%d}T100000" in ical
            assert "RRULE:FREQ=WEEKLY;BYDAY=WE;UNTIL=" in ical
            assert "152000" not in ical and "081500" not in ical, "canonical export must not use legacy PERIOD_TIMES"

            # A mutation that cannot keep the session snapshot synchronized is
            # rejected before any row write.
            from app.services.write_tools import delete_timetable_entry
            with pytest.raises(ValueError, match="legacy row mutations are disabled"):
                await delete_timetable_entry(db, agent_session.id, row_ids[0])
            await db.rollback()

        # The PostgreSQL trigger makes the canonical envelope write-once; this
        # is a direct DB mutation attempt, not only a Python-side guard check.
        from sqlalchemy.exc import DBAPIError
        async with admin.connect() as conn:
            with pytest.raises(DBAPIError, match="CANNOT_MODIFY_IMMUTABLE_SESSION_SNAPSHOT"):
                async with conn.begin():
                    await conn.execute(text("UPDATE timetable_versions SET session_contract_snapshot='{}'::jsonb WHERE id=:id"),
                                       {"id": version_id})
        async with admin.connect() as conn:
            stored_digest = (await conn.execute(text("SELECT session_contract_snapshot->>'content_sha256' FROM timetable_versions WHERE id=:id"),
                                                {"id": version_id})).scalar_one()
            assert stored_digest == result["session_contract_sha256"]

        # A post-flush sidecar failure must roll back the draft and all projected
        # rows together; nothing is allowed to commit half a bridge.
        import app.services.session_compatibility_bridge as bridge
        original_bind = bridge.bind_persisted_entry_ids
        monkeypatch.setattr(bridge, "bind_persisted_entry_ids", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("injected sidecar bind failure")))
        async with async_sessionmaker(restricted, expire_on_commit=False, autoflush=False)() as db:
            db.info["institution_id"] = fixture["tenant"]
            await db.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(fixture["tenant"])})
            from app.models.agent import AgentSession
            agent_session = AgentSession(institution_id=fixture["tenant"], goal="P04 rollback test", status="active")
            db.add(agent_session)
            await db.flush()
            with pytest.raises(RuntimeError, match="injected sidecar bind failure"):
                await publish_session_contract_schedule(
                    db, session_id=agent_session.id, snapshot_data=snapshot,
                version_label=f"B-{prefix[-8:]}", source_version_id=fixture["source_version"],
                )
            await db.rollback()
        monkeypatch.setattr(bridge, "bind_persisted_entry_ids", original_bind)
        async with admin.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant AND version_label=:label"),
                {"tenant": fixture["tenant"], "label": f"B-{prefix[-8:]}"})).scalar_one() == 0
            assert (await conn.execute(text("SELECT count(*) FROM timetable_entries e JOIN timetable_versions v ON v.id=e.timetable_version_id WHERE v.institution_id=:tenant AND v.version_label=:label"),
                {"tenant": fixture["tenant"], "label": f"B-{prefix[-8:]}"})).scalar_one() == 0

        # Migration downgrade/upgrade acceptance lives in the dedicated
        # migration tests. This P04 workflow shares the disposable master DB,
        # which can contain preserved notification snapshots from other lanes;
        # do not downgrade schema beneath those durable rows here.
    finally:
        await redis.aclose()
        await restricted.dispose()
        await admin.dispose()
