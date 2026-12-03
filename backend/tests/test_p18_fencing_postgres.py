"""P18 worker-attempt fencing against the routed disposable PostgreSQL lane."""
import asyncio
import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from redis.asyncio import Redis

from app.services import durable_solve_jobs as jobs

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


async def _seed_archivable_version(conn, prefix: str) -> dict[str, int]:
    tenant = (await conn.execute(text("""INSERT INTO institutions
        (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
        VALUES (:name,:short,'[\"MON\"]',3,50,'08:00',true,now(),now()) RETURNING id"""),
        {"name": f"P18 recovery {prefix}", "short": prefix})).scalar_one()
    year = (await conn.execute(text("""INSERT INTO academic_years
        (institution_id,year,semester,is_current,created_at,updated_at)
        VALUES (:tenant,2099,1,false,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
    dept = (await conn.execute(text("""INSERT INTO departments
        (institution_id,code,name,created_at,updated_at)
        VALUES (:tenant,:code,'P18 Recovery Department',now(),now()) RETURNING id"""),
        {"tenant": tenant, "code": f"{prefix}D"})).scalar_one()
    branch = (await conn.execute(text("""INSERT INTO branches
        (institution_id,dept_id,code,name,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'P18 Recovery Branch',now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}B"})).scalar_one()
    section = (await conn.execute(text("""INSERT INTO sections
        (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
        VALUES (:tenant,:branch,2,'A',:name,20,:year,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "branch": branch, "name": f"II {prefix}-A", "year": year})).scalar_one()
    subject = (await conn.execute(text("""INSERT INTO subjects
        (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
        VALUES (:tenant,:dept,:code,:title,1,0,0,false,false,'L',now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}S", "title": f"P18 Recovery Subject {prefix}"})).scalar_one()
    faculty = (await conn.execute(text("""INSERT INTO faculty
        (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
        VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "employee": f"{prefix}F", "name": f"P18 Faculty {prefix}"})).scalar_one()
    room = (await conn.execute(text("""INSERT INTO rooms
        (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'classroom',40,'1','P18',false,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}R"})).scalar_one()
    slot = (await conn.execute(text("""INSERT INTO time_slots
        (institution_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
        VALUES (:tenant,'MON',1,'P1','08:15','09:05',false,now(),now()) RETURNING id"""),
        {"tenant": tenant})).scalar_one()
    version = (await conn.execute(text("""INSERT INTO timetable_versions
        (institution_id,academic_year_id,version_label,is_current,source,notes,created_at,updated_at)
        VALUES (:tenant,:year,:label,false,'MANUAL','P18 disposable restore fixture',now(),now()) RETURNING id"""),
        {"tenant": tenant, "year": year, "label": f"P18R-{prefix}"})).scalar_one()
    await conn.execute(text("""INSERT INTO section_subjects
        (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
        VALUES (:tenant,:section,:subject,1,0,0,:faculty,'[]'::json,now(),now())"""),
        {"tenant": tenant, "section": section, "subject": subject, "faculty": faculty})
    entry = (await conn.execute(text("""INSERT INTO timetable_entries
        (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,entry_type,is_global_sync,span_periods,raw_subject_text,raw_room_text,version_token,created_at,updated_at)
        VALUES (:tenant,:version,:section,:subject,:room,:slot,CAST(:faculty_ids AS jsonb),'L',false,1,:subject_text,:room_code,7,now(),now()) RETURNING id"""),
        {"tenant": tenant, "version": version, "section": section, "subject": subject, "room": room,
         "slot": slot, "faculty_ids": json.dumps([faculty]), "subject_text": f"P18 Recovery Subject {prefix}",
         "room_code": f"{prefix}R"})).scalar_one()
    await conn.execute(text("""INSERT INTO timetable_entry_faculty
        (institution_id,timetable_entry_id,faculty_id,role_type,created_at,updated_at)
        VALUES (:tenant,:entry,:faculty,'LEAD',now(),now())"""),
        {"tenant": tenant, "entry": entry, "faculty": faculty})
    return {"tenant": tenant, "year": year, "section": section, "subject": subject,
            "room": room, "slot": slot, "version": version, "entry": entry, "faculty": faculty}


async def test_expired_worker_attempt_is_fenced_under_postgres_row_locks():
    raw_url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw_url, "P18 requires the automatic router's disposable master PostgreSQL lane"
    parsed = make_url(raw_url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P18 may only use the labelled disposable master database"

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")
    engine = create_async_engine(raw_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    prefix = f"p18-{uuid.uuid4().hex[:10]}"
    institution_id = None
    try:
        async with engine.begin() as conn:
            await conn.execute(text("LOCK TABLE institutions IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text("""SELECT setval(pg_get_serial_sequence('institutions','id'),
                GREATEST(COALESCE((SELECT max(id) FROM institutions),0),1),true)"""))
            institution_id = (await conn.execute(text("""INSERT INTO institutions
                (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
                 is_active,created_at,updated_at)
                VALUES (:name,:short,'[\"MON\"]',2,60,'08:00',true,now(),now()) RETURNING id"""),
                {"name": f"P18 synthetic tenant {prefix}", "short": prefix})).scalar_one()

        async with session_factory() as db:
            db.info["institution_id"] = institution_id
            job, created = await jobs.create_job(
                db, institution_id=institution_id, request_kind="solve_config",
                request_snapshot={"algorithm": "CP-SAT", "scope": "P18-SYNTHETIC"},
                idempotency_key=f"{prefix}-idempotency",
            )
            assert created is True
            job_id = job.id
            attempt_one = await jobs.claim_job(db, institution_id, job_id)
            assert attempt_one is not None
            assert int(attempt_one.attempt_count) == 1

            # Model a worker loss after its PostgreSQL lease expires; retry
            # reuses the logical job row, then the second claim gets generation 2.
            setattr(attempt_one, "lease_expires_at", datetime.now(timezone.utc) - timedelta(seconds=1))
            await db.commit()
            await jobs.retry_job(db, institution_id, job_id)
            attempt_two = await jobs.claim_job(db, institution_id, job_id)
            assert attempt_two is not None
            assert int(attempt_two.attempt_count) == 2
            current_lease = attempt_two.lease_expires_at
            current_sequence = attempt_two.event_sequence

            # These calls acquire SELECT FOR UPDATE on PostgreSQL. A stale
            # generation is rejected while the current attempt stays unchanged.
            assert await jobs.renew_job_lease(db, institution_id, job_id, 1) is False
            with pytest.raises(HTTPException) as stale_progress:
                await jobs.append_job_event(db, institution_id, job_id, "stale_progress",
                                            expected_attempt_count=1)
            assert stale_progress.value.status_code == 409
            with pytest.raises(HTTPException) as stale_terminal:
                await jobs.transition_job(db, institution_id, job_id, "failed",
                                          expected_attempt_count=1)
            assert stale_terminal.value.status_code == 409

            await db.refresh(attempt_two)
            assert attempt_two.status == "running"
            assert attempt_two.attempt_count == 2
            assert attempt_two.event_sequence == current_sequence
            assert attempt_two.lease_expires_at.replace(tzinfo=timezone.utc) == current_lease.replace(tzinfo=timezone.utc)

            assert await jobs.renew_job_lease(db, institution_id, job_id, 2) is True
            await jobs.append_job_event(db, institution_id, job_id, "attempt_two_progress",
                                        expected_attempt_count=2)
            await jobs.transition_job(
                db, institution_id, job_id, "failed", expected_attempt_count=2,
                error_code="SYNTHETIC_P18_COMPLETE", error_message="Disposable PostgreSQL fencing fixture",
            )
            await db.refresh(attempt_two)
            assert attempt_two.status == "failed"
            assert attempt_two.error_code == "SYNTHETIC_P18_COMPLETE"

    finally:
        # The router destroys this labelled disposable PostgreSQL container
        # after the lane; keep the append-only event ledger intact until then.
        await engine.dispose()


async def test_archive_restore_recovers_version_entries_faculty_and_invalidates_disposable_redis(monkeypatch):
    from app.core.tenant_context import set_current_institution_id, reset_current_institution_id
    from app.core.redis_cache import RedisCacheManager
    from app.models.timetable import TimetableEntry, TimetableVersion
    from app.models.timetable_backup import TimetableVersionBackup
    from app.models.timetable_entry_faculty import TimetableEntryFaculty
    from app.services.version_lifecycle_service import VersionLifecycleService

    raw_url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    redis_url = os.environ.get("REDIS_URL")
    assert raw_url and redis_url, "P18 recovery requires routed disposable PostgreSQL and Redis"
    parsed = make_url(raw_url)
    redis_parsed = make_url(redis_url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P18 recovery may only use the labelled disposable master database"
    assert (redis_parsed.host in {"127.0.0.1", "localhost"}
            and redis_parsed.port == int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))), \
        "P18 recovery may only use the labelled disposable Redis service"

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw_url)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    session_factory = async_sessionmaker(restricted, expire_on_commit=False, autoflush=False)
    redis = Redis.from_url(redis_url, decode_responses=True)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)
    monkeypatch.setattr(RedisCacheManager, "_redis_available", True)
    prefix = f"r{uuid.uuid4().hex[:8]}"
    try:
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                          "faculty", "rooms", "time_slots", "timetable_versions", "timetable_entries",
                          "timetable_entry_faculty", "timetable_versions_backup", "timetable_entries_backup"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            fixture = await _seed_archivable_version(conn, prefix)

        stale_version_key = f"cache:tt:{{i{fixture['tenant']}_v{fixture['version']}}}:full"
        tenant_sentinel_key = f"cache:tt:{{i{fixture['tenant']}_v999999999}}:full"
        await redis.set(stale_version_key, "stale-original-version")
        await redis.set(tenant_sentinel_key, "stale-tenant-version")
        tenant_token = set_current_institution_id(fixture["tenant"])
        try:
            async with session_factory() as db:
                db.info["institution_id"] = fixture["tenant"]
                archived = await VersionLifecycleService.archive_version(
                    db, fixture["version"], deleted_by="P18-disposable-recovery-test",
                )
                assert archived["slots_archived"] == 1
                backup_id = int(archived["backup_id"])
                assert await redis.get(stale_version_key) is None
                backup = (await db.execute(select(TimetableVersionBackup).where(
                    TimetableVersionBackup.id == backup_id,
                    TimetableVersionBackup.institution_id == fixture["tenant"],
                ))).scalar_one()
                snapshot = backup.snapshot_data[0]
                assert snapshot["original_entry_id"] == fixture["entry"]
                assert snapshot["version_token"] == 7
                assert snapshot["faculty_mappings"] == [{
                    "faculty_id": fixture["faculty"], "role_type": "LEAD", "role": "LEAD",
                }]

                restored = await VersionLifecycleService.restore_version(db, backup_id)
                assert restored["slots_restored"] == 1
                restored_version_id = int(restored["restored_version_id"])
                assert await db.get(TimetableVersionBackup, backup_id) is None
                row = (await db.execute(select(TimetableVersion).where(
                    TimetableVersion.id == restored_version_id,
                    TimetableVersion.institution_id == fixture["tenant"],
                ))).scalar_one()
                assert row.is_current is False
                assert row.version_label == f"P18R-{prefix}"
                assert row.source == "RESTORED(MANUAL)"
                restored_entry = (await db.execute(select(TimetableEntry).where(
                    TimetableEntry.timetable_version_id == restored_version_id,
                    TimetableEntry.institution_id == fixture["tenant"],
                ))).scalar_one()
                assert restored_entry.section_id == fixture["section"]
                assert restored_entry.subject_id == fixture["subject"]
                assert restored_entry.room_id == fixture["room"]
                assert restored_entry.time_slot_id == fixture["slot"]
                assert restored_entry.faculty_ids == [fixture["faculty"]]
                assert restored_entry.version_token == 1
                mapping = (await db.execute(select(TimetableEntryFaculty).where(
                    TimetableEntryFaculty.timetable_entry_id == restored_entry.id,
                    TimetableEntryFaculty.institution_id == fixture["tenant"],
                ))).scalar_one()
                assert mapping.faculty_id == fixture["faculty"]
                assert mapping.role_type == "LEAD"
                # Restore cache invalidation removes all version entries for this tenant.
                assert await redis.get(tenant_sentinel_key) is None
                assert not await redis.keys(f"cache:tt:{{i{fixture['tenant']}_v*}}*")
        finally:
            reset_current_institution_id(tenant_token)
    finally:
        await redis.aclose()
        await restricted.dispose()
        await admin.dispose()
