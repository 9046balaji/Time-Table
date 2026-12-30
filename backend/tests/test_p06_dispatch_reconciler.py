"""Unit tests for the opt-in tenant-safe dispatch reconciler process."""
import asyncio
from contextlib import asynccontextmanager

import pytest

from backend.tasks import dispatch_reconciler as reconciler


_DEFAULT_IDENTITY = object()


def test_dispatch_reconciler_is_disabled_without_explicit_deployment_flag():
    config = reconciler.load_config(environ={})
    assert config.enabled is False
    assert config.database_url is None


@pytest.mark.parametrize("value", ["tru", "enabled", "2", "falsehood"])
def test_dispatch_reconciler_rejects_malformed_enabled_flag(value):
    with pytest.raises(ValueError, match="must be a boolean value"):
        reconciler.load_config(environ={"TIMETABLE_DISPATCH_RECONCILER_ENABLED": value})


@pytest.mark.parametrize("value", ["0", "false", "no", "off", "  "])
def test_dispatch_reconciler_accepts_explicit_false_enabled_flag(value):
    assert reconciler.load_config(
        environ={"TIMETABLE_DISPATCH_RECONCILER_ENABLED": value}
    ).enabled is False


def test_enabled_reconciler_requires_dedicated_database_url():
    config = reconciler.load_config(environ={"TIMETABLE_DISPATCH_RECONCILER_ENABLED": "true"})
    assert config.enabled is True
    assert config.database_url is None


@pytest.mark.asyncio
async def test_enabled_reconciler_without_database_url_fails_before_pool_creation():
    config = reconciler.load_config(environ={"TIMETABLE_DISPATCH_RECONCILER_ENABLED": "true"})
    pool_factory_called: bool = False

    async def pool_factory(_dsn):
        nonlocal pool_factory_called
        pool_factory_called = True
        raise AssertionError("A missing URL must be rejected before creating a pool")

    with pytest.raises(RuntimeError, match="dedicated database URL is missing"):
        await reconciler.run_forever(
            config,
            stop_event=asyncio.Event(),
            pool_factory=pool_factory,
            broker_url="redis://localhost:6379/0",
        )
    assert not pool_factory_called


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "identity",
    [
        {"rolcanlogin": True, "rolsuper": False, "rolbypassrls": False, "dispatcher_member": True},
        {"rolcanlogin": False, "rolsuper": False, "rolbypassrls": False, "dispatcher_member": True},
        {"rolcanlogin": True, "rolsuper": True, "rolbypassrls": False, "dispatcher_member": True},
        {"rolcanlogin": True, "rolsuper": False, "rolbypassrls": True, "dispatcher_member": True},
        {"rolcanlogin": True, "rolsuper": False, "rolbypassrls": False, "dispatcher_member": False},
        None,
    ],
)
async def test_reconciler_requires_dedicated_non_privileged_dispatcher_login(identity):
    pool = _FakePool(asyncio.Event(), asyncio.get_running_loop(), identity=identity)
    if identity and identity["rolcanlogin"] and not identity["rolsuper"] \
            and not identity["rolbypassrls"] and identity["dispatcher_member"]:
        await reconciler.validate_dispatcher_login(pool)
    else:
        with pytest.raises(RuntimeError, match="non-superuser, non-BYPASSRLS LOGIN"):
            await reconciler.validate_dispatcher_login(pool)


@pytest.mark.parametrize(
    "raw_url",
    [
        "postgresql://dispatcher:secret@db/timetable",
        "postgresql+asyncpg://dispatcher:secret@db/timetable",
        "postgres+asyncpg://dispatcher:secret@db/timetable",
    ],
)
def test_reconciler_accepts_postgres_dsn_forms_without_logging_secrets(raw_url):
    assert reconciler._asyncpg_dsn(raw_url).startswith("postgresql://")


def test_reconciler_rejects_non_postgres_dsn():
    with pytest.raises(ValueError, match="requires a PostgreSQL URL"):
        reconciler._asyncpg_dsn("sqlite:///unsafe.db")


