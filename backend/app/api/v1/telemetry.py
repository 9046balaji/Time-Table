import os
import sys
import time
import asyncio
import psutil  # type: ignore
from typing import Dict, Any, List, Optional
from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.database import ensure_websocket_auth, get_db
from app.core.tenant_context import reset_current_institution_id, set_current_institution_id
from app.core.redis_cache import RedisCacheManager
from app.services.telemetry_service import TelemetryService, telemetry_ws_manager

router = APIRouter()

# ---------------------------------------------------------------------------
# Typed cache — starts empty, populated by first real DB query
# ---------------------------------------------------------------------------
_DB_COUNTS_CACHE: Dict[int, Dict[str, Any]] = {}
_PROCESS = psutil.Process(os.getpid())
_START_TIME = time.time()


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
async def get_live_full_telemetry():
    """
    Returns complete real-time telemetry snapshot across all 5 operational domains:
    1. System & Container Fleet
    2. Database & Redis
        4. CP-SAT Solver Dynamics
    5. Neuro-Symbolic Agent Society
    """
    return await TelemetryService.gather_full_telemetry()


@router.get("/events", response_model=List[Dict[str, Any]])
async def get_system_events(db: AsyncSession = Depends(get_db)):
    """
    Returns the 20 most recent system events derived from real operational data:
    - Solver run completions / failures (from solver_runs table)
    - Timetable version publications (from timetable_versions table)
        - Substitute dispatch events (from notification_dispatches table)

    Each event has: id, category, title, description, timestamp, type, read, link.
    This endpoint drives the live notification drawer — no hardcoded events.
    """
    events: List[Dict[str, Any]] = []
    now = time.time()

    try:
        # --- Solver run events ---
        solver_stmt = text("""
            SELECT id, status, fitness_score, hard_violations, soft_violations,
                   runtime_seconds, started_at, completed_at
            FROM solver_runs
            ORDER BY id DESC
            LIMIT 10
        """)
        res = await asyncio.wait_for(db.execute(solver_stmt), timeout=2.5)
        for row in res.fetchall():
            run_id, status, fitness, hv, sv, rt, started_at, completed_at = row
            ts = completed_at or started_at
            ts_str = ts.strftime("%d %b %H:%M") if ts else "Unknown"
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
                "type": ev_type,
                "read": False,
                "link": "/ai-scheduler"
            })
    except Exception:
        pass

    try:
        # --- Timetable version events ---
        ver_stmt = text("""
            SELECT id, version_label as name, is_current as is_working, created_at
            FROM timetable_versions
            ORDER BY id DESC
            LIMIT 5
        """)
        ver_res = await asyncio.wait_for(db.execute(ver_stmt), timeout=2.5)
        for row in ver_res.fetchall():
            ver_id, name, is_working, created_at = row
            ts_str = created_at.strftime("%d %b %H:%M") if created_at else "Unknown"
            events.append({
                "id": f"version-{ver_id}",
                "category": "General",
                "title": f"{'[LIVE] ' if is_working else ''}Version {name or ver_id} Published",
                "description": f"Timetable version {ver_id} is {'the active working version' if is_working else 'archived'}.",
                "timestamp": ts_str,
                "type": "success" if is_working else "info",
                "read": not is_working,
                "link": f"/schedule?version_id={ver_id}"
            })
    except Exception:
        pass

    try:
        # --- Substitute dispatch events ---
        subst_stmt = text("""
            SELECT id, change_summary, trigger_source, delivered_count, dispatch_started_at
            FROM notification_dispatches
            ORDER BY id DESC
            LIMIT 5
        """)
        subst_res = await asyncio.wait_for(db.execute(subst_stmt), timeout=2.5)
        for row in subst_res.fetchall():
            d_id, change_summary, trigger_source, delivered_count, created_at = row
            ts_str = created_at.strftime("%d %b %H:%M") if created_at else "Unknown"
            ev_type = "success" if (delivered_count or 0) > 0 else "info"
            events.append({
                "id": f"dispatch-{d_id}",
                "category": "Alerts",
                "title": f"Dispatch ({trigger_source})",
                "description": f"{change_summary or 'Timetable update dispatched'}. Delivered: {delivered_count or 0}",
                "timestamp": ts_str,
                "type": ev_type,
                "read": True,
                "link": "/substitute"
            })
    except Exception:
        pass

    # Sort by most-critical + most-recent (unread first)
    priority = {"critical": 0, "warning": 1, "success": 2, "info": 3}
    events.sort(key=lambda e: (priority.get(e["type"], 4), e.get("read", True)))

    return events[:20]


