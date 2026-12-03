"""P13 synthetic exam route/worker acceptance on disposable PostgreSQL."""
from __future__ import annotations

import asyncio
import json
import os
from datetime import date, timedelta
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit
import uuid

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
from main import app

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _master_url():
    raw = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw, "P13 PostgreSQL acceptance requires the disposable master lane"
    parsed = make_url(raw)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "P13 may only use the router-labelled disposable master database"
    redis_url = os.environ.get("REDIS_URL", "")
    redis_parts = urlsplit(redis_url)
    assert (redis_parts.hostname in {"127.0.0.1", "localhost"}
            and redis_parts.port == int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
            and redis_parts.path == "/0"), \
        "P13 authentication must use the router-labelled disposable Redis database"
    return raw, parsed, redis_url


async def _seed_exam_tenant(conn, prefix: str, *, with_course: bool):
    tenant_id = (await conn.execute(text("""INSERT INTO institutions
        (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
        VALUES (:name,:short,'["MON","TUE","WED","THU","FRI","SAT"]',8,50,'08:15',true,now(),now())
        RETURNING id"""), {"name": f"{prefix} exam tenant", "short": prefix[:20]})).scalar_one()
    user_email = f"{prefix.lower()}@synthetic.test"
    await conn.execute(text("""INSERT INTO users
        (institution_id,email,password_hash,role,is_active,created_at,updated_at)
        VALUES (:tenant,:email,'synthetic-no-password','ADMIN',true,now(),now())"""),
        {"tenant": tenant_id, "email": user_email})
    if not with_course:
        return {"tenant_id": tenant_id, "email": user_email}

    year_id = (await conn.execute(text("""INSERT INTO academic_years
        (institution_id,year,semester,is_current,created_at,updated_at)
        VALUES (:tenant,2099,1,true,now(),now()) RETURNING id"""),
        {"tenant": tenant_id})).scalar_one()
    dept_id = (await conn.execute(text("""INSERT INTO departments
        (institution_id,code,name,created_at,updated_at)
        VALUES (:tenant,:code,'Synthetic exam department',now(),now()) RETURNING id"""),
        {"tenant": tenant_id, "code": f"{prefix[:12]}-D"})).scalar_one()
    branch_id = (await conn.execute(text("""INSERT INTO branches
        (institution_id,dept_id,code,name,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'Synthetic exam branch',now(),now()) RETURNING id"""),
        {"tenant": tenant_id, "dept": dept_id, "code": f"{prefix[:12]}-B"})).scalar_one()
    section_name = f"II {prefix[:12]}-A"
    section_id = (await conn.execute(text("""INSERT INTO sections
        (institution_id,branch_id,year_level,label,name,strength,academic_year_id,is_active,created_at,updated_at)
        VALUES (:tenant,:branch,2,'A',:name,24,:year,true,now(),now()) RETURNING id"""),
        {"tenant": tenant_id, "branch": branch_id, "name": section_name, "year": year_id})).scalar_one()
    subject_code = f"{prefix[:12]}-EX101"
    subject_id = (await conn.execute(text("""INSERT INTO subjects
        (institution_id,dept_id,code,full_name,lecture_hours,tutorial_hours,lab_hours,is_lab,gpu_required,slot_type,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'Synthetic theory paper',1,0,0,false,false,'L',now(),now()) RETURNING id"""),
        {"tenant": tenant_id, "dept": dept_id, "code": subject_code})).scalar_one()
    teacher_id = (await conn.execute(text("""INSERT INTO faculty
        (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
        VALUES (:tenant,:dept,:employee,'Synthetic course teacher','Assistant Professor',0,16,5,false,now(),now()) RETURNING id"""),
        {"tenant": tenant_id, "dept": dept_id, "employee": f"{prefix[:11]}-T"})).scalar_one()
    for suffix, display_name in (("I1", "Synthetic invigilator one"), ("I2", "Synthetic invigilator two")):
        await conn.execute(text("""INSERT INTO faculty
            (institution_id,dept_id,employee_id,name,designation,relief_hours,max_hours_per_week,max_daily_classes,is_external,created_at,updated_at)
            VALUES (:tenant,:dept,:employee,:name,'Assistant Professor',0,16,5,false,now(),now())"""),
            {"tenant": tenant_id, "dept": dept_id, "employee": f"{prefix[:10]}-{suffix}", "name": display_name})
    await conn.execute(text("""INSERT INTO rooms
        (institution_id,dept_id,code,room_type,capacity,floor,block,gpu_capable,is_available,created_at,updated_at)
        VALUES (:tenant,:dept,:code,'classroom',60,'1','P13',false,true,now(),now())"""),
        {"tenant": tenant_id, "dept": dept_id, "code": f"{prefix[:12]}-R1"})
    await conn.execute(text("""INSERT INTO section_subjects
        (institution_id,section_id,subject_id,lecture_slots_needed,tutorial_slots_needed,lab_slots_needed,
         lecture_faculty_id,lab_co_faculty_ids,created_at,updated_at)
        VALUES (:tenant,:section,:subject,1,0,0,:teacher,'[]'::json,now(),now())"""),
        {"tenant": tenant_id, "section": section_id, "subject": subject_id, "teacher": teacher_id})
    return {"tenant_id": tenant_id, "email": user_email, "section_name": section_name,
            "subject_code": subject_code}


