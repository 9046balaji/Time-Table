import os
import sys
import time
import asyncio
from datetime import datetime, timezone
import psutil  # type: ignore
from uuid import UUID
from app.services.solver_execution import list_executions
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.auth import require_roles
from app.core.database import ensure_websocket_auth, get_db
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.core.redis_cache import RedisCacheManager
from app.core.analytics_request_metrics import get_analytics_request_metrics_shared
from app.services.telemetry_service import TelemetryService, telemetry_ws_manager

router = APIRouter()

_execution_reader = require_roles(["ADMIN", "INSTITUTION_ADMIN", "HOD", "DEPT_COORDINATOR"])


@router.get("/solver-executions")
async def executions(limit: int = Query(50, ge=1, le=100), cursor: Optional[str] = None,
                     solver: Optional[str] = None, status: Optional[str] = None,
                     since: Optional[datetime] = None, until: Optional[datetime] = None,
                     db: AsyncSession = Depends(get_db), actor=Depends(_execution_reader)):
    return await list_executions(db, limit=limit, cursor=cursor, solver=solver, status=status,
                                 since=since, until=until)


@router.get("/solver-executions/{execution_id}")
async def execution(execution_id: UUID, cursor: Optional[str] = None,
                    db: AsyncSession = Depends(get_db), actor=Depends(_execution_reader)):
    return await list_executions(db, execution_id=execution_id, cursor=cursor)

# ---------------------------------------------------------------------------
# Typed cache — starts empty, populated by first real DB query
# ---------------------------------------------------------------------------
_DB_COUNTS_CACHE: Dict[int, Dict[str, Any]] = {}
_PROCESS = psutil.Process(os.getpid())
_START_TIME = time.monotonic()


@router.websocket("/ws")
async def websocket_telemetry_stream(websocket: WebSocket):
    """
    Real-time 1-Hz WebSocket streaming endpoint for live telemetry.
    Streams system health, CP-SAT convergence, and Laya cognitive metrics.
    """
    from starlette.websockets import WebSocketState
    if websocket.client_state == WebSocketState.DISCONNECTED:
        return
    current_user = getattr(websocket.state, "authenticated_user", None)
    if not isinstance(current_user, dict):
        await websocket.close(code=4401, reason="Authentication required")
        return
    user_role = str(current_user.get("role") or "").strip().upper()
    if user_role not in {"ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"}:
        await websocket.close(code=4403, reason="Admin role required")
        return
    institution_id = current_user["institution_id"]
    tenant_token = set_current_institution_id(institution_id)
    try:
        await telemetry_ws_manager.connect(websocket, institution_id)
        first_frame = await TelemetryService.gather_full_telemetry()
        await ensure_websocket_auth(websocket)
        await websocket.send_json(first_frame)
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await ensure_websocket_auth(websocket)
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        telemetry_ws_manager.disconnect(websocket)
    except Exception:
        telemetry_ws_manager.disconnect(websocket)
    finally:
        reset_current_institution_id(tenant_token)


@router.get("/live-full", response_model=Dict[str, Any])
async def get_live_full_telemetry(
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"])),
):
    """
    Returns complete real-time telemetry snapshot across all 5 operational domains:
    1. System & Container Fleet
    2. Database & Redis
        4. CP-SAT Solver Dynamics
    5. Neuro-Symbolic Agent Society
    """
    return await TelemetryService.gather_full_telemetry()


def _format_event_time(cat: Any, now: float) -> tuple[str, float]:
    """Helper to safely format timestamps across PostgreSQL and SQLite test dialects."""
    if cat is None:
        return "Recent", now
    if isinstance(cat, (int, float)):
        try:
            dt = datetime.fromtimestamp(cat, tz=timezone.utc)
            return dt.strftime("%d %b %H:%M"), float(cat)
        except Exception:
            return "Recent", now
    if hasattr(cat, "strftime"):
        try:
            return cat.strftime("%d %b %H:%M"), cat.timestamp()
        except Exception:
            return "Recent", now
    if isinstance(cat, str):
        try:
            dt = datetime.fromisoformat(cat.replace("Z", "+00:00"))
            return dt.strftime("%d %b %H:%M"), dt.timestamp()
        except Exception:
            pass
        return cat[:16], now
    return "Recent", now


