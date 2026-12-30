"""Tenant-scoped, durable selection of the outbound WhatsApp adapter."""
from __future__ import annotations

import inspect
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system_setting import SystemSetting
from app.models.institution import Institution

SETTING_KEY = "whatsapp_gateway"
SUPPORTED_MODES = frozenset({"waha", "console"})


def normalize_gateway_mode(value: Any) -> str:
    mode = str(value or "").strip().lower()
    if mode not in SUPPORTED_MODES:
        raise HTTPException(status_code=422, detail="Only WAHA and console modes are supported")
    return mode


def build_notification_gateway(mode: str):
    """Build an adapter from an explicit mode without process-local state."""
    from app.services.notification_gateway import ConsoleNotificationAdapter, WAHAWhatsAppAdapter

    normalized = normalize_gateway_mode(mode)
    if normalized == "waha":
        return WAHAWhatsAppAdapter()
    return ConsoleNotificationAdapter()


def _verified_tenant(db: AsyncSession, institution_id: int) -> int:
    session_tenant = (getattr(db, "info", {}) or {}).get("institution_id")
    if (type(institution_id) is not int or institution_id < 1
            or session_tenant != institution_id):
        raise ValueError("WhatsApp gateway settings require the authenticated tenant session")
    return institution_id


async def _tenant_mode_override(db: AsyncSession, institution_id: int) -> str | None:
    tenant_id = _verified_tenant(db, institution_id)
    result = await db.execute(select(SystemSetting).where(
        SystemSetting.institution_id == tenant_id,
        SystemSetting.key == SETTING_KEY,
    ))
    row = result.scalar_one_or_none()
    if inspect.isawaitable(row):
        row = await row
    if not isinstance(row, SystemSetting):
        return None
    value = row.value
    if isinstance(value, dict) and isinstance(value.get("mode"), str):
        candidate = value["mode"].strip().lower()
        if candidate in SUPPORTED_MODES:
            return candidate
    raise ValueError(
        "Persisted WhatsApp gateway mode is invalid; repair the tenant setting before sending."
    )


async def get_tenant_gateway_mode(db: AsyncSession, institution_id: int) -> str:
    mode = await _tenant_mode_override(db, institution_id)
    if mode is not None:
        return mode
    # Existing installations keep their environment-configured mode until an
    # administrator explicitly chooses a tenant-scoped override.
    from app.services.notification_gateway import get_notification_gateway

    gateway = get_notification_gateway()
    return "console" if type(gateway).__name__ == "ConsoleNotificationAdapter" else "waha"


async def get_tenant_notification_gateway(db: AsyncSession, institution_id: int):
    """Resolve the same configured adapter in API and independent Celery processes."""
    mode = await _tenant_mode_override(db, institution_id)
    if mode is not None:
        return build_notification_gateway(mode)
    # Preserve injected/development adapters when there is no durable override.
    # In production, independently started processes fall back to their shared
    # WHATSAPP_GATEWAY_MODE environment configuration.
    from app.services.notification_gateway import get_notification_gateway

    return get_notification_gateway()


async def get_session_notification_gateway(db: AsyncSession):
    """Resolve a gateway from an already tenant-bound request or worker session."""
    from app.core.tenant_context import current_institution_id

    institution_id = (
        (getattr(db, "info", {}) or {}).get("institution_id")
        or current_institution_id()
    )
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("WhatsApp delivery requires an authenticated tenant session")
    return await get_tenant_notification_gateway(db, institution_id)


async def set_tenant_gateway_mode(
    db: AsyncSession, institution_id: int, mode: str,
):
    tenant_id = _verified_tenant(db, institution_id)
    normalized = normalize_gateway_mode(mode)
    try:
        from sqlalchemy import text
        dialect = getattr(getattr(db, "bind", None), "dialect", None)
        if getattr(dialect, "name", None) == "postgresql":
            await db.execute(
                text("SELECT pg_advisory_xact_lock(:ns, :iid)"),
                {"ns": 74002, "iid": int(tenant_id)},
            )
        tenant_row = (await db.execute(select(Institution.id).where(
            Institution.id == tenant_id,
        ))).scalar_one_or_none()
        if tenant_row is None:
            raise ValueError("The authenticated institution no longer exists")
        row = (await db.execute(select(SystemSetting).where(
            SystemSetting.institution_id == tenant_id,
            SystemSetting.key == SETTING_KEY,
        ).with_for_update())).scalar_one_or_none()
        if row is None:
            db.add(SystemSetting(
                institution_id=tenant_id,
                key=SETTING_KEY,
                value={"mode": normalized},
            ))
        else:
            row.value = {"mode": normalized}
        await db.commit()
    except Exception:
        await db.rollback()
        raise
    return build_notification_gateway(normalized)
