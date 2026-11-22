"""P07 disposable two-tenant PostgreSQL read/write-boundary evidence.

These tests cover tenant-scoped reads, real restricted-role RLS/FK guards, and
persisted row/faculty-link parity. They deliberately do not replace the hard
rule matrix or certify solver publication; those remain P05/P06 dependencies.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import uuid
from datetime import time
from pathlib import Path
from typing import Any

import pytest
import asyncpg
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.auth import create_access_token
from app.core.config import settings
from app.core.redis_cache import RedisCacheManager
from main import app

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _master_url() -> tuple[str, URL]:
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw, "P07 requires the automatic router's disposable master PostgreSQL lane"
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"} and parsed.port == 15433
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P07 may only use the labelled disposable master database"
    return raw, parsed


async def _seed_tenant(
    conn,
    prefix: str,
    n: int,
    *,
    working_days: tuple[str, ...] = ("MON", "TUE", "WED", "THU", "FRI", "SAT"),
    daily_periods: int = 8,
    period_duration_minutes: int = 50,
    period_intervals: tuple[tuple[time, time], ...] | None = None,
    section_name_prefix: str = "III",
    demand_slots: int = 1,
    login_passwords: tuple[str, str] | None = None,
) -> dict[str, Any]:
    if login_passwords is None:
        admin_password_hash = proposer_password_hash = "synthetic-p07-no-password"
    else:
        from app.core.security import hash_password

        admin_password_hash = hash_password(login_passwords[0])
        proposer_password_hash = hash_password(login_passwords[1])
    tenant = (await conn.execute(text("""INSERT INTO institutions
        (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
        VALUES (:name,:short,CAST(:days AS jsonb),:periods,:duration,'08:00',true,now(),now()) RETURNING id"""),
        {"name": f"P07 Synthetic {prefix} {n}", "short": f"{prefix}-{n}",
         "days": json.dumps(working_days), "periods": daily_periods,
         "duration": period_duration_minutes})).scalar_one()
    year = (await conn.execute(text("""INSERT INTO academic_years
        (institution_id,year,semester,is_current,created_at,updated_at)
        VALUES (:tenant,2099,1,true,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
    dept = (await conn.execute(text("""INSERT INTO departments
        (institution_id,code,name,created_at,updated_at)
        VALUES (:tenant,:code,'P07 synthetic department',now(),now()) RETURNING id"""),
        {"tenant": tenant, "code": f"{prefix}-D{n}"})).scalar_one()
    branch = (await conn.execute(text("""INSERT INTO branches
        (institution_id,dept_id,code,name,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'P07 synthetic branch',now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}-B{n}"})).scalar_one()
    section = (await conn.execute(text("""INSERT INTO sections
        (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
        VALUES (:tenant,:branch,3,'A',:name,24,:year,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "branch": branch, "name": f"{section_name_prefix} {prefix}-{n}-A", "year": year})).scalar_one()
    subject = (await conn.execute(text("""INSERT INTO subjects
        (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
        VALUES (:tenant,:dept,:code,:title,:hours,0,0,false,false,'L',now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}S{n}", "title": f"P07 Subject {n}", "hours": 1})).scalar_one()
    faculty = (await conn.execute(text("""INSERT INTO faculty
        (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
        VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "employee": f"{prefix}F{n}", "name": f"P07 Faculty {n}"})).scalar_one()
    faculty_ids = [faculty]
    faculty_names = [f"P07 Faculty {n}"]
    for faculty_index in range(1, min(demand_slots, 3)):
        extra_name = f"P07 Faculty {n}-{faculty_index + 1}"
        extra_faculty = (await conn.execute(text("""INSERT INTO faculty
            (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
            VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
            {"tenant": tenant, "dept": dept, "employee": f"{prefix}F{n}-{faculty_index + 1}",
             "name": extra_name})).scalar_one()
        faculty_ids.append(extra_faculty)
        faculty_names.append(extra_name)
    room = (await conn.execute(text("""INSERT INTO rooms
        (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'classroom',40,'1','P07',false,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "dept": dept, "code": f"{prefix}R{n}"})).scalar_one()
    assignment = (await conn.execute(text("""INSERT INTO section_subjects
        (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
         lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
        VALUES (:tenant,:section,:subject,1,0,0,:faculty,'[]'::json,now(),now()) RETURNING id"""),
        {"tenant": tenant, "section": section, "subject": subject, "faculty": faculty})).scalar_one()
    # Keep multi-period synthetic quotas as distinct single-period subjects so
    # a short teaching week does not ask the solver to repeat one course on the
    # same day many times.
    for index in range(1, demand_slots):
        extra_subject = (await conn.execute(text("""INSERT INTO subjects
            (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
            VALUES (:tenant,:dept,:code,:title,1,0,0,false,false,'L',now(),now()) RETURNING id"""),
            {"tenant": tenant, "dept": dept, "code": f"{prefix}S{n}-{index+1}",
             "title": f"P07 Subject {n}-{index+1}"})).scalar_one()
        await conn.execute(text("""INSERT INTO section_subjects
            (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
             lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
            VALUES (:tenant,:section,:subject,1,0,0,:faculty,'[]'::json,now(),now())"""),
            {"tenant": tenant, "section": section, "subject": extra_subject,
             "faculty": faculty_ids[index % len(faculty_ids)]})
    slot_ids = {}
    if period_intervals is not None:
        assert len(period_intervals) == daily_periods
    for day_index, day in enumerate(working_days):
        for period in range(1, daily_periods + 1):
            if period_intervals is not None:
                start_at, end_at = period_intervals[period - 1]
            else:
                slot_start_minutes = 8 * 60 + (period - 1) * period_duration_minutes
                slot_end_minutes = slot_start_minutes + period_duration_minutes
                start_at = time(slot_start_minutes // 60, slot_start_minutes % 60)
                end_at = time(slot_end_minutes // 60, slot_end_minutes % 60)
            slot_id = (await conn.execute(text("""INSERT INTO time_slots
                (institution_id,day,period,slot_label,start_time,end_time,is_blocked,created_at,updated_at)
                VALUES (:tenant,:day,:period,:label,:start,:end,false,now(),now()) RETURNING id"""),
                {"tenant": tenant, "day": day, "period": period, "label": f"P{period}",
                 "start": start_at, "end": end_at})).scalar_one()
            slot_ids[(day, period)] = slot_id
    first_calendar_slot = (working_days[0], 1)
    slot = slot_ids[first_calendar_slot]
    version = (await conn.execute(text("""INSERT INTO timetable_versions
        (institution_id,academic_year_id,version_label,is_current,source,notes,created_at,updated_at)
        VALUES (:tenant,:year,'P07-CURRENT',true,'MANUAL','Synthetic P07 source',now(),now()) RETURNING id"""),
        {"tenant": tenant, "year": year})).scalar_one()
    entry = (await conn.execute(text("""INSERT INTO timetable_entries
        (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,
         entry_type,is_global_sync,span_periods,raw_subject_text,raw_room_text,version_token,created_at,updated_at)
        VALUES (:tenant,:version,:section,:subject,:room,:slot,CAST(:faculties AS jsonb),
         'L',false,1,:subject_name,:room_code,1,now(),now()) RETURNING id"""),
        {"tenant": tenant, "version": version, "section": section, "subject": subject,
         "room": room, "slot": slot, "faculties": json.dumps([faculty]),
         "subject_name": f"P07 Subject {n}", "room_code": f"{prefix}R{n}"})).scalar_one()
    await conn.execute(text("""INSERT INTO timetable_entry_faculty
        (institution_id,timetable_entry_id,faculty_id,role_type,created_at,updated_at)
        VALUES (:tenant,:entry,:faculty,'LEAD',now(),now())"""),
        {"tenant": tenant, "entry": entry, "faculty": faculty})
    user_email = f"{prefix}-{n}@synthetic.test"
    user_id = (await conn.execute(text("""INSERT INTO users
        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
        VALUES (:tenant,:email,:password_hash,'ADMIN',true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "email": user_email, "password_hash": admin_password_hash})).scalar_one()
    proposer_email = f"{prefix}-{n}-proposer@synthetic.test"
    proposer_id = (await conn.execute(text("""INSERT INTO users
        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
        VALUES (:tenant,:email,:password_hash,'HOD',true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "email": proposer_email, "password_hash": proposer_password_hash})).scalar_one()
    return {"tenant": tenant, "year": year, "department": dept, "branch": branch,
            "section": section, "subject": subject, "faculty": faculty, "room": room,
            "assignment": assignment, "slot": slot, "slot_ids": slot_ids,
            "working_days": working_days, "daily_periods": daily_periods,
            "period_intervals": period_intervals,
            "version": version, "entry": entry,
            "user": user_id, "email": user_email, "proposer": proposer_id,
            "proposer_email": proposer_email, "section_name": f"{section_name_prefix} {prefix}-{n}-A",
            "demand_slots": demand_slots,
            "faculty_ids": faculty_ids, "faculty_names": faculty_names,
            "subject_code": f"{prefix}S{n}", "room_code": f"{prefix}R{n}",
            "subject_name": f"P07 Subject {n}", "faculty_name": f"P07 Faculty {n}"}


async def _approve_synthetic_policy_bundle(client, fixture, *, proposer_headers, approver_headers):
    """Exercise real P02 proposal/review/approval records for a synthetic tenant."""
    days = list(fixture["working_days"])
    periods = int(fixture["daily_periods"])
    section_id = int(fixture["section"])
    # Neither synthetic curriculum includes a counselling component. Keep the
    # approved scope aligned with what the legacy CP-SAT lock can enforce.
    counselling = {
        "applicable": False,
        "not_applicable_reason": "Synthetic curriculum has no counselling component.",
    }
    params = {
        "COUNSELLING": counselling,
        "YEAR3_SL": {"applicable": False, "not_applicable_reason": "Synthetic curriculum has no SL/EL component."},
        "YEAR4_SL": {"applicable": False, "not_applicable_reason": "Synthetic curriculum has no SL/EL component."},
        "CREDITS": {"applicable": False, "not_applicable_reason": "Synthetic fixture supplies explicit scheduled period demand and contains no credit-bearing curriculum fields."},
        "LIBRARY": {"required_periods_by_section": {str(section_id): 0}, "allowed_days": days, "allowed_periods": list(range(1, periods + 1))},
        # CP-SAT currently supports the legacy Saturday P8 block only; do not
        # approve an unblocking policy that the solver cannot honor.
        "SAT_P8": (
            {"blocked": True, "day": "SAT", "period": 8}
            if "SAT" in days and periods >= 8
            else {"applicable": False, "not_applicable_reason": "Synthetic calendar has no Saturday Period 8 coordinate."}
        ),
        "LAB_SPAN": {"max_continuous_periods": 2},
        "WEEKLY_QUOTAS": {"periods_by_section": {str(section_id): int(fixture["demand_slots"])}},
        "MINORS": {"applicable": False, "not_applicable_reason": "Synthetic B has no minors/honors cohort."},
        "GPU_ROOMS": {"applicable": False, "not_applicable_reason": "Synthetic B has no GPU subjects."},
        "TAS": {"required_joint_sessions": [], "not_applicable_reason": "Synthetic B has one section."},
        "RELIEF": {"applicable": False, "not_applicable_reason": "Synthetic fixture has no administrative relief appointments or workload policy authority."},
        "BELL_TIMES": {"working_days": days, "daily_periods": periods,
                        "periods": [{"day": day, "period": period} for day in days for period in range(1, periods + 1)]},
    }
    from datetime import date, timedelta
    for topic, parameters in params.items():
        proposal = await client.post("/api/v1/academic-policies", headers=proposer_headers, json={
            "academic_year_id": fixture["year"], "topic": topic,
            "scope": {"cohort_years": [3], "section_ids": [section_id]},
            "rule_version": "synthetic-p07-v1",
            "effective_from": date.today().isoformat(),
            "effective_to": (date.today() + timedelta(days=365)).isoformat(),
            "parameters": parameters,
            "source_authority": "Synthetic test authority for isolated College B acceptance only",
            "reason": "Explicit synthetic timetable acceptance fixture",
        })
        assert proposal.status_code == 201, proposal.text
        version_id = proposal.json()["id"]
        for action, sequence in (("REVIEWED", 1), ("APPROVED", 2)):
            decision = await client.post(f"/api/v1/academic-policies/{version_id}/decisions",
                headers=approver_headers, json={
                    "action": action, "expected_sequence": sequence,
                    "reason": f"Synthetic acceptance {action.lower()}",
                    "source_evidence": "Isolated P07 two-tenant synthetic fixture",
                })
            assert decision.status_code == 200, decision.text


async def test_p07_restricted_role_two_tenant_http_read_parity_and_negative_fk(monkeypatch, tmp_path):
    raw_url, parsed = _master_url()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", raw_url)
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw_url)
    restricted_url = parsed.set(username="timetable_app")
    restricted = create_async_engine(restricted_url)

    async with admin.connect() as conn:
        role = (await conn.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname='timetable_app'"))).one()
        assert role == (False, False), "Application test client must use non-superuser/non-BYPASSRLS role"
        app_role_password = restricted_url.password
        assert app_role_password, "Router must provide a restricted test-role credential"

    import app.core.database as database
    restricted_sessions = async_sessionmaker(restricted, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        restricted_sessions)
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)
    prefix = f"p07-{uuid.uuid4().hex[:9]}"
    credentials = {
        0: (f"{prefix}-tenant-a-admin-password", f"{prefix}-tenant-a-hod-password"),
        1: (f"{prefix}-tenant-b-admin-password", f"{prefix}-tenant-b-hod-password"),
    }
    try:
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                          "faculty", "rooms", "section_subjects", "time_slots", "timetable_versions",
                          "timetable_entries", "timetable_entry_faculty", "users"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            tenant_a = await _seed_tenant(conn, prefix, 0, login_passwords=credentials[0])
            tenant_b = await _seed_tenant(
                conn, prefix, 1,
                working_days=("TUE", "WED"),
                daily_periods=3,
                period_duration_minutes=45,
                demand_slots=6,
                login_passwords=credentials[1],
            )

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p07-test") as client:
            async def login_headers(fixture, *, email, password, role):
                login = await client.post(
                    "/api/v1/auth/login",
                    json={"username": email, "password": password},
                )
                assert login.status_code == 200, login.text
                login_body = login.json()
                assert login_body["username"] == email
                assert login_body["role"] == role
                assert login_body["token_type"] == "bearer"
                auth_headers = {"Authorization": f"Bearer {login_body['access_token']}"}

                # Login's issued token must resolve back to the exact active
                # institution membership used for credential verification.
                profile = await client.get("/api/v1/auth/me", headers=auth_headers)
                assert profile.status_code == 200, profile.text
                profile_body = profile.json()
                assert profile_body["authenticated"] is True
                assert profile_body["username"] == email
                assert profile_body["role"] == role
                assert profile_body["institution_id"] == fixture["tenant"]
                return auth_headers

            admin_headers = {}
            proposer_headers = {}
            for index, fixture in enumerate((tenant_a, tenant_b)):
                admin_headers[int(fixture["tenant"])] = await login_headers(
                    fixture,
                    email=fixture["email"],
                    password=credentials[index][0],
                    role="ADMIN",
                )
                proposer_headers[int(fixture["tenant"])] = await login_headers(
                    fixture,
                    email=fixture["proposer_email"],
                    password=credentials[index][1],
                    role="HOD",
                )

            def headers(fixture):
                return admin_headers[int(fixture["tenant"])]

            a_read = await client.get(f"/api/v1/timetable/version/{tenant_a['version']}",
                                      params={"section_name": "ALL"}, headers=headers(tenant_a))
            b_read = await client.get(f"/api/v1/timetable/version/{tenant_b['version']}",
                                      params={"section_name": "ALL"}, headers=headers(tenant_b))
            assert a_read.status_code == b_read.status_code == 200
            a_body, b_body = a_read.json(), b_read.json()
            assert a_body["version_id"] == tenant_a["version"] and len(a_body["entries"]) == 1
            assert b_body["version_id"] == tenant_b["version"] and len(b_body["entries"]) == 1
            assert a_body["entries"][0]["section"] == tenant_a["section_name"]
            assert b_body["entries"][0]["section"] == tenant_b["section_name"]
            assert a_body["entries"][0]["subject"] == tenant_a["subject_name"]
            assert b_body["entries"][0]["subject"] == tenant_b["subject_name"]
            assert a_body["entries"][0]["room"] == tenant_a["room_code"]
            assert b_body["entries"][0]["room"] == tenant_b["room_code"]
            assert a_body["entries"][0]["faculty"] == [tenant_a["faculty_name"]]
            assert b_body["entries"][0]["faculty"] == [tenant_b["faculty_name"]]

            # Tenant A and B use distinct persisted calendars (A is the
            # canonical six-day/eight-period grid; B is Tue/Wed × P1–P3).
            assert tenant_a["working_days"] != tenant_b["working_days"]
            assert tenant_a["daily_periods"] == 8 and tenant_b["daily_periods"] == 3

            # Exercise the authenticated durable generation lifecycle for both
            # institutions. Celery publication is suppressed so this test uses
            # only the disposable PostgreSQL lane; the production worker
            # orchestration and wizard generation/persistence paths still run.
            from app.api.v1 import solve_jobs as solve_jobs_api
            from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
            from backend.tasks.solve_job_tasks import _execute as execute_durable_job

            async def suppress_external_celery_dispatch(_job):
                return None

            monkeypatch.setattr(solve_jobs_api, "dispatch_job", suppress_external_celery_dispatch)

            # Exercise the actual P02 review/approval workflow for both
            # synthetic tenants. Unwired and missing-policy rejection is
            # covered by the focused P05 policy-topic tests.
            await _approve_synthetic_policy_bundle(
                client, tenant_a,
                proposer_headers=proposer_headers[int(tenant_a["tenant"])],
                approver_headers=admin_headers[int(tenant_a["tenant"])],
            )
            await _approve_synthetic_policy_bundle(
                client, tenant_b,
                proposer_headers=proposer_headers[int(tenant_b["tenant"])],
                approver_headers=admin_headers[int(tenant_b["tenant"])],
            )

            version_counts_before = {}
            async with admin.connect() as conn:
                for tenant in (tenant_a, tenant_b):
                    version_counts_before[tenant["tenant"]] = (await conn.execute(
                        text("SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant"),
                        {"tenant": tenant["tenant"]},
                    )).scalar_one()

            queued_jobs = {}
            for tenant in (tenant_a, tenant_b):
                tenant_headers = {
                    **headers(tenant),
                    "Idempotency-Key": f"{prefix}-generation-{tenant['tenant']}",
                }
                enqueue = await client.post(
                    "/api/v1/solve/generate-from-wizard",
                    headers=tenant_headers,
                    json={
                        "sections": [str(tenant["section_name"])],
                        "generation_mode": "fresh",
                        "is_incremental": False,
                        "publish_if_complete": True,
                    },
                )
                assert enqueue.status_code == 202, enqueue.text
                queued = enqueue.json()
                assert queued["status"] == "queued" and queued["created"] is True
                assert queued["institution_id"] == tenant["tenant"]
                queued_jobs[int(tenant["tenant"])] = (tenant, tenant_headers, queued["run_id"])

                # HTTP idempotency must return the same tenant job without
                # creating another generation intent.
                replay = await client.post(
                    "/api/v1/solve/generate-from-wizard",
                    headers=tenant_headers,
                    json={
                        "sections": [str(tenant["section_name"])],
                        "generation_mode": "fresh",
                        "is_incremental": False,
                        "publish_if_complete": True,
                    },
                )
                assert replay.status_code == 202, replay.text
                assert replay.json()["run_id"] == queued["run_id"]
                assert replay.json()["created"] is False

            async def run_tenant_job(tenant, job_id):
                context_token = set_current_institution_id(int(tenant["tenant"]))
                try:
                    return await execute_durable_job(int(tenant["tenant"]), str(job_id))
                finally:
                    reset_current_institution_id(context_token)

            # These independent A/B jobs execute concurrently. Each carries
            # its own authoritative tenant context and different calendar.
            worker_results = await asyncio.gather(*(
                run_tenant_job(tenant, job_id)
                for tenant, _tenant_headers, job_id in queued_jobs.values()
            ))
            assert len(worker_results) == 2

            for result, (tenant, tenant_headers, job_id) in zip(
                worker_results, queued_jobs.values(), strict=True
            ):
                assert result["run_id"] == job_id
                assert result["status"] == "published"
                job_response = await client.get(
                    f"/api/v1/solve/jobs/{job_id}?after_sequence=0",
                    headers=headers(tenant),
                )
                assert job_response.status_code == 200, job_response.text
                job_body = job_response.json()
                outcome = job_body["outcome"]
                assert job_body["status"] == "published"
                version_id = job_body["committed_version_id"]
                assert version_id is not None
                assert outcome["solver_status"] in {"OPTIMAL", "FEASIBLE", "PARTIAL"}
                assert job_body["committed_version_id"] == version_id
                assert "constraint_matrix" in outcome, sorted(outcome)
                assert outcome["validation_status"] == "VALIDATED", outcome
                assert outcome["persistence_status"] == "COMMITTED", outcome
                assert outcome["publication_status"] == "PUBLISHED", outcome
                assert outcome["constraint_matrix"]["is_valid"] is True
                assert not any(rule["status"] in {"NOT_EVALUATED", "PARTIAL", "FAIL"}
                               for rule in outcome["constraint_matrix"]["rules"].values()
                               if rule["category"] == "HARD")
                event_sequences = [event["sequence"] for event in job_body["events"]]
                assert event_sequences == sorted(set(event_sequences))
                assert job_body["events"][-1]["status"] == "published"
                async with admin.connect() as conn:
                    snapshot = (await conn.execute(text(
                        "SELECT constraint_config_snapshot FROM timetable_versions "
                        "WHERE institution_id=:tenant AND id=:version"
                    ), {"tenant": tenant["tenant"], "version": version_id})).scalar_one()
                    assert snapshot["institution_id"] == tenant["tenant"]
                    assert snapshot["academic_year_id"] == tenant["year"]
                    assert len(snapshot["approved_policy_sha256"]) == 64
                    current_versions = (await conn.execute(text(
                        "SELECT id FROM timetable_versions WHERE institution_id=:tenant AND is_current=true"
                    ), {"tenant": tenant["tenant"]})).scalars().all()
                    assert current_versions == [version_id]
                    after_count = (await conn.execute(
                        text("SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant"),
                        {"tenant": tenant["tenant"]},
                    )).scalar_one()
                    assert after_count == version_counts_before[tenant["tenant"]] + 1
                generated_read = await client.get(
                    f"/api/v1/timetable/version/{version_id}",
                    params={"section_name": "ALL"}, headers=headers(tenant),
                )
                assert generated_read.status_code == 200
                assert generated_read.json()["version_id"] == version_id
                generated_export = await client.get(
                    f"/api/v1/export/json?version_id={version_id}", headers=tenant_headers
                )
                assert generated_export.status_code == 200
                assert len(generated_export.json()["entries"]) == outcome["persisted_entry_count"]

            # Tenant A cannot inspect, cancel, or retry Tenant B's durable job
            # even when it knows the opaque job identifier.
            tenant_b_job_id = queued_jobs[int(tenant_b["tenant"])][2]
            for foreign_response in (
                await client.get(f"/api/v1/solve/jobs/{tenant_b_job_id}", headers=headers(tenant_a)),
                await client.post(f"/api/v1/solve/jobs/{tenant_b_job_id}/cancel", headers=headers(tenant_a)),
                await client.post(f"/api/v1/solve/jobs/{tenant_b_job_id}/retry", headers=headers(tenant_a)),
            ):
                assert foreign_response.status_code == 404, foreign_response.text

            # Tenant-scoped exports read the same rows and do not fall back to
            # another tenant's workbook when a foreign version ID is supplied.
            a_export = await client.get(
                f"/api/v1/export/json?version_id={tenant_a['version']}", headers=headers(tenant_a)
            )
            b_export = await client.get(
                f"/api/v1/export/json?version_id={tenant_b['version']}", headers=headers(tenant_b)
            )
            assert a_export.status_code == b_export.status_code == 200
            assert a_export.json()["entries"][0]["section"] == tenant_a["section_name"]
            assert b_export.json()["entries"][0]["section"] == tenant_b["section_name"]
            foreign_export = await client.get(
                f"/api/v1/export/json?version_id={tenant_b['version']}", headers=headers(tenant_a)
            )
            assert foreign_export.status_code == 200
            assert foreign_export.json()["version_id"] is None
            assert foreign_export.json()["entries"] == []

            # IDs are opaque: requesting tenant B's version as tenant A must
            # return no B records, even though the numeric ID is known.
            foreign_read = await client.get(f"/api/v1/timetable/version/{tenant_b['version']}",
                                            params={"section_name": "ALL"}, headers=headers(tenant_a))
            assert foreign_read.status_code == 200
            assert foreign_read.json()["version_id"] is None
            assert foreign_read.json()["entries"] == []
            assert foreign_read.json()["session_contract_snapshot"] is None

            unauthenticated = await client.get("/api/v1/timetable/versions", params={"nocache": "true"})
            assert unauthenticated.status_code == 401

        # Exercise the database composite tenant FK through the actual restricted
        # role under tenant A's RLS context. The cross-tenant insert must fail,
        # and its failure must leave A/B row counts untouched.
        async with admin.connect() as conn:
            before = (await conn.execute(text("SELECT count(*) FROM timetable_entries"))).scalar_one()
        async with restricted.connect() as conn:
            transaction = await conn.begin()
            await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"),
                               {"tenant": str(tenant_a["tenant"])})
            with pytest.raises(DBAPIError):
                await conn.execute(text("""INSERT INTO timetable_entries
                    (institution_id,timetable_version_id,section_id,subject_id,room_id,time_slot_id,faculty_ids,
                     entry_type,is_global_sync,span_periods,version_token,created_at,updated_at)
                    VALUES (:tenant,:version,:foreign_section,:subject,:room,:slot,'[]'::jsonb,'L',false,1,1,now(),now())"""),
                    {"tenant": tenant_a["tenant"], "version": tenant_a["version"],
                     "foreign_section": tenant_b["section"], "subject": tenant_a["subject"],
                     "room": tenant_a["room"], "slot": tenant_a["slot"]})
            await transaction.rollback()
        async with admin.connect() as conn:
            after = (await conn.execute(text("SELECT count(*) FROM timetable_entries"))).scalar_one()
            assert before == after
            assert (await conn.execute(text("SELECT count(*) FROM timetable_entries WHERE institution_id=:tenant"),
                                       {"tenant": tenant_a["tenant"]})).scalar_one() == 2
            assert (await conn.execute(text("SELECT count(*) FROM timetable_entries WHERE institution_id=:tenant"),
                                       {"tenant": tenant_b["tenant"]})).scalar_one() == 7
    finally:
        await redis.aclose()
        await restricted.dispose()
        await admin.dispose()


async def test_p07_two_tenant_celery_worker_process_publishes_durable_jobs(monkeypatch, tmp_path):
    """Exercise worker publication under tenant-specific calendars, including P12 custom bell times."""
    from urllib.parse import urlsplit

    from celery import Celery
    from kombu import Connection

    from app.services.solve_service import SolveService
    from backend.tasks.solve_job_tasks import execute_durable_solve_job

    raw_url, parsed = _master_url()
    assert os.environ.get("TIMETABLE_PYTEST_CHILD") == "1", (
        "Celery worker-process acceptance must run inside the automatic disposable router"
    )
    redis_url = os.environ.get("REDIS_URL", "")
    redis_parts = urlsplit(redis_url)
    assert (redis_parts.scheme == "redis" and redis_parts.hostname in {"127.0.0.1", "localhost"}
            and redis_parts.port == 16379 and redis_parts.path == "/0"), (
        "Celery worker must use only the router's disposable Redis database"
    )
    monkeypatch.setattr(settings, "DATABASE_URL", raw_url)
    monkeypatch.setattr(settings, "REDIS_URL", redis_url)
    redis_probe = Redis.from_url(redis_url, decode_responses=True)
    await redis_probe.ping()

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw_url)
    restricted_url = parsed.set(username="timetable_app")
    restricted = create_async_engine(restricted_url)
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    monkeypatch.setattr(RedisCacheManager, "_redis", None)
    monkeypatch.setattr(RedisCacheManager, "_redis_available", None)

    from test_p07_postgres_acceptance import _approve_synthetic_policy_bundle

    prefix = f"p07w-{uuid.uuid4().hex[:8]}"
    credentials = {
        0: (f"{prefix}-a-admin-password", f"{prefix}-a-hod-password"),
        1: (f"{prefix}-b-admin-password", f"{prefix}-b-hod-password"),
    }
    fixtures = []
    worker = None
    worker_log = None
    worker_tmp = tmp_path / f"celery-{uuid.uuid4().hex[:8]}"
    worker_tmp.mkdir()
    worker_log_path = worker_tmp / "worker.log"

    def worker_log_text():
        if not worker_log_path.exists():
            return ""
        return worker_log_path.read_text(encoding="utf-8", errors="replace")

    async def version_count(tenant_id: int) -> int:
        async with admin.connect() as conn:
            return await conn.scalar(text(
                "SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant"
            ), {"tenant": tenant_id})

    async def db_entries(version_id: int, tenant_id: int):
        async with admin.connect() as conn:
            rows = (await conn.execute(text("""SELECT e.id,e.section_id,e.subject_id,e.room_id,e.time_slot_id,
                    e.faculty_ids,e.entry_type,e.span_periods,ts.day,ts.period,ts.start_time,ts.end_time
                FROM timetable_entries e
                JOIN time_slots ts ON ts.institution_id=e.institution_id AND ts.id=e.time_slot_id
                WHERE e.institution_id=:tenant AND e.timetable_version_id=:version
                ORDER BY e.id"""), {"tenant": tenant_id, "version": version_id})).mappings().all()
            return [dict(row) for row in rows]

    try:
        async with admin.begin() as conn:
            for table in (
                "institutions", "academic_years", "departments", "branches", "sections", "subjects",
                "faculty", "rooms", "section_subjects", "time_slots", "timetable_versions",
                "timetable_entries", "timetable_entry_faculty", "users",
            ):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
                ))
            fixtures.append(await _seed_tenant(
                conn, prefix, 0, login_passwords=credentials[0], demand_slots=1,
            ))
            fixtures.append(await _seed_tenant(
                conn, prefix, 1, working_days=("MON", "TUE", "THU", "FRI"), daily_periods=4,
                period_duration_minutes=45,
                period_intervals=(
                    (time(7, 30), time(8, 15)),
                    (time(8, 20), time(9, 5)),
                    (time(9, 10), time(9, 55)),
                    (time(10, 10), time(10, 55)),
                ),
                demand_slots=6, login_passwords=credentials[1],
            ))

        # Start a fresh worker pointed explicitly at the router-owned Redis and
        # the same restricted PostgreSQL role used by the HTTP process.
        worker_env = os.environ.copy()
        worker_env.update(
            DATABASE_URL=restricted_url.render_as_string(hide_password=False),
            REDIS_URL=redis_url,
            CELERY_BROKER_URL=redis_url,
            CELERY_RESULT_BACKEND=redis_url,
        )
        repo_root = Path(__file__).resolve().parents[2]
        worker_env["PYTHONPATH"] = os.pathsep.join(
            path for path in (str(repo_root), str(repo_root / "backend"), worker_env.get("PYTHONPATH", "")) if path
        )
        worker_log = worker_log_path.open("w", encoding="utf-8")
        worker = subprocess.Popen(
            [sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
             "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
             f"--hostname=p07-{uuid.uuid4().hex[:8]}@%h", "--without-gossip", "--without-mingle",
             "--without-heartbeat", "-Q", "celery"],
            cwd=repo_root, env=worker_env, stdout=worker_log, stderr=subprocess.STDOUT,
        )
        ready_deadline = asyncio.get_running_loop().time() + 30
        while asyncio.get_running_loop().time() < ready_deadline:
            if worker.poll() is not None:
                raise AssertionError(f"Disposable P07 Celery worker exited before readiness:\n{worker_log_text()}")
            worker_log.flush()
            if "ready." in worker_log_text().lower():
                break
            await asyncio.sleep(0.1)
        else:
            raise AssertionError(f"Disposable P07 Celery worker did not become ready:\n{worker_log_text()}")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p07-worker.test") as client:
            auth_headers = {}
            for index, fixture in enumerate(fixtures):
                login = await client.post("/api/v1/auth/login", json={
                    "username": fixture["email"], "password": credentials[index][0],
                })
                assert login.status_code == 200, login.text
                assert login.json()["username"] == fixture["email"]
                assert login.json()["role"] == "ADMIN"
                headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
                profile = await client.get("/api/v1/auth/me", headers=headers)
                assert profile.status_code == 200, profile.text
                assert profile.json()["institution_id"] == fixture["tenant"]
                auth_headers[int(fixture["tenant"])] = headers

                proposer_login = await client.post("/api/v1/auth/login", json={
                    "username": fixture["proposer_email"], "password": credentials[index][1],
                })
                assert proposer_login.status_code == 200, proposer_login.text
                assert proposer_login.json()["role"] == "HOD"
                proposer_headers = {"Authorization": f"Bearer {proposer_login.json()['access_token']}"}
                proposer_profile = await client.get("/api/v1/auth/me", headers=proposer_headers)
                assert proposer_profile.status_code == 200, proposer_profile.text
                assert proposer_profile.json()["institution_id"] == fixture["tenant"]
                await _approve_synthetic_policy_bundle(
                    client, fixture, proposer_headers=proposer_headers, approver_headers=headers,
                )

            before_counts = {int(f["tenant"]): await version_count(int(f["tenant"])) for f in fixtures}
            queued_by_tenant = {}
            for fixture in fixtures:
                tenant_id = int(fixture["tenant"])
                headers = {**auth_headers[tenant_id], "Idempotency-Key": f"{prefix}-worker-{tenant_id}"}
                queued = await client.post(
                    "/api/v1/solve/generate-from-wizard", headers=headers,
                    json={"sections": [str(fixture["section_name"])], "generation_mode": "fresh",
                          "is_incremental": False, "publish_if_complete": True,
                          "solver_timeout_seconds": 30},
                )
                assert queued.status_code == 202, queued.text
                assert queued.json()["status"] == "queued"
                assert queued.json()["created"] is True
                assert queued.json()["institution_id"] == tenant_id
                assert queued.json().get("dispatch_warning") is None, queued.json()
                queued_by_tenant[tenant_id] = (fixture, headers, queued.json()["run_id"])

                replay = await client.post(
                    "/api/v1/solve/generate-from-wizard", headers=headers,
                    json={"sections": [str(fixture["section_name"])], "generation_mode": "fresh",
                          "is_incremental": False, "publish_if_complete": True,
                          "solver_timeout_seconds": 30},
                )
                assert replay.status_code == 202, replay.text
                assert replay.json()["run_id"] == queued.json()["run_id"]
                assert replay.json()["created"] is False

            completed_by_tenant = {}
            for tenant_id, (fixture, headers, job_id) in queued_by_tenant.items():
                deadline = asyncio.get_running_loop().time() + 90
                completed = None
                while asyncio.get_running_loop().time() < deadline:
                    response = await client.get(
                        f"/api/v1/solve/jobs/{job_id}?after_sequence=0", headers=auth_headers[tenant_id],
                    )
                    assert response.status_code == 200, response.text
                    candidate = response.json()
                    if candidate["status"] in {"draft", "published", "failed", "cancelled"}:
                        completed = candidate
                        break
                    await asyncio.sleep(0.25)
                assert completed is not None, f"worker timed out; log:\n{worker_log_text()}"
                assert completed["status"] == "published", completed
                assert completed["outcome"]["validation_status"] == "VALIDATED", completed
                assert completed["outcome"]["persistence_status"] == "COMMITTED", completed
                assert completed["outcome"]["publication_status"] == "PUBLISHED", completed
                matrix = completed["outcome"]["constraint_matrix"]
                assert matrix["is_valid"] is True
                assert not any(rule["status"] in {"NOT_EVALUATED", "PARTIAL", "FAIL"}
                               for rule in matrix["rules"].values() if rule["category"] == "HARD")
                assert completed["events"][-1]["status"] == "published"
                version_id = completed["committed_version_id"]
                assert version_id is not None

                async with admin.connect() as conn:
                    snapshot = (await conn.execute(text(
                        "SELECT constraint_config_snapshot FROM timetable_versions "
                        "WHERE institution_id=:tenant AND id=:version"
                    ), {"tenant": tenant_id, "version": version_id})).scalar_one()
                    assert snapshot["institution_id"] == tenant_id
                    assert snapshot["academic_year_id"] == fixture["year"]
                    assert len(snapshot["approved_policy_sha256"]) == 64
                    current = (await conn.execute(text(
                        "SELECT id FROM timetable_versions WHERE institution_id=:tenant AND is_current=true"
                    ), {"tenant": tenant_id})).scalars().all()
                    assert current == [version_id]
                    assert await version_count(tenant_id) == before_counts[tenant_id] + 1

                readback = await client.get(
                    f"/api/v1/timetable/version/{version_id}", params={"section_name": "ALL"},
                    headers=auth_headers[tenant_id],
                )
                assert readback.status_code == 200, readback.text
                assert readback.json()["version_id"] == version_id
                exported = await client.get(
                    f"/api/v1/export/json?version_id={version_id}", headers=auth_headers[tenant_id],
                )
                assert exported.status_code == 200, exported.text
                read_entries = readback.json()["entries"]
                export_entries = exported.json()["entries"]
                persisted = await db_entries(int(version_id), tenant_id)
                assert len(read_entries) == len(export_entries) == len(persisted) > 0
                assert exported.json()["version_id"] == version_id
                assert {row["id"] for row in read_entries} == {row["id"] for row in export_entries}
                assert {row["id"] for row in read_entries} == {row["id"] for row in persisted}
                assert all(bool(row["faculty_ids"]) for row in persisted), "each persisted row retains its faculty payload"
                # The generated tenant-B records must resolve through its exact
                # persisted four-day/four-period grid and non-VFSTR bell times.
                allowed_coordinates = {
                    (day, period)
                    for day in fixture["working_days"]
                    for period in range(1, int(fixture["daily_periods"]) + 1)
                }
                assert all((row["day"], row["period"]) in allowed_coordinates for row in persisted)
                if fixture.get("period_intervals") is not None:
                    expected_intervals = {
                        period: interval
                        for period, interval in enumerate(fixture["period_intervals"], start=1)
                    }
                    assert all(
                        (row["start_time"], row["end_time"]) == expected_intervals[row["period"]]
                        for row in persisted
                    )
                completed_by_tenant[tenant_id] = (fixture, headers, job_id, completed, version_id)

            # Explicit broker redelivery of each already-terminal job must be
            # consumed by the child worker as a no-op and leave event/version
            # state unchanged.
            duplicate_publisher = Celery("p07_duplicate_delivery", broker=redis_url, backend=None,
                                         set_as_current=False, fixups=[])
            for tenant_id, (fixture, headers, job_id, completed, version_id) in completed_by_tenant.items():
                duplicate_id = f"{job_id}-duplicate-delivery"
                with Connection(redis_url) as connection:
                    sent = duplicate_publisher.send_task(
                        execute_durable_solve_job.name,
                        kwargs={"institution_id": tenant_id, "job_id": job_id}, task_id=duplicate_id,
                        ignore_result=True, retry=False, connection=connection,
                    )
                assert sent.id == duplicate_id
                received = f"Task execute_durable_solve_job[{duplicate_id}] received"
                succeeded = f"Task execute_durable_solve_job[{duplicate_id}] succeeded"
                deadline = asyncio.get_running_loop().time() + 30
                while asyncio.get_running_loop().time() < deadline:
                    worker_log.flush()
                    if succeeded in worker_log_text():
                        break
                    await asyncio.sleep(0.1)
                assert worker_log_text().count(received) == 1, worker_log_text()
                assert succeeded in worker_log_text(), worker_log_text()
                after = await client.get(
                    f"/api/v1/solve/jobs/{job_id}?after_sequence=0", headers=auth_headers[tenant_id],
                )
                assert after.status_code == 200, after.text
                assert after.json()["event_sequence"] == completed["event_sequence"]
                assert after.json()["committed_version_id"] == version_id
                assert await version_count(tenant_id) == before_counts[tenant_id] + 1
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                await asyncio.to_thread(worker.wait, 15)
            except subprocess.TimeoutExpired:
                worker.kill()
                await asyncio.to_thread(worker.wait, 10)
        if worker_log is not None:
            worker_log.close()
        await redis_probe.aclose()
        await RedisCacheManager.close_client()
        await restricted.dispose()
        await admin.dispose()


async def test_p19_mcp_http_tools_are_authenticated_and_rls_tenant_scoped(monkeypatch):
    """Exercise MCP through HTTP over the real disposable restricted-role PostgreSQL lane."""
    raw_url, parsed = _master_url()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", raw_url)
    await asyncio.to_thread(command.upgrade, config, "head")
    admin = create_async_engine(raw_url)
    restricted_url = parsed.set(username="timetable_app")
    restricted = create_async_engine(restricted_url)
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)
    prefix = f"p19-mcp-{uuid.uuid4().hex[:9]}"
    try:
        async with admin.connect() as conn:
            role = (await conn.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname='timetable_app'"
            ))).one()
            assert role == (False, False), "MCP must execute as a restricted non-superuser without BYPASSRLS"
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                          "faculty", "rooms", "section_subjects", "time_slots", "timetable_versions",
                          "timetable_entries", "timetable_entry_faculty", "users"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
                ))
            tenant_a = await _seed_tenant(conn, prefix, 0)
            tenant_b = await _seed_tenant(conn, prefix, 1)

        def headers(fixture):
            token = create_access_token({
                "sub": fixture["email"],
                "institution_id": fixture["tenant"],
                "role": "ADMIN",
            })
            return {"Authorization": f"Bearer {token}"}

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p19-mcp-test") as client:
            unauthenticated = await client.post(
                "/api/v1/agent/mcp/rpc",
                json={"jsonrpc": "2.0", "id": "unauth", "method": "tools/list", "params": {}},
            )
            assert unauthenticated.status_code == 401

            # MCP tool discovery is an authenticated request, and valid
            # notifications must remain response-less over the HTTP boundary.
            listed = await client.post(
                "/api/v1/agent/mcp/rpc",
                headers=headers(tenant_a),
                json={"jsonrpc": "2.0", "id": "tools-a", "method": "tools/list", "params": {}},
            )
            assert listed.status_code == 200, listed.text
            assert listed.json()["id"] == "tools-a"
            advertised = {item["name"] for item in listed.json()["result"]["tools"]}
            assert advertised == {"detect_room_clashes", "validate_candidate_conflicts"}
            unsupported_alias = await client.post(
                "/api/v1/agent/mcp/rpc",
                headers=headers(tenant_a),
                json={
                    "jsonrpc": "2.0",
                    "id": "formal-proof-alias",
                    "method": "tools/call",
                    "params": {
                        "name": "generate_formal_proof_certificate",
                        "arguments": {"entries": [{"day": "MON", "period": 1}]},
                    },
                },
            )
            assert unsupported_alias.status_code == 200, unsupported_alias.text
            assert unsupported_alias.json()["error"]["code"] == -32601
            assert "result" not in unsupported_alias.json()
            notification = await client.post(
                "/api/v1/agent/mcp/rpc",
                headers=headers(tenant_b),
                json={"jsonrpc": "2.0", "method": "tools/list", "params": {}},
            )
            assert notification.status_code == 204
            assert notification.content == b""

            async def call(token, version_id, request_id):
                response = await client.post(
                    "/api/v1/agent/mcp/rpc",
                    headers=token,
                    json={
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "method": "tools/call",
                        "params": {
                            "name": "detect_room_clashes",
                            "arguments": {"version_id": version_id},
                        },
                    },
                )
                assert response.status_code == 200, response.text
                return response.json()

            a_own = await call(headers(tenant_a), tenant_a["version"], "a-own")
            b_own = await call(headers(tenant_b), tenant_b["version"], "b-own")
            a_foreign = await call(headers(tenant_a), tenant_b["version"], "a-foreign")
            b_foreign = await call(headers(tenant_b), tenant_a["version"], "b-foreign")

            for own in (a_own, b_own):
                assert own["result"]["status"] == "SUCCESS"
                assert own["result"]["room_clashes"] == 0
                assert own["result"]["evidence_type"] == "ROOM_CONFLICT_CHECK"
                assert "demand and policy completeness are not certified" in own["result"]["validation_scope"]
            for foreign in (a_foreign, b_foreign):
                assert foreign["error"]["code"] == -32004
                assert "VERSION_NOT_FOUND" in foreign["error"]["message"]
                assert "result" not in foreign
    finally:
        await redis.aclose()
        await restricted.dispose()
        await admin.dispose()