@router.get("/events", response_model=List[Dict[str, Any]])
async def get_system_events(
    db: AsyncSession = Depends(get_db),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"])),
):
    """
    Returns the most recent system events derived from real operational data:
    - Physical room clashes and faculty clashes (from clash_reports table)
    - Autonomous repair approval requests (from approval_requests table)
    - IoT edge room & capacity surges (from agent_events table)
    - Operational & emergency events (from agent_events table)
    - Solver run completions / failures (from solver_runs table)
    - Timetable version publications (from timetable_versions table)
    - Substitute dispatch events (from notification_dispatches table)

    Each event has: id, category, title, description, timestamp, type, read, link.
    This endpoint drives the live notification drawer and dashboard activity feed.
    """
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise RuntimeError("Telemetry events require an authenticated institution context")

    events: List[Dict[str, Any]] = []
    now = time.time()
    params = {"inst_id": institution_id}

    # --- 1. Physical room and faculty clashes (Category: Alerts) ---
    try:
        clash_stmt = text("""
            SELECT id, clash_type, severity, message, day, period_id, created_at
            FROM clash_reports
            WHERE institution_id = :inst_id
            ORDER BY id DESC
            LIMIT 6
        """)
        clash_res = await asyncio.wait_for(db.execute(clash_stmt, params), timeout=2.5)
        for row in clash_res.fetchall():
            cid, ctype, sev, msg, day, pid, cat = row
            ts_str, ts_raw = _format_event_time(cat, now)
            is_hard = (sev or "").upper() == "HARD"
            ev_type = "critical" if is_hard else "warning"
            day_str = f" {day}" if day else ""
            p_str = f" Period {pid}" if pid else ""
            title = f"[{ctype or 'Schedule'} Clash]{day_str}{p_str}".strip()
            events.append({
                "id": f"clash-{cid}",
                "category": "Alerts",
                "title": title,
                "description": msg or "Room or Faculty conflict detected in timetable.",
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": ev_type,
                "read": False,
                "link": "/schedule",
            })
    except Exception:
        pass

    # --- 2. Autonomous repair approvals (Category: Alerts) ---
    try:
        approval_stmt = text("""
            SELECT id, risk_level, status, rationale, created_at
            FROM approval_requests
            WHERE institution_id = :inst_id
            ORDER BY id DESC
            LIMIT 6
        """)
        approval_res = await asyncio.wait_for(db.execute(approval_stmt, params), timeout=2.5)
        for row in approval_res.fetchall():
            aid, risk, st, rat, cat = row
            ts_str, ts_raw = _format_event_time(cat, now)
            is_pending = (st or "").lower() == "pending_approval"
            is_high = (risk or "").lower() == "high"
            ev_type = "critical" if (is_high and is_pending) else ("warning" if is_pending else "info")
            title = f"Approval Required ({(risk or 'High').upper()})" if is_pending else f"Action {(st or 'Handled').title()}"
            events.append({
                "id": f"approval-{aid}",
                "category": "Alerts",
                "title": title,
                "description": rat or "Autonomous schedule adjustment proposed.",
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": ev_type,
                "read": not is_pending,
                "link": "/agent",
            })
    except Exception:
        pass

    # --- 3. Software/ERP venue telemetry & capacity surges (Category: Telemetry) ---
    try:
        iot_stmt = text("""
            SELECT id, event_type, source, severity, room_code, summary, created_at
            FROM agent_events
            WHERE institution_id = :inst_id
              AND (
                  event_type IN ('CAPACITY_SURGE', 'ROOM_UNAVAILABLE', 'GPU_LAB_UNAVAILABLE')
                  OR source IN ('TelemetryService', 'CampusDigitalTwinService')
              )
            ORDER BY id DESC
            LIMIT 8
        """)
        iot_res = await asyncio.wait_for(db.execute(iot_stmt, params), timeout=2.5)
        for row in iot_res.fetchall():
            eid, etype, src, sev, room, summ, cat = row
            ts_str, ts_raw = _format_event_time(cat, now)
            sev_lower = (sev or "").lower()
            ev_type = "critical" if sev_lower in ("high", "critical") else ("warning" if sev_lower in ("medium", "warn") else "info")
            clean_etype = (etype or "Venue Event").replace("_", " ").title()
            title = f"Venue Telemetry: Room {room} {clean_etype}" if (room and room != "--") else f"Venue Telemetry: {clean_etype}"
            events.append({
                "id": f"iot-{eid}",
                "category": "IoT",
                "title": title,
                "description": summ or f"ERP/biometric attendance log triggered {clean_etype}.",
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": ev_type,
                "read": False,
                "link": "/telemetry",
            })
    except Exception:
        pass

    # --- 4. Agent operational alerts & emergency leave (Category: Alerts) ---
    try:
        alert_stmt = text("""
            SELECT id, event_type, source, severity, room_code, summary, created_at
            FROM agent_events
            WHERE institution_id = :inst_id
              AND event_type IN ('FACULTY_UNAVAILABLE', 'REPAIR_SUGGESTED', 'SCHEDULE_ROLLED_BACK')
            ORDER BY id DESC
            LIMIT 6
        """)
        alert_res = await asyncio.wait_for(db.execute(alert_stmt, params), timeout=2.5)
        for row in alert_res.fetchall():
            eid, etype, src, sev, room, summ, cat = row
            ts_str, ts_raw = _format_event_time(cat, now)
            sev_lower = (sev or "").lower()
            ev_type = "critical" if sev_lower in ("high", "critical") else "warning"
            clean_etype = (etype or "Operation").replace("_", " ").title()
            link = "/agent?tab=substitute" if etype == "FACULTY_UNAVAILABLE" else "/agent"
            events.append({
                "id": f"agent-{eid}",
                "category": "Alerts",
                "title": f"Operations: {clean_etype}",
                "description": summ or f"Operational event: {clean_etype}.",
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": ev_type,
                "read": False,
                "link": link,
            })
    except Exception:
        pass

    # --- 5. Solver run events (Category: Solver) ---
    try:
        solver_stmt = text("""
            SELECT id, status, fitness_score, hard_violations, soft_violations,
                   runtime_seconds, started_at, completed_at
            FROM solver_runs
            WHERE institution_id = :inst_id
            ORDER BY id DESC
            LIMIT 6
        """)
        res = await asyncio.wait_for(db.execute(solver_stmt, params), timeout=2.5)
        for row in res.fetchall():
            run_id, status, fitness, hv, sv, rt, started_at, completed_at = row
            ts = completed_at or started_at
            ts_str, ts_raw = _format_event_time(ts, now)
            if status == "completed":
                ev_type = "success" if (hv or 0) == 0 else "warning"
                title = "Timetable Generated Successfully" if (hv or 0) == 0 else f"Timetable: {hv} Hard Violation(s)"
                desc = (
                    f"Fitness {round(float(fitness or 0), 1)}% | "
                    f"{hv or 0} hard, {sv or 0} soft violations | {round(float(rt or 0), 1)}s"
                )
            elif status == "failed":
                ev_type = "critical"
                title = "Solver Run Failed"
                desc = f"Run #{run_id} failed after {round(float(rt or 0), 1)}s. Check solver logs."
            elif status == "running":
                ev_type = "info"
                title = "Solver Run In Progress"
                desc = f"Run #{run_id} is currently generating. Started {ts_str}."
            else:
                ev_type = "info"
                title = f"Solver Run #{run_id} — {status.title()}"
                desc = f"Started {ts_str}"

            events.append({
                "id": f"solver-{run_id}",
                "category": "Solver",
                "title": title,
                "description": desc,
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": ev_type,
                "read": status == "completed" and (hv or 0) == 0,
                "link": "/ai-scheduler",
            })
    except Exception:
        pass

    # --- 6. Timetable version events (Category: General) ---
    try:
        ver_stmt = text("""
            SELECT id, version_label as name, is_current as is_working, created_at
            FROM timetable_versions
            WHERE institution_id = :inst_id
            ORDER BY id DESC
            LIMIT 5
        """)
        ver_res = await asyncio.wait_for(db.execute(ver_stmt, params), timeout=2.5)
        for row in ver_res.fetchall():
            ver_id, name, is_working, created_at = row
            ts_str, ts_raw = _format_event_time(created_at, now)
            events.append({
                "id": f"version-{ver_id}",
                "category": "General",
                "title": f"{'[LIVE] ' if is_working else ''}Version {name or ver_id} Published",
                "description": f"Timetable version {ver_id} is {'the active working version' if is_working else 'archived'}.",
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": "success" if is_working else "info",
                "read": not is_working,
                "link": f"/schedule?version_id={ver_id}",
            })
    except Exception:
        pass

    # --- 7. Substitute dispatch events (Category: Alerts) ---
    try:
        subst_stmt = text("""
            SELECT id, change_summary, trigger_source, delivered_count, dispatch_started_at
            FROM notification_dispatches
            WHERE institution_id = :inst_id
            ORDER BY id DESC
            LIMIT 5
        """)
        subst_res = await asyncio.wait_for(db.execute(subst_stmt, params), timeout=2.5)
        for row in subst_res.fetchall():
            d_id, change_summary, trigger_source, delivered_count, created_at = row
            ts_str, ts_raw = _format_event_time(created_at, now)
            ev_type = "success" if (delivered_count or 0) > 0 else "info"
            events.append({
                "id": f"dispatch-{d_id}",
                "category": "Alerts",
                "title": f"Dispatch ({trigger_source})",
                "description": f"{change_summary or 'Timetable update dispatched'}. Delivered: {delivered_count or 0}",
                "timestamp": ts_str,
                "_ts_raw": ts_raw,
                "type": ev_type,
                "read": True,
                "link": "/agent?tab=substitute",
            })
    except Exception:
        pass

    # Sort: unread first, then priority (critical > warning > info > success), then newest first
    priority_rank = {"critical": 0, "warning": 1, "info": 2, "success": 3}
    events.sort(
        key=lambda e: (
            1 if e.get("read") else 0,
            priority_rank.get(e.get("type", "info"), 4),
            -e.get("_ts_raw", 0.0),
        )
    )
    for e in events:
        e.pop("_ts_raw", None)

    return events[:30]


