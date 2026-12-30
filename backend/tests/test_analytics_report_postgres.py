"""Migration and narrow RLS enumerator verification on routed disposable PostgreSQL only."""
import asyncio
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from app.core.config import settings

pytestmark = [pytest.mark.no_db, pytest.mark.asyncio, pytest.mark.skipif(
    not os.getenv("MASTER_TEST_POSTGRES_URL"), reason="Disposable PostgreSQL test URL not supplied"
)]


async def test_scheduled_report_migration_and_enumerator_work_under_application_role(monkeypatch):
    url = os.environ["MASTER_TEST_POSTGRES_URL"]
    parsed = make_url(url)
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), "Only routed disposable PostgreSQL is permitted"
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    config.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    monkeypatch.setattr(settings, "DATABASE_URL", url)
    # Verify the scheduled-report migration and its immediately chained what-if
    # migration; stop before unrelated later revisions.
    await asyncio.to_thread(command.upgrade, config, "20261129_whatif_run")

    admin = create_async_engine(url)
    try:
        async with admin.connect() as conn:
            metadata = (await conn.execute(text("""
                SELECT p.prosecdef, p.proconfig, pg_get_userbyid(p.proowner)
                FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = current_schema() AND p.proname = 'poll_due_analytics_report_tenants'
            """))).one()
            assert metadata.prosecdef is True
            assert any("row_security=off" in setting for setting in metadata.proconfig or [])
            assert "search_path=pg_catalog, public" in (metadata.proconfig or [])
            what_if_security = (await conn.execute(text("""
                SELECT c.relrowsecurity, c.relforcerowsecurity,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'SELECT') AS can_select,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'INSERT') AS can_insert,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'UPDATE') AS can_update,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'DELETE') AS can_delete,
                       has_table_privilege('timetable_app', 'public.what_if_scenario_evidence', 'TRUNCATE') AS can_truncate
                FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public' AND c.relname = 'what_if_scenario_evidence'
            """))).one()
            assert what_if_security.relrowsecurity and what_if_security.relforcerowsecurity
            assert what_if_security.can_select and what_if_security.can_insert
            assert not what_if_security.can_update and not what_if_security.can_delete and not what_if_security.can_truncate
            trigger_count = (await conn.execute(text("""
                SELECT count(*) FROM pg_trigger t
                JOIN pg_class c ON c.oid = t.tgrelid
                WHERE c.relname = 'what_if_scenario_evidence' AND NOT t.tgisinternal
                  AND t.tgname IN ('what_if_evidence_immutable', 'what_if_evidence_no_truncate')
            """))).scalar_one()
            assert trigger_count == 2
        restricted = create_async_engine(parsed.set(username="timetable_app"))
        try:
            async with restricted.connect() as conn:
                # The app may observe tenant identifiers only through this bounded
                # function; FORCE RLS remains enabled on both report tables.
                ids = (await conn.execute(text("SELECT institution_id FROM poll_due_analytics_report_tenants()"))).scalars().all()
                assert len(ids) <= 500
                states = (await conn.execute(text("""
                    SELECT relname, relrowsecurity, relforcerowsecurity
                    FROM pg_class WHERE relname IN ('analytics_report_schedules', 'analytics_report_deliveries')
                """))).all()
                assert len(states) == 2 and all(row.relrowsecurity and row.relforcerowsecurity for row in states)
        finally:
            await restricted.dispose()
    finally:
        await admin.dispose()


