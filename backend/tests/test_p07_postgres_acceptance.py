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
    expected_port = int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
    assert expected_port in {15433, 15434, 16433}, "P07 requires a designated loopback test port"
    assert (parsed.host in {"127.0.0.1", "localhost"} and parsed.port == expected_port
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
    # Seed entries before the version can be made current. Database output
    # guards correctly reject writes to published versions.
    version_is_current: bool = False,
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
        (institution_id,year,semester,start_date,end_date,is_current,created_at,updated_at)
        VALUES (:tenant,2099,1,DATE '2099-01-05',DATE '2099-05-15',true,now(),now()) RETURNING id"""), {"tenant": tenant})).scalar_one()
    shift_id = (await conn.execute(text("""INSERT INTO calendar_shifts
        (institution_id,academic_year_id,code,name,start_time,end_time,is_default,is_active,created_at,updated_at)
        VALUES (:tenant,:year,'REGULAR','Synthetic regular shift','08:00','16:00',true,true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "year": year})).scalar_one()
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
    await conn.execute(text("""INSERT INTO section_profiles
        (institution_id,section_id,shift_code,shift_profile_id)
        VALUES (:tenant,:section,'REGULAR',:shift_id)"""),
        {"tenant": tenant, "section": section, "shift_id": shift_id})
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
        VALUES (:tenant,:year,'P07-CURRENT',:is_current,'MANUAL','Synthetic P07 source',now(),now()) RETURNING id"""),
        {"tenant": tenant, "year": year, "is_current": version_is_current})).scalar_one()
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
    reviewer_email = f"{prefix}-{n}-reviewer@synthetic.test"
    reviewer_id = (await conn.execute(text("""INSERT INTO users
        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
        VALUES (:tenant,:email,:password_hash,'HOD',true,now(),now()) RETURNING id"""),
        {"tenant": tenant, "email": reviewer_email, "password_hash": proposer_password_hash})).scalar_one()
    return {"tenant": tenant, "year": year, "department": dept, "branch": branch,
            "section": section, "subject": subject, "faculty": faculty, "room": room,
            "assignment": assignment, "slot": slot, "slot_ids": slot_ids,
            "working_days": working_days, "daily_periods": daily_periods,
            "period_intervals": period_intervals,
            "version": version, "entry": entry,
            "user": user_id, "email": user_email, "proposer": proposer_id,
            "proposer_email": proposer_email, "reviewer": reviewer_id,
            "reviewer_email": reviewer_email, "section_name": f"{section_name_prefix} {prefix}-{n}-A",
            "demand_slots": demand_slots,
            "faculty_ids": faculty_ids, "faculty_names": faculty_names,
            "subject_code": f"{prefix}S{n}", "room_code": f"{prefix}R{n}",
            "subject_name": f"P07 Subject {n}", "faculty_name": f"P07 Faculty {n}",
            "department_code": f"{prefix}-D{n}", "department_name": "P07 synthetic department",
            "branch_code": f"{prefix}-B{n}", "branch_name": "P07 synthetic branch"}


async def _assert_tenant_index_dedup_applied(conn) -> None:
    """Verify the forward migration removed only duplicate tenant indexes/key."""
    duplicate_indexes = (
        ("users", "idx_users_institution_id"),
        ("institution_period_config", "idx_period_config_institution_id"),
        ("institution_constraint_config", "idx_inst_constraint_institution_id"),
        ("institutional_mandatory_sessions", "idx_inst_mandatory_institution_id"),
        ("elective_baskets", "idx_elective_baskets_institution_id"),
        ("elective_basket_subjects", "idx_elective_basket_subjects_inst_id"),
        ("section_batches", "idx_section_batches_institution_id"),
    )
    for table_name, duplicate_name in duplicate_indexes:
        duplicate_exists = await conn.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname='public' AND indexname=:name)"
        ), {"name": duplicate_name})
        assert duplicate_exists is False, f"redundant index {duplicate_name} remains on {table_name}"
        model_index_name = f"ix_{table_name}_institution_id"
        model_index_exists = await conn.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM pg_indexes WHERE schemaname='public' AND indexname=:name)"
        ), {"name": model_index_name})
        assert model_index_exists is True, f"model index {model_index_name} was removed from {table_name}"

    retained_key = await conn.scalar(text(
        "SELECT EXISTS (SELECT 1 FROM pg_constraint "
        "WHERE conrelid='public.academic_years'::regclass AND conname='uq_academic_years_inst_id')"
    ))
    duplicate_key = await conn.scalar(text(
        "SELECT EXISTS (SELECT 1 FROM pg_constraint "
        "WHERE conrelid='public.academic_years'::regclass "
        "AND conname='uq_academic_years_policy_tenant_id')"
    ))
    assert retained_key is True
    assert duplicate_key is False


async def _approve_synthetic_policy_bundle(client, fixture, *, proposer_headers, reviewer_headers, approver_headers):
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
        for action, sequence, actor_headers in (
            ("REVIEWED", 1, reviewer_headers),
            ("APPROVED", 2, approver_headers),
        ):
            decision = await client.post(f"/api/v1/academic-policies/{version_id}/decisions",
                headers=actor_headers, json={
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
    async with admin.connect() as migration_check:
        await _assert_tenant_index_dedup_applied(migration_check)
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
            reviewer_headers = {}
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
                reviewer_headers[int(fixture["tenant"])] = await login_headers(
                    fixture,
                    email=fixture["reviewer_email"],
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
                reviewer_headers=reviewer_headers[int(tenant_a["tenant"])],
                approver_headers=admin_headers[int(tenant_a["tenant"])],
            )
            await _approve_synthetic_policy_bundle(
                client, tenant_b,
                proposer_headers=proposer_headers[int(tenant_b["tenant"])],
                reviewer_headers=reviewer_headers[int(tenant_b["tenant"])],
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

            generated_versions = {}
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
                # V10 P04 canonical emission: wizard solve now persists and
                # verifies a digest-bound SessionContractSnapshot before publication.
                assert generated_read.json()["session_contract_snapshot"] is not None
                assert generated_read.json()["session_contract_status"] == "VERIFIED"
                generated_export = await client.get(
                    f"/api/v1/export/json?version_id={version_id}", headers=tenant_headers
                )
                assert generated_export.status_code == 200
                assert len(generated_export.json()["entries"]) == outcome["persisted_entry_count"]
                generated_versions[int(tenant["tenant"])] = int(version_id)

            # Canonically bound versions now pass calendar publication for their
            # owning tenant; a foreign tenant must still receive the tenant-hidden
            # response even when it knows the version ID.
            tenant_a_version = generated_versions[int(tenant_a["tenant"])]
            tenant_b_version = generated_versions[int(tenant_b["tenant"])]
            tenant_a_publish = await client.post(
                f"/api/v1/export/ical/versions/{tenant_a_version}/publish",
                headers=headers(tenant_a),
                json={
                    "approval_ref": f"{prefix}-tenant-a-calendar-approval",
                    "provenance": "Synthetic P07 tenant A authenticated publication acceptance",
                },
            )
            assert tenant_a_publish.status_code == 200, tenant_a_publish.text

            foreign_publish = await client.post(
                f"/api/v1/export/ical/versions/{tenant_a_version}/publish",
                headers=headers(tenant_b),
                json={
                    "approval_ref": f"{prefix}-tenant-b-foreign-attempt",
                    "provenance": "Synthetic P07 tenant B cross-tenant denial assertion",
                },
            )
            assert foreign_publish.status_code == 409, foreign_publish.text
            assert "not found in this tenant" in foreign_publish.json()["detail"]

            tenant_b_publish = await client.post(
                f"/api/v1/export/ical/versions/{tenant_b_version}/publish",
                headers=headers(tenant_b),
                json={
                    "approval_ref": f"{prefix}-tenant-b-calendar-approval",
                    "provenance": "Synthetic P07 tenant B authenticated publication acceptance",
                },
            )
            assert tenant_b_publish.status_code == 200, tenant_b_publish.text

            # Publication approvals exist ONLY for each owning tenant; the
            # rejected foreign attempt creates zero foreign calendar event series.
            async with admin.connect() as conn:
                approval_rows = (await conn.execute(text(
                    "SELECT institution_id, version_id FROM calendar_publication_approvals "
                    "WHERE version_id IN (:a_version, :b_version) ORDER BY institution_id"
                ), {"a_version": tenant_a_version, "b_version": tenant_b_version})).all()
                assert sorted(tuple(r) for r in approval_rows) == sorted([
                    (int(tenant_a["tenant"]), tenant_a_version),
                    (int(tenant_b["tenant"]), tenant_b_version),
                ])
                foreign_series_count = (await conn.execute(text(
                    "SELECT count(*) FROM calendar_event_series "
                    "WHERE institution_id=:tenant_b AND version_id=:tenant_a_version"
                ), {"tenant_b": int(tenant_b["tenant"]), "tenant_a_version": tenant_a_version})).scalar_one()
                assert foreign_series_count == 0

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
            await conn.rollback()

            # Prove the section anchor relation itself at the database layer,
            # independent of configure-service tenant validation and RLS.
            same_tenant_anchor = await conn.begin()
            same_tenant_result = await conn.execute(text("""UPDATE sections
                SET anchor_room_id=:room
                WHERE id=:section AND institution_id=:tenant"""),
                {"room": tenant_a["room"], "section": tenant_a["section"], "tenant": tenant_a["tenant"]})
            assert same_tenant_result.rowcount == 1
            await same_tenant_anchor.rollback()

            cross_tenant_anchor = await conn.begin()
            with pytest.raises(DBAPIError) as rejected_anchor:
                await conn.execute(text("""UPDATE sections
                    SET anchor_room_id=:room
                    WHERE id=:section AND institution_id=:tenant"""),
                    {"room": tenant_b["room"], "section": tenant_a["section"], "tenant": tenant_a["tenant"]})
            await cross_tenant_anchor.rollback()
            assert getattr(rejected_anchor.value.orig, "sqlstate", None) == "23503"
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
            and redis_parts.port == int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
            and redis_parts.path == "/0"), (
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
    async with admin.connect() as migration_check:
        await _assert_tenant_index_dedup_applied(migration_check)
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

                # Exercise the signed tenant-scoped bootstrap contract before
                # policy approval and solve. Master data is preseeded for a
                # deterministic worker fixture; bootstrap reconciles the
                # academic period and creates real campus/building records.
                bootstrap_payload = {
                    "department_code": fixture["department_code"],
                    "department_name": fixture["department_name"],
                    "branch_code": fixture["branch_code"],
                    "branch_name": fixture["branch_name"],
                    "academic_year": 2099,
                    "semester": 1,
                    "academic_label": "P07 Synthetic 2099 S1",
                    "campus_code": f"P07-{fixture['tenant']}-CAMPUS",
                    "campus_name": "P07 Acceptance Campus",
                    "building_code": f"P07-{fixture['tenant']}-BLDG",
                    "building_name": "P07 Acceptance Building",
                }
                preview = await client.post(
                    f"/api/v1/institutions/{fixture['tenant']}/bootstrap/preview",
                    headers=headers,
                    json=bootstrap_payload,
                )
                assert preview.status_code == 200, preview.text
                preview_entities = {
                    operation["entity"]
                    for operation in preview.json()["operations"]
                    if operation["action"] == "create"
                }
                assert {"campuses", "buildings"} <= preview_entities
                bootstrap = await client.post(
                    f"/api/v1/institutions/{fixture['tenant']}/bootstrap",
                    headers=headers,
                    json={
                        "payload": bootstrap_payload,
                        "preview_token": preview.json()["preview_token"],
                    },
                )
                assert bootstrap.status_code == 200, bootstrap.text
                assert bootstrap.json()["saved"] is True
                assert bootstrap.json()["readback"]["verified"] is True

                proposer_login = await client.post("/api/v1/auth/login", json={
                    "username": fixture["proposer_email"], "password": credentials[index][1],
                })
                assert proposer_login.status_code == 200, proposer_login.text
                assert proposer_login.json()["role"] == "HOD"
                proposer_headers = {"Authorization": f"Bearer {proposer_login.json()['access_token']}"}
                proposer_profile = await client.get("/api/v1/auth/me", headers=proposer_headers)
                assert proposer_profile.status_code == 200, proposer_profile.text
                assert proposer_profile.json()["institution_id"] == fixture["tenant"]
                reviewer_login = await client.post("/api/v1/auth/login", json={
                    "username": fixture["reviewer_email"], "password": credentials[index][1],
                })
                assert reviewer_login.status_code == 200, reviewer_login.text
                assert reviewer_login.json()["role"] == "HOD"
                reviewer_headers = {"Authorization": f"Bearer {reviewer_login.json()['access_token']}"}
                await _approve_synthetic_policy_bundle(
                    client, fixture,
                    proposer_headers=proposer_headers,
                    reviewer_headers=reviewer_headers,
                    approver_headers=headers,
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
                certificate = await client.get(
                    f"/api/v1/institutions/{tenant_id}/versions/{version_id}/certificate",
                    headers=auth_headers[tenant_id],
                )
                assert certificate.status_code == 200, certificate.text
                certificate_body = certificate.json()
                assert certificate_body["institution_id"] == tenant_id
                assert certificate_body["version_id"] == version_id
                assert certificate_body["publication_status"] == "PUBLISHED"
                assert certificate_body["is_verified_conflict_free"] is True
                assert certificate_body["hard_violations"] == 0
                assert certificate_body["entries_count"] == len(readback.json()["entries"])
                assert len(certificate_body["certificate_sha256"]) == 64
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


async def test_p07_what_if_real_worker_success_cancel_stale_baseline_and_redelivery(monkeypatch, tmp_path):
    """Exercise the actual what-if worker, immutable evidence, cancellation fence and duplicate delivery.

    All writes are made only to the routed disposable master PostgreSQL database and Redis lane.
    """
    from urllib.parse import urlsplit

    from celery import Celery
    from kombu import Connection

    from app.api.v1 import scenario as scenario_api
    from app.services import durable_solve_jobs as jobs
    from backend.tasks import solve_job_tasks
    from app.models.what_if_scenario import WhatIfScenarioEvidence

    raw_url, parsed = _master_url()
    assert os.environ.get("TIMETABLE_PYTEST_CHILD") == "1", (
        "What-if worker acceptance must run in the automatic disposable router"
    )
    redis_url = os.environ.get("REDIS_URL", "")
    redis_parts = urlsplit(redis_url)
    assert (redis_parts.scheme == "redis" and redis_parts.hostname in {"127.0.0.1", "localhost"}
            and redis_parts.port == int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
            and redis_parts.path == "/0"), "Only the router's disposable Redis database is permitted"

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

    prefix = f"p07wi-{uuid.uuid4().hex[:8]}"
    fixture = None
    worker = None
    worker_log_handle = None
    worker_tmp = tmp_path / f"what-if-{uuid.uuid4().hex[:8]}"
    worker_tmp.mkdir()
    worker_log_path = worker_tmp / "worker.log"

    def worker_log_text():
        return worker_log_path.read_text(encoding="utf-8", errors="replace") if worker_log_path.exists() else ""

    async def baseline_rows(version_id: int, tenant_id: int):
        async with admin.connect() as conn:
            return [dict(row) for row in (await conn.execute(text("""
                SELECT id,room_id,time_slot_id,faculty_ids,entry_type,span_periods
                FROM timetable_entries WHERE institution_id=:tenant AND timetable_version_id=:version
                ORDER BY id
            """), {"tenant": tenant_id, "version": version_id})).mappings().all()]

    async def evidence_rows(tenant_id: int, job_id: str):
        async with admin.connect() as conn:
            return await conn.scalar(text("""SELECT count(*) FROM what_if_scenario_evidence
                WHERE institution_id=:tenant AND job_id=:job"""), {"tenant": tenant_id, "job": job_id})

    try:
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "departments", "branches", "sections", "subjects",
                          "faculty", "rooms", "section_subjects", "time_slots", "timetable_versions",
                          "timetable_entries", "timetable_entry_faculty", "users"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
                ))
            fixture = await _seed_tenant(conn, prefix, 1, demand_slots=1)
            alternate_room_id = (await conn.execute(text("""INSERT INTO rooms
                (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
                VALUES (:tenant,:dept,:code,'classroom',40,'1','P07',false,true,now(),now()) RETURNING id"""),
                {"tenant": fixture["tenant"], "dept": fixture["department"], "code": f"{prefix}R-ALT"})).scalar_one()

        tenant_id = int(fixture["tenant"])
        version_id = int(fixture["version"])
        target_room_id = int(fixture["room"])
        token = create_access_token({"sub": fixture["email"], "institution_id": tenant_id, "role": "ADMIN"})
        headers = {"Authorization": f"Bearer {token}"}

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
        worker_log_handle = open(worker_log_path, "w", encoding="utf-8")
        worker = subprocess.Popen(
            [sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
             "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
             f"--hostname=whatif-{uuid.uuid4().hex[:8]}@%h", "--without-gossip", "--without-mingle",
             "--without-heartbeat", "-Q", "celery"],
            cwd=repo_root, env=worker_env, stdout=worker_log_handle, stderr=subprocess.STDOUT,
        )
        ready_deadline = asyncio.get_running_loop().time() + 30
        while asyncio.get_running_loop().time() < ready_deadline:
            if worker.poll() is not None:
                raise AssertionError(f"Disposable what-if worker exited before readiness:\n{worker_log_text()}")
            worker_log_handle.flush()
            if "ready." in worker_log_text().lower():
                break
            await asyncio.sleep(0.1)
        else:
            raise AssertionError(f"Disposable what-if worker did not become ready:\n{worker_log_text()}")

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://what-if-disposable.test") as client:
            async def enqueue(key: str):
                return await client.post("/api/v1/scenario/simulate",
                    headers={**headers, "Idempotency-Key": key},
                    json={"scenario_name": "Synthetic room outage", "baseline_version_id": version_id,
                          "disruption": {"kind": "room_unavailable", "target_id": target_room_id},
                          "reason": "Disposable worker acceptance"})

            before = await baseline_rows(version_id, tenant_id)
            success_response = await enqueue(f"{prefix}-success")
            assert success_response.status_code == 202, success_response.text
            success_job_id = success_response.json()["run_id"]
            deadline = asyncio.get_running_loop().time() + 60
            completed = None
            while asyncio.get_running_loop().time() < deadline:
                response = await client.get(f"/api/v1/scenario/jobs/{success_job_id}", headers=headers)
                assert response.status_code == 200, response.text
                candidate = response.json()
                if candidate["status"] in {"what_if_complete", "failed", "cancelled"}:
                    completed = candidate
                    break
                await asyncio.sleep(0.2)
            assert completed is not None, f"What-if Celery task timed out:\n{worker_log_text()}"
            assert completed["status"] == "what_if_complete", completed
            evidence = completed["evidence"]
            assert evidence["candidate_status"] == "VALIDATED", evidence
            assert evidence["publishable"] is False
            assert evidence["persistence_status"] == "NOT_ATTEMPTED"
            assert evidence["diff"]["relocated_entries"] == 1
            assert (await evidence_rows(tenant_id, success_job_id)) == 1
            assert await baseline_rows(version_id, tenant_id) == before, "What-if must not write timetable rows"
            assert completed["committed_version_id"] is None

            replay = await enqueue(f"{prefix}-success")
            assert replay.status_code == 202, replay.text
            assert replay.json()["run_id"] == success_job_id and replay.json()["created"] is False

            duplicate_id = f"{success_job_id}-duplicate"
            publisher = Celery("what_if_duplicate", broker=redis_url, backend=None, set_as_current=False, fixups=[])
            with Connection(redis_url) as connection:
                publisher.send_task("execute_durable_solve_job",
                    kwargs={"institution_id": tenant_id, "job_id": success_job_id},
                    task_id=duplicate_id, ignore_result=True, retry=False, connection=connection)
            succeeded = f"Task execute_durable_solve_job[{duplicate_id}] succeeded"
            duplicate_deadline = asyncio.get_running_loop().time() + 30
            while asyncio.get_running_loop().time() < duplicate_deadline:
                worker_log_handle.flush()
                if succeeded in worker_log_text():
                    break
                await asyncio.sleep(0.1)
            assert succeeded in worker_log_text(), worker_log_text()
            async with admin.connect() as conn:
                event_count = await conn.scalar(text(
                    "SELECT count(*) FROM solve_job_events WHERE institution_id=:tenant AND job_id=:job"),
                    {"tenant": tenant_id, "job": success_job_id})
            assert await evidence_rows(tenant_id, success_job_id) == 1
            assert (await client.get(f"/api/v1/scenario/jobs/{success_job_id}", headers=headers)).json()["event_sequence"] == event_count

            # Race cancellation against a running _execute after its claim; keep only the repair body gated.
            from app.services import what_if_scenario_service
            entered, release = asyncio.Event(), asyncio.Event()
            async def hold_repair(*_args, **_kwargs):
                entered.set()
                await release.wait()
                return {"status": "COMPLETED", "outcome": {}, "evidence_status": "validated"}

            with monkeypatch.context() as patcher:
                async def defer_dispatch(db, requested_tenant, job_id, sender):
                    return await jobs.get_job(db, requested_tenant, job_id), None
                patcher.setattr(scenario_api, "ensure_job_dispatched", defer_dispatch)
                patcher.setattr(what_if_scenario_service, "execute_room_unavailable", hold_repair)
                cancel_response = await enqueue(f"{prefix}-cancel")
                assert cancel_response.status_code == 202, cancel_response.text
                cancel_job_id = cancel_response.json()["run_id"]
                execution = asyncio.create_task(solve_job_tasks._execute(tenant_id, cancel_job_id))
                await asyncio.wait_for(entered.wait(), timeout=15)
                cancelled = await client.post(f"/api/v1/solve/jobs/{cancel_job_id}/cancel", headers=headers)
                assert cancelled.status_code == 200, cancelled.text
                release.set()
                await execution
            async with admin.connect() as conn:
                cancel_state = (await conn.execute(text("""SELECT status,cancel_requested FROM solve_jobs
                    WHERE institution_id=:tenant AND id=:job"""),
                    {"tenant": tenant_id, "job": cancel_job_id})).one()
            assert tuple(cancel_state) == ("cancelled", True)
            assert await evidence_rows(tenant_id, cancel_job_id) == 0

            # Change only the isolated baseline row after enqueue; source fingerprint intentionally excludes outputs.
            with monkeypatch.context() as patcher:
                async def defer_dispatch(db, requested_tenant, job_id, sender):
                    return await jobs.get_job(db, requested_tenant, job_id), None
                patcher.setattr(scenario_api, "ensure_job_dispatched", defer_dispatch)
                stale_response = await enqueue(f"{prefix}-stale")
                assert stale_response.status_code == 202, stale_response.text
                stale_job_id = stale_response.json()["run_id"]
            async with admin.begin() as conn:
                await conn.execute(text("UPDATE timetable_entries SET room_id=:room WHERE institution_id=:tenant AND id=:entry"),
                    {"room": alternate_room_id, "tenant": tenant_id, "entry": fixture["entry"]})
            stale_result = await solve_job_tasks._execute(tenant_id, stale_job_id)
            assert stale_result["status"] == "failed", stale_result
            assert await evidence_rows(tenant_id, stale_job_id) == 0
            async with admin.connect() as conn:
                stale_state = (await conn.execute(text("""SELECT status,error_code FROM solve_jobs
                    WHERE institution_id=:tenant AND id=:job"""),
                    {"tenant": tenant_id, "job": stale_job_id})).one()
            assert stale_state.status == "failed"
            assert stale_state.error_code in {"SOLVE_EXECUTION_FAILED", "SOURCE_OR_REQUEST_REJECTED"}
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                await asyncio.to_thread(worker.wait, 15)
            except subprocess.TimeoutExpired:
                worker.kill()
                await asyncio.to_thread(worker.wait, 10)
        if worker_log_handle is not None and not worker_log_handle.closed:
            worker_log_handle.close()
        await redis_probe.aclose()
        await RedisCacheManager.close_client()
        await restricted.dispose()
        await admin.dispose()


async def test_p07_source_revision_triggers_are_tenant_scoped_and_serialized(monkeypatch):
    """Real PostgreSQL check of source-row triggers under the restricted role."""
    raw_url, parsed_url = _master_url()
    postgres_url = parsed_url.set(drivername="postgresql").render_as_string(hide_password=False)
    preflight = await asyncpg.connect(postgres_url)
    try:
        identity = await preflight.fetchrow("""SELECT current_database(), current_user, session_user,
            role.rolsuper, role.rolbypassrls FROM pg_roles AS role WHERE role.rolname=current_user""")
        assert identity == ("master_test", "codex", "codex", True, True), (
            "Migrations require the designated disposable master database and its administrative role"
        )
    finally:
        await preflight.close()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", raw_url)
    from alembic.script import ScriptDirectory
    expected_head = ScriptDirectory.from_config(config).get_current_head()
    await asyncio.to_thread(command.upgrade, config, "head")
    conn = await asyncpg.connect(postgres_url)
    try:
        current_head = await conn.fetchval("SELECT version_num FROM alembic_version")
        assert current_head == expected_head
        # The restored fixture may carry sequences behind its explicit IDs.
        # Repair only these disposable-test sequence values before inserts.
        async with conn.transaction():
            for table in (
                "institutions", "departments", "faculty", "subjects",
                "faculty_subject_competencies",
            ):
                await conn.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
                await conn.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1), true)"
                )

        marker = uuid.uuid4().hex[:10]

        async def create_tenant(label: str) -> int:
            return await conn.fetchval(
                """INSERT INTO institutions (
                    name, short_name, working_days, daily_periods,
                    period_duration_minutes, morning_start, is_active,
                    created_at, updated_at
                ) VALUES ($1, $2, '[\"MON\"]'::jsonb, 2, 60, '08:00', true, now(), now())
                RETURNING id""",
                f"P07 source revision {label}", f"P07-SR-{label}",
            )

        tenant_a = await create_tenant(f"{marker}-A")
        tenant_b = await create_tenant(f"{marker}-B")
        baseline_rows = await conn.fetch(
            "SELECT institution_id, revision FROM institution_source_revisions "
            "WHERE institution_id = ANY($1::int[]) ORDER BY institution_id",
            [tenant_a, tenant_b],
        )
        assert {row["institution_id"]: row["revision"] for row in baseline_rows} == {
            tenant_a: 1,
            tenant_b: 1,
        }

        async def insert_department(connection, tenant_id: int, code: str) -> int:
            return await connection.fetchval(
                """INSERT INTO departments
                    (institution_id, code, name, created_at, updated_at)
                    VALUES ($1, $2, $3, now(), now()) RETURNING id""",
                tenant_id, code, f"P07 source revision {code}",
            )

        await conn.execute("SET ROLE timetable_app")
        await conn.execute("SELECT set_config('app.current_institution_id', $1, false)", str(tenant_a))
        department_id = await insert_department(conn, tenant_a, f"{marker}-A1")
        assert await conn.fetchval(
            "SELECT revision FROM institution_source_revisions WHERE institution_id=$1", tenant_a
        ) == 2, "restricted-role INSERT must bump its tenant revision"
        assert await conn.fetchval(
            "SELECT revision FROM institution_source_revisions WHERE institution_id=$1", tenant_b
        ) is None, "source revision ledger must remain hidden across tenant RLS"

        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await insert_department(conn, tenant_b, f"{marker}-CROSS")
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(
                "UPDATE institution_source_revisions SET revision=99 WHERE institution_id=$1", tenant_a
            )

        await conn.execute(
            "UPDATE departments SET name=$1, updated_at=now() WHERE id=$2",
            f"P07 source revision updated {marker}", department_id,
        )
        assert await conn.fetchval(
            "SELECT revision FROM institution_source_revisions WHERE institution_id=$1", tenant_a
        ) == 3, "restricted-role UPDATE must bump the owning tenant revision"
        await conn.execute("DELETE FROM departments WHERE id=$1", department_id)
        assert await conn.fetchval(
            "SELECT revision FROM institution_source_revisions WHERE institution_id=$1", tenant_a
        ) == 4, "restricted-role DELETE must bump the owning tenant revision"

        # The later faculty-competency migration installs its own trigger;
        # exercise that table separately from the original source-table list.
        department_id = await insert_department(conn, tenant_a, f"{marker}-COMP")
        faculty_id = await conn.fetchval(
            """INSERT INTO faculty (
                institution_id, dept_id, employee_id, name, designation,
                relief_hours, max_hours_per_week, max_daily_classes, is_external,
                created_at, updated_at
            ) VALUES ($1, $2, $3, $4, 'Assistant Professor', 0, 16, 5, false, now(), now())
            RETURNING id""",
            tenant_a, department_id, f"{marker}-F", f"P07 source revision faculty {marker}",
        )
        subject_id = await conn.fetchval(
            """INSERT INTO subjects (
                institution_id, dept_id, code, full_name, lecture_hours,
                tutorial_hours, lab_hours, is_lab, gpu_required, slot_type,
                created_at, updated_at
            ) VALUES ($1, $2, $3, $4, 1, 0, 0, false, false, 'L', now(), now())
            RETURNING id""",
            tenant_a, department_id, f"{marker}-SUBJ", f"P07 source revision subject {marker}",
        )
        competency_id = await conn.fetchval(
            """INSERT INTO faculty_subject_competencies (
                institution_id, faculty_id, subject_id, component, rating
            ) VALUES ($1, $2, $3, 'L', 1.0) RETURNING id""",
            tenant_a, faculty_id, subject_id,
        )
        assert await conn.fetchval(
            "SELECT revision FROM institution_source_revisions WHERE institution_id=$1", tenant_a
        ) == 8, "faculty competency INSERT must bump the tenant revision"
        await conn.execute(
            "UPDATE faculty_subject_competencies SET rating=0.7 WHERE id=$1", competency_id
        )
        assert await conn.fetchval(
            "SELECT revision FROM institution_source_revisions WHERE institution_id=$1", tenant_a
        ) == 9, "faculty competency UPDATE must bump the tenant revision"
        await conn.execute("DELETE FROM faculty_subject_competencies WHERE id=$1", competency_id)
        assert await conn.fetchval(
            "SELECT revision FROM institution_source_revisions WHERE institution_id=$1", tenant_a
        ) == 10, "faculty competency DELETE must bump the tenant revision"
        await conn.execute("RESET ROLE")

        async def concurrent_insert(code: str) -> None:
            concurrent = await asyncpg.connect(postgres_url)
            try:
                await concurrent.execute("SET ROLE timetable_app")
                await concurrent.execute(
                    "SELECT set_config('app.current_institution_id', $1, false)", str(tenant_a)
                )
                async with concurrent.transaction():
                    await insert_department(concurrent, tenant_a, code)
            finally:
                await concurrent.close()

        await asyncio.gather(
            concurrent_insert(f"{marker}-RACE1"),
            concurrent_insert(f"{marker}-RACE2"),
        )
        final_rows = await conn.fetch(
            "SELECT institution_id, revision FROM institution_source_revisions "
            "WHERE institution_id = ANY($1::int[]) ORDER BY institution_id",
            [tenant_a, tenant_b],
        )
        assert {row["institution_id"]: row["revision"] for row in final_rows} == {
            tenant_a: 12,
            tenant_b: 1,
        }, "concurrent source inserts must serialize without losing revision bumps"
    finally:
        try:
            await conn.execute("RESET ROLE")
        except Exception:
            pass
        await conn.close()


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
        from alembic.script import ScriptDirectory as _SD
        _alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        _alembic_cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
        expected_head = _SD.from_config(_alembic_cfg).get_current_head()
        assert result["alembic_revisions"] == [expected_head]
        assert result["status"] == "upgraded_to_head"

        fresh_admin = await asyncpg.connect(target_connect_url)
        try:
            revision = await fresh_admin.fetchval("SELECT version_num FROM alembic_version")
            assert revision == expected_head
            # Check all declared ORM tables/columns exist in the bootstrapped
            # physical schema. Extra historical database-only objects remain
            # represented by the separately captured full object manifest.
            import sys as _sys
            backend_path = str(Path(__file__).resolve().parents[1])
            if backend_path not in _sys.path:
                _sys.path.insert(0, backend_path)
            import app.models  # noqa: F401
            from app.models.base import BaseModel

            def run_migration(direction: str, revision_id: str) -> None:
                migration_url = target_url.render_as_string(hide_password=False)
                child_env = os.environ.copy()
                child_env["MIGRATION_DATABASE_URL"] = migration_url
                child_env["DATABASE_URL"] = migration_url
                completed = subprocess.run(
                    [sys.executable, "-m", "alembic", direction, revision_id],
                    cwd=backend_path,
                    env=child_env,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=180,
                )
                assert completed.returncode == 0, (
                    f"Alembic {direction} {revision_id} failed: "
                    f"{(completed.stderr or completed.stdout)[-2500:]}"
                )

            def run_migration_expect_failure(direction: str, revision_id: str, expected: str) -> None:
                migration_url = target_url.render_as_string(hide_password=False)
                child_env = os.environ.copy()
                child_env["MIGRATION_DATABASE_URL"] = migration_url
                child_env["DATABASE_URL"] = migration_url
                completed = subprocess.run(
                    [sys.executable, "-m", "alembic", direction, revision_id],
                    cwd=backend_path,
                    env=child_env,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=180,
                )
                output = completed.stderr + completed.stdout
                assert completed.returncode != 0, (
                    f"Alembic {direction} {revision_id} unexpectedly succeeded"
                )
                assert expected in output, (
                    f"Alembic {direction} {revision_id} failed for an unexpected reason: "
                    f"{output[-2500:]}"
                )

            async def calendar_id_index_rows():
                return await fresh_admin.fetch("""
                    WITH expected(table_name, index_name) AS (VALUES
                        ('calendar_publication_approvals', 'ix_calendar_publication_approvals_id'),
                        ('calendar_event_series', 'ix_calendar_event_series_id'),
                        ('calendar_occurrence_mutations', 'ix_calendar_occurrence_mutations_id'),
                        ('calendar_exception_outbox', 'ix_calendar_exception_outbox_id')
                    )
                    SELECT expected.table_name, expected.index_name,
                           pk.relname AS primary_key_index,
                           primary_idx.indisunique AS primary_key_is_unique,
                           primary_idx.indnkeyatts AS primary_key_key_count,
                           primary_idx.indkey::text AS primary_key_key_vector,
                           primary_idx.indclass::text AS primary_key_opclasses,
                           primary_idx.indcollation::text AS primary_key_collations,
                           primary_idx.indoption::text AS primary_key_options,
                           primary_am.amname AS primary_key_access_method,
                           (SELECT att.attname
                            FROM unnest(primary_idx.indkey) WITH ORDINALITY AS pk_attr(attnum, position)
                            JOIN pg_catalog.pg_attribute att
                              ON att.attrelid = tbl.oid AND att.attnum = pk_attr.attnum
                            WHERE pk_attr.position = 1) AS primary_key_column,
                           named.oid IS NOT NULL AS redundant_index_exists,
                           named_idx.indisunique AS redundant_index_is_unique,
                           named_idx.indnkeyatts AS redundant_index_key_count,
                           named_idx.indnatts AS redundant_index_attribute_count,
                           named_idx.indpred IS NULL AS redundant_index_is_unfiltered,
                           named_idx.indexprs IS NULL AS redundant_index_has_no_expressions,
                           named_idx.indisvalid AS redundant_index_is_valid,
                           named_idx.indisready AS redundant_index_is_ready,
                           named_idx.indkey::text AS redundant_key_vector,
                           named_idx.indclass::text AS redundant_opclasses,
                           named_idx.indcollation::text AS redundant_collations,
                           named_idx.indoption::text AS redundant_options,
                           named_am.amname AS redundant_access_method
                    FROM expected
                    JOIN pg_class AS tbl ON tbl.relname = expected.table_name
                    JOIN pg_namespace AS ns ON ns.oid = tbl.relnamespace AND ns.nspname = 'public'
                    JOIN pg_index AS primary_idx
                      ON primary_idx.indrelid = tbl.oid AND primary_idx.indisprimary
                    JOIN pg_class AS pk ON pk.oid = primary_idx.indexrelid
                    JOIN pg_am AS primary_am ON primary_am.oid = pk.relam
                    LEFT JOIN pg_class AS named
                      ON named.relname = expected.index_name AND named.relnamespace = ns.oid
                    LEFT JOIN pg_index AS named_idx
                      ON named_idx.indexrelid = named.oid AND named_idx.indrelid = tbl.oid
                    LEFT JOIN pg_am AS named_am ON named_am.oid = named.relam
                """)

            async def assert_calendar_index_state(*, duplicates_present: bool) -> None:
                rows = await calendar_id_index_rows()
                assert {row["table_name"] for row in rows} == {
                    "calendar_publication_approvals", "calendar_event_series",
                    "calendar_occurrence_mutations", "calendar_exception_outbox",
                }
                for row in rows:
                    assert row["primary_key_is_unique"] is True
                    assert row["primary_key_key_count"] == 1
                    assert row["primary_key_column"] == "id"
                    assert row["primary_key_access_method"] == "btree"
                    assert row["redundant_index_exists"] is duplicates_present, row["index_name"]
                    if duplicates_present:
                        assert row["redundant_index_is_unique"] is False
                        assert row["redundant_index_key_count"] == 1
                        assert row["redundant_index_attribute_count"] == 1
                        assert row["redundant_index_is_unfiltered"] is True
                        assert row["redundant_index_has_no_expressions"] is True
                        assert row["redundant_index_is_valid"] is True
                        assert row["redundant_index_is_ready"] is True
                        assert row["redundant_access_method"] == "btree"
                        assert row["redundant_key_vector"] == row["primary_key_key_vector"]
                        assert row["redundant_opclasses"] == row["primary_key_opclasses"]
                        assert row["redundant_collations"] == row["primary_key_collations"]
                        assert row["redundant_options"] == row["primary_key_options"]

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

            # A populated archive snapshot is evidence that downgrade would
            # destroy. Verify PostgreSQL refuses the real Alembic rollback and
            # leaves both the head revision and row intact.
            archive_institution_id = await fresh_admin.fetchval("""
                INSERT INTO institutions (
                    name, short_name, working_days, daily_periods,
                    period_duration_minutes, morning_start, is_active,
                    created_at, updated_at
                ) VALUES (
                    $1, $2, '["MON"]'::jsonb, 2, 60, '08:00', true, now(), now()
                ) RETURNING id
            """, f"P07 retention {uuid.uuid4().hex[:8]}",
                f"P07-R-{uuid.uuid4().hex[:8]}")
            archive_marker = f"P07_RETENTION_GUARD_{uuid.uuid4().hex}"
            archive_id = await fresh_admin.fetchval("""
                INSERT INTO notification_dispatches (
                    institution_id, version_id, version_snapshot, trigger_source,
                    total_recipients, delivered_count, failed_count
                ) VALUES (
                    $1, NULL, $2::json, $3, 0, 0, 0
                ) RETURNING id
            """, archive_institution_id,
                json.dumps({"version_id": 900001, "archived_evidence": True}),
                archive_marker)
            run_migration_expect_failure(
                "downgrade",
                "20261202_period_shift_owner",
                "Refusing to downgrade notification retention",
            )
            assert await fresh_admin.fetchval(
                "SELECT version_num FROM alembic_version"
            ) == expected_head
            archived_dispatch = await fresh_admin.fetchrow("""
                SELECT version_id, version_snapshot
                FROM notification_dispatches WHERE id=$1
            """, archive_id)
            assert archived_dispatch["version_id"] is None
            archived_snapshot = archived_dispatch["version_snapshot"]
            if isinstance(archived_snapshot, str):
                archived_snapshot = json.loads(archived_snapshot)
            assert archived_snapshot["archived_evidence"] is True
            await fresh_admin.execute(
                "DELETE FROM notification_dispatches WHERE id=$1", archive_id
            )

            # The frozen bootstrap reached the current head. Rewind to the
            # pre-dedup revision to prove the duplicate indexes exist, then
            # apply the dedup revision and exercise the reversible transition.
            run_migration("downgrade", "20261202_timeslot_shift_uq")
            assert await fresh_admin.fetchval("SELECT version_num FROM alembic_version") == "20261202_timeslot_shift_uq"
            await assert_calendar_index_state(duplicates_present=True)

            run_migration("upgrade", "20261202_calendar_pk_dedup")
            assert await fresh_admin.fetchval("SELECT version_num FROM alembic_version") == "20261202_calendar_pk_dedup"
            await assert_calendar_index_state(duplicates_present=False)
            run_migration("upgrade", "head")
            assert await fresh_admin.fetchval("SELECT version_num FROM alembic_version") == expected_head

            run_migration("downgrade", "20261202_timeslot_shift_uq")
            assert await fresh_admin.fetchval("SELECT version_num FROM alembic_version") == "20261202_timeslot_shift_uq"
            await assert_calendar_index_state(duplicates_present=True)

            run_migration("upgrade", "head")
            assert await fresh_admin.fetchval("SELECT version_num FROM alembic_version") == expected_head
            await assert_calendar_index_state(duplicates_present=False)

            tenant_a, tenant_b = uuid.uuid4().hex[:12], uuid.uuid4().hex[:12]
            institution_ids = []
            for marker in (tenant_a, tenant_b):
                institution_ids.append(await fresh_admin.fetchval("""INSERT INTO institutions
                    (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
                     is_active,created_at,updated_at)
                    VALUES ($1,$2,'[\"MON\"]'::jsonb,2,60,'08:00',true,now(),now()) RETURNING id""",
                    f"P07 fresh {marker}", f"P07-{marker}"))

            # Exercise the current academic-year RESTRICT and shift-owner
            # invariants using synthetic rows in this disposable database.
            calendar_institution_id = institution_ids[0]
            academic_year_id = await fresh_admin.fetchval("""
                INSERT INTO academic_years
                    (institution_id, year, semester, label, is_current, created_at, updated_at)
                VALUES ($1, 2099, 1, 'P07 synthetic 2099-1', false, now(), now())
                RETURNING id
            """, calendar_institution_id)
            # Shift codes pass through CalendarShiftCreate in app writes,
            # which uppercases them. Keep this direct-SQL fixture canonical
            # as well so it exercises the trigger contract, not malformed
            # lowercase ownership data.
            shift_code = f"P07-{uuid.uuid4().hex[:10]}".upper()
            shift_id = await fresh_admin.fetchval("""
                INSERT INTO calendar_shifts
                    (institution_id, academic_year_id, code, name, start_time, end_time,
                     is_default, is_active, created_at, updated_at)
                VALUES ($1, $2, $3, 'P07 synthetic shift', '08:15', '16:00',
                        false, true, now(), now())
                RETURNING id
            """, calendar_institution_id, academic_year_id, shift_code)
            owner_scope = await fresh_admin.fetchrow("""
                SELECT institution_id, academic_year_id, code
                FROM calendar_shifts WHERE id=$1
            """, shift_id)
            assert owner_scope == (calendar_institution_id, academic_year_id, shift_code), (
                "Synthetic calendar shift must own the same tenant/year/canonical shift code as its TimeSlot"
            )
            slot_id = await fresh_admin.fetchval("""
                INSERT INTO time_slots
                    (institution_id, academic_year_id, shift_code, day, period, slot_label,
                     start_time, end_time, is_blocked, created_at, updated_at)
                VALUES ($1, $2, $3, 'MON', 1, 'P07 synthetic P1',
                        '08:15', '09:05', false, now(), now())
                RETURNING id
            """, calendar_institution_id, academic_year_id, shift_code)

            with pytest.raises(asyncpg.PostgresError):
                await fresh_admin.execute("DELETE FROM calendar_shifts WHERE id=$1", shift_id)
            assert await fresh_admin.fetchval(
                "SELECT count(*) FROM calendar_shifts WHERE id=$1", shift_id
            ) == 1, "A rejected direct last-owner delete must preserve the shift"
            assert await fresh_admin.fetchval(
                "SELECT count(*) FROM time_slots WHERE id=$1", slot_id
            ) == 1, "A rejected direct last-owner delete must preserve the scoped slot"

            with pytest.raises(asyncpg.PostgresError):
                await fresh_admin.execute("""
                    DELETE FROM academic_years WHERE institution_id=$1 AND id=$2
                """, calendar_institution_id, academic_year_id)
            assert await fresh_admin.fetchval(
                "SELECT count(*) FROM academic_years WHERE institution_id=$1 AND id=$2",
                calendar_institution_id, academic_year_id,
            ) == 1, "RESTRICT must preserve the academic year when scoped calendar rows exist"
            assert await fresh_admin.fetchval(
                "SELECT count(*) FROM calendar_shifts WHERE id=$1", shift_id
            ) == 1
            assert await fresh_admin.fetchval(
                "SELECT count(*) FROM time_slots WHERE id=$1", slot_id
            ) == 1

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