@router.get("/metrics", response_model=Dict[str, Any])
async def get_telemetry_metrics(
    db: AsyncSession = Depends(get_db),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"])),
):
    """
    Returns real-time system telemetry metrics including memory usage, CPU load,
    Redis status, database connection state, and live container uptime.
    """
    memory_info = _PROCESS.memory_info()
    uptime_sec = max(0, int(time.monotonic() - _START_TIME))
    uptime_str = f"Up {uptime_sec // 60}m"

    redis_status = "UNKNOWN"
    try:
        redis_metrics = await RedisCacheManager.get_redis_telemetry_metrics()
        redis_status = "HEALTHY" if redis_metrics.get("status") == "CONNECTED" else "DISCONNECTED"
    except Exception:
        redis_status = "DISCONNECTED"

    from app.core.celery_health import get_celery_worker_status
    celery_status = await get_celery_worker_status()

    # Query counts from database — cached for 60s to prevent connection pool exhaustion
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise RuntimeError("Telemetry metrics require an authenticated institution context")
    tenant_cache = _DB_COUNTS_CACHE.setdefault(institution_id, {"expires_at": 0.0, "data": {}})
    now = time.time()
    db_connected = False
    btree_gist_status = "UNKNOWN"
    registered_tables_count: Optional[int] = None
    if now < tenant_cache.get("expires_at", 0.0) and tenant_cache.get("data"):
        cached = tenant_cache["data"]
        db_connected = bool(cached)
    else:
        cached = tenant_cache.get("data", {})
        try:
            stmt = text("""
                SELECT
                    (SELECT count(*) FROM sections WHERE institution_id = :inst_id),
                    (SELECT count(*) FROM faculty WHERE institution_id = :inst_id),
                    (SELECT count(*) FROM rooms WHERE institution_id = :inst_id),
                    (SELECT count(*) FROM timetable_entries WHERE institution_id = :inst_id),
                    (SELECT count(*) FROM subjects WHERE institution_id = :inst_id),
                    (SELECT json_object_agg(b.code, count_sec) FROM (
                        SELECT b.code, count(s.id) as count_sec
                        FROM branches b JOIN sections s ON s.branch_id = b.id
                        WHERE b.institution_id = :inst_id AND s.institution_id = :inst_id
                        GROUP BY b.code
                    ) b),
                    (SELECT json_object_agg(s.year_level, count_y) FROM (
                        SELECT s.year_level, count(*) as count_y
                        FROM sections s
                        WHERE s.institution_id = :inst_id
                        GROUP BY s.year_level
                    ) s),
                    (SELECT json_object_agg(r.room_type, count_r) FROM (
                        SELECT r.room_type, count(*) as count_r
                        FROM rooms r
                        WHERE r.institution_id = :inst_id
                        GROUP BY r.room_type
                    ) r),
                    (SELECT sum(strength) FROM sections WHERE institution_id = :inst_id AND is_active = true)
            """)
            res = await asyncio.wait_for(db.execute(stmt, {"inst_id": institution_id}), timeout=2.5)
            row = res.first()
            if row:
                db_connected = True
                rooms_by_type: Dict[str, int] = row[7] or {}
                cached = {
                    "total_sections": row[0] or 0,
                    "total_faculty": row[1] or 0,
                    "total_rooms": row[2] or 0,
                    "total_entries": row[3] or 0,
                    "total_subjects": row[4] or 0,
                    "sections_by_branch": row[5] or {},
                    "sections_by_year": row[6] or {},
                    "rooms_by_type": rooms_by_type,
                    "gpu_labs_count": rooms_by_type.get("gpu_lab", 0),
                    "computer_labs_count": rooms_by_type.get("computer_lab", 0),
                    "classrooms_count": rooms_by_type.get("classroom", 0),
                    "total_students": row[8] or 0,
                }
                tenant_cache["expires_at"] = now + 60.0
                tenant_cache["data"] = cached
        except Exception:
            tenant_cache["expires_at"] = now + 15.0

    if db_connected:
        try:
            async with db.begin_nested():
                ext_res = await asyncio.wait_for(
                    db.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")),
                    timeout=1.5,
                )
                btree_gist_status = "ACTIVE" if ext_res.first() is not None else "MISSING"
        except Exception:
            btree_gist_status = "UNKNOWN"
        try:
            async with db.begin_nested():
                tbl_res = await asyncio.wait_for(
                    db.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'")),
                    timeout=1.5,
                )
                tbl_count = tbl_res.scalar()
                if tbl_count is not None:
                    registered_tables_count = int(tbl_count)
        except Exception:
            registered_tables_count = None

    overall_status = "UP" if db_connected and redis_status == "HEALTHY" else "DEGRADED"
    pg_status = "CONNECTED" if db_connected else "DISCONNECTED"

    return {
        "status": overall_status,
        "analytics_requests": await get_analytics_request_metrics_shared(),
        "system": {
            "cpu_percent": round(psutil.cpu_percent(interval=None) or 0.0, 1),
            "memory_mb": round(memory_info.rss / (1024 * 1024), 1),
            "threads_count": _PROCESS.num_threads(),
            "os_platform": sys.platform,
            "uptime_seconds": uptime_sec,
        },
        "services": {
            "postgresql": pg_status,
            "redis_cache": redis_status,
            "btree_gist_extension": btree_gist_status,
            "celery_workers": (
                f"READY ({celery_status['workers']} Worker Active)"
                if celery_status["status"] == "ready"
                else "UNAVAILABLE"
            )
        },
        "database": {
            "registered_tables": registered_tables_count,
            **cached
        },
        "containers": [
            {"name": "backend", "status": "running", "uptime": uptime_str},
            {"name": "frontend", "status": "unknown", "uptime": None},
            {"name": "postgres", "status": "running" if db_connected else "disconnected", "uptime": None},
            {"name": "redis", "status": "running" if redis_status == "HEALTHY" else "disconnected", "uptime": None},
            {"name": "celery_worker", "status": celery_status["status"], "uptime": None},
            {"name": "pgbouncer", "status": "unknown", "uptime": None},
            {"name": "laya_cpu", "status": "unknown", "uptime": None},
            {"name": "nginx", "status": "unknown", "uptime": None},
            {"name": "whatsapp_gateway", "status": "unknown", "uptime": None},
        ],
        "python_version": sys.version.split()[0]
    }


