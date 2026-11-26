"""Event-loop lifecycle helpers for synchronous Celery task entry points.

Celery invokes these functions repeatedly in a worker process.  Each
``asyncio.run`` closes its event loop, so async database and Redis pools must be
disposed on that loop before returning; otherwise their pooled Futures may be
reused by the next invocation's loop.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")
logger = logging.getLogger(__name__)


async def _dispose_loop_bound_resources() -> None:
    """Close the active SQLAlchemy and Redis resources inside their owning loop."""
    try:
        import app.core.database as database
        from sqlalchemy.pool import StaticPool

        engines = []
        maker = getattr(database, "_CURRENT_SESSION_MAKER", None)
        maker_engine = getattr(maker, "kw", {}).get("bind") if maker is not None else None
        for engine in (maker_engine, getattr(database, "engine", None)):
            if engine is not None and all(engine is not seen for seen in engines):
                engines.append(engine)
        for engine in engines:
            # Never dispose in-memory SQLite StaticPool connections; doing so destroys the fixture DB.
            pool = getattr(engine, "pool", None)
            if isinstance(pool, StaticPool):
                continue
            try:
                await engine.dispose()
            except Exception:
                logger.exception("Could not dispose worker database pool before its event loop closed")
    except Exception:
        logger.exception("Could not identify worker database pools for loop teardown")

    # RedisCacheManager holds one process-global async client. It must not
    # retain a connection pool tied to the loop that asyncio.run closes.
    try:
        from app.core.redis_cache import RedisCacheManager

        await RedisCacheManager.close_client()
    except Exception:
        logger.exception("Could not dispose worker Redis pool before its event loop closed")


def run_worker_async(factory: Callable[[], Awaitable[T]]) -> T:
    """Run one Celery coroutine and release all loop-bound shared pools."""
    async def run_and_dispose() -> T:
        try:
            return await factory()
        finally:
            await _dispose_loop_bound_resources()

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(run_and_dispose())

    # Eager / inline Celery execution inside an already-running event loop must not crash.
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, run_and_dispose()).result()
