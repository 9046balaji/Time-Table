"""P06 RLS/grant/append-only checks on the disposable master PostgreSQL lane."""
import os
import secrets
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


async def test_authenticated_api_worker_lifecycle_reconnects_from_postgres(monkeypatch):
    """Exercise real authenticated HTTP + restricted PostgreSQL job replay without solving."""
    import asyncio
    from httpx import ASGITransport, AsyncClient
    from redis.asyncio import Redis

    from app.core.auth import create_access_token
    from app.core.config import settings
    from app.core.redis_cache import RedisCacheManager
    from app.services import durable_solve_jobs as jobs
    from app.services.solve_service import SolveService
    from backend.tasks import solve_job_tasks
    from celery import Celery
    from kombu import Connection
    from main import app

    raw_url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw_url, "Run through automatic pytest routing to provision disposable master PostgreSQL"
    parsed = make_url(raw_url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "Only the disposable master PostgreSQL database is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")

    admin = create_async_engine(raw_url)
    restricted_url = parsed.set(username="timetable_app")
    restricted = create_async_engine(restricted_url)
    prefix = f"p06-api-{uuid.uuid4().hex[:10]}"
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    await redis.ping()
    monkeypatch.setattr(RedisCacheManager, "get_client", lambda: redis)
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))

    async def suppress_external_celery_dispatch(_job):
        # The persistent API/worker lifecycle below is exercised explicitly;
        # no live Celery task or timetable publication is triggered.
        return None

    async def synthetic_solver_execution(run_id, _config, _institution_id, _session_id, **_kwargs):
        # Exercise the real worker orchestration and database lifecycle without
        # invoking CP-SAT or publishing a timetable. The synthetic solver has
        # no accepted candidate, so persistence must remain unattempted.
        SolveService._solver_runs_memory[run_id].update({
            "status": "FAILED",
            "validation_status": "NOT_CONFIRMED",
            "persistence_status": "NOT_ATTEMPTED",
            "publication_status": "NOT_APPLICABLE",
            "version_id": None,
            "message": "Synthetic worker acceptance produced no timetable candidate.",
        })

    from app.api.v1 import solve_jobs as solve_jobs_api
    monkeypatch.setattr(solve_jobs_api, "dispatch_job", suppress_external_celery_dispatch)
    async def scope_ready(_db, _institution_id, _config):
        return None

    monkeypatch.setattr(solve_jobs_api, "_require_solve_config_readiness", scope_ready)
    monkeypatch.setattr(SolveService, "_execute_solver_async", synthetic_solver_execution)
    institution_id = None
    foreign_institution_id = None
    try:
        async with admin.begin() as conn:
            for table in ("institutions", "users"):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}','id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            institution_id = (await conn.execute(text("""INSERT INTO institutions
                (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
                 is_active,created_at,updated_at)
                VALUES (:name,:short,'[\"MON\"]',2,60,'08:00',true,now(),now()) RETURNING id"""),
                {"name": f"P06 durable lifecycle {prefix}", "short": prefix})).scalar_one()
            email = f"{prefix}@synthetic.test"
            await conn.execute(text("""INSERT INTO users
                (institution_id,email,password_hash,role,is_active,created_at,updated_at)
                VALUES (:tenant,:email,'synthetic-no-password','ADMIN',true,now(),now())"""),
                {"tenant": institution_id, "email": email})
            foreign_institution_id = (await conn.execute(text("""INSERT INTO institutions
                (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
                 is_active,created_at,updated_at)
                VALUES (:name,:short,'[\"MON\"]',2,60,'08:00',true,now(),now()) RETURNING id"""),
                {"name": f"P06 foreign lifecycle {prefix}", "short": f"{prefix}-b"})).scalar_one()
            foreign_email = f"foreign-{prefix}@synthetic.test"
            await conn.execute(text("""INSERT INTO users
                (institution_id,email,password_hash,role,is_active,created_at,updated_at)
                VALUES (:tenant,:email,'synthetic-no-password','ADMIN',true,now(),now())"""),
                {"tenant": foreign_institution_id, "email": foreign_email})

        token = create_access_token({"sub": email, "institution_id": institution_id, "role": "ADMIN"})
        headers = {"Authorization": f"Bearer {token}", "Idempotency-Key": f"{prefix}-idem"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p06-disposable-test") as client:
            enqueued = await client.post("/api/v1/solve/jobs", headers=headers,
                                         json={"algorithm": "CP-SAT", "scope": "P06-SYNTHETIC",
                                               "timeout_seconds": 5, "academic_year_id": 1,
                                               "shift_code": "REGULAR"})
            assert enqueued.status_code == 202, enqueued.text
            queued = enqueued.json()
            job_id = queued["run_id"]
            assert queued["status"] == "queued" and queued["created"] is True

            # Run the real worker orchestration against the durable job. Only
            # its solver execution is stubbed; claim, source verification,
            # run association, terminal transition, and event writes use the
            # production code paths and the restricted PostgreSQL role.
            first_delivery = await solve_job_tasks._execute(institution_id, job_id)
            assert first_delivery == {"run_id": job_id, "status": "FAILED", "version_id": None}

            # Simulate broker ACK loss after the terminal database commit:
            # redelivery must observe the terminal row and make no new attempt
            # or event.
            duplicate_delivery = await solve_job_tasks._execute(institution_id, job_id)
            assert duplicate_delivery == {
                "run_id": job_id, "status": "failed", "duplicate_delivery": True,
            }

            # Simulate a reconnect by polling from cursor 0 and then from the
            # already-observed cursor. Both views must match DB event history.
            replay = await client.get(f"/api/v1/solve/jobs/{job_id}?after_sequence=0",
                                      headers={"Authorization": headers["Authorization"]})
            assert replay.status_code == 200, replay.text
            body = replay.json()
            assert body["status"] == "failed" and body["attempt_count"] == 1
            assert body["outcome"]["persistence_status"] == "NOT_ATTEMPTED"
            assert body["committed_version_id"] is None
            assert [event["sequence"] for event in body["events"]] == [1, 2, 3, 4, 5]
            assert [event["type"] for event in body["events"]] == [
                "queued", "dispatch_started", "dispatch_submitted", "running", "failed",
            ]
            assert [event["status"] for event in body["events"]] == [
                "queued", "queued", "queued", "running", "failed",
            ]
            resumed = await client.get(f"/api/v1/solve/jobs/{job_id}?after_sequence=2",
                                       headers={"Authorization": headers["Authorization"]})
            assert resumed.status_code == 200, resumed.text
            assert [event["sequence"] for event in resumed.json()["events"]] == [3, 4, 5]

            # Tenant ownership still applies to the returned job resource.
            foreign_token = create_access_token({
                "sub": foreign_email,
                "institution_id": foreign_institution_id,
                "role": "ADMIN",
            })
            foreign = await client.get(f"/api/v1/solve/jobs/{job_id}",
                                       headers={"Authorization": f"Bearer {foreign_token}"})
            assert foreign.status_code == 404
    finally:
        await RedisCacheManager.close_client()
        await restricted.dispose()
        await admin.dispose()


async def test_p06_worker_persists_approved_synthetic_candidate_and_redelivery_is_noop(monkeypatch):
    """Run authenticated enqueue through disposable Redis, a child worker, and DB persistence."""
    import asyncio
    from httpx import ASGITransport, AsyncClient
    from redis.asyncio import Redis

    from app.core.auth import create_access_token
    from app.core.config import settings
    from app.core.redis_cache import RedisCacheManager
    from app.services import durable_solve_jobs as jobs
    from backend.tasks.solve_job_tasks import execute_durable_solve_job
    from backend.tasks.celery_app import celery_app
    import backend.tasks.celery_app as celery_app_module
    from celery import current_app as celery_current_app
    from celery import Celery
    from kombu import Connection
    from main import app

    # Reuse P07's proven synthetic curriculum/policy fixture. This test does
    # not edit the fixture or rely on real institutional policy.
    from test_p07_postgres_acceptance import _approve_synthetic_policy_bundle, _seed_tenant

    raw_url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert raw_url, "Run through automatic pytest routing to provision disposable master PostgreSQL"
    parsed = make_url(raw_url)
    assert os.environ.get("TIMETABLE_PYTEST_CHILD") == "1", "Worker process test must use routed disposable services"
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "Only the routed disposable master PostgreSQL database is permitted"
    test_redis_url = os.environ.get("REDIS_URL", "")
    redis_parts = urlsplit(test_redis_url)
    assert (redis_parts.scheme == "redis" and redis_parts.hostname in {"127.0.0.1", "localhost"}
            and redis_parts.port == int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
            and redis_parts.path == "/0"), \
        "Worker process must use the routed disposable Redis database"

    def safe_broker_target(value: str) -> str:
        parts = urlsplit(value)
        return f"{parts.scheme}://{parts.hostname}:{parts.port}{parts.path}"

    redis_probe = Redis.from_url(test_redis_url, decode_responses=True)
    await redis_probe.ping()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")

    admin = create_async_engine(raw_url)
    restricted_url = parsed.set(username="timetable_app")
    restricted = create_async_engine(restricted_url)
    monkeypatch.setattr(settings, "REDIS_URL", test_redis_url)
    import app.core.database as database
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER",
                        async_sessionmaker(restricted, expire_on_commit=False, autoflush=False))
    monkeypatch.setattr(RedisCacheManager, "_redis", None)
    monkeypatch.setattr(RedisCacheManager, "_redis_available", None)

    # The API publisher uses an explicit disposable Redis connection derived
    # from settings.REDIS_URL. The child worker is separately started with the
    # same disposable URL; module-global Celery config is not mutated.
    # Several master-data codes are VARCHAR(20); keep every derived code within
    # that schema limit while retaining uniqueness across disposable runs.
    prefix = f"p6-{uuid.uuid4().hex[:8]}"
    tenant = None
    worker = None
    worker_log_handles = []
    worker_log_paths = []
    worker_tmp = tempfile.TemporaryDirectory(prefix="p06-celery-worker-")

    async def version_count(tenant_id: int) -> int:
        async with admin.connect() as conn:
            return await conn.scalar(
                text("SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant"),
                {"tenant": tenant_id},
            )

    async def entry_count(version_id: int) -> int:
        async with admin.connect() as conn:
            return await conn.scalar(
                text("SELECT count(*) FROM timetable_entries WHERE timetable_version_id=:version"),
                {"version": version_id},
            )

    def worker_log_text() -> str:
        return "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in worker_log_paths if path.exists()
        )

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
            tenant = await _seed_tenant(
                conn, prefix, 0, working_days=("TUE", "WED"), daily_periods=3,
                section_name_prefix="III", demand_slots=1, version_is_current=False,
            )
            foreign_tenant = await _seed_tenant(
                conn, prefix, 1, working_days=("TUE", "WED"), daily_periods=3,
                section_name_prefix="III", demand_slots=1, version_is_current=False,
            )

        token = create_access_token({
            "sub": tenant["email"], "institution_id": tenant["tenant"], "role": "ADMIN",
        })
        headers = {"Authorization": f"Bearer {token}"}
        proposer_token = create_access_token({
            "sub": tenant["proposer_email"],
            "institution_id": tenant["tenant"],
            "role": "HOD",
        })
        proposer_headers = {"Authorization": f"Bearer {proposer_token}"}
        reviewer_token = create_access_token({
            "sub": tenant["reviewer_email"],
            "institution_id": tenant["tenant"],
            "role": "HOD",
        })
        reviewer_headers = {"Authorization": f"Bearer {reviewer_token}"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p06-worker-positive.test") as client:
            await _approve_synthetic_policy_bundle(
                client,
                tenant,
                proposer_headers=proposer_headers,
                reviewer_headers=reviewer_headers,
                approver_headers=headers,
            )
            before_count = await version_count(int(tenant["tenant"]))

            worker_env = os.environ.copy()
            worker_env.update(
                DATABASE_URL=restricted_url.render_as_string(hide_password=False),
                REDIS_URL=test_redis_url,
                CELERY_BROKER_URL=test_redis_url,
                CELERY_RESULT_BACKEND=test_redis_url,
            )
            repo_root = Path(__file__).resolve().parents[2]
            existing_pythonpath = worker_env.get("PYTHONPATH", "")
            worker_env["PYTHONPATH"] = os.pathsep.join(
                path for path in (str(repo_root), str(repo_root / "backend"), existing_pythonpath) if path
            )
            worker_log_path = Path(worker_tmp.name) / "worker.log"
            worker_log_paths.append(worker_log_path)
            worker_log = open(worker_log_path, "w", encoding="utf-8")
            worker_log_handles.append(worker_log)
            worker = subprocess.Popen(
                [
                    sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
                    "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
                    f"--hostname=p06-{uuid.uuid4().hex[:8]}@%h",
                    "--without-gossip", "--without-mingle", "--without-heartbeat", "-Q", "celery",
                ],
                cwd=repo_root,
                env=worker_env,
                stdout=worker_log,
                stderr=subprocess.STDOUT,
            )
            ready_deadline = time.monotonic() + 30
            while time.monotonic() < ready_deadline:
                if worker.poll() is not None:
                    raise AssertionError(f"Disposable Celery worker exited before readiness:\n{worker_log_text()}")
                worker_log.flush()
                if "ready." in worker_log_text().lower():
                    break
                await asyncio.sleep(0.1)
            else:
                raise AssertionError(f"Disposable Celery worker did not become ready:\n{worker_log_text()}")

            queued = await client.post(
                "/api/v1/solve/wizard",
                headers={**headers, "Idempotency-Key": f"{prefix}-job"},
                json={
                    "sections": [tenant["section_name"]],
                    "generation_mode": "fresh",
                    "is_incremental": False,
                    "publish_if_complete": True,
                    # Keep this disposable end-to-end solver path bounded.
                    "solver_timeout_seconds": 5,
                },
            )
            assert queued.status_code == 202, queued.text
            job_id = queued.json()["run_id"]
            assert queued.json()["status"] == "queued"
            queued_body = queued.json()
            assert queued_body.get("dispatch_warning") is None, (
                f"dispatch_warning={queued_body.get('dispatch_warning')!r}; "
                f"dispatch_error={queued_body.get('dispatch_error')!r}; "
                f"dispatch_status={queued_body.get('dispatch_status')!r}; "
                f"broker={safe_broker_target(test_redis_url)!r}; "
                f"settings_redis_broker={safe_broker_target(settings.REDIS_URL)!r}; "
                f"settings_broker={safe_broker_target(settings.CELERY_BROKER_URL)!r}; "
                f"module_app_id={id(celery_app_module.celery_app)}; "
                f"task_app_id={id(execute_durable_solve_job.app)}; "
                f"test_app_id={id(celery_app)}; "
                f"current_app_id={id(celery_current_app._get_current_object())}; "
                f"publisher_app_broker={safe_broker_target(celery_app_module.celery_app.conf.broker_url)!r}; "
                f"task_broker={safe_broker_target(execute_durable_solve_job.app.conf.broker_url)!r}; "
                f"worker_log={worker_log_text()}"
            )

            deadline = time.monotonic() + 60
            completed = None
            while time.monotonic() < deadline:
                status = await client.get(f"/api/v1/solve/jobs/{job_id}?after_sequence=0", headers=headers)
                assert status.status_code == 200, status.text
                candidate = status.json()
                if candidate["status"] in {"draft", "published", "failed", "cancelled"}:
                    completed = candidate
                    break
                await asyncio.sleep(0.25)
            if completed is None:
                broker_state = {
                    key: await redis_probe.type(key)
                    for key in await redis_probe.keys("*")
                }
                from typing import Any
                queue_state = {}
                for key, kind in broker_state.items():
                    if kind == "list":
                        llen_val: Any = redis_probe.llen(key)
                        queue_state[key] = (await llen_val) if hasattr(llen_val, "__await__") else llen_val
                raise AssertionError(
                    "Celery worker did not finish the durable job; "
                    f"broker={safe_broker_target(test_redis_url)!r}, "
                    f"task_broker={safe_broker_target(execute_durable_solve_job.app.conf.broker_url)!r}, "
                    f"queue_state={queue_state}, broker_keys={broker_state}, worker_log={worker_log_text()}"
                )
            result = completed.get("outcome") or {}
            if completed.get("status") not in {"draft", "published"}:
                publish_diagnostics = [
                    line for line in worker_log_text().splitlines()
                    if any(marker in line for marker in (
                        "SolveService Publish Warning", "Traceback", "ERROR", "Exception",
                    ))
                ][-30:]
            else:
                publish_diagnostics = []
            assert completed["status"] in {"draft", "published"}, (
                f"Durable solve rejected: status={completed.get('status')!r}, "
                f"error_code={completed.get('error_code')!r}, "
                f"validation={result.get('validation_status')!r}, "
                f"persistence={result.get('persistence_status')!r}, "
                f"publication={result.get('publication_status')!r}, "
                f"unscheduled={result.get('unscheduled_demand')!r}, "
                f"hard_violations={result.get('hard_violations')!r}, "
                f"demand_report={result.get('demand_report')!r}, "
                f"worker_publish_diagnostics={publish_diagnostics!r}"
            )
            assert completed["attempt_count"] == 1
            assert completed["outcome"]["validation_status"] == "VALIDATED"
            assert completed["outcome"]["persistence_status"] == "COMMITTED"
            version_id = completed["committed_version_id"]
            assert version_id is not None

            readback = await client.get(
                f"/api/v1/timetable/version/{version_id}", params={"section_name": "ALL"}, headers=headers,
            )
            assert readback.status_code == 200, readback.text
            assert readback.json()["version_id"] == version_id
            persisted_rows = await entry_count(int(version_id))
            assert len(readback.json()["entries"]) == persisted_rows > 0
            assert {
                row.get("section_name") or row.get("section")
                for row in readback.json()["entries"]
            } == {tenant["section_name"]}

            # Carry this exact worker-committed version through the independent
            # validation and consumer export APIs. Compare IDs/content instead
            # of only checking that the endpoints return successful responses.
            validation = await client.get(f"/api/v1/validate/{version_id}", headers=headers)
            assert validation.status_code == 200, validation.text
            validation_body = validation.json()
            assert validation_body["version_id"] == version_id
            assert validation_body["status"] == "VALID"
            assert validation_body["hard_violations"] == 0

            json_export = await client.get(
                f"/api/v1/export/json?version_id={version_id}", headers=headers,
            )
            assert json_export.status_code == 200, json_export.text
            json_body = json_export.json()
            assert json_body["version_id"] == version_id
            readback_ids = sorted(int(row["id"]) for row in readback.json()["entries"])
            export_ids = sorted(int(row["id"]) for row in json_body["entries"])
            assert export_ids == readback_ids
            assert {
                row.get("section_name") or row.get("section")
                for row in json_body["entries"]
            } == {tenant["section_name"]}

            workbook_export = await client.get(
                f"/api/v1/export/excel?version_id={version_id}", headers=headers,
            )
            assert workbook_export.status_code == 200, workbook_export.text
            assert workbook_export.headers["content-type"].startswith(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
            assert f"V{version_id}" in workbook_export.headers.get("content-disposition", "")
            import io
            import openpyxl
            workbook = openpyxl.load_workbook(io.BytesIO(workbook_export.content), data_only=True)
            workbook_values = [
                str(cell.value)
                for sheet in workbook.worksheets
                for row in sheet.iter_rows()
                for cell in row
                if cell.value is not None
            ]
            # The workbook displays the persisted subject title; the catalogue
            # code is checked in JSON export above via persisted entry identity.
            assert any(tenant["subject_name"] in value for value in workbook_values)
            assert any(tenant["section_name"] in value for value in workbook_values)

            foreign_token = create_access_token({
                "sub": foreign_tenant["email"],
                "institution_id": foreign_tenant["tenant"],
                "role": "ADMIN",
            })
            foreign_headers = {"Authorization": f"Bearer {foreign_token}"}
            foreign_validation = await client.get(
                f"/api/v1/validate/{version_id}", headers=foreign_headers,
            )
            assert foreign_validation.status_code == 404, foreign_validation.text
            foreign_export = await client.get(
                f"/api/v1/export/json?version_id={version_id}", headers=foreign_headers,
            )
            assert foreign_export.status_code == 200, foreign_export.text
            assert foreign_export.json()["version_id"] is None
            assert foreign_export.json()["entries"] == []
            foreign_workbook_export = await client.get(
                f"/api/v1/export/excel?version_id={version_id}", headers=foreign_headers,
            )
            assert foreign_workbook_export.status_code == 404, foreign_workbook_export.text

            after_count = await version_count(int(tenant["tenant"]))
            assert after_count == before_count + 1

            event_sequence = completed["event_sequence"]
            # Restart the actual disposable worker before replaying a duplicate
            # of the completed durable job. The queue/process recovery path
            # must observe the terminal database row after process replacement.
            worker.terminate()
            await asyncio.to_thread(worker.wait, 15)
            # Windows/Celery may use a non-zero exit code for SIGTERM even
            # after a completed task; this check only requires the process to
            # have stopped without the test resorting to a forced kill.
            assert worker.poll() is not None, worker_log_text()
            worker = None
            worker_log.flush()
            worker_log.close()
            restart_log_path = Path(worker_tmp.name) / "worker-restart.log"
            worker_log_paths.append(restart_log_path)
            worker_log = open(restart_log_path, "w", encoding="utf-8")
            worker_log_handles.append(worker_log)
            worker = subprocess.Popen(
                [
                    sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
                    "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
                    f"--hostname=p06-restart-{uuid.uuid4().hex[:8]}@%h",
                    "--without-gossip", "--without-mingle", "--without-heartbeat", "-Q", "celery",
                ],
                cwd=repo_root,
                env=worker_env,
                stdout=worker_log,
                stderr=subprocess.STDOUT,
            )
            restart_ready_deadline = time.monotonic() + 30
            while time.monotonic() < restart_ready_deadline:
                if worker.poll() is not None:
                    raise AssertionError(
                        "Replacement disposable Celery worker exited before readiness:\n"
                        + restart_log_path.read_text(encoding="utf-8", errors="replace")
                    )
                worker_log.flush()
                if restart_log_path.exists() and "ready." in restart_log_path.read_text(
                    encoding="utf-8", errors="replace"
                ).lower():
                    break
                await asyncio.sleep(0.1)
            else:
                raise AssertionError(
                    "Replacement disposable Celery worker did not become ready:\n"
                    + restart_log_path.read_text(encoding="utf-8", errors="replace")
                )

            duplicate_publisher = Celery(
                "p06_duplicate_delivery", broker=test_redis_url, backend=None,
                set_as_current=False, fixups=[],
            )
            with Connection(test_redis_url) as duplicate_connection:
                duplicate_task = duplicate_publisher.send_task(
                    execute_durable_solve_job.name,
                    kwargs={"institution_id": int(tenant["tenant"]), "job_id": job_id},
                    task_id=f"{job_id}-duplicate-delivery",
                    ignore_result=True,
                    retry=False,
                    connection=duplicate_connection,
                )
            assert duplicate_task.id == f"{job_id}-duplicate-delivery"
            duplicate_received = f"Task execute_durable_solve_job[{duplicate_task.id}] received"
            duplicate_succeeded = f"Task execute_durable_solve_job[{duplicate_task.id}] succeeded"
            duplicate_deadline = time.monotonic() + 30
            while time.monotonic() < duplicate_deadline:
                worker_log.flush()
                if duplicate_succeeded in restart_log_path.read_text(encoding="utf-8", errors="replace"):
                    break
                await asyncio.sleep(0.1)
            restart_log_text = restart_log_path.read_text(encoding="utf-8", errors="replace")
            assert restart_log_text.count(duplicate_received) == 1, restart_log_text
            assert duplicate_succeeded in restart_log_text, restart_log_text
            # Inspect the durable source of truth directly after duplicate
            # delivery. This avoids making Redis-backed HTTP auth availability
            # a requirement for the worker idempotency assertion.
            async with admin.connect() as conn:
                durable = (await conn.execute(text("""
                    SELECT status, attempt_count, event_sequence, committed_version_id
                    FROM solve_jobs WHERE institution_id=:tenant AND id=:job_id
                """), {"tenant": tenant["tenant"], "job_id": job_id})).mappings().one()
                event_count = await conn.scalar(text("""
                    SELECT count(*) FROM solve_job_events
                    WHERE institution_id=:tenant AND job_id=:job_id
                """), {"tenant": tenant["tenant"], "job_id": job_id})
            assert durable["status"] == completed["status"]
            assert durable["attempt_count"] == 1
            assert durable["event_sequence"] == event_sequence == event_count
            assert durable["committed_version_id"] == version_id
            assert await version_count(int(tenant["tenant"])) == before_count + 1
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                await asyncio.to_thread(worker.wait, 15)
            except subprocess.TimeoutExpired:
                worker.kill()
                await asyncio.to_thread(worker.wait, 10)
        for worker_log in worker_log_handles:
            if not worker_log.closed:
                worker_log.close()
        worker_tmp.cleanup()
        await redis_probe.aclose()
        await RedisCacheManager.close_client()
        await restricted.dispose()
        await admin.dispose()


async def test_dispatch_reconciler_least_privilege_claim_fencing_and_backoff():
    """Exercise the migration routines under a no-login, function-only scheduler role."""
    url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert url, "Run through automatic pytest routing to provision disposable master PostgreSQL"
    parsed = make_url(url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "Only the routed disposable master PostgreSQL database is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await __import__("asyncio").to_thread(command.upgrade, config, "head")

    admin = create_async_engine(url)
    prefix = f"p06d-{uuid.uuid4().hex[:8]}"
    dispatcher_login = "p06_dispatch_" + uuid.uuid4().hex[:8]
    dispatcher_password = secrets.token_urlsafe(32)
    dispatcher_engine = None
    tenant_ids = []
    job_ids = {"a": str(uuid.uuid4()), "b": str(uuid.uuid4()),
               "future": str(uuid.uuid4()), "exhausted": str(uuid.uuid4())}
    try:
        async with admin.begin() as conn:
            await conn.execute(text("LOCK TABLE institutions IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text(
                "SELECT setval(pg_get_serial_sequence('institutions','id'), "
                "GREATEST(COALESCE((SELECT max(id) FROM institutions),0),1),true)"
            ))
            for number in range(2):
                tenant_id = (await conn.execute(text("""INSERT INTO institutions
                    (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
                    VALUES (:name,:short,'["MON","TUE"]',4,50,'08:00',true,now(),now()) RETURNING id"""),
                    {"name": f"P06 dispatch tenant {prefix} {number}",
                     "short": f"{prefix}-{number}"})).scalar_one()
                tenant_ids.append(tenant_id)
            for label, tenant_id, attempts, next_offset, lease_offset in (
                ("a", tenant_ids[0], 0, -120, None),
                ("b", tenant_ids[1], 0, -60, None),
                ("future", tenant_ids[0], 0, 3600, None),
                ("exhausted", tenant_ids[1], 5, -60, None),
            ):
                await conn.execute(text("""INSERT INTO solve_jobs
                    (id,institution_id,request_kind,idempotency_key,status,request_snapshot,input_sha256,
                     policy_snapshot,policy_sha256,source_sha256,policy_snapshot_status,event_sequence,
                     attempt_count,max_attempts,cancel_requested,dispatch_attempts,dispatch_next_at,
                     dispatch_lease_expires_at,created_at,updated_at)
                    VALUES (:id,:tenant,'wizard',:key,'queued','{}'::jsonb,:hash,'[]'::jsonb,:hash,:hash,
                     'CAPTURED_NOT_COMPILED',1,0,3,false,:attempts,
                     now() + (:next_offset * interval '1 second'),
                     CASE WHEN CAST(:lease_offset AS integer) IS NULL THEN NULL
                          ELSE now() + (CAST(:lease_offset AS integer) * interval '1 second') END,
                     now() + (:created_offset * interval '1 second'),now())"""), {
                    "id": job_ids[label], "tenant": tenant_id, "key": prefix + "-" + label,
                    "hash": "d" * 64, "attempts": attempts, "next_offset": next_offset,
                    "lease_offset": lease_offset,
                    "created_offset": -120 if label == "a" else (-60 if label == "b" else 0),
                })
                await conn.execute(text("""INSERT INTO solve_job_events
                    (institution_id,job_id,sequence,event_type,status,payload,created_at)
                    VALUES (:tenant,:job,1,'queued','queued','{}'::jsonb,now())"""),
                    {"tenant": tenant_id, "job": job_ids[label]})

            owner_flags = (await conn.execute(text("""SELECT rolsuper,rolbypassrls
                FROM pg_roles WHERE rolname='timetable_dispatch_owner'"""))).one()
            dispatcher_flags = (await conn.execute(text("""SELECT rolsuper,rolbypassrls
                FROM pg_roles WHERE rolname='timetable_dispatcher'"""))).one()
            app_is_dispatcher = (await conn.execute(text("""SELECT EXISTS (
                SELECT 1 FROM pg_auth_members m JOIN pg_roles parent ON parent.oid=m.roleid
                JOIN pg_roles member ON member.oid=m.member WHERE parent.rolname='timetable_dispatcher'
                  AND member.rolname='timetable_app')"""))).scalar_one()
            assert owner_flags == dispatcher_flags == (False, False)
            assert app_is_dispatcher is False

            # Provision only a disposable test login; the migration itself
            # creates no login or password and never grants membership to app.
            await conn.execute(text(
                f'CREATE ROLE "{dispatcher_login}" LOGIN NOSUPERUSER NOBYPASSRLS '
                f'NOCREATEDB NOCREATEROLE NOINHERIT PASSWORD \'{dispatcher_password}\''
            ))
            await conn.execute(text(f'GRANT timetable_dispatcher TO "{dispatcher_login}"'))

        dispatcher_url = parsed.set(username=dispatcher_login, password=dispatcher_password)
        dispatcher_engine = create_async_engine(dispatcher_url)

        # The dispatch principal can use the fixed routines after SET ROLE but
        # has no direct table rights and receives only the function's 3 fields.
        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            role_name = (await conn.execute(text("SELECT current_user"))).scalar_one()
            assert role_name == "timetable_dispatcher"
        with pytest.raises(DBAPIError) as direct_table_access:
            async with dispatcher_engine.begin() as conn:
                await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
                await conn.execute(text("SELECT * FROM public.solve_jobs LIMIT 1"))
        assert getattr(direct_table_access.value.orig, "sqlstate", None) == "42501"

        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            result = await conn.execute(text("""SELECT institution_id,job_id,dispatch_attempts
                FROM public.claim_due_solve_dispatches(10,30)"""))
            claimed = [dict(row._mapping) for row in result]
            assert set(result.keys()) == {"institution_id", "job_id", "dispatch_attempts"}
        assert {(row["institution_id"], row["job_id"]) for row in claimed} == {
            (tenant_ids[0], job_ids["a"]), (tenant_ids[1], job_ids["b"]),
        }
        assert all(row["dispatch_attempts"] == 1 for row in claimed)

        # Exhausted work is marked with a durable event, while not-yet-due
        # work is neither returned nor modified.
        async with admin.connect() as conn:
            states = (await conn.execute(text("""SELECT id,dispatch_error,dispatch_attempts,
                dispatch_lease_expires_at,dispatch_next_at FROM solve_jobs
                WHERE id = ANY(:ids)"""), {"ids": list(job_ids.values())})).mappings().all()
            by_id = {row["id"]: row for row in states}
            assert by_id[job_ids["exhausted"]]["dispatch_error"] == "DISPATCH_RETRIES_EXHAUSTED"
            assert by_id[job_ids["exhausted"]]["dispatch_next_at"] is None
            assert by_id[job_ids["future"]]["dispatch_attempts"] == 0
            events = (await conn.execute(text("SELECT event_type FROM solve_job_events WHERE job_id=:job ORDER BY sequence"),
                                         {"job": job_ids["exhausted"]})).scalars().all()
            assert events == ["queued", "dispatch_exhausted"]

        # A claimed-but-crashed sender cannot reclaim before lease expiry.
        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            none_due = await conn.execute(text("SELECT * FROM public.claim_due_solve_dispatches(10,30)"))
            assert none_due.fetchall() == []
        async with admin.begin() as conn:
            await conn.execute(text("UPDATE solve_jobs SET dispatch_lease_expires_at=now()-interval '1 second' WHERE id=:id"),
                               {"id": job_ids["b"]})
        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            recovered = (await conn.execute(text("SELECT institution_id,job_id,dispatch_attempts FROM public.claim_due_solve_dispatches(10,30)"))).mappings().all()
        assert [(r["job_id"], r["dispatch_attempts"]) for r in recovered] == [(job_ids["b"], 2)]

        # Old attempts are fenced; broker failure schedules backoff; successful
        # retry is idempotently finalized with the matching attempt.
        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            stale = (await conn.execute(text("SELECT public.finish_solve_dispatch(:tenant,:job,1,NULL)"),
                                        {"tenant": tenant_ids[1], "job": job_ids["b"]})).scalar_one()
            assert stale is False
            failed = (await conn.execute(text("SELECT public.finish_solve_dispatch(:tenant,:job,2,'BROKER_ERROR')"),
                                         {"tenant": tenant_ids[1], "job": job_ids["b"]})).scalar_one()
            assert failed is True
        async with admin.connect() as conn:
            b_state = (await conn.execute(text("SELECT dispatch_error,dispatch_next_at,dispatch_lease_expires_at FROM solve_jobs WHERE id=:id"),
                                          {"id": job_ids["b"]})).one()
            assert b_state.dispatch_error == "BROKER_ERROR"
            assert b_state.dispatch_next_at is not None and b_state.dispatch_next_at > await conn.scalar(text("SELECT now()"))
            assert b_state.dispatch_lease_expires_at is None

        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            not_due = await conn.execute(text("SELECT * FROM public.claim_due_solve_dispatches(10,30)"))
            assert not_due.fetchall() == []
        async with admin.begin() as conn:
            await conn.execute(text("UPDATE solve_jobs SET dispatch_next_at=now()-interval '1 second' WHERE id=:id"),
                               {"id": job_ids["b"]})
        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            retried = (await conn.execute(text("SELECT institution_id,job_id,dispatch_attempts FROM public.claim_due_solve_dispatches(10,30)"))).mappings().all()
            assert [(r["job_id"], r["dispatch_attempts"]) for r in retried] == [(job_ids["b"], 3)]
            sent = (await conn.execute(text("SELECT public.finish_solve_dispatch(:tenant,:job,3,NULL)"),
                                       {"tenant": tenant_ids[1], "job": job_ids["b"]})).scalar_one()
            assert sent is True

        # The other in-flight job also recovers after simulated process death.
        async with admin.begin() as conn:
            await conn.execute(text("UPDATE solve_jobs SET dispatch_lease_expires_at=now()-interval '1 second' WHERE id=:id"),
                               {"id": job_ids["a"]})
        async with dispatcher_engine.begin() as conn:
            await conn.execute(text("SET LOCAL ROLE timetable_dispatcher"))
            recovered_a = (await conn.execute(text("SELECT institution_id,job_id,dispatch_attempts FROM public.claim_due_solve_dispatches(10,30)"))).mappings().all()
            assert [(r["job_id"], r["dispatch_attempts"]) for r in recovered_a] == [(job_ids["a"], 2)]
            assert (await conn.execute(text("SELECT public.finish_solve_dispatch(:tenant,:job,2,NULL)"),
                                       {"tenant": tenant_ids[0], "job": job_ids["a"]})).scalar_one() is True
        async with admin.connect() as conn:
            a_state = (await conn.execute(text("SELECT dispatch_sent_at,celery_task_id FROM solve_jobs WHERE id=:id"),
                                          {"id": job_ids["a"]})).one()
            assert a_state.dispatch_sent_at is not None and a_state.celery_task_id == job_ids["a"]
    finally:
        if dispatcher_engine is not None:
            await dispatcher_engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(text(f'DROP ROLE IF EXISTS "{dispatcher_login}"'))
        await admin.dispose()


async def test_solve_job_rls_and_event_history_as_restricted_role(monkeypatch):
    url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    assert url, "Run through automatic pytest routing to provision disposable master PostgreSQL"
    parsed = make_url(url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "Only the disposable master PostgreSQL database is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await __import__("asyncio").to_thread(command.upgrade, config, "head")
    admin = create_async_engine(url)
    restricted = create_async_engine(parsed.set(username="timetable_app"))
    prefix = f"p06-{uuid.uuid4().hex[:10]}"
    job_id = str(uuid.uuid4())
    tenants = []
    try:
        async with admin.begin() as conn:
            for table in ("institutions",):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"))
            for number in range(2):
                tenant_id = (await conn.execute(text("""INSERT INTO institutions
                    (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,is_active,created_at,updated_at)
                    VALUES (:name,:short,'[\"MON\",\"TUE\"]',4,50,'08:00',true,now(),now()) RETURNING id"""),
                    {"name": f"P06 isolated job tenant {prefix} {number}", "short": f"{prefix}-{number}"})).scalar_one()
                tenants.append(tenant_id)

        async with restricted.connect() as conn:
            flags = (await conn.execute(text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"))).one()
            assert flags == (False, False)
            assert (await conn.execute(text("SELECT count(*) FROM solve_jobs"))).scalar_one() == 0
            assert (await conn.execute(text("SELECT count(*) FROM solve_job_events"))).scalar_one() == 0

        async with restricted.begin() as conn:
            await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(tenants[0])})
            await conn.execute(text("""INSERT INTO solve_jobs
                (id,institution_id,request_kind,idempotency_key,status,request_snapshot,input_sha256,
                 policy_snapshot,policy_sha256,source_sha256,policy_snapshot_status,event_sequence,
                 attempt_count,max_attempts,cancel_requested,created_at,updated_at)
                VALUES (:id,:tenant,'wizard',:key,'queued','{}'::jsonb,:hash,'[]'::jsonb,:hash,:hash,
                 'CAPTURED_NOT_COMPILED',1,0,3,false,now(),now())"""),
                {"id": job_id, "tenant": tenants[0], "key": prefix, "hash": "a" * 64})
            await conn.execute(text("""INSERT INTO solve_job_events
                (institution_id,job_id,sequence,event_type,status,payload,created_at)
                VALUES (:tenant,:job,1,'queued','queued','{}'::jsonb,now())"""),
                {"tenant": tenants[0], "job": job_id})

        async with restricted.begin() as conn:
            await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(tenants[1])})
            assert (await conn.execute(text("SELECT count(*) FROM solve_jobs WHERE id=:id"), {"id": job_id})).scalar_one() == 0
            assert (await conn.execute(text("SELECT count(*) FROM solve_job_events WHERE job_id=:id"), {"id": job_id})).scalar_one() == 0

        for statement, params in (
            ("INSERT INTO solve_jobs (id,institution_id,request_kind,idempotency_key,status,request_snapshot,input_sha256,policy_snapshot,policy_sha256,source_sha256,policy_snapshot_status,event_sequence,attempt_count,max_attempts,cancel_requested,created_at,updated_at) VALUES (:id,:tenant,'wizard',:key,'queued','{}'::jsonb,:hash,'[]'::jsonb,:hash,:hash,'CAPTURED_NOT_COMPILED',0,0,3,false,now(),now())",
             {"id": str(uuid.uuid4()), "tenant": tenants[1], "key": prefix + "-spoof", "hash": "b" * 64}),
            ("INSERT INTO solve_job_events (institution_id,job_id,sequence,event_type,status,payload,created_at) VALUES (:tenant,:job,2,'spoof','running','{}'::jsonb,now())",
             {"tenant": tenants[1], "job": job_id}),
        ):
            with pytest.raises(DBAPIError) as cross_tenant:
                async with restricted.begin() as conn:
                    await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(tenants[0])})
                    await conn.execute(text(statement), params)
            assert getattr(cross_tenant.value.orig, "sqlstate", None) == "42501"

        for statement in (
            "UPDATE solve_job_events SET event_type='rewritten' WHERE job_id=:job",
            "DELETE FROM solve_job_events WHERE job_id=:job",
            "TRUNCATE solve_job_events",
        ):
            with pytest.raises(DBAPIError) as immutable:
                async with restricted.begin() as conn:
                    await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(tenants[0])})
                    await conn.execute(text(statement), {"job": job_id})
            assert getattr(immutable.value.orig, "sqlstate", None) == "42501"

        async with restricted.begin() as conn:
            await conn.execute(text("SELECT set_config('app.current_institution_id', :tenant, true)"), {"tenant": str(tenants[0])})
            assert (await conn.execute(text("SELECT count(*) FROM solve_jobs WHERE id=:id"), {"id": job_id})).scalar_one() == 1
            assert (await conn.execute(text("SELECT count(*) FROM solve_job_events WHERE job_id=:id"), {"id": job_id})).scalar_one() == 1
    finally:
        await restricted.dispose()
        await admin.dispose()
