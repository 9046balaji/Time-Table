"""P18 process-loss recovery through the routed disposable PostgreSQL lane.

The first worker process is stopped after it claims a durable job but before it
returns a candidate. A second process reclaims the expired attempt and records a
truthful failure. Re-delivery of the terminal job must not append events or
create a timetable version.
"""
import asyncio
import json
import os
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
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.services import durable_solve_jobs as jobs

pytestmark = [
    pytest.mark.no_db,
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"),
]


def _worker_script(outcome: str) -> str:
    if outcome == "hold":
        handler = """
async def interrupted_generation(_request, **_kwargs):
    print('P18_WORKER_ENTERED_GENERATION', flush=True)
    await asyncio.Event().wait()
"""
    else:
        handler = """
async def recovered_generation(_request, **_kwargs):
    return {
        'status': 'FAILED',
        'validation_status': 'NOT_CONFIRMED',
        'persistence_status': 'NOT_ATTEMPTED',
        'publication_status': 'NOT_APPLICABLE',
        'version_id': None,
        'entries': [],
        'hard_violations': None,
        'soft_violations': None,
        'message': 'Synthetic recovery attempt produced no candidate.',
    }
"""
    assignment = "interrupted_generation" if outcome == "hold" else "recovered_generation"
    return f"""
import asyncio
import json
import sys
from app.api.v1 import wizard_solve
{handler}
wizard_solve.execute_wizard_generation = {assignment}
from backend.tasks.solve_job_tasks import execute_durable_solve_job
result = execute_durable_solve_job.run(institution_id=int(sys.argv[1]), job_id=sys.argv[2])
print('P18_RESULT ' + json.dumps(result, sort_keys=True), flush=True)
"""