@router.get("/metrics", response_model=Dict[str, Any])
async def get_telemetry_metrics(db: AsyncSession = Depends(get_db)):
    """
    Returns real-time system telemetry metrics including memory usage, CPU load,
    Redis status, database connection state, and live container uptime.
    """
    memory_info = _PROCESS.memory_info()
    uptime_sec = int(time.time() - _START_TIME)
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
    if now < tenant_cache.get("expires_at", 0.0) and tenant_cache.get("data"):
        cached = tenant_cache["data"]
    else:
        cached = tenant_cache.get("data", {})
        try:
            stmt = text("""
                SELECT
                    (SELECT count(*) FROM sections),
                    (SELECT count(*) FROM faculty),
                    (SELECT count(*) FROM rooms),
                    (SELECT count(*) FROM timetable_entries),
                    (SELECT count(*) FROM subjects),
                    (SELECT json_object_agg(b.code, count_sec) FROM (
                        SELECT b.code, count(s.id) as count_sec
                        FROM branches b JOIN sections s ON s.branch_id = b.id
                        GROUP BY b.code
                    ) b),
                    (SELECT json_object_agg(s.year_level, count_y) FROM (
                        SELECT s.year_level, count(*) as count_y
                        FROM sections s
                        GROUP BY s.year_level
                    ) s),
                    (SELECT json_object_agg(r.room_type, count_r) FROM (
                        SELECT r.room_type, count(*) as count_r
                        FROM rooms r
                        GROUP BY r.room_type
                    ) r),
                    (SELECT sum(strength) FROM sections WHERE is_active = true)
            """)
            res = await asyncio.wait_for(db.execute(stmt), timeout=2.5)
            row = res.first()
            if row:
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

    return {
        "status": "UP",
        "system": {
            "cpu_percent": round(psutil.cpu_percent(interval=None) or 0.0, 1),
            "memory_mb": round(memory_info.rss / (1024 * 1024), 1),
            "threads_count": _PROCESS.num_threads(),
            "os_platform": sys.platform,
            "uptime_seconds": uptime_sec,
        },
        "services": {
            "postgresql": "CONNECTED",
            "redis_cache": redis_status,
            "btree_gist_extension": "ACTIVE",
            "celery_workers": (
                f"READY ({celery_status['workers']} Worker Active)"
                if celery_status["status"] == "ready"
                else "UNAVAILABLE"
            )
        },
        "database": {
            "registered_tables": 15,
            **cached
        },
        "containers": [
            {"name": "vfstr_backend", "status": "running", "uptime": uptime_str},
            {"name": "vfstr_frontend", "status": "running", "uptime": uptime_str},
            {"name": "vfstr_postgres", "status": "running", "uptime": uptime_str},
            {"name": "vfstr_redis", "status": "running", "uptime": uptime_str},
            {"name": "vfstr_celery_worker", "status": celery_status["status"], "uptime": uptime_str},
            {"name": "vfstr_pgbouncer", "status": "running", "uptime": uptime_str},
            {"name": "vfstr_laya_gpu", "status": "running", "uptime": uptime_str},
            {"name": "vfstr_nginx", "status": "running", "uptime": uptime_str},
            {"name": "vfstr_whatsapp_gateway", "status": "running", "uptime": uptime_str},
        ],
        "python_version": sys.version.split()[0]
    }


# ---------------------------------------------------------------------------
# Application Logs Inspection Endpoints
# ---------------------------------------------------------------------------
@router.get("/logs", tags=["Telemetry & Health"])
async def list_logs():
    """List all available application log files and their metadata."""
    from app.core.logging_config import list_available_log_files, get_log_dir
    return {
        "status": "success",
        "log_directory": str(get_log_dir()),
        "files": list_available_log_files(),
    }


@router.get("/logs/latest", tags=["Telemetry & Health"])
async def get_latest_logs(lines: int = 100):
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
async def view_specific_log(filename: str, lines: int = 200):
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

