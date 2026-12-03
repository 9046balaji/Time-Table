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

    @abstractmethod
    async def send_poll(
        self,
        to_phone: str,
        question: str,
        options: List[str],
        multiple_answers: bool = False
    ) -> Dict[str, Any]:
        """Dispatches an interactive poll to the recipient."""
        pass

    @abstractmethod
    async def send_reaction(
        self,
        to_phone: str,
        message_id: str,
        reaction: str
    ) -> Dict[str, Any]:
        """Reacts to a message with an emoji."""
        pass

    @abstractmethod
    async def send_presence(
        self,
        to_phone: str,
        presence: str = "typing"
    ) -> Dict[str, Any]:
        """Sends a presence indicator (typing / paused)."""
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

    async def send_poll(
        self,
        to_phone: str,
        question: str,
        options: List[str],
        multiple_answers: bool = False
    ) -> Dict[str, Any]:
        record = {
            "type": "POLL",
            "to_phone": to_phone,
            "question": question,
            "options": options,
            "multiple_answers": multiple_answers,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "DISPATCHED_SIMULATED"
        }
        self.dispatched_messages.append(record)
        logger.info("[ConsoleNotificationAdapter] Interactive poll dispatched.")
        return record

    async def send_reaction(
        self,
        to_phone: str,
        message_id: str,
        reaction: str
    ) -> Dict[str, Any]:
        record = {
            "type": "REACTION",
            "to_phone": to_phone,
            "message_id": message_id,
            "reaction": reaction,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "status": "DISPATCHED_SIMULATED"
        }
        self.dispatched_messages.append(record)
        return record

    async def send_presence(
        self,
        to_phone: str,
        presence: str = "typing"
    ) -> Dict[str, Any]:
        return {"status": "DISPATCHED_SIMULATED", "presence": presence}