# ---------------------------------------------------------------------------
# Cutover & Staging Certification Audit Endpoint (Admin Only)
# ---------------------------------------------------------------------------
@router.get("/cutover-readiness", response_model=Dict[str, Any], tags=["Telemetry & Health"])
async def get_cutover_readiness(
    db: AsyncSession = Depends(get_db),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"])),
):
    """Run live read-only Phase 2 database, RLS, migration, security, and publication gates."""
    from app.services.cutover_readiness_service import CutoverReadinessService

    return await CutoverReadinessService.evaluate(db)


# ---------------------------------------------------------------------------
# Application Logs Inspection Endpoints (Admin Only)
# ---------------------------------------------------------------------------
@router.get("/logs", tags=["Telemetry & Health"])
async def list_logs(
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"])),
):
    """List all available application log files and their metadata."""
    from app.core.logging_config import list_available_log_files, get_log_dir
    return {
        "status": "success",
        "log_directory": str(get_log_dir()),
        "files": list_available_log_files(),
    }


@router.get("/logs/latest", tags=["Telemetry & Health"])
async def get_latest_logs(
    lines: int = Query(100, ge=1, le=1000),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"])),
):
    """Retrieve the most recent log lines from the latest backend log file."""
    from app.core.logging_config import read_recent_log_lines, get_latest_log_file
    latest_file = get_latest_log_file()
    lines_content = read_recent_log_lines(lines=lines, target_file=latest_file)
    return {
        "file": latest_file.name if latest_file else "unknown",
        "total_lines_returned": len(lines_content),
        "lines": lines_content,
    }


@router.get("/logs/view", tags=["Telemetry & Health"])
async def view_specific_log(
    filename: str,
    lines: int = Query(200, ge=1, le=1000),
    _admin: Dict[str, Any] = Depends(require_roles(["ADMIN", "INSTITUTION_ADMIN", "SUPER_ADMIN"])),
):
    """View lines from a specific log file by filename."""
    from app.core.logging_config import read_recent_log_lines, get_log_dir
    log_dir = get_log_dir()
    safe_name = os.path.basename(filename)
    target = log_dir / safe_name
    if not target.exists() or not target.is_file():
        return {"error": f"Log file '{safe_name}' not found."}

    lines_content = read_recent_log_lines(lines=lines, target_file=target)
    return {
        "file": safe_name,
        "total_lines_returned": len(lines_content),
        "lines": lines_content,
    }

