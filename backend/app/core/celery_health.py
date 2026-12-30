"""Small, bounded Celery worker health probe shared by API health and telemetry."""

import asyncio
import logging
import time
from typing import Any

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 15.0
_probe_lock = asyncio.Lock()
_cached_result: dict[str, Any] | None = None
_cached_at: float = 0.0


def reset_celery_health_cache() -> None:
    """Clear the global worker-availability cache (for unit tests)."""
    global _cached_result, _cached_at
    _cached_result = None
    _cached_at = 0.0


async def get_celery_worker_status() -> dict[str, Any]:
    """Return global worker availability with a 15s TTL cache without blocking the event loop."""
    global _cached_result, _cached_at
    now = time.monotonic()
    if _cached_result is not None and (now - _cached_at) < _CACHE_TTL_SECONDS:
        return dict(_cached_result)

    async with _probe_lock:
        now = time.monotonic()
        if _cached_result is not None and (now - _cached_at) < _CACHE_TTL_SECONDS:
            return dict(_cached_result)
        try:
            from backend.tasks.celery_app import celery_app

            replies = await asyncio.wait_for(
                asyncio.to_thread(celery_app.control.ping, timeout=1.5, limit=1),
                timeout=2.0,
            )
            workers = len(replies or [])
            result = {"status": "ready" if workers else "unavailable", "workers": workers}
        except Exception as exc:
            logger.warning("Celery worker health probe failed (%s)", type(exc).__name__)
            result = {"status": "unavailable", "workers": 0}
        _cached_result = result
        _cached_at = time.monotonic()
        return dict(result)