async def test_p07_fresh_database_bootstrap_from_frozen_schema(monkeypatch):
    """Bootstrap a genuinely empty local test DB, never the cloned/live DB."""
    raw_url, parsed = _master_url()
    database_name = f"p07_fresh_{uuid.uuid4().hex[:12]}"
    admin_url = parsed.set(database="postgres")
    admin = await asyncpg.connect(admin_url.set(drivername="postgresql").render_as_string(hide_password=False))
    target_url = parsed.set(database=database_name)
    target_connect_url = target_url.set(drivername="postgresql").render_as_string(hide_password=False)
    created = False
    try:
        existing = await admin.fetchval("SELECT 1 FROM pg_database WHERE datname=$1", database_name)
        assert existing is None
        await admin.execute(f'CREATE DATABASE "{database_name}"')
        created = True
        monkeypatch.setenv("P07_BOOTSTRAP_DATABASE_URL", target_url.render_as_string(hide_password=False))
        bootstrap = Path(__file__).resolve().parents[2] / "scripts" / "p07_postgres_bootstrap.py"
        completed = subprocess.run([sys.executable, str(bootstrap), "--bootstrap"],
                                   capture_output=True, text=True, check=False, timeout=300)
        assert completed.returncode == 0, completed.stderr or completed.stdout
        result = json.loads(completed.stdout)
        assert result["database"] == database_name
        assert result["baseline_revision"] == "20261111_tenant_fk_integrity"
        assert result["head_count"] == 1
        assert result["status"] == "upgraded_to_head"

        fresh_admin = await asyncpg.connect(target_connect_url)
        try:
            revision = await fresh_admin.fetchval("SELECT version_num FROM alembic_version")
            assert revision == result["alembic_revisions"][0]
            # Check all declared ORM tables/columns exist in the bootstrapped
            # physical schema. Extra historical database-only objects remain
            # represented by the separately captured full object manifest.
            import sys as _sys
            backend_path = str(Path(__file__).resolve().parents[1])
            if backend_path not in _sys.path:
                _sys.path.insert(0, backend_path)
            import app.models  # noqa: F401
            from app.models.base import BaseModel
            actual = await fresh_admin.fetch("""SELECT table_name,column_name
                FROM information_schema.columns WHERE table_schema='public'""")
            actual_columns: dict[str, set[str]] = {}
            for row in actual:
                actual_columns.setdefault(row["table_name"], set()).add(row["column_name"])
            missing = {
                table.name: sorted(column.name for column in table.columns
                                   if column.name not in actual_columns.get(table.name, set()))
                for table in BaseModel.metadata.sorted_tables
                if table.name not in actual_columns
                or any(column.name not in actual_columns.get(table.name, set()) for column in table.columns)
            }
            assert missing == {}, f"ORM metadata tables/columns absent after fresh bootstrap: {missing}"

            for table in ("solve_jobs", "solve_job_events"):
                flags = await fresh_admin.fetchrow("""SELECT c.relrowsecurity,c.relforcerowsecurity,
                    has_table_privilege('timetable_app',c.oid,'SELECT') AS can_select,
                    has_table_privilege('timetable_app',c.oid,'INSERT') AS can_insert
                    FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    WHERE n.nspname='public' AND c.relname=$1""", table)
                assert flags == (True, True, True, True), f"{table} must have forced RLS and restricted read/append grants"
            event_mutation = await fresh_admin.fetchrow("""SELECT
                has_table_privilege('timetable_app','public.solve_job_events','UPDATE') AS can_update,
                has_table_privilege('timetable_app','public.solve_job_events','DELETE') AS can_delete""")
            assert event_mutation == (False, False), "Restricted role must not rewrite or delete solve event history"
            role_flags = await fresh_admin.fetchrow("""SELECT rolsuper,rolbypassrls,rolinherit
                FROM pg_roles WHERE rolname='timetable_app'""")
            assert role_flags == (False, False, False)

            tenant_a, tenant_b = uuid.uuid4().hex[:12], uuid.uuid4().hex[:12]
            institution_ids = []
            for marker in (tenant_a, tenant_b):
                institution_ids.append(await fresh_admin.fetchval("""INSERT INTO institutions
                    (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
                     is_active,created_at,updated_at)
                    VALUES ($1,$2,'[\"MON\"]'::jsonb,2,60,'08:00',true,now(),now()) RETURNING id""",
                    f"P07 fresh {marker}", f"P07-{marker}"))
            job_ids = [str(uuid.uuid4()), str(uuid.uuid4())]
            for institution_id, job_id in zip(institution_ids, job_ids):
                await fresh_admin.execute("""INSERT INTO solve_jobs
                    (id,institution_id,request_kind,idempotency_key,status,request_snapshot,input_sha256,
                     policy_snapshot,policy_sha256,source_sha256,policy_snapshot_status,event_sequence,
                     attempt_count,max_attempts,cancel_requested,created_at,updated_at)
                    VALUES ($1,$2,'FULL',$3,'queued','{}'::jsonb,$4,'[]'::jsonb,$4,$4,
                            'CAPTURED_NOT_COMPILED',1,0,3,false,now(),now())""",
                    job_id,institution_id,f"p07-{job_id}","a"*64)
                await fresh_admin.execute("""INSERT INTO solve_job_events
                    (institution_id,job_id,sequence,event_type,status,payload,created_at)
                    VALUES ($1,$2,1,'queued','queued','{}'::jsonb,now())""", institution_id,job_id)

            restricted_url = target_url.set(username="timetable_app", password=os.environ["TIMETABLE_APP_PASSWORD"])
            restricted_conn = await asyncpg.connect(
                restricted_url.set(drivername="postgresql").render_as_string(hide_password=False))
            try:
                transaction = restricted_conn.transaction()
                await transaction.start()
                await restricted_conn.execute("SELECT set_config('app.current_institution_id',$1,true)",
                                              str(institution_ids[0]))
                assert await restricted_conn.fetchval("SELECT count(*) FROM solve_jobs WHERE institution_id=$1",
                                                      institution_ids[0]) == 1
                assert await restricted_conn.fetchval("SELECT count(*) FROM solve_jobs WHERE institution_id=$1",
                                                      institution_ids[1]) == 0
                assert await restricted_conn.fetchval("SELECT count(*) FROM solve_job_events WHERE institution_id=$1",
                                                      institution_ids[0]) == 1
                assert await restricted_conn.fetchval("SELECT count(*) FROM solve_job_events WHERE institution_id=$1",
                                                      institution_ids[1]) == 0
                with pytest.raises(asyncpg.PostgresError):
                    await restricted_conn.execute("""INSERT INTO solve_job_events
                        (institution_id,job_id,sequence,event_type,status,payload,created_at)
                        VALUES ($1,$2,2,'candidate','candidate','{}'::jsonb,now())""",
                        institution_ids[1],job_ids[1])
                await transaction.rollback()
            finally:
                await restricted_conn.close()
            persisted = await fresh_admin.fetchrow("""SELECT
                (SELECT count(*) FROM solve_jobs),(SELECT count(*) FROM solve_job_events)""")
            assert persisted == (2, 2), "Rejected cross-tenant event write must leave both tenant rows unchanged"
        finally:
            await fresh_admin.close()
    finally:
        if created:
            await admin.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=$1", database_name)
            await admin.execute(f'DROP DATABASE "{database_name}"')
        await admin.close()