async def test_exam_route_and_worker_persist_tenant_scoped_result(monkeypatch, tmp_path):
    """Queue through HTTP, run the real task on disposable PostgreSQL, then read it back."""
    raw_url, parsed_url, redis_url = _master_url()
    worker_database_url = parsed_url.set(
        username="timetable_app", password=os.environ["TIMETABLE_APP_PASSWORD"]
    )
    monkeypatch.setattr(settings, "DATABASE_URL", raw_url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")

    # Exercise the same restricted role used by application workers, not the
    # disposable lane's administrative fixture owner.
    monkeypatch.setattr(settings, "DATABASE_URL",
                        worker_database_url.render_as_string(hide_password=False))
    admin = create_async_engine(raw_url)
    restricted = create_async_engine(worker_database_url)
    redis = Redis.from_url(redis_url, decode_responses=True)
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    monkeypatch.setattr(RedisCacheManager, "_redis", None)
    monkeypatch.setattr(RedisCacheManager, "_redis_available", None)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)

    prefix = f"p13-{uuid.uuid4().hex[:10]}"
    worker = None
    worker_log = None
    celery_app = None
    original_broker_url = None
    original_result_backend = None
    original_backend = None
    worker_log_path = tmp_path / f"p13-celery-{uuid.uuid4().hex[:8]}.log"

    def worker_log_text() -> str:
        if not worker_log_path.exists():
            return ""
        return worker_log_path.read_text(encoding="utf-8", errors="replace")

    try:
        async with admin.begin() as conn:
            for table in ("institutions", "academic_years", "users", "departments", "branches",
                          "sections", "subjects", "faculty", "rooms", "section_subjects", "solver_runs"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                                        f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            tenant = await _seed_exam_tenant(conn, f"{prefix}-a", with_course=True)
            other = await _seed_exam_tenant(conn, f"{prefix}-b", with_course=False)

        from backend.tasks.celery_app import celery_app
        original_broker_url = celery_app.conf.broker_url
        original_result_backend = celery_app.conf.result_backend
        original_backend = celery_app._backend
        # Celery's environment-backed settings outrank app.conf values. The
        # router may supply its own URLs, so redirect this API process too.
        monkeypatch.setenv("CELERY_BROKER_URL", redis_url)
        monkeypatch.setenv("CELERY_RESULT_BACKEND", redis_url)
        celery_app.conf.update(
            broker_url=redis_url,
            result_backend=redis_url,
            task_always_eager=False,
            broker_transport_options={
                **(celery_app.conf.broker_transport_options or {}),
                "socket_connect_timeout": 2,
                "socket_timeout": 2,
            },
            result_backend_transport_options={
                "socket_connect_timeout": 2,
                "socket_timeout": 2,
                "retry_policy": {"timeout": 2.0},
            },
        )
        # Celery caches the result backend on first access. The API module may
        # have accessed that property before this test redirected its config;
        # clear the cache so AsyncResult uses the disposable Redis endpoint.
        celery_app._backend_cache = None
        assert celery_app.conf.broker_url == redis_url
        assert celery_app.backend is not None
        assert celery_app.backend.url == redis_url
        repo_root = Path(__file__).resolve().parents[2]
        worker_env = os.environ.copy()
        worker_env.update(
            DATABASE_URL=worker_database_url.render_as_string(hide_password=False),
            REDIS_URL=redis_url,
            CELERY_BROKER_URL=redis_url,
            CELERY_RESULT_BACKEND=redis_url,
        )
        assert worker_env["CELERY_BROKER_URL"] == redis_url
        assert worker_env["CELERY_RESULT_BACKEND"] == redis_url
        worker_env["PYTHONPATH"] = os.pathsep.join(
            value for value in (str(repo_root), str(repo_root / "backend"), worker_env.get("PYTHONPATH", ""))
            if value
        )
        worker_log = worker_log_path.open("w", encoding="utf-8")
        worker = subprocess.Popen(
            [sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
             "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
             f"--hostname=p13-{uuid.uuid4().hex[:8]}@%h", "--without-gossip", "--without-mingle",
             "--without-heartbeat", "-Q", "celery,solver"],
            cwd=repo_root, env=worker_env, stdout=worker_log, stderr=subprocess.STDOUT,
        )
        ready_deadline = asyncio.get_running_loop().time() + 30
        while asyncio.get_running_loop().time() < ready_deadline:
            if worker.poll() is not None:
                raise AssertionError(f"Disposable P13 Celery worker exited before readiness:\n{worker_log_text()}")
            worker_log.flush()
            if "ready." in worker_log_text().lower():
                break
            await asyncio.sleep(0.1)
        else:
            raise AssertionError(f"Disposable P13 Celery worker did not become ready:\n{worker_log_text()}")

        token = create_access_token({"sub": tenant["email"], "institution_id": tenant["tenant_id"], "role": "ADMIN"})
        headers = {"Authorization": f"Bearer {token}"}
        payload = {"exam_type": "MID_TERM_1",
                   "start_date": (date.today() + timedelta(days=2)).isoformat(),
                   "num_days": 2, "spacing_factor": 0.5, "target_sections": [tenant["section_name"]],
                   "exam_mode": "THEORY", "papers_per_section": 1}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p13-exam-test") as client:
            queued = await client.post("/api/v1/agent/exam/jobs", headers=headers, json=payload)
            assert queued.status_code == 200, queued.text
            job_id = queued.json()["job_id"]
            assert queued.json()["status"] == "QUEUED"

            async def wait_for_exam_job(candidate_job_id: str) -> dict:
                deadline = asyncio.get_running_loop().time() + 45
                last_status = None
                while asyncio.get_running_loop().time() < deadline:
                    response = await client.get(
                        f"/api/v1/agent/exam/jobs/{candidate_job_id}", headers=headers,
                    )
                    assert response.status_code == 200, response.text
                    last_status = response.json()
                    if last_status.get("status") in {"SUCCESS", "FAILURE"}:
                        return last_status
                    await asyncio.sleep(0.1)
                raise AssertionError(
                    f"Exam job did not reach a terminal state; last status={last_status!r}. "
                    f"Worker log tail:\n{worker_log_text()[-4000:]}"
                )

            success_response = await wait_for_exam_job(job_id)
            assert success_response["status"] == "SUCCESS", success_response
            result = success_response["result"]
            assert result["status"] == "COMPLETED"
            assert result["total_exams_scheduled"] == 1
            assert result["hard_violations"] == 0
            assert result["solver_run_id"] is not None

            readback = await client.get(f"/api/v1/agent/exam/jobs/{job_id}", headers=headers)
            assert readback.status_code == 200, readback.text
            assert readback.json()["status"] == "SUCCESS"
            persisted = readback.json()["result"]
            assert persisted["status"] == "COMPLETED"
            assert persisted["solver_run_id"] == result["solver_run_id"]
            assert len(persisted["scheduled_exams"]) == 1
            exam = persisted["scheduled_exams"][0]
            assert exam["section"] == tenant["section_name"]
            assert exam["subject"] == tenant["subject_code"]
            assigned_faculty = set(exam.get("invigilators") or [])
            assert assigned_faculty <= {"Synthetic course teacher", "Synthetic invigilator one",
                                        "Synthetic invigilator two"}

            foreign_token = create_access_token({
                "sub": other["email"], "institution_id": other["tenant_id"], "role": "ADMIN",
            })
            foreign_read = await client.get(
                f"/api/v1/agent/exam/jobs/{job_id}",
                headers={"Authorization": f"Bearer {foreign_token}"},
            )
            assert foreign_read.status_code == 404, foreign_read.text

            # A syntactically valid request with an unknown section must fail
            # in the worker and remain a truthful durable FAILURE on readback.
            bad_payload = {**payload, "target_sections": ["II P13-UNKNOWN-A"]}
            failed_queue = await client.post(
                "/api/v1/agent/exam/jobs", headers=headers, json=bad_payload,
            )
            assert failed_queue.status_code == 200, failed_queue.text
            failed_job_id = failed_queue.json()["job_id"]
            failed_job = await wait_for_exam_job(failed_job_id)
            assert failed_job["status"] == "FAILURE", failed_job
            failed_readback = await client.get(
                f"/api/v1/agent/exam/jobs/{failed_job_id}", headers=headers,
            )
            assert failed_readback.status_code == 200, failed_readback.text
            assert failed_readback.json()["status"] == "FAILURE"
            assert "Unknown sections" in failed_readback.json()["error"]

        async with admin.connect() as conn:
            row = (await conn.execute(text("""SELECT institution_id,status,algorithm,completed_at,
                result_json->>'status',result_json->>'metrics_status'
                FROM solver_runs WHERE id=:id"""), {"id": result["solver_run_id"]})).one()
            assert row[0] == tenant["tenant_id"]
            assert row[1] == "completed" and row[2] == "CP-SAT-EXAM" and row[3] is not None
            assert row[4] == "COMPLETED" and row[5] == "MEASURED"
            other_rows = (await conn.execute(text("""SELECT count(*) FROM solver_runs
                WHERE institution_id=:tenant AND celery_job_id=:job"""),
                {"tenant": other["tenant_id"], "job": job_id})).scalar_one()
            assert other_rows == 0
            failed_row = (await conn.execute(text("""SELECT status,completed_at,result_json,error_message
                FROM solver_runs WHERE institution_id=:tenant AND celery_job_id=:job"""),
                {"tenant": tenant["tenant_id"], "job": failed_job_id})).one()
            assert failed_row[0] == "failed" and failed_row[1] is not None
            assert failed_row[2] is None and "Unknown sections" in failed_row[3]
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                await asyncio.to_thread(worker.wait, timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                await asyncio.to_thread(worker.wait, timeout=10)
        if worker_log is not None:
            worker_log.close()
        if celery_app is not None:
            celery_app.conf.update(
                broker_url=original_broker_url,
                result_backend=original_result_backend,
            )
            celery_app._backend_cache = original_backend
        await redis.aclose()
        await restricted.dispose()
        await admin.dispose()
