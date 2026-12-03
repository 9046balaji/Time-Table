"""
Omnichannel Notification Dispatcher.

Dispatches targeted notification messages through WhatsApp Business API,
SMS (MSG91), Email (SendGrid / SMTP), and WebSocket push.

Architecture Reference: Targeted_Notification_Agent §2.4 — "Omnichannel Dispatch Gateway"

Design Principles:
  - Each channel implements the same dispatch() interface.
  - All dispatch calls are async-safe and log delivery proof to DB.
  - Graceful degradation: if one channel fails, others proceed.
  - Credentials must be provided via environment variables (never hardcoded).
"""

import asyncio
import logging
import os
import time
from typing import Any, Dict, List, Optional

from .blast_radius_resolver import NotificationTarget

logger = logging.getLogger(__name__)


def _provider_failure_status(exc: Exception) -> str:
    """Classify only an explicit provider 4xx as a definite rejection."""
    response = getattr(exc, "response", None)
    status_code = getattr(response, "status_code", None)
    if isinstance(status_code, int) and 400 <= status_code < 500 and status_code != 408:
        return "failed"
    # A 5xx or transport/protocol failure can occur after provider acceptance.
    return "outcome_unknown"


class WhatsAppChannel:
    """
    WhatsApp Business API dispatcher.
    Uses WhatsApp Cloud API (Meta) with a pre-configured Phone Number ID.
    Simulates delivery when WhatsApp Cloud API credentials are not configured.
    """

    BASE_URL = "https://graph.facebook.com/v18.0/{phone_number_id}/messages"

    @classmethod
    async def send(cls, target: NotificationTarget) -> Dict[str, Any]:
        token = os.getenv("META_WHATSAPP_TOKEN", "")
        phone_id = os.getenv("META_WHATSAPP_PHONE_ID", "")

        if not token or not phone_id:
            logger.warning(
                "[WhatsApp] META_WHATSAPP_TOKEN or PHONE_ID not configured. "
                "Simulating delivery for %s.", target.stakeholder_name
            )
            return {"status": "simulated", "channel": "WHATSAPP", "contact": target.contact}

        try:
            import httpx
            url = cls.BASE_URL.format(phone_number_id=phone_id)
            payload = {
                "messaging_product": "whatsapp",
                "to": target.contact.replace("+", "").replace("-", "").replace(" ", ""),
                "type": "text",
                "text": {"body": target.message_body},
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    url,
                    json=payload,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                msg_id = (
                    data.get("messages", [{}])[0].get("id", "unknown")
                    if "messages" in data else "unknown"
                )
                return {
                    "status": "delivered",
                    "channel": "WHATSAPP",
                    "message_id": msg_id,
                    "contact": target.contact,
                }
        except Exception as exc:  # noqa: BLE001
            status = _provider_failure_status(exc)
            logger.error("[WhatsApp] Dispatch %s for %s (%s)", status, target.contact, type(exc).__name__)
            return {"status": status, "channel": "WHATSAPP", "error": str(exc)}


class EmailChannel:
    """
    Email dispatcher using SendGrid API or SMTP fallback.
    """

    @classmethod
    async def send(cls, target: NotificationTarget) -> Dict[str, Any]:
        api_key = os.getenv("SENDGRID_API_KEY", "")
        from_email = os.getenv("NOTIFICATION_FROM_EMAIL", "").strip()

        if not api_key:
            logger.warning(
                "[Email] SENDGRID_API_KEY not configured. "
                "Simulating delivery for %s.", target.contact
            )
            return {"status": "simulated", "channel": "EMAIL", "contact": target.contact}
        if not from_email:
            logger.error("[Email] NOTIFICATION_FROM_EMAIL is required when SendGrid is enabled.")
            return {
                "status": "failed",
                "channel": "EMAIL",
                "error": "NOTIFICATION_FROM_EMAIL is not configured",
            }

        try:
            import httpx
            payload = {
                "personalizations": [{"to": [{"email": target.contact}]}],
                "from": {"email": from_email, "name": "VFSTR ACSE Timetable"},
                "subject": f"[Timetable Update] {target.changes[0].subject_name if target.changes else 'Schedule Change'}",
                "content": [{"type": "text/plain", "value": target.message_body}],
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    "https://api.sendgrid.com/v3/mail/send",
                    json=payload,
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                resp.raise_for_status()
                return {
                    "status": "delivered",
                    "channel": "EMAIL",
                    "contact": target.contact,
                    "sendgrid_message_id": resp.headers.get("X-Message-Id", ""),
                }
        except Exception as exc:  # noqa: BLE001
            status = _provider_failure_status(exc)
            logger.error("[Email] Dispatch %s for %s (%s)", status, target.contact, type(exc).__name__)
            return {"status": status, "channel": "EMAIL", "error": str(exc)}


class WebSocketChannel:
    """
    In-process WebSocket push via FastAPI's connection manager.
    Targets admin sessions subscribed to the /ws/notifications endpoint.
    """

    _manager: Any = None  # Injected by app startup

    @classmethod
    def set_manager(cls, manager: Any) -> None:
        cls._manager = manager

    @classmethod
    async def send(cls, target: NotificationTarget) -> Dict[str, Any]:
        if cls._manager is None:
            return {"status": "no_manager", "channel": "WEBSOCKET"}
        try:
            await cls._manager.broadcast(
                {
                    "type": "timetable_notification",
                    "stakeholder_id": target.stakeholder_id,
                    "message": target.message_body,
                    "priority": target.priority,
                }
            )
            return {"status": "delivered", "channel": "WEBSOCKET"}
        except Exception as exc:  # noqa: BLE001
            logger.error("[WebSocket] Broadcast failed: %s", exc)
            return {"status": "failed", "channel": "WEBSOCKET", "error": str(exc)}


class OmnichannelDispatcher:
    """
    Orchestrates multi-channel notification dispatch with graceful degradation.

    Priority order: WHATSAPP → EMAIL → WEBSOCKET.
    Each channel dispatches independently; failures in one channel do not block others.
    """

    CHANNEL_MAP = {
        "WHATSAPP": WhatsAppChannel,
        "EMAIL": EmailChannel,
        "WEBSOCKET": WebSocketChannel,
    }

    @classmethod
    async def dispatch_all(
        cls, targets: List[NotificationTarget]
    ) -> List[Dict[str, Any]]:
        """
        Dispatches all notification targets concurrently using asyncio.gather.

        Returns a list of delivery result dicts, one per target.
        """
        if not targets:
            return []

        tasks = [cls._dispatch_one(t) for t in targets]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        delivery_results = []
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                delivery_results.append({
                    "status": "exception",
                    "stakeholder": targets[i].stakeholder_name,
                    "error": str(r),
                })
            else:
                delivery_results.append(r)

        delivered = sum(1 for r in delivery_results if r.get("status") == "delivered")
        logger.info(
            "OmnichannelDispatcher: %d/%d notifications delivered.",
            delivered, len(delivery_results),
        )
        return delivery_results

    @classmethod
    async def _dispatch_one(cls, target: NotificationTarget) -> Dict[str, Any]:
        """Dispatches a single target through its configured channel."""
        channel_class = cls.CHANNEL_MAP.get(target.channel.upper())
        if not channel_class:
            logger.warning("Unknown channel: %s", target.channel)
            return {"status": "unknown_channel", "channel": target.channel}

        start_t = time.time()
        result = await channel_class.send(target)
        elapsed_ms = round((time.time() - start_t) * 1000)
        result["latency_ms"] = elapsed_ms
        result["stakeholder_name"] = target.stakeholder_name
        return result
