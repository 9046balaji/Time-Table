"""Opt-in process for autonomously publishing durable solve dispatch intents.

This module is intentionally not imported by the API or normal Celery worker.
Run it only as a separately configured deployment process with a dedicated
database login that is a member of the no-login ``timetable_dispatcher`` role.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import os
import signal
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ReconcilerConfig:
    enabled: bool
    database_url: str | None
    interval_seconds: float = 2.0
    batch_size: int = 25
    lease_seconds: int = 30


def _strict_bool(value: str | None) -> bool:
    normalized = (value or "").strip().lower()
    if not normalized:
        return False
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError("TIMETABLE_DISPATCH_RECONCILER_ENABLED must be a boolean value")


def load_config(environ: dict[str, str] | None = None) -> ReconcilerConfig:
    env = os.environ if environ is None else environ
    enabled = _strict_bool(env.get("TIMETABLE_DISPATCH_RECONCILER_ENABLED"))
    raw_interval = env.get("TIMETABLE_DISPATCH_RECONCILER_INTERVAL_SECONDS", "2")
    raw_batch = env.get("TIMETABLE_DISPATCH_RECONCILER_BATCH_SIZE", "25")
    raw_lease = env.get("TIMETABLE_DISPATCH_RECONCILER_LEASE_SECONDS", "30")
    try:
        interval = float(raw_interval)
        batch_size = int(raw_batch)
        lease_seconds = int(raw_lease)
    except (TypeError, ValueError) as exc:
        raise ValueError("Dispatch reconciler timing/batch settings are invalid") from exc
    if not 0.25 <= interval <= 60:
        raise ValueError("Dispatch reconciler interval must be between 0.25 and 60 seconds")
    if not 1 <= batch_size <= 100:
        raise ValueError("Dispatch reconciler batch size must be between 1 and 100")
    if not 5 <= lease_seconds <= 300:
        raise ValueError("Dispatch reconciler lease must be between 5 and 300 seconds")
    return ReconcilerConfig(
        enabled=enabled,
        database_url=(env.get("TIMETABLE_DISPATCH_RECONCILER_DATABASE_URL") or "").strip() or None,
        interval_seconds=interval,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
    )


def _asyncpg_dsn(database_url: str) -> str:
    """Accept standard PostgreSQL URLs and SQLAlchemy's asyncpg URL form."""
    if database_url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + database_url.removeprefix("postgresql+asyncpg://")
    if database_url.startswith("postgres+asyncpg://"):
        return "postgresql://" + database_url.removeprefix("postgres+asyncpg://")
    if not database_url.startswith(("postgresql://", "postgres://")):
        raise ValueError("Dispatch reconciler requires a PostgreSQL URL")
    return database_url


async def _call_as_dispatcher(connection: Any, query: str, *args: Any) -> Any:
    """Use the no-login role only inside this single transaction."""
    async with connection.transaction():
        await connection.execute("SET LOCAL ROLE timetable_dispatcher")
        return await connection.fetch(query, *args)


async def validate_dispatcher_login(pool: Any) -> None:
    """Require a dedicated, non-privileged login that can assume the dispatcher role.

    A PostgreSQL superuser can SET ROLE to any role, so merely checking that
    `SET LOCAL ROLE timetable_dispatcher` works would not prove least privilege.
    This check uses `session_user` (the configured login), not the role selected
    inside a transaction, and intentionally emits no connection identity data.
    """
    async with pool.acquire() as connection:
        identity = await connection.fetchrow(
            """
            SELECT login.rolcanlogin, login.rolsuper, login.rolbypassrls,
                   CASE WHEN dispatcher.oid IS NULL THEN false
                        ELSE pg_catalog.pg_has_role(login.oid, dispatcher.oid, 'MEMBER')
                   END AS dispatcher_member
              FROM pg_catalog.pg_roles AS login
              LEFT JOIN pg_catalog.pg_roles AS dispatcher
                ON dispatcher.rolname = 'timetable_dispatcher'
             WHERE login.rolname = session_user
            """
        )
    if (not identity or not identity["rolcanlogin"] or identity["rolsuper"]
            or identity["rolbypassrls"] or not identity["dispatcher_member"]):
        raise RuntimeError(
            "Dispatch reconciler login must be a non-superuser, non-BYPASSRLS LOGIN "
            "that is a member of timetable_dispatcher"
        )


async def claim_due(connection: Any, *, limit: int, lease_seconds: int) -> list[dict[str, Any]]:
    records = await _call_as_dispatcher(
        connection,
        "SELECT institution_id, job_id, dispatch_attempts "
        "FROM public.claim_due_solve_dispatches($1, $2)",
        limit,
        lease_seconds,
    )
    return [dict(record) for record in records]


async def finish_dispatch(
    connection: Any,
    *,
    institution_id: int,
    job_id: str,
    attempt: int,
    error_code: str | None,
) -> bool:
    records = await _call_as_dispatcher(
        connection,
        "SELECT public.finish_solve_dispatch($1, $2, $3, $4) AS finalized",
        institution_id,
        job_id,
        attempt,
        error_code,
    )
    return bool(records and records[0]["finalized"])


