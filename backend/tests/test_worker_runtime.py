"""Celery coroutine teardown keeps pooled async resources loop-local."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from backend.tasks.worker_runtime import run_worker_async


def test_worker_runtime_disposes_engine_and_redis_inside_each_worker_loop(monkeypatch):
    import app.core.database as database
    from app.core.redis_cache import RedisCacheManager

    engine_loops = []
    redis_loops = []
    task_loops = []

    class LoopBoundEngine:
        async def dispose(self):
            engine_loops.append(asyncio.get_running_loop())

    class LoopBoundRedis:
        async def aclose(self):
            redis_loops.append(asyncio.get_running_loop())

    engine = LoopBoundEngine()
    monkeypatch.setattr(database, "_CURRENT_SESSION_MAKER", SimpleNamespace(kw={"bind": engine}))
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(RedisCacheManager, "_redis", LoopBoundRedis())

    async def task():
        task_loops.append(asyncio.get_running_loop())
        return "completed"

    async def invoke_twice_from_api_loop():
        first = await asyncio.to_thread(run_worker_async, task)
        # The task constructor runs again after a distinct asyncio.run loop was
        # closed. A fresh loop-bound client is installed for the next attempt.
        monkeypatch.setattr(RedisCacheManager, "_redis", LoopBoundRedis())
        second = await asyncio.to_thread(run_worker_async, task)
        return first, second

    assert asyncio.run(invoke_twice_from_api_loop()) == ("completed", "completed")
    assert len(task_loops) == len(engine_loops) == len(redis_loops) == 2
    assert task_loops[0] is engine_loops[0] is redis_loops[0]
    assert task_loops[1] is engine_loops[1] is redis_loops[1]
    assert task_loops[0] is not task_loops[1]
    assert RedisCacheManager._redis is None
