"""Authoritative tenant resource quota enforcement backed by `system_settings`.

When an institution has no `institution_quotas` setting or sets a resource
limit to `None`, that resource is unlimited. When a positive integer limit is
configured, creation fails closed with HTTP 409 (`QUOTA_EXCEEDED`) once the
persisted tenant count reaches or exceeds the limit.
"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.faculty import Faculty
from app.models.room import Room
from app.models.section import Section
from app.models.subject import Subject
from app.models.system_setting import SystemSetting

QUOTA_RESOURCE_MODELS = {
    "sections": Section,
    "rooms": Room,
    "faculty": Faculty,
    "subjects": Subject,
}


async def enforce_institution_quota(
    db: AsyncSession,
    institution_id: int | None,
    resource_key: str,
) -> None:
    """Reject creation if the tenant has reached its configured resource quota."""
    if institution_id is None or resource_key not in QUOTA_RESOURCE_MODELS:
        return

    # Coordinate with concurrent quota initialization/updates using the exact same
    # transaction-scoped PostgreSQL advisory lock domain as `update_institution_quotas`
    # (never FOR UPDATE on public.institutions, where timetable_app has UPDATE revoked).
    from sqlalchemy import text
    get_bind = getattr(db, "get_bind", None)
    bind = get_bind() if callable(get_bind) else None
    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect == "postgresql":
        lock_key = (int(institution_id) << 8) | 2
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key})

    setting = (
        await db.execute(
            select(SystemSetting.value)
            .where(
                SystemSetting.institution_id == int(institution_id),
                SystemSetting.key == "institution_quotas",
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if not isinstance(setting, dict):
        return

    limit = setting.get(resource_key)
    if limit is None or isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        return

    model = QUOTA_RESOURCE_MODELS[resource_key]
    current_count = int(
        (
            await db.execute(
                select(func.count(model.id)).where(model.institution_id == int(institution_id))
            )
        ).scalar()
        or 0
    )
    if current_count >= limit:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "QUOTA_EXCEEDED",
                "message": (
                    f"Institution quota exceeded for '{resource_key}' "
                    f"({current_count}/{limit}). Contact a platform administrator to adjust limits."
                ),
                "resource": resource_key,
                "current_count": current_count,
                "limit": limit,
            },
        )
