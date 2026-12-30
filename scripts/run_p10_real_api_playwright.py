"""Run a real-browser P10 journey against router-owned disposable services.

This harness never targets the application's published API port or live database. It creates
the same labelled throw-away PostgreSQL/Redis pair used by the pytest router, boots an isolated
FastAPI (uvicorn) instance and a dedicated isolated Celery worker bound to those throw-away
resources, seeds a 44-section synthetic scenario with 1,618 contact periods, runs the real-browser
Playwright end-to-end journey against that private API origin, and verifies the resulting
persisted roomless draft timetable entries directly via PostgreSQL.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid


ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def _free_port() -> int:
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return int(server.getsockname()[1])


def _wait_for_api(api_url: str, process: subprocess.Popen, api_log: Path) -> None:
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"isolated uvicorn exited early; inspect {api_log}")
        try:
            with urllib.request.urlopen(f"{api_url}/health", timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, urllib.error.URLError):
            time.sleep(0.35)
    raise RuntimeError(f"isolated uvicorn did not become ready; inspect {api_log}")


def _run_checked(command: list[str], *, cwd: Path, env: dict[str, str], log_path: Path) -> None:
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(command, cwd=cwd, env=env, stdout=log,
                                   stderr=subprocess.STDOUT, check=False)
    if completed.returncode:
        raise RuntimeError(f"command failed with exit {completed.returncode}; inspect {log_path}")


async def _seed_synthetic_tenant_and_approve(admin_url: str, env: dict[str, str]) -> dict:
    os.environ.update(env)
    # Import test helpers only after DATABASE_URL points at the disposable
    # master database and the API module has been configured for its app role.
    sys.path.insert(0, str(BACKEND))
    sys.path.insert(0, str(BACKEND / "tests"))
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from main import app
    from test_p08_synthetic_full44_postgres import _seed_synthetic_44, _approve_all_synthetic_topics

    fixture_dir = BACKEND / "tests" / "fixtures" / "synthetic_full44_20261117"
    scenario = json.loads((fixture_dir / "scenario.json").read_text(encoding="utf-8"))
    source_fixture = json.loads((fixture_dir / "source_components.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256()
    for path in (fixture_dir / "scenario.json", fixture_dir / "source_components.json"):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    source_sha256 = digest.hexdigest().upper()

    password = secrets.token_urlsafe(32)
    admin_engine = create_async_engine(admin_url, pool_pre_ping=True)
    try:
        async with admin_engine.begin() as conn:
            for table in (
                "institutions", "academic_years", "calendar_shifts", "departments", "branches", "sections",
                "subjects", "faculty", "rooms", "section_subjects", "time_slots", "combined_cohorts",
                "academic_policy_versions", "academic_policy_events", "timetable_versions",
                "timetable_entries", "timetable_entry_faculty", "users"
            ):
                await conn.execute(text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}),0),1),true)"
                ))
            fixture = await _seed_synthetic_44(
                conn, scenario, source_fixture, password, raw_source_only=True,
            )
            # The P10 acceptance path persists year-scoped TimeSlots. Seed the
            # explicit calendar owner required by the production PostgreSQL
            # guard; the legacy institution-wide test grid cannot own scoped rows.
            await conn.execute(text("""
                INSERT INTO calendar_shifts
                    (institution_id, academic_year_id, code, name, start_time, end_time,
                     expected_working_days, expected_periods_by_day, is_default, is_active,
                     created_at, updated_at)
                VALUES
                    (:institution, :year, 'REGULAR', 'Synthetic Regular', TIME '08:15', TIME '16:05',
                     CAST(:working_days AS jsonb), CAST(:periods_by_day AS jsonb), TRUE, TRUE, now(), now())
            """), {
                "institution": fixture["institution"],
                "year": fixture["year"],
                "working_days": json.dumps(scenario["working_days"]),
                "periods_by_day": json.dumps({
                    day: list(range(1, int(scenario["daily_periods"]) + 1))
                    for day in scenario["working_days"]
                }),
            })

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://p10-isolated") as client:
            async def login(email: str, pwd: str, expected_role: str) -> dict[str, str]:
                response = await client.post("/api/v1/auth/login", json={
                    "username": email, "password": pwd,
                })
                if response.status_code != 200:
                    raise RuntimeError(f"synthetic test login failed: HTTP {response.status_code}")
                token = response.json()["access_token"]
                headers = {"Authorization": f"Bearer {token}"}
                profile = await client.get("/api/v1/auth/me", headers=headers)
                body = profile.json()
                if profile.status_code != 200 or body.get("institution_id") != fixture["institution"]:
                    raise RuntimeError("synthetic login did not resolve to its isolated tenant")
                if body.get("role") != expected_role:
                    raise RuntimeError("synthetic login returned an unexpected role")
                return headers

            admin_headers = await login(fixture["admin_email"], password, "ADMIN")
            proposer_headers = await login(fixture["proposer_email"], password, "HOD")

        section_name_by_source_id = {
            int(item["source_section_id"]): f"{item['synthetic_section_name']} {fixture['token']}"
            for item in source_fixture["sections"]
        }
        expected_components = [
            {
                "section_name": section_name_by_source_id[int(row["source_section_id"])],
                "subject_code": str(row["subject_code"]).strip().upper(),
                "component": str(row["component"]).strip().upper(),
                "required_periods": int(row["weekly_periods_candidate"]),
            }
            for row in source_fixture["rows"]
        ]

        return {
            "tenant_id": int(fixture["institution"]),
            "year_id": int(fixture["year"]),
            "section_names": fixture["section_names"],
            "admin_email": fixture["admin_email"],
            "admin_password": password,
            "source_sha256": source_sha256,
            "expected_components": expected_components,
            "expected_periods": 1618,
            "expected_periods_by_component": {
                component: sum(row["required_periods"] for row in expected_components if row["component"] == component)
                for component in "LTP"
            },
            "source": "synthetic P08 raw 44-section fixture (680 components, 1618 periods)",
        }
    finally:
        await admin_engine.dispose()


async def _verify_job_persisted(admin_url: str, tenant_id: int, result_path: Path) -> dict:
    from asyncpg import connect

    if not result_path.is_file():
        raise RuntimeError(f"Playwright did not produce its job receipt at {result_path}")
    browser_result = json.loads(result_path.read_text(encoding="utf-8"))
    connection = await connect(admin_url.replace("postgresql+asyncpg://", "postgresql://", 1))
    try:
        rows = await connection.fetch("""
            SELECT id, institution_id, request_kind, status, idempotency_key,
                   input_sha256, policy_sha256, committed_version_id
              FROM solve_jobs
             WHERE institution_id = $1
             ORDER BY created_at DESC
        """, tenant_id)
        if len(rows) != 1:
            raise RuntimeError(f"expected one synthetic solve_jobs row, found {len(rows)}")
        row = rows[0]
        if row["status"] != "draft" or row["request_kind"] != "wizard":
            raise RuntimeError(f"expected terminal draft solve_jobs row, found {row['status']}")
        version_id = row["committed_version_id"]
        if not version_id:
            raise RuntimeError("solve_job did not record a committed_version_id")

        version_row = await connection.fetchrow("""
            SELECT is_current
              FROM timetable_versions
             WHERE id = $1 AND institution_id = $2
        """, version_id, tenant_id)
        if not version_row:
            raise RuntimeError(f"committed timetable_versions row {version_id} not found")
        if version_row["is_current"] is not False:
            raise RuntimeError("committed timetable version must be nonpublishable (is_current=False)")

        entry_stats = await connection.fetchrow("""
            SELECT count(*) as total_entries,
                   count(distinct (e.section_id, ts.day, ts.period)) as distinct_slots,
                   count(e.room_id) as assigned_rooms
              FROM timetable_entries e
              JOIN time_slots ts ON ts.id = e.time_slot_id
             WHERE e.timetable_version_id = $1 AND e.institution_id = $2
        """, version_id, tenant_id)
        if entry_stats["total_entries"] != 1618:
            raise RuntimeError(f"expected 1618 timetable_entries, found {entry_stats['total_entries']}")
        if entry_stats["distinct_slots"] != 1618:
            raise RuntimeError(f"expected 1618 distinct (section, day, period) slots, found {entry_stats['distinct_slots']}")
        if entry_stats["assigned_rooms"] != 0:
            raise RuntimeError(f"expected 0 room assignments (roomless), found {entry_stats['assigned_rooms']}")

        return {
            "run_id": row["id"],
            "institution_id": row["institution_id"],
            "request_kind": row["request_kind"],
            "status": row["status"],
            "committed_version_id": version_id,
            "is_current": version_row["is_current"],
            "total_entries": entry_stats["total_entries"],
            "distinct_slots": entry_stats["distinct_slots"],
            "assigned_rooms": entry_stats["assigned_rooms"],
            "browser_result": browser_result,
        }
    finally:
        await connection.close()


def main() -> int:
    sys.path.insert(0, str(ROOT / "scripts"))
    from timetable_test_environments import disposable_databases
    from sqlalchemy.engine import make_url

    run_id = uuid.uuid4().hex[:10]
    timestamp = time.strftime("%Y%m%dT%H%M%S")
    redis_port = int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
    artifact_dir = ROOT / "verification_artifacts" / f"p10_real_api_{run_id}"
    log_dir = ROOT / "logs" / "p10-real-browser" / f"{timestamp}-{run_id}"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    (artifact_dir / "router_resources").mkdir(parents=True, exist_ok=True)
    api_port, frontend_port = _free_port(), _free_port()
    while frontend_port == api_port:
        frontend_port = _free_port()
    api_url = f"http://127.0.0.1:{api_port}"
    api_log = artifact_dir / "isolated_api.log"
    worker_log_path = artifact_dir / "isolated_worker.log"
    playwright_log = artifact_dir / "playwright.log"
    api_process: subprocess.Popen | None = None
    worker_process: subprocess.Popen | None = None
    frontend_process: subprocess.Popen | None = None
    api_log_handle = None
    worker_log_handle = None
    frontend_log_handle = None

    with disposable_databases(artifact_dir / "router_resources") as (_clone_env, master_env):
        admin_url = master_env["MASTER_TEST_POSTGRES_URL"]
        admin_parsed = make_url(admin_url)
        app_url = admin_parsed.set(username="timetable_app").render_as_string(hide_password=False)
        env = os.environ.copy()
        env.update(master_env)
        env.update(
            DATABASE_URL=app_url,
            MIGRATION_DATABASE_URL=admin_url,
            SYNC_DATABASE_URL=admin_url.replace("postgresql+asyncpg://", "postgresql://", 1),
            SECRET_KEY=secrets.token_urlsafe(48),
            ALLOWED_ORIGINS=json.dumps([f"http://127.0.0.1:{frontend_port}"]),
            REDIS_URL=f"redis://127.0.0.1:{redis_port}/0",
            CELERY_BROKER_URL=f"redis://127.0.0.1:{redis_port}/0",
            CELERY_RESULT_BACKEND=f"redis://127.0.0.1:{redis_port}/0",
            DECISION_ENGINE_BACKEND="disabled",
            DECISION_MODEL_BACKEND="disabled",
            LAYA_BACKEND="disabled",
            LAYA_SERVICE_URL="http://127.0.0.1:9",
            TIMETABLE_REJECTED_CANDIDATE_DIAGNOSTIC=str(artifact_dir / "rejected_candidate_diagnostic.json"),
            PYTHONPATH=os.pathsep.join((str(ROOT), str(BACKEND), str(BACKEND / "tests"), env.get("PYTHONPATH", ""))),
        )
        _run_checked([sys.executable, "-m", "alembic", "upgrade", "head"],
                     cwd=BACKEND, env=env, log_path=artifact_dir / "alembic_upgrade.log")
        synthetic = asyncio.run(_seed_synthetic_tenant_and_approve(admin_url, env))

        worker_log_handle = worker_log_path.open("w", encoding="utf-8")
        worker_process = subprocess.Popen(
            [sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
             "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
             f"--hostname=p10-s44-{uuid.uuid4().hex[:8]}@%h", "--without-gossip",
             "--without-mingle", "--without-heartbeat", "-Q", "celery"],
            cwd=ROOT, env=env, stdout=worker_log_handle, stderr=subprocess.STDOUT,
        )

        api_log_handle = api_log.open("w", encoding="utf-8")
        api_process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1",
             "--port", str(api_port), "--log-level", "warning"],
            cwd=BACKEND, env=env, stdout=api_log_handle,
            stderr=subprocess.STDOUT,
        )
        try:
            _wait_for_api(api_url, api_process, api_log)
            frontend_env = env.copy()
            frontend_env.update(
                P10_TEST_ONLY="1",
                NEXT_PUBLIC_API_URL=api_url,
                NEXT_PUBLIC_WS_URL=api_url.replace("http://", "ws://"),
                P10_API_BASE_URL=api_url,
                P10_FRONTEND_PORT=str(frontend_port),
                P10_RESULT_PATH=str(artifact_dir / "browser_job.json"),
                P10_PLAYWRIGHT_ARTIFACT_DIR=str(artifact_dir / "playwright_traces"),
                P10_USERNAME=synthetic["admin_email"],
                P10_PASSWORD=synthetic["admin_password"],
                P10_SYNTHETIC_SECTIONS_JSON=json.dumps(synthetic["section_names"]),
                P10_EXPECTED_COMPONENT_COUNT=str(len(synthetic["expected_components"])),
                P10_EXPECTED_PERIODS=str(synthetic["expected_periods"]),
                P10_EXPECTED_SOURCE_SHA256=synthetic["source_sha256"],
                P10_EXPECTED_PERIODS_BY_COMPONENT_JSON=json.dumps(synthetic["expected_periods_by_component"]),
                P10_TERMINAL_TIMEOUT_MS="900000",
                P10_KEEP_RUNTIME=os.getenv("P10_KEEP_RUNTIME", "0"),
            )
            npm_cmd = shutil.which("npm.cmd")
            if not npm_cmd:
                raise RuntimeError("npm.cmd is not available on PATH; install Node.js for the isolated browser run")
            if frontend_env["P10_KEEP_RUNTIME"] == "1":
                frontend_log_handle = (artifact_dir / "isolated_frontend.log").open("w", encoding="utf-8")
                frontend_process = subprocess.Popen(
                    [npm_cmd, "run", "dev", "--", "--hostname", "127.0.0.1", "--port", str(frontend_port)],
                    cwd=FRONTEND, env=frontend_env, stdout=frontend_log_handle,
                    stderr=subprocess.STDOUT,
                )
                frontend_url = f"http://127.0.0.1:{frontend_port}"
                frontend_ready_by = time.monotonic() + 120
                while time.monotonic() < frontend_ready_by:
                    if frontend_process.poll() is not None:
                        raise RuntimeError(f"isolated frontend exited early; inspect {artifact_dir / 'isolated_frontend.log'}")
                    try:
                        with urllib.request.urlopen(frontend_url, timeout=2) as response:
                            if response.status == 200:
                                break
                    except (OSError, urllib.error.URLError):
                        time.sleep(0.5)
                else:
                    raise RuntimeError(f"isolated frontend did not become ready; inspect {artifact_dir / 'isolated_frontend.log'}")
            _run_checked(
                [npm_cmd, "run", "test:e2e", "--", "--config=playwright.real-api.config.ts"],
                cwd=FRONTEND, env=frontend_env, log_path=playwright_log,
            )
            persisted = asyncio.run(_verify_job_persisted(
                admin_url, synthetic["tenant_id"], artifact_dir / "browser_job.json",
            ))
            summary = {
                "status": "PASS",
                "scope": "authenticated browser -> isolated FastAPI -> Celery worker -> disposable PostgreSQL job readback",
                "generation_status": "draft committed (1618 periods roomless, 44 sections)",
                "synthetic": {
                    "tenant_id": synthetic["tenant_id"],
                    "year_id": synthetic["year_id"],
                    "section_count": len(synthetic["section_names"]),
                    "source": synthetic["source"],
                },
                "database_job": persisted,
                "api_origin": api_url,
                "frontend_port": frontend_port,
                "artifacts": {
                    "playwright_log": str(playwright_log.relative_to(ROOT)),
                    "browser_job": str((artifact_dir / "browser_job.json").relative_to(ROOT)),
                    "isolated_api_log": str(api_log.relative_to(ROOT)),
                    "isolated_worker_log": str(worker_log_path.relative_to(ROOT)),
                },
            }
            summary_bytes = json.dumps(summary, indent=2).encode("utf-8")
            (artifact_dir / "summary.json").write_bytes(summary_bytes)
            (log_dir / "summary.json").write_bytes(summary_bytes)
            if (artifact_dir / "browser_job.json").exists():
                shutil.copy2(artifact_dir / "browser_job.json", log_dir / "browser_job.json")
            if playwright_log.exists():
                shutil.copy2(playwright_log, log_dir / "playwright.log")
            if frontend_log_handle is not None:
                runtime_manifest = artifact_dir / "runtime.private.json"
                runtime_manifest.write_text(json.dumps({
                    "api_url": api_url,
                    "frontend_url": f"http://127.0.0.1:{frontend_port}",
                    "tenant_id": synthetic["tenant_id"],
                    "username": synthetic["admin_email"],
                    "password": synthetic["admin_password"],
                    "release_file": str(artifact_dir / "release-runtime"),
                    "source": synthetic["source"],
                }, indent=2), encoding="utf-8")
                print(json.dumps({"runtime_ready": True, "runtime_manifest": str(runtime_manifest)}))
                while not (artifact_dir / "release-runtime").exists():
                    if api_process.poll() is not None or worker_process.poll() is not None or frontend_process.poll() is not None:
                        raise RuntimeError("isolated runtime process exited before dynamic scans completed")
                    time.sleep(1)
            if api_log.exists():
                shutil.copy2(api_log, log_dir / "isolated_api.log")
            if worker_log_path.exists():
                shutil.copy2(worker_log_path, log_dir / "isolated_worker.log")

            print(json.dumps(summary, indent=2))
            return 0
        finally:
            if api_process is not None and api_process.poll() is None:
                api_process.terminate()
                try:
                    api_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    api_process.kill()
                    api_process.wait(timeout=5)
            if api_log_handle is not None:
                api_log_handle.close()

            if frontend_process is not None and frontend_process.poll() is None:
                frontend_process.terminate()
                try:
                    frontend_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    frontend_process.kill()
                    frontend_process.wait(timeout=5)
            if frontend_log_handle is not None:
                frontend_log_handle.close()

            if worker_process is not None and worker_process.poll() is None:
                worker_process.terminate()
                try:
                    worker_process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    worker_process.kill()
                    worker_process.wait(timeout=5)
            if worker_log_handle is not None:
                worker_log_handle.close()


if __name__ == "__main__":
    raise SystemExit(main())