def publish_dispatch(institution_id: int, job_id: str, broker_url: str) -> None:
    """Publish only tenant/job identifiers; never load a request snapshot."""
    import inspect
    from celery import Celery
    from backend.tasks.solve_job_tasks import execute_durable_solve_job
    from kombu import Connection

    publisher = Celery(
        "durable_solve_dispatch_reconciler",
        broker=broker_url,
        backend=None,
        set_as_current=False,
        fixups=[],
    )
    if getattr(publisher, "conf", None) is not None:
        publisher.conf.broker_transport_options = {
            "socket_timeout": 5.0,
            "socket_connect_timeout": 5.0,
        }
    conn_kwargs: dict[str, Any] = {}
    try:
        if "transport_options" in inspect.signature(Connection).parameters:
            conn_kwargs["transport_options"] = {
                "socket_timeout": 5.0,
                "socket_connect_timeout": 5.0,
            }
    except (TypeError, ValueError):
        pass
    with Connection(broker_url, **conn_kwargs) as broker_connection:
        publisher.send_task(
            execute_durable_solve_job.name,
            kwargs={"institution_id": institution_id, "job_id": job_id},
            task_id=job_id,
            ignore_result=True,
            retry=False,
            connection=broker_connection,
        )


async def dispatch_batch(
    pool: Any,
    *,
    batch_size: int,
    lease_seconds: int,
    broker_url: str,
    publisher: Callable[[int, str, str], None] = publish_dispatch,
) -> dict[str, int]:
    """Claim a bounded batch, publish each ID pair, and finalize with fences."""
    async with pool.acquire() as connection:
        claimed = await claim_due(connection, limit=batch_size, lease_seconds=lease_seconds)
    sent = failed = stale = 0
    for item in claimed:
        institution_id = int(item["institution_id"])
        job_id = str(item["job_id"])
        attempt = int(item["dispatch_attempts"])
        error_code = None
        try:
            await asyncio.wait_for(
                asyncio.to_thread(publisher, institution_id, job_id, broker_url),
                timeout=15.0,
            )
        except Exception as exc:
            # Never persist/log the exception message: broker errors can embed
            # connection strings. Persist only a fixed, non-sensitive code.
            logger.error("Solve dispatch publish failed (error_type=%s)", type(exc).__name__)
            error_code = "BROKER_ERROR"
        async with pool.acquire() as connection:
            finalized = await finish_dispatch(
                connection,
                institution_id=institution_id,
                job_id=job_id,
                attempt=attempt,
                error_code=error_code,
            )
        if not finalized:
            stale += 1
        elif error_code is None:
            sent += 1
        else:
            failed += 1
    return {"claimed": len(claimed), "sent": sent, "failed": failed, "stale": stale}


async def run_forever(
    config: ReconcilerConfig,
    *,
    stop_event: asyncio.Event,
    pool_factory: Callable[[str], Awaitable[Any]] | None = None,
    publisher: Callable[[int, str, str], None] = publish_dispatch,
    broker_url: str | None = None,
) -> None:
    if not config.enabled:
        logger.info("Solve dispatch reconciler is disabled")
        return
    if not config.database_url:
        raise RuntimeError("Reconciler is enabled but its dedicated database URL is missing")
    if not broker_url:
        from app.core.config import settings
        broker_url = settings.REDIS_URL
    if pool_factory is None:
        import asyncpg

        async def _default_pool(dsn: str) -> Any:
            return await asyncpg.create_pool(dsn, statement_cache_size=0)

        pool_factory = _default_pool
    pool = await pool_factory(_asyncpg_dsn(config.database_url))
    try:
        await validate_dispatcher_login(pool)
        while not stop_event.is_set():
            try:
                outcome = await dispatch_batch(
                    pool,
                    batch_size=config.batch_size,
                    lease_seconds=config.lease_seconds,
                    broker_url=broker_url,
                    publisher=publisher,
                )
                if outcome["claimed"]:
                    logger.info(
                        "Solve dispatch reconciliation completed (claimed=%d sent=%d failed=%d stale=%d)",
                        outcome["claimed"], outcome["sent"], outcome["failed"], outcome["stale"],
                    )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error("Solve dispatch reconciliation failed (error_type=%s)", type(exc).__name__)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=config.interval_seconds)
            except asyncio.TimeoutError:
                pass
    finally:
        await pool.close()


async def _main() -> None:
    config = load_config()
    if not config.enabled:
        logger.info("Solve dispatch reconciler is disabled; enable it only in a configured deployment")
        return
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            # Windows test/development hosts may not support asyncio signal handlers.
            pass
    await run_forever(config, stop_event=stop_event)


def main() -> None:
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    asyncio.run(_main())


if __name__ == "__main__":
    main()
