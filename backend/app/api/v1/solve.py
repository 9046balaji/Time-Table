from fastapi import APIRouter, WebSocket, HTTPException, Depends, Header, status
from typing import Dict, Any, List
import asyncio
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from backend.solver.csat_solver import CPSATSolver, SolverConfig
from app.schemas.solve import ScopedSolverRequest
from app.services.solve_service import SolveService
from app.core.database import get_db
from app.core.auth import get_current_user, require_roles
from app.services.durable_solve_jobs import get_job, job_payload, request_cancel
from app.core.calendar_limits import MAX_CALENDAR_PERIODS

router = APIRouter()


class SuggestCascadeRequest(BaseModel):
    entries: List[Dict[str, Any]]
    target_index: int = Field(ge=0)
    desired_day: str
    desired_period: int = Field(ge=1, le=MAX_CALENDAR_PERIODS)
    desired_room: str
    rooms: List[Dict[str, Any]]
    max_suggestions: int = Field(default=3, ge=1, le=5)
    max_depth: int = Field(default=3, ge=1, le=5)


def _require_institution_id(db: AsyncSession) -> int:
    institution_id = db.info.get("institution_id")
    if type(institution_id) is not int or institution_id < 1:
        raise HTTPException(status_code=401, detail="Authenticated institution context is required")
    return institution_id


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=Dict[str, Any])
async def trigger_solver(
    config: ScopedSolverRequest,
    db: AsyncSession = Depends(get_db),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key header is required")
    from app.api.v1.solve_jobs import enqueue_solve_config_with_readiness
    return await enqueue_solve_config_with_readiness(config, db, idempotency_key.strip())


@router.post("/benchmark", response_model=Dict[str, Any])
async def benchmark_solver(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Run full-scale CP-SAT benchmark test generating timetables for 44 sections and 72 faculty."""
    return await SolveService.run_benchmark_suite()


@router.post("/suggest", response_model=Dict[str, Any])
async def suggest_cascade_moves(
    req: SuggestCascadeRequest,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Compute bounded depth<=3 ripple cascade suggestions for interactive timetable edits."""
    solver = CPSATSolver(SolverConfig())
    return await asyncio.to_thread(
        solver.suggest_cascade_moves,
        current_entries=req.entries,
        target_index=req.target_index,
        desired_day=req.desired_day,
        desired_period=req.desired_period,
        desired_room_code=req.desired_room,
        available_rooms=req.rooms,
        max_suggestions=req.max_suggestions,
        max_depth=req.max_depth,
    )


@router.get("/{run_id}/status", response_model=Dict[str, Any])
async def get_solver_status(run_id: str, db: AsyncSession = Depends(get_db)):
    institution_id = _require_institution_id(db)
    job = await get_job(db, institution_id, run_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Solver run not found.")
    return job_payload(job)


@router.post("/{run_id}/abort", response_model=Dict[str, Any])
async def abort_solver_run(
    run_id: str,
    db: AsyncSession = Depends(get_db),
    _actor: Dict[str, Any] = Depends(require_roles(["DEPT_COORDINATOR", "ADMIN"])),
):
    institution_id = _require_institution_id(db)
    job = await request_cancel(db, institution_id, run_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Active solver run not found or already finished.")
    return job_payload(job)


@router.websocket("/{run_id}/stream")
async def websocket_solver_stream(
    websocket: WebSocket,
    run_id: str,
    after_sequence: int = 0,
):
    from app.api.v1.solve_jobs import stream_solve_job
    await stream_solve_job(websocket, run_id, after_sequence=after_sequence)