async def test_authenticated_scheduled_report_dispatches_once_with_complete_audit_on_disposable_worker(
    monkeypatch, tmp_path,
):
    """Exercise API authorization, routed Redis worker delivery, and persisted outcome.

    The worker receives a test-only sitecustomize shim that replaces the email
    adapter with an in-process fake. No external notification provider is used.
    """
    import asyncio
    import importlib
    import json
    import os
    import subprocess
    import sys
    import time
    import uuid
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    from urllib.parse import urlsplit

    from httpx import ASGITransport, AsyncClient
    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from celery import current_app as celery_current_app

    from app.core.auth import create_access_token
    from app.core.config import settings
    from main import app
    from test_p07_postgres_acceptance import _master_url

    raw_url, parsed = _master_url()
    redis_url = os.environ.get("REDIS_URL", "")
    redis_parts = urlsplit(redis_url)
    expected_redis_port = int(os.getenv("TIMETABLE_TEST_REDIS_PORT", "16379"))
    assert (redis_parts.scheme == "redis" and redis_parts.hostname in {"127.0.0.1", "localhost"}
            and redis_parts.port == expected_redis_port and redis_parts.path == "/0"), \
        "Scheduled report acceptance must use the routed disposable Redis database"
    assert (parsed.host in {"127.0.0.1", "localhost"}
            and parsed.port == int(os.getenv("TIMETABLE_TEST_POSTGRES_PORT", "15433"))
            and parsed.database == "master_test" and parsed.username == "codex"), \
        "Scheduled report acceptance must use the routed disposable master database"

    # The Celery modules may already have been imported during pytest
    # collection, before the routed disposable broker exists. Recreate the
    # worker task app with the isolated broker in its environment so Celery's
    # lazy configuration cannot restore the developer-machine default.
    monkeypatch.setenv("REDIS_URL", redis_url)
    monkeypatch.setenv("CELERY_BROKER_URL", redis_url)
    monkeypatch.setenv("CELERY_RESULT_BACKEND", redis_url)
    import backend.tasks.celery_app as celery_app_module
    celery_app_module = importlib.reload(celery_app_module)
    import backend.tasks.analytics_report_tasks as report_tasks_module
    report_tasks_module = importlib.reload(report_tasks_module)
    celery_app = celery_app_module.celery_app
    _poll_due = report_tasks_module._poll_due
    dispatch_scheduled_analytics_report = report_tasks_module.dispatch_scheduled_analytics_report

    from redis.asyncio import Redis

    redis_probe = Redis.from_url(redis_url, decode_responses=True)
    await redis_probe.ping()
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
    task_app = dispatch_scheduled_analytics_report.app
    # Finalize before overriding transport settings: Celery can otherwise
    # finalize lazily on the first publish and restore environment defaults.
    task_app.finalize()
    previous_current_app = celery_current_app._get_current_object()
    configured_apps = {id(app): app for app in (
        celery_app, task_app, previous_current_app,
    )}.values()
    previous_broker_settings = {
        id(app): (app, {key: app.conf.get(key) for key in (
            "broker_url", "broker_read_url", "broker_write_url", "result_backend",
        )})
        for app in configured_apps
    }
    for celery_instance in configured_apps:
        celery_instance.conf.update(
            broker_url=redis_url,
            broker_read_url=redis_url,
            broker_write_url=redis_url,
            result_backend=redis_url,
        )
    task_routes = dict(task_app.conf.task_routes or {})
    task_routes[dispatch_scheduled_analytics_report.name] = {"queue": "notifications"}
    task_app.conf.update(task_routes=task_routes)
    # The FastAPI import can install a second Celery app as current_app. Bind the
    # actual task app so any task publication in this process uses the routed broker.
    task_app.set_current()

    prefix = f"ar-{uuid.uuid4().hex[:8]}"
    email_a, email_b = f"{prefix}-admin-a@synthetic.test", f"{prefix}-admin-b@synthetic.test"
    worker = None
    worker_log_handle = None
    worker_log_path = tmp_path / "scheduled-report-worker.log"
    fake_calls_path = tmp_path / "fake-provider-calls.json"
    worker_tmp = tmp_path / "worker_python"
    worker_tmp.mkdir()
    (worker_tmp / "sitecustomize.py").write_text(
        "import json, os\n"
        "from pathlib import Path\n"
        "from app.services.notifications.omnichannel_dispatcher import OmnichannelDispatcher\n"
        "from app.services import analytics_report_schedule\n"
        "async def _fake_dispatch(cls, targets):\n"
        "    marker = Path(os.environ['TIMETABLE_REPORT_FAKE_CALLS'])\n"
        "    calls = json.loads(marker.read_text(encoding='utf-8')) if marker.exists() else []\n"
        "    calls.append({'targets': len(targets), 'channels': [target.channel for target in targets],\n"
        "                  'bodies': [target.message_body for target in targets]})\n"
        "    marker.write_text(json.dumps(calls), encoding='utf-8')\n"
        "    return [{'status': 'delivered', 'channel': 'EMAIL', 'sendgrid_message_id': 'fake-test-receipt'}\n"
        "            for _ in targets]\n"
        "async def _fake_dispatch_targets(dispatcher, targets, provider_key):\n"
        "    return await _fake_dispatch(dispatcher, targets)\n"
        "OmnichannelDispatcher.dispatch_all = classmethod(_fake_dispatch)\n"
        "analytics_report_schedule.dispatch_report_targets = _fake_dispatch_targets\n",
        encoding="utf-8",
    )
    fake_calls_path.write_text("[]", encoding="utf-8")

    worker_env = os.environ.copy()
    worker_env.update(
        DATABASE_URL=restricted_url.render_as_string(hide_password=False),
        REDIS_URL=redis_url,
        CELERY_BROKER_URL=redis_url,
        CELERY_RESULT_BACKEND=redis_url,
        PYTHONPATH=os.pathsep.join(str(path) for path in (
            worker_tmp, Path(__file__).resolve().parents[2], Path(__file__).resolve().parents[1],
        ) if str(path)),
        TIMETABLE_REPORT_FAKE_CALLS=str(fake_calls_path),
    )
    # Make it impossible for a broken test shim to fall through to real email.
    worker_env.pop("SENDGRID_API_KEY", None)
    worker_env.pop("NOTIFICATION_FROM_EMAIL", None)

    def worker_log_text() -> str:
        if worker_log_handle:
            worker_log_handle.flush()
        return worker_log_path.read_text(encoding="utf-8", errors="replace") if worker_log_path.exists() else ""

    try:
        async with admin.begin() as conn:
            # The cloned test fixture may have serials behind explicitly seeded IDs.
            # Advance only the disposable DB's sequences before inserting our rows.
            for table in ("institutions", "academic_years", "timetable_versions", "users"):
                await conn.execute(text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                    f"GREATEST(COALESCE((SELECT max(id) FROM {table}), 0), 1), true)"
                ))
            tenant_ids = []
            version_ids = []
            user_ids = []
            for index, email in enumerate((email_a, email_b)):
                tenant = (await conn.execute(text("""
                    INSERT INTO institutions
                        (name,short_name,working_days,daily_periods,period_duration_minutes,morning_start,
                         is_active,created_at,updated_at)
                    VALUES (:name,:short,'[\"MON\",\"TUE\",\"WED\",\"THU\",\"FRI\"]'::jsonb,
                            8,50,'08:00',true,now(),now()) RETURNING id
                """), {"name": f"Analytics report {prefix} {index}", "short": f"{prefix}-{index}"})).scalar_one()
                year = (await conn.execute(text("""
                    INSERT INTO academic_years (institution_id,year,semester,is_current,created_at,updated_at)
                    VALUES (:tenant,2099,1,true,now(),now()) RETURNING id
                """), {"tenant": tenant})).scalar_one()
                version = (await conn.execute(text("""
                    INSERT INTO timetable_versions
                        (institution_id,academic_year_id,version_label,is_current,source,notes,created_at,updated_at)
                    VALUES (:tenant,:year,:label,true,'MANUAL','synthetic analytics report acceptance',now(),now())
                    RETURNING id
                """), {"tenant": tenant, "year": year, "label": f"{prefix}-{index}"})).scalar_one()
                user = (await conn.execute(text("""
                    INSERT INTO users (institution_id,email,password_hash,role,is_active,created_at,updated_at)
                    VALUES (:tenant,:email,'synthetic-no-password','ADMIN',true,now(),now()) RETURNING id
                """), {"tenant": tenant, "email": email})).scalar_one()
                tenant_ids.append(int(tenant))
                version_ids.append(int(version))
                user_ids.append(int(user))

            now = datetime.now(timezone.utc)
            audit_run_key = str(uuid.uuid4())
            await conn.execute(text("""
                INSERT INTO analytics_audit_runs
                    (institution_id,timetable_version_id,audit_run_key,status,checker_name,checker_version,
                     policy_sha256,source_sha256,evidence_sha256,rule_coverage,summary,started_at,completed_at,
                     created_at,updated_at)
                VALUES (:tenant,:version,:audit_key,'complete','ConflictChecker','scheduled-report-test',
                        :policy_hash,:source_hash,:evidence_hash,CAST(:coverage AS jsonb),CAST(:summary AS jsonb),
                        :started,:completed,now(),now())
            """), {
                "tenant": tenant_ids[0], "version": version_ids[0], "audit_key": audit_run_key,
                "policy_hash": "a" * 64, "source_hash": "b" * 64, "evidence_hash": "c" * 64,
                "coverage": json.dumps({"required": ["HC-01"], "evaluated": ["HC-01"], "complete": True}),
                "summary": json.dumps({"entry_count": 0, "hard_violations": 0, "room_clashes": 0,
                                        "faculty_clashes": 0, "validator_status": "PASS", "zero_clash_gate": True}),
                "started": now - timedelta(seconds=1), "completed": now,
            })
        await admin.dispose()

        token_a = create_access_token({"sub": email_a, "institution_id": tenant_ids[0], "role": "ADMIN"})
        headers_a = {"Authorization": f"Bearer {token_a}"}
        token_b = create_access_token({"sub": email_b, "institution_id": tenant_ids[1], "role": "ADMIN"})
        headers_b = {"Authorization": f"Bearer {token_b}"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://analytics-report-test") as client:
            recipients = await client.get("/api/v1/analytics/reports/recipients", headers=headers_a)
            assert recipients.status_code == 200, recipients.text
            assert [row["id"] for row in recipients.json()] == [user_ids[0]]
            foreign = await client.post("/api/v1/analytics/reports/schedules", headers=headers_a, json={
                "follow_current_version": True, "version_id": None, "frequency": "weekly",
                "day_of_week": 0, "day_of_month": None, "local_time": "09:00:00", "timezone": "UTC",
                "recipient_user_ids": [user_ids[1]], "consent_confirmed": True,
            })
            assert foreign.status_code == 422, foreign.text

            created = await client.post("/api/v1/analytics/reports/schedules", headers=headers_a, json={
                "follow_current_version": True, "version_id": None, "frequency": "weekly",
                "day_of_week": 0, "day_of_month": None, "local_time": "09:00:00", "timezone": "UTC",
                "recipient_user_ids": [user_ids[0]], "consent_confirmed": True,
            })
            assert created.status_code == 201, created.text
            schedule = created.json()
            assert schedule["status"] == "PAUSED"
            assert "institution_id" not in schedule  # tenant scope is not exposed
            activated = await client.patch(
                f"/api/v1/analytics/reports/schedules/{schedule['id']}", headers=headers_a,
                json={"status": "ACTIVE"},
            )
            assert activated.status_code == 200, activated.text
            foreign_list = await client.get("/api/v1/analytics/reports/schedules", headers=headers_b)
            assert foreign_list.status_code == 200 and foreign_list.json() == []

            async with admin.begin() as conn:
                await conn.execute(text("UPDATE analytics_report_schedules SET next_run_at=:due WHERE id=:id AND institution_id=:tenant"), {
                    "due": datetime.now(timezone.utc) - timedelta(minutes=1),
                    "id": schedule["id"], "tenant": tenant_ids[0],
                })

            repo_root = Path(__file__).resolve().parents[2]
            worker_log_handle = worker_log_path.open("w", encoding="utf-8")
            worker = subprocess.Popen(
                [sys.executable, "-m", "celery", "-A", "backend.tasks.celery_app:celery_app",
                 "worker", "--pool=solo", "--concurrency=1", "--loglevel=INFO",
                 f"--hostname=analytics-report-{uuid.uuid4().hex[:8]}@%h",
                 "--without-gossip", "--without-mingle", "--without-heartbeat", "-Q", "notifications"],
                cwd=repo_root, env=worker_env, stdout=worker_log_handle, stderr=subprocess.STDOUT,
            )
            ready_deadline = time.monotonic() + 30
            while time.monotonic() < ready_deadline:
                if worker.poll() is not None:
                    raise AssertionError(f"Disposable scheduled-report worker exited before readiness:\n{worker_log_text()}")
                if "ready." in worker_log_text().lower():
                    break
                await asyncio.sleep(0.1)
            else:
                raise AssertionError(f"Disposable scheduled-report worker did not become ready:\n{worker_log_text()}")

            # Configure the exact app bound to this task immediately before
            # publication. Other app imports (notably FastAPI startup) may
            # install their own Celery app as current_app after test setup.
            task_app.conf.update(
                broker_url=redis_url,
                broker_read_url=redis_url,
                broker_write_url=redis_url,
                result_backend=redis_url,
            )
            task_app.conf.update(task_routes=task_routes)
            task_app.set_current()
            assert dispatch_scheduled_analytics_report.app is task_app
            assert celery_current_app._get_current_object() is task_app
            assert task_app.conf.broker_url == redis_url, (
                f"Task app broker was reset before publication: {task_app.conf.broker_url!r}"
            )
            polled = await _poll_due()
            assert polled["created"] == 1, polled
            route = task_app.amqp.router.route(
                {}, dispatch_scheduled_analytics_report.name, args=(tenant_ids[0], 1),
            )
            route_queue = getattr(route.get("queue"), "name", None)
            queue_depths = {}
            import inspect
            from typing import Awaitable, cast

            for key in await redis_probe.keys("*"):
                if await redis_probe.type(key) == "list":
                    raw_len = redis_probe.llen(key)
                    queue_depths[key] = await cast(Awaitable[int], raw_len) if inspect.isawaitable(raw_len) else raw_len
            assert task_app.conf.broker_url == redis_url and route_queue == "notifications", (
                f"Publisher broker/route mismatch: broker={task_app.conf.broker_url!r}, "
                f"route={route_queue!r}, redis_queue_depths={queue_depths!r}"
            )

            deadline = time.monotonic() + 30
            rows = None
            while time.monotonic() < deadline:
                response = await client.get("/api/v1/analytics/reports/schedules", headers=headers_a)
                assert response.status_code == 200, response.text
                rows = response.json()
                if rows and rows[0]["deliveries"] and rows[0]["deliveries"][0]["status"] in {"SENT", "FAILED", "SKIPPED", "PARTIAL"}:
                    break
                await asyncio.sleep(0.2)
            assert rows and rows[0]["deliveries"], f"No worker delivery persisted; logs:\n{worker_log_text()}"
            delivery = rows[0]["deliveries"][0]
            assert delivery["status"] == "SENT", (
                f"Delivery did not succeed via fake provider: {delivery}; "
                f"broker={task_app.conf.broker_url!r}, route={route_queue!r}, "
                f"redis_queue_depths={queue_depths!r}; logs:\n{worker_log_text()}"
            )
            assert delivery["delivered_count"] == 1 and delivery["failed_count"] == 0
            assert delivery["failure_code"] is None
            assert delivery["payload_sha256"]

            delivery_id = delivery["id"]
            duplicate_ids = [dispatch_scheduled_analytics_report.delay(tenant_ids[0], delivery_id).id for _ in range(2)]
            task_received_deadline = time.monotonic() + 15
            while time.monotonic() < task_received_deadline:
                received = worker_log_text().lower().count("task analytics_reports.dispatch_delivery[")
                if received >= 3:
                    break
                await asyncio.sleep(0.2)
            assert worker_log_text().lower().count("task analytics_reports.dispatch_delivery[") >= 3, \
                f"Worker did not consume duplicate delivery tasks {duplicate_ids}:\n{worker_log_text()}"
            assert len(json.loads(fake_calls_path.read_text(encoding="utf-8"))) == 1, \
                "Duplicate Celery delivery tasks must not invoke the provider twice"

            async with admin.connect() as conn:
                persisted = (await conn.execute(text("""
                    SELECT d.status,d.delivered_count,d.failed_count,d.payload_sha256,
                           n.delivered_count AS notification_delivered,
                           n.failed_count AS notification_failed,
                           r.status AS recipient_status
                    FROM analytics_report_deliveries d
                    JOIN notification_dispatches n ON n.id=d.notification_dispatch_id
                    JOIN notification_recipients r ON r.dispatch_id=n.id
                    WHERE d.id=:delivery AND d.institution_id=:tenant
                """), {"delivery": delivery_id, "tenant": tenant_ids[0]})).one()
            assert persisted.status == "SENT" and persisted.delivered_count == 1 and persisted.failed_count == 0
            assert persisted.notification_delivered == 1 and persisted.notification_failed == 0
            assert persisted.recipient_status == "DELIVERED"
            calls = json.loads(fake_calls_path.read_text(encoding="utf-8"))
            assert calls[0]["targets"] == 1 and calls[0]["channels"] == ["EMAIL"]
            body = calls[0]["bodies"][0]
            assert audit_run_key in body and "evidence_sha256" in body and email_b not in body
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=10)
        if worker_log_handle:
            worker_log_handle.close()
        for celery_instance, config_values in previous_broker_settings.values():
            celery_instance.conf.update(**config_values)
        previous_current_app.set_current()
        await admin.dispose()
        await restricted.dispose()
        await redis_probe.aclose()
