"""Role-scoped, tenant-isolated notifications endpoint.

Provides notification continuity for EVERY authenticated institutional role
without exposing administrative telemetry, clash reports, approval internals,
or infrastructure diagnostics to non-admin users.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.database import get_db

logger = logging.getLogger(__name__)
router = APIRouter()

_ADMIN_NOTIFICATION_ROLES = {"ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"}


def _format_ts(val: Any, now: float) -> tuple[str, float]:
    if val is None:
        return "Recent", now
    if isinstance(val, (int, float)):
        try:
            dt = datetime.fromtimestamp(val, tz=timezone.utc)
            return dt.strftime("%d %b %H:%M"), float(val)
        except Exception:
            return "Recent", now
    if hasattr(val, "strftime"):
        try:
            return val.strftime("%d %b %H:%M"), val.timestamp()
        except Exception:
            return "Recent", now
    if isinstance(val, str):
        try:
            dt = datetime.fromisoformat(val.replace("Z", "+00:00"))
            return dt.strftime("%d %b %H:%M"), dt.timestamp()
        except Exception:
            return val[:16], now
    return "Recent", now


@router.get("", response_model=List[Dict[str, Any]])
@router.get("/", response_model=List[Dict[str, Any]], include_in_schema=False)
async def get_role_scoped_notifications(
    db: AsyncSession = Depends(get_db),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Return notifications scoped to the caller's institution and role."""
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context required.")

    role = str(current_user.get("role") or "STUDENT").strip().upper()
    if role in _ADMIN_NOTIFICATION_ROLES:
        from app.api.v1.telemetry import get_system_events

        return await get_system_events(db=db, _admin=current_user)

    # Non-admin roles (FACULTY, STUDENT, DEPT_COORDINATOR, HOD, RESOURCE_MANAGER)
    # receive published/current timetable version notices inside their own tenant.
    events: List[Dict[str, Any]] = []
    now = time.time()
    params = {"inst_id": institution_id}
    try:
        ver_stmt = text("""
            SELECT id, version_label, is_current, created_at
            FROM timetable_versions
            WHERE institution_id = :inst_id AND is_current = TRUE
            ORDER BY id DESC
            LIMIT 5
        """)
        ver_res = await asyncio.wait_for(db.execute(ver_stmt, params), timeout=2.5)
        for row in ver_res.fetchall():
            ver_id, label, _is_current, created_at = row
            ts_str, ts_raw = _format_ts(created_at, now)
            events.append({
                "id": f"version-live-{ver_id}",
                "category": "General",
                "title": f"Published Timetable: {label or f'Version {ver_id}'}",
                "description": "The current institutional timetable version is active.",
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": "info",
                "read": False,
                "link": f"/schedule?version_id={ver_id}",
            })
    except Exception as exc:
        logger.warning(
            "Role-scoped notification query failed for institution %s (role=%s): %s",
            institution_id,
            role,
            type(exc).__name__,
        )

    events.sort(key=lambda e: -e.get("_ts_raw", 0.0))
    for e in events:
        e.pop("_ts_raw", None)
    return events[:20]
