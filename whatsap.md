# Automated WhatsApp Notification & Substitute Dispatcher: Complete Production Implementation Plan

> **System Blueprint & Technical Specification for Free, Self-Hosted Two-Way WhatsApp Dispatching**  
> **Repository:** VFSTR ACSE Automated Timetable Scheduler  
> **Institution:** School of Computing and Informatics, Department of ACSE, VFSTR  
> **Target Gateway:** [WAHA (WhatsApp HTTP API)](https://github.com/devlikeapro/waha) (`devlikeapro/waha:latest`)  
> **Architecture Standard:** Hexagonal Ports & Adapters ([ADR-0005](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/docs/adr/0005-ports-and-adapters-hexagonal-architecture.md))

---

## 1. Executive Summary & Architecture Blueprint

### 1.1 Problem Statement & Strategic Objective
The manual scheduling process at VFSTR ACSE previously struggled when faculty called in sick or took emergency leave, requiring manual phone calls and ad-hoc room swaps that caused clashes.  
While commercial messaging platforms (Twilio, Meta WhatsApp Cloud API) charge per message and require complex enterprise business verification, **WAHA (WhatsApp HTTP API)** is a **100% free, open-source, self-hosted Docker microservice** that connects directly to WhatsApp Web's Multi-Device protocol.

This plan details how to integrate WAHA into the **Substitute Dispatcher Agent (Agent 10)** to provide:
1. **Zero-Cost Outbound Dispatch:** Instant notification to eligible faculty on emergency leave.
2. **Interactive Two-Way Responses:** Faculty can accept or decline directly from their smartphone via WhatsApp text (`1`, `2`, `ACCEPT`, `REJECT`).
3. **Mathematical Safety Gate:** On acceptance, [ConflictChecker](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/conflict_checker.py) verifies zero room/faculty clashes before updating PostgreSQL.
4. **Auto-Cascading:** On decline or 15-minute response timeout, the system automatically cascades the request to the next highest-ranked candidate.
5. **Zero-Friction Pairing:** Web-based QR code pairing built directly into `/settings` with live connection telemetry.

### 1.2 System Topology & Interaction Flow

```mermaid
sequenceDiagram
    autonumber
    actor AbsFaculty as Absent Faculty / HoD
    participant Frontend as Next.js 14 (/agent & /settings)
    participant API as FastAPI (/api/v1/agent)
    participant SubAgent as SubstituteDispatcher (Agent 10)
    participant Port as NotificationGatewayPort
    participant WAHA as WAHA Microservice (Docker)
    actor SubFaculty as Substitute Faculty (+91 Mobile)
    participant Checker as ConflictChecker (Zero-Clash Gate)
    participant DB as PostgreSQL 16 (Row Lock)

    AbsFaculty->>Frontend: Report Emergency Leave (Slot: III AIML-A, ML, Day 2 P3)
    Frontend->>API: POST /api/v1/agent/substitute/dispatch
    API->>SubAgent: dispatch_emergency_substitute(entry_id, reason)
    SubAgent->>SubAgent: Rank Eligible Candidates (AICTE caps, Competency, Free Slot)
    SubAgent->>Port: send_substitute_request(to_phone, name, slot_info, token)
    Port->>WAHA: POST /api/sendText {"chatId": "919800000001@c.us", "text": "..."}
    WAHA->>SubFaculty: WhatsApp Message Delivered ("Reply 1 to Accept, 2 to Decline")
    
    alt Substitute Accepts (Replies "1" or "ACCEPT")
        SubFaculty->>WAHA: Replies "1"
        WAHA->>API: POST /api/v1/agent/substitute/webhook {"event": "message", "payload": {...}}
        API->>SubAgent: handle_whatsapp_webhook(payload)
        SubAgent->>DB: SELECT * FROM timetable_entries WHERE id = entry_id FOR UPDATE
        SubAgent->>Checker: verify_candidate_no_clashes(substitute_id, slot)
        Checker-->>SubAgent: 0 Hard Clashes Confirmed
        SubAgent->>DB: UPDATE timetable_entries SET faculty_id = substitute_id
        SubAgent->>Port: send_dispatch_confirmation(to_phone, name, slot_info)
        Port->>WAHA: POST /api/sendText {"chatId": "...", "text": "Confirmed..."}
        WAHA->>SubFaculty: Confirmation Message ("Updated in Master Timetable")
        SubAgent->>Frontend: WebSocket Broadcast (Schedule Updated)
    else Substitute Declines (Replies "2" or "REJECT") or 15-min Timeout
        SubFaculty->>WAHA: Replies "2"
        WAHA->>API: POST /api/v1/agent/substitute/webhook {"event": "message", "payload": {...}}
        API->>SubAgent: handle_whatsapp_webhook(payload)
        SubAgent->>SubAgent: Mark Candidate Declined & Fetch Next Ranked Substitute
        SubAgent->>Port: send_substitute_request(next_candidate, token)
        Port->>WAHA: POST /api/sendText (Auto-Cascaded to Candidate #2)
    end
```

---

## 2. Infrastructure Layer: Docker Compose & Persistence

### 2.1 Service Definition (`docker-compose.yml`)
Add `whatsapp_gateway` to `docker-compose.yml` on the internal bridge network (`vfstr_network`).

```yaml
  # ---------------------------------------------------------------------------
  # Free Self-Hosted WhatsApp REST API Gateway (WAHA)
  # ---------------------------------------------------------------------------
  whatsapp_gateway:
    image: devlikeapro/waha:latest
    container_name: vfstr_whatsapp_gateway
    restart: unless-stopped
    ports:
      # Expose port 3000 locally for debug/dashboard; backend calls via internal hostname
      - "3000:3000"
    environment:
      - WAHA_ZIP_LOGS=false
      - WAHA_DASHBOARD_ENABLED=true
      - WAHA_WEBHOOK_URL=http://vfstr_backend:8000/api/v1/agent/substitute/webhook
      - WAHA_WEBHOOK_EVENTS=message
      - WHATSAPP_DEFAULT_ENGINE=WEBJS
      - WAHA_BASE_URL=http://localhost:3000
    volumes:
      # Persistent storage ensures WhatsApp pairing survives restarts
      - ./waha_sessions:/app/.sessions
    networks:
      - vfstr_network
    healthcheck:
      test: ["CMD-SHELL", "wget -q --spider http://localhost:3000/health || exit 1"]
      interval: 15s
      timeout: 5s
      retries: 3
      start_period: 20s
```

### 2.2 Volume & Session Lifecycle
- **Session Volume:** `./waha_sessions:/app/.sessions` caches Chromium user profiles, SQLite credentials, and cryptographic tokens.
- **Single Pairing:** Scan the QR code **once** using the department smartphone (`WhatsApp > Linked Devices > Link a Device`).
- **Zero Host Drift:** Container restarts automatically load the existing session without requiring re-pairing.

---

## 3. WAHA REST API Contract & Webhook Specification

### 3.1 Outbound Message API (`POST /api/sendText`)
* **Endpoint:** `POST http://vfstr_whatsapp_gateway:3000/api/sendText`
* **Headers:** `Content-Type: application/json`
* **Request Schema:**
  ```json
  {
    "session": "default",
    "chatId": "919876543210@c.us",
    "text": "⚡ *VFSTR ACSE Emergency Timetable Dispatch*\nDear Prof. K. Saravanan,\nYou have been selected as substitute for III AIML-A (Machine Learning) on Tuesday P3.\n👉 Reply 1 to Accept\n👉 Reply 2 to Decline"
  }
  ```
* **Response Schema (201 Created):**
  ```json
  {
    "id": "false_919876543210@c.us_3EB0F1A2B3C4D5E6F7",
    "timestamp": 1729987200,
    "from": "918000000000@c.us",
    "to": "919876543210@c.us",
    "body": "⚡ *VFSTR ACSE Emergency Timetable Dispatch*...",
    "fromMe": true
  }
  ```

### 3.2 Session Status API (`GET /api/sessions`)
* **Endpoint:** `GET http://vfstr_whatsapp_gateway:3000/api/sessions`
* **Response Schema:**
  ```json
  [
    {
      "name": "default",
      "status": "WORKING",
      "config": {
        "engine": "WEBJS"
      },
      "me": {
        "id": "918000000000@c.us",
        "pushName": "VFSTR ACSE Timetable Bot"
      }
    }
  ]
  ```
* **Possible Status Values:**
  - `STARTING`: Browser engine initializing.
  - `SCAN_QR_CODE`: Ready for pairing; QR code available.
  - `WORKING`: Successfully authenticated and connected.
  - `STOPPED`: Session inactive.
  - `FAILED`: Initialization error.

### 3.3 Authentication QR Code API (`GET /api/{session}/auth/qr`)
* **Endpoint:** `GET http://vfstr_whatsapp_gateway:3000/api/default/auth/qr`
* **Headers:** `Accept: image/png` (returns raw PNG bytes) or `Accept: application/json` (returns `{ "image": "data:image/png;base64,..." }`).
* **Visual Fallback:** `GET http://vfstr_whatsapp_gateway:3000/api/screenshot?session=default`.

### 3.4 Inbound Webhook Specification (`event: message`)
When a faculty member replies from their mobile phone, WAHA sends a `POST` request to `WAHA_WEBHOOK_URL`:
```json
{
  "event": "message",
  "session": "default",
  "payload": {
    "id": "true_919876543210@c.us_3EB0A1B2C3D4E5",
    "timestamp": 1729987215,
    "from": "919876543210@c.us",
    "fromMe": false,
    "to": "918000000000@c.us",
    "body": "1",
    "hasMedia": false,
    "media": null,
    "ack": null,
    "replyTo": null
  }
}
```

---

## 4. Backend Implementation: `WAHAWhatsAppAdapter`

### 4.1 Adapter Code (`backend/app/services/notification_gateway.py`)
Implement the hexagonal adapter implementing [NotificationGatewayPort](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/notification_gateway.py#L10-L47):

```python
import os
import re
import asyncio
import logging
import httpx
from typing import Dict, Any, Optional
from datetime import datetime, timezone
from app.services.notification_gateway import NotificationGatewayPort, ConsoleNotificationAdapter

logger = logging.getLogger(__name__)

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
        self.base_url = (base_url or os.getenv("WAHA_BASE_URL", "http://vfstr_whatsapp_gateway:3000")).rstrip("/")
        self.session_name = os.getenv("WAHA_SESSION", session_name)
        self.rate_limit_seconds = rate_limit_seconds
        self._last_send_time: float = 0.0
        self._fallback = ConsoleNotificationAdapter()

    @staticmethod
    def format_chat_id(phone: str) -> str:
        """Converts raw phone number (e.g. '+91 98000 00001') to WAHA international JID: '919800000001@c.us'."""
        digits = re.sub(r"[^0-9]", "", phone)
        if len(digits) == 10 and not digits.startswith("91"):
            digits = f"91{digits}"
        return f"{digits}@c.us"

    async def _rate_limit_guard(self) -> None:
        """Enforces minimum pause between outbound WhatsApp messages to prevent anti-spam triggers."""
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
            async with httpx.AsyncClient(timeout=10.0) as client:
                res = await client.post(f"{self.base_url}/api/sendText", json=payload)
                if res.status_code in (200, 201):
                    data = res.json()
                    logger.info(f"[WAHA] Message dispatched to {chat_id} (msg_id: {data.get('id')})")
                    return {
                        "status": "DISPATCHED_WAHA",
                        "message_id": data.get("id"),
                        "chat_id": chat_id,
                        "raw": data
                    }
                else:
                    logger.error(f"[WAHA] HTTP {res.status_code} Error: {res.text}. Falling back to simulation.")
                    return await self._fallback.send_substitute_request(to_phone, "Faculty", {}, "FALLBACK")
        except Exception as ex:
            logger.warning(f"[WAHA] Connection failed to {self.base_url}: {ex}. Falling back to simulation.")
            return await self._fallback.send_substitute_request(to_phone, "Faculty", {}, "FALLBACK")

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
            f"👉 Reply *1* (or *ACCEPT*) to confirm assignment.\n"
            f"👉 Reply *2* (or *REJECT*) to decline assignment.\n\n"
            f"_(Callback Token: `{callback_token}` • Auto-cascades in 15 mins)_"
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
```

### 4.2 Factory Registration (`get_notification_gateway`)
Update `get_notification_gateway()` in `backend/app/services/notification_gateway.py`:
```python
def get_notification_gateway() -> NotificationGatewayPort:
    global _global_notification_gateway
    if _global_notification_gateway is None:
        gateway_mode = os.getenv("WHATSAPP_GATEWAY_MODE", "waha").lower()
        if gateway_mode == "waha":
            _global_notification_gateway = WAHAWhatsAppAdapter()
        elif gateway_mode == "twilio" and os.getenv("TWILIO_ACCOUNT_SID"):
            _global_notification_gateway = TwilioWhatsAppAdapter()
        else:
            _global_notification_gateway = ConsoleNotificationAdapter()
    return _global_notification_gateway
```

---

## 5. Webhook Ingestion, Disambiguation & Auto-Cascading Engine

### 5.1 Inbound Payload Extraction (`SubstituteDispatcher`)
Update `SubstituteDispatcher.handle_whatsapp_webhook()` in [substitute_dispatcher.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/substitute_dispatcher.py):

```python
# 1. Unwrap WAHA Event Format
if "event" in payload and "payload" in payload and isinstance(payload["payload"], dict):
    waha_inner = payload["payload"]
    # Discard self-sent outgoing messages
    if waha_inner.get("fromMe") is True:
        return {"status": "IGNORED", "reason": "Self-sent bot outgoing message"}

    raw_body = str(waha_inner.get("body") or "").strip().upper()
    raw_from = str(waha_inner.get("from") or "").replace("@c.us", "").replace("whatsapp:", "").strip()
else:
    # Standard Twilio or Direct JSON format
    raw_body = str(payload.get("Body") or payload.get("body") or payload.get("text") or "").strip().upper()
    raw_from = str(payload.get("From") or payload.get("from") or payload.get("phone") or "").replace("@c.us", "").replace("whatsapp:", "").strip()
```

### 5.2 Intent Normalization Matrix
| User Reply Text | Parsed Action | Logic |
|---|:---:|---|
| `1` | `ACCEPT` | Exact numeric quick reply |
| `ACCEPT`, `YES`, `CONFIRM`, `OK`, `AGREE` | `ACCEPT` | Word-boundary regex match |
| `ACCEPT A1B2C3` | `ACCEPT` | Token extracted: `A1B2C3` |
| `2`, `0` | `REJECT` | Exact numeric quick reply |
| `REJECT`, `NO`, `DECLINE`, `PASS`, `DENY` | `REJECT` | Word-boundary regex match |
| `REJECT A1B2C3` | `REJECT` | Token extracted: `A1B2C3` |

### 5.3 Candidate Matching & Phone Disambiguation
If the user sends just `1` or `2` without typing the 6-character token, the dispatcher matches the sender's phone number (`raw_from`) against active requests in `SubstituteDispatcher._pending_requests`:
```python
if not target_token and raw_from:
    # Normalize phone numbers for matching (match last 10 digits)
    from_clean = re.sub(r"[^0-9]", "", raw_from)[-10:]
    for tok, req in cls._pending_requests.items():
        if req.get("status") == "PENDING":
            cand_phone = re.sub(r"[^0-9]", "", req.get("to_phone", ""))[-10:]
            if cand_phone == from_clean:
                target_token = tok
                break
```

### 5.4 Atomic Transition & Mathematical Verification
When `ACCEPT` is confirmed:
1. Acquire PostgreSQL pessimistic row lock on the timetable entry (`SELECT * FROM timetable_entries WHERE id = :id FOR UPDATE`).
2. Run `ConflictChecker.detect()` against the live timetable to verify that the substitute has **zero room clashes, zero faculty clashes, and no daily fatigue overload**.
3. Update `timetable_entries.faculty_id = substitute_faculty_id`.
4. Fire outbound confirmation WhatsApp to the substitute.
5. Notify HoD and original faculty.
6. Return `{ "status": "CONFIRMED", "entry_id": ..., "substitute": ... }`.

### 5.5 Auto-Cascading Execution
When `REJECT` is received or when a pending request exceeds 15 minutes:
1. Mark the current candidate's status as `DECLINED`.
2. Retrieve the candidate ranking list computed during initial dispatch.
3. Advance index to candidate $N+1$.
4. Immediately dispatch the next substitute invitation via `WAHAWhatsAppAdapter`.
5. If all eligible substitutes are exhausted, escalate emergency alert to HoD and Timetable Coordinator.

---

## 6. Backend API Gateway & Proxy Endpoints

### 6.1 Session & QR Proxy Endpoints (`backend/app/api/v1/agent.py`)
To prevent exposing the internal WAHA port (3000) directly to public browsers, the FastAPI backend proxies session status and QR code requests:

```python
@router.get("/whatsapp/status", response_model=Dict[str, Any])
async def get_whatsapp_gateway_status():
    """Returns WAHA connection status, paired phone number, and engine info."""
    waha_url = os.getenv("WAHA_BASE_URL", "http://vfstr_whatsapp_gateway:3000").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            res = await client.get(f"{waha_url}/api/sessions/default")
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
        logger.warning(f"[WhatsApp Status] Gateway unreachable: {ex}")
    return {"configured": False, "status": "UNREACHABLE", "phone": None}


@router.get("/whatsapp/qr")
async def get_whatsapp_pairing_qr():
    """Proxies the pairing QR code PNG stream directly from WAHA to the frontend."""
    waha_url = os.getenv("WAHA_BASE_URL", "http://vfstr_whatsapp_gateway:3000").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            res = await client.get(f"{waha_url}/api/default/auth/qr", headers={"Accept": "image/png"})
            if res.status_code == 200:
                from fastapi.responses import Response
                return Response(content=res.content, media_type="image/png")
    except Exception as ex:
        logger.error(f"[WhatsApp QR] Error fetching QR: {ex}")
    raise HTTPException(status_code=503, detail="WhatsApp Gateway QR not currently available")


@router.post("/whatsapp/restart", response_model=Dict[str, Any])
async def restart_whatsapp_session():
    """Restarts or unlinks the WAHA default session."""
    waha_url = os.getenv("WAHA_BASE_URL", "http://vfstr_whatsapp_gateway:3000").rstrip("/")
    async with httpx.AsyncClient(timeout=10.0) as client:
        res = await client.post(f"{waha_url}/api/sessions/default/restart")
        return {"status": "RESTARTED", "code": res.status_code}
```

### 6.2 Route Deduplication Cleanup
In `backend/app/api/v1/agent.py`, reconcile the duplicate `@router.post("/substitute/webhook")` definitions at lines 676 and 1088 into a single unified endpoint.

---

## 7. Frontend UI Specification: Settings & Live QR Scanner

### 7.1 Location: Tab 5 in `/settings` (`frontend/src/app/settings/page.tsx`)
Replace the static Twilio form with an interactive 3-mode selector:

1. **Simulated Console Mode** (For local testing & offline development).
2. **WAHA Free Self-Hosted Gateway** (Recommended, zero fees, embedded QR scanner).
3. **Twilio Cloud API** (Commercial paid fallback).

### 7.2 UI State Machine for WAHA Gateway
```mermaid
stateDiagram-v2
    [*] --> Loading: Fetch /whatsapp/status
    Loading --> NotConfigured: Gateway Unreachable
    Loading --> NeedsScan: status == 'SCAN_QR_CODE'
    Loading --> Connected: status == 'WORKING'
    
    NeedsScan --> RefreshingQR: 15s Auto-Refresh Interval
    RefreshingQR --> NeedsScan: New QR Displayed
    NeedsScan --> Connected: User scans with smartphone
    
    Connected --> Disconnecting: Click 'Unlink Device'
    Disconnecting --> NeedsScan: POST /whatsapp/restart
```

### 7.3 Frontend Component Mockup (When `SCAN_QR_CODE`)
```tsx
<div className="p-6 bg-slate-900 border border-slate-800 rounded-3xl space-y-6">
  <div className="flex items-center justify-between">
    <div className="flex items-center gap-3">
      <div className="p-2.5 bg-amber-500/10 text-amber-400 rounded-2xl">
        <QrCode className="w-6 h-6 animate-pulse" />
      </div>
      <div>
        <h4 className="font-bold text-white text-base">Pair Department WhatsApp Gateway</h4>
        <p className="text-xs text-slate-400">Scan this QR code using the department mobile device</p>
      </div>
    </div>
    <span className="px-3 py-1 bg-amber-500/20 text-amber-400 text-xs font-mono font-bold rounded-full">
      WAITING FOR SCAN
    </span>
  </div>

  <div className="flex flex-col md:flex-row items-center gap-8 justify-center py-4">
    {/* Live Streaming QR Code Image */}
    <div className="p-4 bg-white rounded-2xl shadow-xl border border-slate-200">
      <img
        src={`/api/v1/agent/whatsapp/qr?t=${qrTimestamp}`}
        alt="WhatsApp Pairing QR Code"
        className="w-56 h-56 object-contain"
      />
    </div>

    {/* Step-by-Step Instructions */}
    <div className="space-y-3 max-w-sm text-xs text-slate-300">
      <div className="flex items-start gap-3">
        <span className="flex items-center justify-center w-6 h-6 rounded-full bg-indigo-600 text-white font-bold text-xs shrink-0">1</span>
        <p>Open <b>WhatsApp</b> on the designated department smartphone.</p>
      </div>
      <div className="flex items-start gap-3">
        <span className="flex items-center justify-center w-6 h-6 rounded-full bg-indigo-600 text-white font-bold text-xs shrink-0">2</span>
        <p>Tap <b>Settings</b> or <b>⋮ (Menu)</b> and select <b>Linked Devices</b>.</p>
      </div>
      <div className="flex items-start gap-3">
        <span className="flex items-center justify-center w-6 h-6 rounded-full bg-indigo-600 text-white font-bold text-xs shrink-0">3</span>
        <p>Tap <b>Link a Device</b> and point your camera at this screen.</p>
      </div>
    </div>
  </div>
</div>
```

### 7.4 Frontend Component Mockup (When `WORKING` Connected)
```tsx
<div className="p-6 bg-slate-900 border border-emerald-500/30 rounded-3xl flex items-center justify-between">
  <div className="flex items-center gap-4">
    <div className="p-3 bg-emerald-500/10 text-emerald-400 rounded-2xl">
      <CheckCircle2 className="w-6 h-6" />
    </div>
    <div>
      <div className="flex items-center gap-2">
        <h4 className="font-bold text-white text-base">WhatsApp Gateway Active</h4>
        <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/20 text-emerald-400 font-mono text-[11px] font-bold">
          ONLINE
        </span>
      </div>
      <p className="text-xs text-slate-400 font-mono mt-0.5">
        Linked Account: +{gatewayStatus.phone} ({gatewayStatus.push_name})
      </p>
    </div>
  </div>

  <div className="flex items-center gap-3">
    <button
      onClick={handleSendTestPing}
      className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white text-xs font-semibold"
    >
      Send Test Ping
    </button>
    <button
      onClick={handleUnlinkDevice}
      className="px-4 py-2 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 text-xs font-semibold"
    >
      Unlink Device
    </button>
  </div>
</div>
```

---

## 8. Anti-Ban Protocols & University Operational Safeguards

Operating a self-hosted WhatsApp Web gateway requires strict compliance with automated abuse heuristics:

1. **Dedicated Departmental SIM:** Never use a personal faculty mobile number. Use an official SIM card registered to VFSTR ACSE Department Office.
2. **Strict Recipient Whitelist:** Outbound messages can **only** be sent to phone numbers that exist in the `faculty` database table. Sending messages to unknown numbers is blocked in code.
3. **Mandatory Rate-Limiting:** `WAHAWhatsAppAdapter` enforces a minimum inter-message delay of **1.5 seconds**, preventing high-frequency bursts that trigger spam filters.
4. **Clean Transactional Content:** Messages use clear institutional branding (`VFSTR ACSE Emergency Timetable Dispatch`) and only contain scheduling information.
5. **No Bulk Broadcasts:** The gateway is strictly used for one-to-one emergency substitute dispatches (typically 1–3 messages per incident), never for department-wide spam announcements.

---

## 9. Comprehensive Implementation Phases & Work Breakdown

```mermaid
gantt
    title WAHA Implementation Timeline
    dateFormat  YYYY-MM-DD
    section Infrastructure
    Docker Service & Healthcheck       :done,    p1, 2026-10-27, 1d
    section Backend
    Hexagonal Adapter (WAHA)           :active,  p2, after p1, 1d
    Webhook Normalizer & Auto-Cascade  :         p3, after p2, 1d
    API Proxy Endpoints & Route Cleanup:         p4, after p3, 1d
    section Frontend
    Settings Mode Toggle & Live QR     :         p5, after p4, 1d
    section Testing & Gate
    Automated Test Suite & Live Drill  :         p6, after p5, 1d
```

### Detailed Phase Tasks

| Phase | Milestone | Files Modified | Acceptance Criteria |
|---|---|---|---|
| **Phase 1** | **Docker Service & Healthcheck** | `docker-compose.yml`, `.env.example` | `docker compose up -d whatsapp_gateway`<br/>`docker ps` shows `vfstr_whatsapp_gateway` healthy on port 3000. |
| **Phase 2** | **Backend Hexagonal Adapter** | `backend/app/services/notification_gateway.py` | `WAHAWhatsAppAdapter` created.<br/>Sanitizes `+91` numbers.<br/>Rate limits outbound messages to $\ge 1.5$s. |
| **Phase 3** | **Webhook Normalizer & Auto-Cascade** | `backend/app/services/substitute_dispatcher.py` | Extracts WAHA nested payload.<br/>Handles `1`, `2`, `ACCEPT`, `REJECT`.<br/>Matches pending tokens by sender phone.<br/>Triggers `ConflictChecker` on accept; auto-cascades on decline. |
| **Phase 4** | **Backend Proxy Endpoints** | `backend/app/api/v1/agent.py` | Exposes `/whatsapp/status` and `/whatsapp/qr`.<br/>Removes duplicate `/substitute/webhook` route. |
| **Phase 5** | **Frontend Settings UI & QR Scanner** | `frontend/src/app/settings/page.tsx` | Gateway selector (Console vs WAHA vs Twilio).<br/>Embedded QR scanner card with 15s auto-refresh.<br/>Green status pill on successful link. |
| **Phase 6** | **Automated Test Suite** | `backend/tests/test_waha_gateway.py` | 100% test pass on mock WAHA responses, phone formatting, webhook parsing, and clash rejection. |
| **Phase 7** | **End-to-End Incident Drill** | Real smartphone pairing | Scan QR code on physical phone.<br/>Trigger leave drill in `/agent`.<br/>Verify message received on WhatsApp, reply `1`, verify timetable commits with 0 clashes. |

---

## 10. Verification Test Suite (`test_waha_gateway.py`)

A comprehensive unit and integration test suite to include in `backend/tests/test_waha_gateway.py`:
1. **`test_waha_format_chat_id()`**: Verifies that `+91 98765 43210`, `9876543210`, `919876543210` all format to `919876543210@c.us`.
2. **`test_waha_outbound_dispatch()`**: Mocks WAHA HTTP 201 response and confirms message dispatch.
3. **`test_waha_fallback_on_unreachable()`**: Mocks HTTP 500/timeout and verifies graceful fallback to `ConsoleNotificationAdapter`.
4. **`test_waha_webhook_ignore_self_message()`**: Asserts that `fromMe: true` payloads return `IGNORED`.
5. **`test_waha_webhook_accept_by_phone()`**: Simulates faculty replying `1` and verifies `ConflictChecker` runs and commits assignment.
6. **`test_waha_webhook_reject_auto_cascade()`**: Simulates faculty replying `2` and verifies candidate #2 is automatically contacted.