"""Small, bounded Celery worker health probe shared by API health and telemetry."""

import asyncio
import logging
from typing import Any

logger = logging.getLogger(__name__)


async def get_celery_worker_status() -> dict[str, Any]:
    """Return worker availability without blocking the FastAPI event loop."""
    try:
        from backend.tasks.celery_app import celery_app

        replies = await asyncio.wait_for(
            asyncio.to_thread(celery_app.control.ping, timeout=1.5, limit=1),
            timeout=2.0,
        )
    except Exception as exc:
        logger.warning("Celery worker health probe failed (%s)", type(exc).__name__)
        return {"status": "unavailable", "workers": 0}

    workers = len(replies or [])
    return {"status": "ready" if workers else "unavailable", "workers": workers}