class WAHAWhatsAppAdapter(NotificationGatewayPort):
    """
    Self-hosted WAHA (WhatsApp HTTP API) production adapter.
    Features:
    - 100% free, unlimited, two-way messaging over WhatsApp Web protocol.
    - Indian phone number sanitization (+91 / 10-digit -> 91XXXXXXXXXX@c.us).
    - Built-in rate limiting (1.5s delay) to comply with WhatsApp safety heuristics.
    - Ambiguous provider outcomes remain explicit and are not silently simulated or retried.
    """

    _last_logged_session_status: Dict[tuple[str, str], str] = {}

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

    @staticmethod
    def format_chat_id(phone: str) -> str:
        """Preserve explicit WAHA contact/group JIDs; normalize plain phone numbers to contact JIDs."""
        supplied_id = (phone or "").strip()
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
                if 400 <= res.status_code < 500 and res.status_code != 408:
                    logger.error("[WAHA] Provider rejected text request with HTTP %s", res.status_code)
                    return {"status": "DELIVERY_FAILED", "error": f"WAHA rejected request with HTTP {res.status_code}"}
                logger.error("[WAHA] Text request returned ambiguous HTTP %s", res.status_code)
                return {
                    "status": "OUTCOME_UNKNOWN",
                    "error": f"WAHA returned HTTP {res.status_code}; provider acceptance is unknown",
                }
        except httpx.TimeoutException:
            logger.warning("[WAHA] Text request timed out; provider acceptance is unknown")
            return {
                "status": "OUTCOME_UNKNOWN",
                "error": "WAHA text request timed out; reconcile before retrying",
            }
        except Exception as ex:
            logger.warning("[WAHA] Text request outcome is unknown (%s)", type(ex).__name__)
            return {
                "status": "OUTCOME_UNKNOWN",
                "error": "WAHA text request outcome is unknown; reconcile before retrying",
            }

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
                    if 400 <= res.status_code < 500 and res.status_code != 408:
                        logger.error("[WAHA] Provider rejected document request with HTTP %s", res.status_code)
                        return {"status": "DELIVERY_FAILED", "error": f"WAHA rejected request with HTTP {res.status_code}"}
                    logger.error("[WAHA] Document request returned ambiguous HTTP %s", res.status_code)
                    return {
                        "status": "OUTCOME_UNKNOWN",
                        "error": f"WAHA returned HTTP {res.status_code}; provider acceptance is unknown",
                    }
        except Exception as ex:
            logger.warning("[WAHA] Document dispatch outcome is unknown (%s)", type(ex).__name__)
            return {
                "status": "OUTCOME_UNKNOWN",
                "error": "WAHA document request outcome is unknown; reconcile before retrying",
            }

    async def send_poll(
        self,
        to_phone: str,
        question: str,
        options: List[str],
        multiple_answers: bool = False
    ) -> Dict[str, Any]:
        """Dispatches an interactive native WhatsApp Poll via WAHA REST API (/api/sendPoll)."""
        chat_id = self.format_chat_id(to_phone)
        payload = {
            "session": self.session_name,
            "chatId": chat_id,
            "poll": {
                "name": question,
                "options": options,
                "multipleAnswers": multiple_answers
            }
        }
        await self._rate_limit_guard()

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                res = await client.post(f"{self.base_url}/api/sendPoll", json=payload, headers=waha_api_headers())
                if res.status_code in (200, 201):
                    data = res.json()
                    msg_id = data.get("id") or (data.get("key", {}) if isinstance(data.get("key"), dict) else {}).get("id")
                    logger.info("[WAHA] Interactive poll dispatched successfully.")
                    return {
                        "status": "DISPATCHED_WAHA",
                        "type": "POLL",
                        "message_id": msg_id,
                        "chat_id": chat_id,
                        "raw": data
                    }
                if 400 <= res.status_code < 500 and res.status_code != 408:
                    logger.warning("[WAHA] Provider rejected poll request with HTTP %s", res.status_code)
                    return {"status": "DELIVERY_FAILED", "error": f"WAHA rejected poll request with HTTP {res.status_code}"}
                logger.warning("[WAHA] Poll request returned ambiguous HTTP %s", res.status_code)
                return {
                    "status": "OUTCOME_UNKNOWN",
                    "error": f"WAHA poll request outcome is unknown (HTTP {res.status_code}); reconcile before retrying",
                }
        except Exception as ex:
            logger.warning("[WAHA] Poll request outcome is unknown (%s)", type(ex).__name__)
            return {
                "status": "OUTCOME_UNKNOWN",
                "error": "WAHA poll request outcome is unknown; reconcile before retrying",
            }

    async def send_reaction(
        self,
        to_phone: str,
        message_id: str,
        reaction: str
    ) -> Dict[str, Any]:
        """Reacts to a message with an emoji via WAHA (/api/reactions)."""
        chat_id = self.format_chat_id(to_phone)
        payload = {
            "session": self.session_name,
            "chatId": chat_id,
            "messageId": message_id,
            "reaction": reaction
        }
        await self._rate_limit_guard()
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.put(f"{self.base_url}/api/reactions", json=payload, headers=waha_api_headers())
                if res.status_code in (200, 201):
                    return {"status": "SUCCESS", "reaction": reaction}
                return {"status": "FAILED", "code": res.status_code}
        except Exception as ex:
            logger.warning(f"[WAHA] Reaction dispatch failed: {ex}")
            return {"status": "FAILED", "error": str(ex)}

    async def send_presence(
        self,
        to_phone: str,
        presence: str = "typing"
    ) -> Dict[str, Any]:
        """Sends presence indicator (typing / paused)."""
        chat_id = self.format_chat_id(to_phone)
        endpoint = "/api/startTyping" if presence == "typing" else "/api/stopTyping"
        payload = {
            "session": self.session_name,
            "chatId": chat_id
        }
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                res = await client.post(f"{self.base_url}{endpoint}", json=payload, headers=waha_api_headers())
                return {"status": "SUCCESS" if res.status_code in (200, 201) else "FAILED"}
        except Exception:
            return {"status": "FAILED"}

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

        # 1. Try sending as an Interactive WhatsApp Poll for 1-tap faculty response
        poll_question = f"⚡ Substitute: {section} - {subject} on {day} P{period} in Room {room}?"
        poll_options = [
            f"✅ Accept ({callback_token})",
            f"❌ Decline ({callback_token})"
        ]
        poll_res = await self.send_poll(to_phone, poll_question, poll_options, multiple_answers=False)
        if poll_res.get("status") == "DISPATCHED_WAHA":
            return poll_res
        if poll_res.get("status") == "OUTCOME_UNKNOWN":
            # The provider may have accepted the poll even though its response was lost.
            # Do not send a second message until the first outcome is reconciled.
            return poll_res

        # 2. Fallback to standard text message if poll was not supported or delivered via text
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
                session_key = (self.base_url, self.session_name)
                if res.status_code == 200:
                    data = res.json()
                    raw_status = str(data.get("status") or "UNKNOWN").upper()
                    status = raw_status if raw_status in {
                        "WORKING", "SCAN_QR_CODE", "FAILED", "STARTING", "STOPPED", "UNKNOWN"
                    } else "OTHER"
                    previous_status = self._last_logged_session_status.get(session_key)
                    if status != previous_status:
                        log = logger.info if status in {"WORKING", "SCAN_QR_CODE"} else logger.warning
                        log("waha_session_state_changed status=%s", status)
                        self._last_logged_session_status[session_key] = status
                    me = data.get("me") or {}
                    return {
                        "configured": True,
                        "status": raw_status if status != "OTHER" else "UNKNOWN",
                        "phone": me.get("id", "").replace("@c.us", ""),
                        "push_name": me.get("pushName", ""),
                        "engine": data.get("config", {}).get("engine", "WEBJS")
                    }
                elif res.status_code == 404:
                    if self._last_logged_session_status.get(session_key) != "NOT_INITIALIZED":
                        logger.warning("waha_session_state_changed status=NOT_INITIALIZED")
                        self._last_logged_session_status[session_key] = "NOT_INITIALIZED"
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
        elif mode == "console":
            _global_notification_gateway = ConsoleNotificationAdapter()
        else:
            logger.warning("Unsupported WhatsApp gateway mode; using console adapter")
            _gateway_mode = "console"
            _global_notification_gateway = ConsoleNotificationAdapter()
    return _global_notification_gateway


def set_notification_gateway(gateway: NotificationGatewayPort) -> None:
    global _global_notification_gateway
    _global_notification_gateway = gateway


def set_gateway_mode(mode: str) -> NotificationGatewayPort:
    """Dynamically reconfigures the supported WAHA or console gateway."""
    global _global_notification_gateway, _gateway_mode
    normalized_mode = mode.strip().lower()
    if normalized_mode not in {"waha", "console"}:
        raise ValueError("Only WAHA and console gateway modes are supported")
    _gateway_mode = normalized_mode
    if _gateway_mode == "waha":
        _global_notification_gateway = WAHAWhatsAppAdapter()
    else:
        _global_notification_gateway = ConsoleNotificationAdapter()
    return _global_notification_gateway