@pytest.mark.asyncio
async def test_reconciler_shutdown_closes_pool_and_stays_configured_off_by_default():
    config = reconciler.ReconcilerConfig(
        enabled=True,
        database_url="postgresql://dispatch@localhost/timetable",
        interval_seconds=10,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    pool = _FakePool(stop, loop)
    sent = []

    async def pool_factory(_dsn):
        return pool

    def publisher(institution_id, job_id, broker_url):
        sent.append((institution_id, job_id, broker_url))
        loop.call_soon_threadsafe(stop.set)

    await reconciler.run_forever(
        config,
        stop_event=stop,
        pool_factory=pool_factory,
        publisher=publisher,
        broker_url="redis://localhost:6379/0",
    )

    assert sent == [(7, "job-7", "redis://localhost:6379/0")]
    assert pool.closed is True


@pytest.mark.asyncio
async def test_dispatch_batch_recovers_publish_ack_loss_with_same_logical_job(monkeypatch):
    """An accepted broker publish with a lost ACK is retried idempotently."""
    claim_attempts = iter((1, 2))
    finalized = []
    accepted_by_broker = []
    publish_calls = []

    async def claim_due(_connection, *, limit, lease_seconds):
        assert limit == 5
        assert lease_seconds == 30
        attempt = next(claim_attempts)
        return [{"institution_id": 7, "job_id": "stable-job-id", "dispatch_attempts": attempt}]

    async def finish_dispatch(_connection, *, institution_id, job_id, attempt, error_code):
        finalized.append((institution_id, job_id, attempt, error_code))
        return True

    def publisher(institution_id, job_id, broker_url):
        publish_calls.append((institution_id, job_id, broker_url))
        if len(publish_calls) == 1:
            # Broker accepted the task, but the producer timed out waiting for
            # its ACK. The reconciler can only record uncertainty and retry.
            accepted_by_broker.append(job_id)
            raise TimeoutError("simulated ACK loss")
        accepted_by_broker.append(job_id)

    monkeypatch.setattr(reconciler, "claim_due", claim_due)
    monkeypatch.setattr(reconciler, "finish_dispatch", finish_dispatch)
    pool = _FakePool(asyncio.Event(), asyncio.get_running_loop())

    first = await reconciler.dispatch_batch(
        pool, batch_size=5, lease_seconds=30, broker_url="redis://broker/0", publisher=publisher,
    )
    second = await reconciler.dispatch_batch(
        pool, batch_size=5, lease_seconds=30, broker_url="redis://broker/0", publisher=publisher,
    )

    assert first == {"claimed": 1, "sent": 0, "failed": 1, "stale": 0}
    assert second == {"claimed": 1, "sent": 1, "failed": 0, "stale": 0}
    assert accepted_by_broker == ["stable-job-id", "stable-job-id"]
    assert publish_calls == [
        (7, "stable-job-id", "redis://broker/0"),
        (7, "stable-job-id", "redis://broker/0"),
    ]
    assert finalized == [
        (7, "stable-job-id", 1, "BROKER_ERROR"),
        (7, "stable-job-id", 2, None),
    ]


def test_celery_publish_uses_logical_job_id_as_task_id(monkeypatch):
    """Broker retries retain the same Celery task ID for consumer dedupe."""
    from backend.tasks.solve_job_tasks import execute_durable_solve_job

    sent = []

    class _Publisher:
        def __init__(self, *_args, **_kwargs):
            pass

        def send_task(self, name, **kwargs):
            sent.append((name, kwargs))

    class _Connection:
        def __init__(self, _url):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    import celery
    import kombu

    monkeypatch.setattr(celery, "Celery", _Publisher)
    monkeypatch.setattr(kombu, "Connection", _Connection)

    reconciler.publish_dispatch(7, "stable-job-id", "redis://broker/0")

    assert len(sent) == 1
    assert sent[0][0] == execute_durable_solve_job.name
    assert sent[0][1]["kwargs"] == {"institution_id": 7, "job_id": "stable-job-id"}
    assert sent[0][1]["task_id"] == "stable-job-id"
    assert sent[0][1]["ignore_result"] is True
    assert sent[0][1]["retry"] is False


class _FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False


class _FakeConnection:
    def __init__(self, identity=_DEFAULT_IDENTITY):
        self.calls = []
        self.identity = {
            "rolcanlogin": True,
            "rolsuper": False,
            "rolbypassrls": False,
            "dispatcher_member": True,
        } if identity is _DEFAULT_IDENTITY else identity

    def transaction(self):
        return _FakeTransaction()

    async def execute(self, query):
        self.calls.append(("execute", query))

    async def fetchrow(self, query, *args):
        self.calls.append(("fetchrow", query, args))
        if "pg_has_role" in query:
            return self.identity
        raise AssertionError("Unexpected reconciler identity query")

    async def fetch(self, query, *args):
        self.calls.append(("fetch", query, args))
        if "claim_due_solve_dispatches" in query:
            return [{"institution_id": 7, "job_id": "job-7", "dispatch_attempts": 1}]
        if "finish_solve_dispatch" in query:
            return [{"finalized": True}]
        raise AssertionError("Unexpected reconciler SQL")


class _FakeAcquire:
    def __init__(self, connection):
        self.connection = connection

    async def __aenter__(self):
        return self.connection

    async def __aexit__(self, *_args):
        return False


class _FakePool:
    def __init__(self, stop, loop, identity=_DEFAULT_IDENTITY):
        self.connection = _FakeConnection(identity)
        self.closed = False
        self.stop = stop
        self.loop = loop

    def acquire(self):
        return _FakeAcquire(self.connection)

    async def close(self):
        self.closed = True
