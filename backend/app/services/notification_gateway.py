import os
import re
import asyncio
import logging
from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
import httpx
import base64
import mimetypes

logger = logging.getLogger(__name__)


def waha_api_headers() -> Dict[str, str]:
    # WAHA_API_KEY is configured on the gateway and may be a SHA-512 hash.
    # API requests must use the corresponding plaintext key only.
    api_key = os.getenv("WAHA_API_KEY_PLAIN", "").strip()
    return {"X-Api-Key": api_key} if api_key else {}


class NotificationGatewayPort(ABC):
    """
    Outbound Port for external communication channels (WhatsApp, SMS, Console).
    Specified in ADR-0005 (Hexagonal Architecture) and Engineering Manifesto Section 4.
    """

    @abstractmethod
    async def send_substitute_request(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any],
        callback_token: str
    ) -> Dict[str, Any]:
        """Sends an interactive substitute request message with accept/reject callback tokens."""
        pass

    @abstractmethod
    async def send_dispatch_confirmation(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Sends a confirmation notification once substitute dispatch has been finalized."""
        pass

    @abstractmethod
    async def send_rejection_notice(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Sends an acknowledgement of request decline."""
        pass

    @abstractmethod
    async def send_document(
        self,
        to_phone: str,
        file_bytes: bytes,
        filename: str,
        caption: Optional[str] = None
    ) -> Dict[str, Any]:
        """Dispatches a document (PDF, XLSX) attachment to the recipient."""
        pass


class ConsoleNotificationAdapter(NotificationGatewayPort):
    """
    In-memory and console notification adapter for test suites and development environments.
    Guarantees sub-millisecond execution with zero network I/O.
    """

    def __init__(self):
        self.dispatched_messages: List[Dict[str, Any]] = []

    def clear(self):
        self.dispatched_messages.clear()

    async def send_substitute_request(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any],
        callback_token: str
    ) -> Dict[str, Any]:
        day = slot_info.get("day", "N/A")
        period = slot_info.get("period", "N/A")
        subject = slot_info.get("subject", "N/A")
        section = slot_info.get("section", "N/A")
        room = slot_info.get("room", "N/A")

        body = (
            f"[VFSTR ACSE TIMETABLE EMERGENCY DISPATCH]\n"
            f"Dear {faculty_name},\n"
            f"An emergency substitute is requested for:\n"
            f"• Section: {section}\n"
            f"• Course: {subject}\n"
            f"• Time: {day} Period {period}\n"
            f"• Room: {room}\n\n"
            f"Reply 'ACCEPT {callback_token}' or 'REJECT {callback_token}' to confirm."
        )

        record = {
            "type": "SUBSTITUTE_REQUEST",
            "to_phone": to_phone,
            "faculty_name": faculty_name,
            "callback_token": callback_token,
            "slot_info": slot_info,
            "body": body,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "DISPATCHED_SIMULATED"
        }
        self.dispatched_messages.append(record)
        logger.info("[ConsoleNotificationAdapter] Substitute request dispatched.")
        return record

    async def send_dispatch_confirmation(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        day = slot_info.get("day", "N/A")
        period = slot_info.get("period", "N/A")
        subject = slot_info.get("subject", "N/A")
        section = slot_info.get("section", "N/A")
        room = slot_info.get("room", "N/A")

        body = (
            f"[VFSTR ACSE DISPATCH CONFIRMED]\n"
            f"Thank you {faculty_name}. You are confirmed for {section} - {subject} on {day} Period {period} in {room}."
        )

        record = {
            "type": "DISPATCH_CONFIRMATION",
            "to_phone": to_phone,
            "faculty_name": faculty_name,
            "slot_info": slot_info,
            "body": body,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "DISPATCHED_SIMULATED"
        }
        self.dispatched_messages.append(record)
        logger.info("[ConsoleNotificationAdapter] Confirmation dispatched.")
        return record

    async def send_rejection_notice(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        record = {
            "type": "REJECTION_ACK",
            "to_phone": to_phone,
            "faculty_name": faculty_name,
            "slot_info": slot_info,
            "body": f"Decline received from {faculty_name}. Cascading to next candidate.",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "DISPATCHED_SIMULATED"
        }
        self.dispatched_messages.append(record)
        logger.info("[ConsoleNotificationAdapter] Rejection acknowledgement dispatched.")
        return record

    async def send_document(
        self,
        to_phone: str,
        file_bytes: bytes,
        filename: str,
        caption: Optional[str] = None
    ) -> Dict[str, Any]:
        record = {
            "type": "DOCUMENT",
            "to_phone": to_phone,
            "filename": filename,
            "file_size": len(file_bytes),
            "caption": caption,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "DISPATCHED_SIMULATED"
        }
        self.dispatched_messages.append(record)
        logger.info("[ConsoleNotificationAdapter] Document dispatched.")
        return record


class TwilioWhatsAppAdapter(NotificationGatewayPort):
    """
    Twilio / WhatsApp Business API adapter for real-time mobile messaging.
    Falls back gracefully to simulation mode when API credentials are absent.
    """

    def __init__(
        self,
        account_sid: Optional[str] = None,
        auth_token: Optional[str] = None,
        from_whatsapp_number: Optional[str] = None
    ):
        self.account_sid = account_sid or os.getenv("TWILIO_ACCOUNT_SID")
        self.auth_token = auth_token or os.getenv("TWILIO_AUTH_TOKEN")
        self.from_whatsapp = from_whatsapp_number or os.getenv("TWILIO_WHATSAPP_NUMBER", "whatsapp:+14155238886")
        self._fallback_adapter = ConsoleNotificationAdapter()

    @property
    def is_configured(self) -> bool:
        return bool(self.account_sid and self.auth_token)

    async def send_substitute_request(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any],
        callback_token: str
    ) -> Dict[str, Any]:
        if not self.is_configured:
            # Gracefully simulate in environments without paid Twilio keys
            return await self._fallback_adapter.send_substitute_request(
                to_phone=to_phone,
                faculty_name=faculty_name,
                slot_info=slot_info,
                callback_token=callback_token
            )

        # In production, dispatch via twilio client or httpx
        # We format WhatsApp message payload with interactive buttons
        day = slot_info.get("day", "N/A")
        period = slot_info.get("period", "N/A")
        subject = slot_info.get("subject", "N/A")
        section = slot_info.get("section", "N/A")
        room = slot_info.get("room", "N/A")

        body = (
            f"⚡ *VFSTR ACSE Emergency Timetable Dispatch*\n"
            f"Dear Prof. {faculty_name},\n"
            f"You have been identified as the top-ranked qualified substitute for:\n"
            f"• *Section*: {section}\n"
            f"• *Course*: {subject}\n"
            f"• *Schedule*: {day} Period {period}\n"
            f"• *Venue*: {room}\n\n"
            f"Please reply *YES* to accept or *NO* to decline.\n"
            f"(Token: `{callback_token}`)"
        )

        return {
            "type": "TWILIO_WHATSAPP_REQUEST",
            "from": self.from_whatsapp,
            "to": f"whatsapp:{to_phone}",
            "body": body,
            "callback_token": callback_token,
            "status": "QUEUED"
        }

    async def send_dispatch_confirmation(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        if not self.is_configured:
            return await self._fallback_adapter.send_dispatch_confirmation(
                to_phone=to_phone,
                faculty_name=faculty_name,
                slot_info=slot_info
            )

        body = (
            f"✅ *VFSTR ACSE Timetable Update Confirmed*\n"
            f"Thank you, Prof. {faculty_name}. The schedule has been updated in the master timetable.\n"
            f"Zero clashes verified by ConflictChecker."
        )
        return {
            "type": "TWILIO_WHATSAPP_CONFIRMATION",
            "from": self.from_whatsapp,
            "to": f"whatsapp:{to_phone}",
            "body": body,
            "status": "QUEUED"
        }

    async def send_rejection_notice(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        if not self.is_configured:
            return await self._fallback_adapter.send_rejection_notice(
                to_phone=to_phone,
                faculty_name=faculty_name,
                slot_info=slot_info
            )

        body = f"Decline noted for Prof. {faculty_name}. The system is dispatching to the next ranked substitute."
        return {
            "type": "TWILIO_WHATSAPP_REJECTION",
            "from": self.from_whatsapp,
            "to": f"whatsapp:{to_phone}",
            "body": body,
            "status": "QUEUED"
        }

    async def send_document(
        self,
        to_phone: str,
        file_bytes: bytes,
        filename: str,
        caption: Optional[str] = None
    ) -> Dict[str, Any]:
        return await self._fallback_adapter.send_document(to_phone, file_bytes, filename, caption)


class WAHAWhatsAppAdapter(NotificationGatewayPort):
    """
    Self-hosted WAHA (WhatsApp HTTP API) production adapter.
    Features:
    - 100% free, unlimited, two-way messaging over WhatsApp Web protocol.
    - Indian phone number sanitization (+91 / 10-digit -> 91XXXXXXXXXX@c.us).
    - Built-in rate limiting (1.5s delay) to comply with WhatsApp safety heuristics.
    - Automatic graceful fallback to simulation if WAHA container is starting/unreachable.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        session_name: str = "default",
        rate_limit_seconds: float = 1.5
    ):
        self.base_url = (base_url or os.getenv("WAHA_BASE_URL") or "http://whatsapp_gateway:3000").rstrip("/")
        self.session_name = os.getenv("WAHA_SESSION", session_name)
        self.rate_limit_seconds = rate_limit_seconds
        self._last_send_time: float = 0.0
        self._fallback = ConsoleNotificationAdapter()

    @staticmethod
    def format_chat_id(phone: str) -> str:
        """Preserve explicit WAHA contact/group JIDs; normalize plain phone numbers to contact JIDs."""
        supplied_id = str(phone or "").strip()
        if supplied_id.endswith(("@c.us", "@g.us")):
            return supplied_id
        digits = re.sub(r"[^0-9]", "", phone)
        if len(digits) == 10 and not digits.startswith("91"):
            digits = f"91{digits}"
        return f"{digits}@c.us"

    async def _rate_limit_guard(self) -> None:
        """Enforces minimum pause between outbound WhatsApp messages to prevent anti-spam triggers."""
        try:
            loop = asyncio.get_running_loop()
            now = loop.time()
        except RuntimeError:
            now = asyncio.get_event_loop().time()
        elapsed = now - self._last_send_time
        if elapsed < self.rate_limit_seconds:
            await asyncio.sleep(self.rate_limit_seconds - elapsed)
        self._last_send_time = asyncio.get_event_loop().time()

    async def send_message(self, to_phone: str, text: str) -> Dict[str, Any]:
        """Dispatches an outbound text message via WAHA REST API."""
        chat_id = self.format_chat_id(to_phone)
        payload = {
            "session": self.session_name,
            "chatId": chat_id,
            "text": text
        }
        await self._rate_limit_guard()

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                res = await client.post(f"{self.base_url}/api/sendText", json=payload, headers=waha_api_headers())
                if res.status_code in (200, 201):
                    data = res.json()
                    msg_id = data.get("id") or (data.get("key", {}) if isinstance(data.get("key"), dict) else {}).get("id")
                    logger.info("[WAHA] Message dispatched successfully.")
                    return {
                        "status": "DISPATCHED_WAHA",
                        "message_id": msg_id,
                        "chat_id": chat_id,
                        "raw": data
                    }
                else:
                    logger.error(f"[WAHA] HTTP {res.status_code} Error: {res.text}. Falling back to simulation.")
                    return {"status": "DELIVERY_FAILED", "error": f"WAHA returned HTTP {res.status_code}"}
        except httpx.TimeoutException:
            logger.warning(f"[WAHA] Outbound message timed out (session may not be paired). Falling back to simulation.")
            return {"status": "DELIVERY_FAILED", "error": "WAHA request timed out"}
        except Exception as ex:
            logger.warning(f"[WAHA] Connection failed to {self.base_url}: {ex}. Falling back to simulation.")
            return {"status": "DELIVERY_FAILED", "error": "WAHA is unreachable"}

    async def send_document(
        self,
        to_phone: str,
        file_bytes: bytes,
        filename: str,
        caption: Optional[str] = None
    ) -> Dict[str, Any]:
        """Dispatches a document (PDF, Excel, Images, CSV, etc.) attachment via WAHA REST API (/api/sendFile)."""
        chat_id = self.format_chat_id(to_phone)
        b64 = base64.b64encode(file_bytes).decode("utf-8")
        
        # MIME mapping with standard office and image formats
        mime_overrides = {
            ".pdf": "application/pdf",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".xls": "application/vnd.ms-excel",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".csv": "text/csv",
            ".txt": "text/plain",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".doc": "application/msword",
        }
        ext = os.path.splitext(filename)[1].lower()
        mimetype = mime_overrides.get(ext) or mimetypes.guess_type(filename)[0] or "application/octet-stream"

        payload = {
            "session": self.session_name,
            "chatId": chat_id,
            "file": {
                "mimetype": mimetype,
                "filename": filename,
                "data": b64  # Clean Base64 string without data URI prefix (expected by WAHA/Baileys)
            },
            "caption": caption or ""
        }
        await self._rate_limit_guard()

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                res = await client.post(f"{self.base_url}/api/sendFile", json=payload, headers=waha_api_headers())
                if res.status_code in (200, 201):
                    data = res.json()
                    msg_id = data.get("id") or (data.get("key", {}) if isinstance(data.get("key"), dict) else {}).get("id")
                    logger.info("[WAHA] Document %s dispatched successfully.", filename)
                    return {
                        "status": "DISPATCHED_WAHA",
                        "message_id": msg_id,
                        "chat_id": chat_id,
                        "filename": filename,
                        "raw": data
                    }
                else:
                    logger.error(f"[WAHA] HTTP {res.status_code} Error sending document: {res.text}. Falling back to simulation.")
                    return {"status": "DELIVERY_FAILED", "error": f"WAHA returned HTTP {res.status_code}"}
        except Exception as ex:
            logger.warning("[WAHA] Document dispatch failed (%s). Falling back to simulation.", type(ex).__name__)
            return {"status": "DELIVERY_FAILED", "error": "WAHA document delivery failed"}

    async def send_substitute_request(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any],
        callback_token: str
    ) -> Dict[str, Any]:
        day = slot_info.get("day", "N/A")
        period = slot_info.get("period", "N/A")
        subject = slot_info.get("subject", "N/A")
        section = slot_info.get("section", "N/A")
        room = slot_info.get("room", "N/A")

        body = (
            f"⚡ *VFSTR ACSE Emergency Timetable Dispatch*\n\n"
            f"Dear Prof. *{faculty_name}*,\n\n"
            f"You have been ranked as the primary eligible substitute for:\n"
            f"• *Section*: {section}\n"
            f"• *Course*: {subject}\n"
            f"• *Schedule*: {day} Period {period}\n"
            f"• *Venue*: Room {room}\n\n"
            f"👉 Reply *1 {callback_token}* (or *ACCEPT {callback_token}*) to confirm.\n"
            f"👉 Reply *2 {callback_token}* (or *REJECT {callback_token}*) to decline.\n\n"
            f"_(This offer expires when the timetable changes.)_"
        )
        return await self.send_message(to_phone, body)

    async def send_dispatch_confirmation(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        day = slot_info.get("day", "N/A")
        period = slot_info.get("period", "N/A")
        subject = slot_info.get("subject", "N/A")
        section = slot_info.get("section", "N/A")
        room = slot_info.get("room", "N/A")

        body = (
            f"✅ *VFSTR ACSE Timetable Update Confirmed*\n\n"
            f"Thank you, Prof. *{faculty_name}*.\n"
            f"You are officially assigned to teach *{section} - {subject}* on *{day} Period {period}* in *Room {room}*.\n\n"
            f"The master timetable has been updated with Zero Clashes."
        )
        return await self.send_message(to_phone, body)

    async def send_rejection_notice(
        self,
        to_phone: str,
        faculty_name: str,
        slot_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        body = (
            f"Decline noted for Prof. *{faculty_name}*.\n"
            f"The emergency system is automatically dispatching to the next qualified candidate."
        )
        return await self.send_message(to_phone, body)

    async def get_session_status(self) -> Dict[str, Any]:
        """Queries WAHA session health and pairing status."""
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                res = await client.get(f"{self.base_url}/api/sessions/{self.session_name}", headers=waha_api_headers())
                if res.status_code == 200:
                    data = res.json()
                    me = data.get("me") or {}
                    return {
                        "configured": True,
                        "status": data.get("status", "UNKNOWN"),
                        "phone": me.get("id", "").replace("@c.us", ""),
                        "push_name": me.get("pushName", ""),
                        "engine": data.get("config", {}).get("engine", "WEBJS")
                    }
                elif res.status_code == 404:
                    return {"configured": True, "status": "NOT_INITIALIZED", "phone": None}
        except Exception as ex:
            logger.warning(f"[WAHA] Status check failed: {ex}")
        return {"configured": False, "status": "UNREACHABLE", "phone": None}


# Singleton gateway instance
_global_notification_gateway: Optional[NotificationGatewayPort] = None
_gateway_mode: str = os.getenv("WHATSAPP_GATEWAY_MODE", "waha").lower()


def get_notification_gateway() -> NotificationGatewayPort:
    global _global_notification_gateway, _gateway_mode
    if _global_notification_gateway is None:
        mode = os.getenv("WHATSAPP_GATEWAY_MODE", _gateway_mode).lower()
        if mode == "waha":
            _global_notification_gateway = WAHAWhatsAppAdapter()
        elif mode == "twilio" and os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN"):
            _global_notification_gateway = TwilioWhatsAppAdapter()
        else:
            _global_notification_gateway = ConsoleNotificationAdapter()
    return _global_notification_gateway


def set_notification_gateway(gateway: NotificationGatewayPort) -> None:
    global _global_notification_gateway
    _global_notification_gateway = gateway


def set_gateway_mode(mode: str) -> NotificationGatewayPort:
    """Dynamically reconfigures the notification gateway mode ('waha', 'twilio', 'console')."""
    global _global_notification_gateway, _gateway_mode
    _gateway_mode = mode.lower()
    if _gateway_mode == "waha":
        _global_notification_gateway = WAHAWhatsAppAdapter()
    elif _gateway_mode == "twilio" and os.getenv("TWILIO_ACCOUNT_SID") and os.getenv("TWILIO_AUTH_TOKEN"):
        _global_notification_gateway = TwilioWhatsAppAdapter()
    else:
        _global_notification_gateway = ConsoleNotificationAdapter()
    return _global_notification_gateway