async def test_killed_worker_attempt_recovers_to_one_truthful_terminal_outcome():
    """Prove a killed attempt is reclaimed once and terminal redelivery is a no-op."""
    raw_url = os.environ.get("MASTER_TEST_POSTGRES_URL")
    redis_url = os.environ.get("REDIS_URL", "")
    assert raw_url, "P18 must run through the automatic router's disposable PostgreSQL lane"
    parsed = make_url(raw_url)
    redis_parts = urlsplit(redis_url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "This test may only use the labelled disposable master PostgreSQL database"
    assert (redis_parts.scheme == "redis" and redis_parts.hostname in {"127.0.0.1", "localhost"}
            and redis_parts.port == int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
            and redis_parts.path == "/0"), \
        "This test may only use the router's disposable Redis service"

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    await asyncio.to_thread(command.upgrade, config, "head")

    admin = create_async_engine(raw_url)
    restricted_url = parsed.set(username="timetable_app")
    admin_sessions = async_sessionmaker(admin, expire_on_commit=False, autoflush=False)
    prefix = f"p18r-{uuid.uuid4().hex[:8]}"
    worker: subprocess.Popen | None = None
    worker_output = None
    recovered_process = None
    duplicate_process = None
    try:
        async with admin.begin() as conn:
            await conn.execute(text("LOCK TABLE institutions IN SHARE ROW EXCLUSIVE MODE"))
            await conn.execute(text(
                "SELECT setval(pg_get_serial_sequence('institutions','id'), "
                "GREATEST(COALESCE((SELECT max(id) FROM institutions),0),1),true)"
            ))
            institution_id = (await conn.execute(text("""INSERT INTO institutions
                (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
                 is_active,created_at,updated_at)
                VALUES (:name,:short,'[\"MON\"]',2,60,'08:00',true,now(),now()) RETURNING id"""),
                {"name": f"P18 worker recovery {prefix}", "short": prefix})).scalar_one()

        request_snapshot = {
            "sections": ["II P18-RECOVERY-A"],
            "institution_id": institution_id,
            "generation_mode": "fresh",
            "is_incremental": False,
            "publish_if_complete": True,
        }
        async with admin_sessions() as db:
            db.info["institution_id"] = institution_id
            job, created = await jobs.create_job(
                db,
                institution_id=institution_id,
                request_kind="wizard",
                request_snapshot=request_snapshot,
                idempotency_key=f"{prefix}-loss-recovery",
            )
            assert created is True
            job_id = str(job.id)

        repo_root = Path(__file__).resolve().parents[2]
        worker_env = os.environ.copy()
        worker_env.update(
            DATABASE_URL=restricted_url.render_as_string(hide_password=False),
            REDIS_URL=redis_url,
            CELERY_BROKER_URL=redis_url,
            CELERY_RESULT_BACKEND=redis_url,
        )
        pythonpath = [str(repo_root), str(repo_root / "backend"), worker_env.get("PYTHONPATH", "")]
        worker_env["PYTHONPATH"] = os.pathsep.join(path for path in pythonpath if path)
        worker_output = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")
        worker = subprocess.Popen(
            [sys.executable, "-c", _worker_script("hold"), str(institution_id), job_id],
            cwd=repo_root,
            env=worker_env,
            stdout=worker_output,
            stderr=subprocess.STDOUT,
        )

        # Wait for the durable claim and for the worker to enter the held
        # generation call. No sleep or solver timing assumption controls this.
        deadline = time.monotonic() + 30
        entered = False
        while time.monotonic() < deadline:
            worker_output.flush()
            worker_output.seek(0)
            worker_log = worker_output.read()
            worker_output.seek(0, os.SEEK_END)
            if "P18_WORKER_ENTERED_GENERATION" in worker_log:
                entered = True
                break
            if worker.poll() is not None:
                raise AssertionError(
                    "Interrupted worker exited before reaching generation "
                    f"(code={worker.returncode}):\n{worker_log}"
                )
            async with admin.connect() as conn:
                state = (await conn.execute(text("""SELECT status,attempt_count FROM solve_jobs
                    WHERE institution_id=:tenant AND id=:job"""),
                    {"tenant": institution_id, "job": job_id})).one()
            if state.status == "running" and state.attempt_count == 1:
                # Give the process a short opportunity to emit its entry marker.
                await asyncio.sleep(0.05)
            else:
                await asyncio.sleep(0.1)
        assert entered, "Worker did not reach the deliberately suspended generation step"

        worker.terminate()
        await asyncio.to_thread(worker.wait, 15)
        assert worker.returncode is not None and worker.returncode != 0
        worker = None

        async with admin.connect() as conn:
            abandoned = (await conn.execute(text("""SELECT status,attempt_count,committed_version_id
                FROM solve_jobs WHERE institution_id=:tenant AND id=:job"""),
                {"tenant": institution_id, "job": job_id})).one()
        assert abandoned.status == "running" and abandoned.attempt_count == 1
        assert abandoned.committed_version_id is None

        # Expire the lease in the isolated test database instead of waiting the
        # production lease duration. claim_job performs the real reclaim and
        # increments the same logical job's attempt generation.
        async with admin.begin() as conn:
            await conn.execute(text("""UPDATE solve_jobs SET lease_expires_at=now()-interval '1 second'
                WHERE institution_id=:tenant AND id=:job AND status='running' AND attempt_count=1"""),
                {"tenant": institution_id, "job": job_id})

        recovered_process = subprocess.run(
            [sys.executable, "-c", _worker_script("reject"), str(institution_id), job_id],
            cwd=repo_root,
            env=worker_env,
            capture_output=True,
            text=True,
            timeout=45,
            check=True,
        )
        recovered_line = next(
            line.removeprefix("P18_RESULT ") for line in recovered_process.stdout.splitlines()
            if line.startswith("P18_RESULT ")
        )
        recovered_result = json.loads(recovered_line)
        assert recovered_result == {"run_id": job_id, "status": "FAILED", "version_id": None}

        async with admin.connect() as conn:
            final = (await conn.execute(text("""SELECT status,attempt_count,event_sequence,
                    committed_version_id,outcome_json,error_code,lease_expires_at
                FROM solve_jobs WHERE institution_id=:tenant AND id=:job"""),
                {"tenant": institution_id, "job": job_id})).one()
            events = (await conn.execute(text("""SELECT sequence,event_type,status
                FROM solve_job_events WHERE institution_id=:tenant AND job_id=:job ORDER BY sequence"""),
                {"tenant": institution_id, "job": job_id})).all()
            versions = await conn.scalar(text(
                "SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant"
            ), {"tenant": institution_id})

        assert final.status == "failed"
        assert final.attempt_count == 2
        assert final.committed_version_id is None
        assert final.outcome_json["persistence_status"] == "NOT_ATTEMPTED"
        assert final.outcome_json["validation_status"] == "NOT_CONFIRMED"
        assert final.error_code == "CANDIDATE_REJECTED"
        assert final.lease_expires_at is None
        assert [(row.sequence, row.event_type, row.status) for row in events] == [
            (1, "queued", "queued"),
            (2, "running", "running"),
            (3, "running", "running"),
            (4, "failed", "failed"),
        ]
        assert versions == 0

        # A duplicate delivery after terminal commit is acknowledged as a
        # no-op; it cannot add a second terminal event or timetable version.
        duplicate_process = subprocess.run(
            [sys.executable, "-c", _worker_script("reject"), str(institution_id), job_id],
            cwd=repo_root,
            env=worker_env,
            capture_output=True,
            text=True,
            timeout=45,
            check=True,
        )
        duplicate_line = next(
            line.removeprefix("P18_RESULT ") for line in duplicate_process.stdout.splitlines()
            if line.startswith("P18_RESULT ")
        )
        duplicate_result = json.loads(duplicate_line)
        assert duplicate_result == {"run_id": job_id, "status": "failed", "duplicate_delivery": True}
        async with admin.connect() as conn:
            after_duplicate = (await conn.execute(text("""SELECT status,attempt_count,event_sequence,
                    committed_version_id FROM solve_jobs WHERE institution_id=:tenant AND id=:job"""),
                {"tenant": institution_id, "job": job_id})).one()
            after_versions = await conn.scalar(text(
                "SELECT count(*) FROM timetable_versions WHERE institution_id=:tenant"
            ), {"tenant": institution_id})
        assert (after_duplicate.status, after_duplicate.attempt_count,
                after_duplicate.event_sequence, after_duplicate.committed_version_id) == (
            final.status, final.attempt_count, final.event_sequence, final.committed_version_id,
        )
        assert after_versions == versions == 0
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                await asyncio.to_thread(worker.wait, 10)
            except subprocess.TimeoutExpired:
                worker.kill()
                await asyncio.to_thread(worker.wait, 10)
        if worker_output is not None:
            worker_output.close()
        await admin.dispose()
