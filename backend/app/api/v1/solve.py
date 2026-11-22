from fastapi import APIRouter, WebSocket, HTTPException, Depends, Header, status
from typing import Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from backend.solver.csat_solver import SolverConfig
from app.services.solve_service import SolveService
from app.core.database import get_db
from app.core.auth import get_current_user
from app.services.durable_solve_jobs import get_job, job_payload, request_cancel

router = APIRouter()


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=Dict[str, Any])
async def trigger_solver(
    config: SolverConfig = SolverConfig(), db: AsyncSession = Depends(get_db),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
):
    from app.api.v1.solve_jobs import enqueue_solve_config
    return await enqueue_solve_config(config, db, idempotency_key)


@router.post("/benchmark", response_model=Dict[str, Any])
async def benchmark_solver(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Run full-scale CP-SAT benchmark test generating timetables for 44 sections and 72 faculty."""
    return await SolveService.run_benchmark_suite()


@router.get("/{run_id}/status", response_model=Dict[str, Any])
async def get_solver_status(run_id: str, db: AsyncSession = Depends(get_db)):
    institution_id = db.info.get("institution_id")
    job = await get_job(db, institution_id, run_id) if isinstance(institution_id, int) else None
    if job is None:
        raise HTTPException(status_code=404, detail="Solver run not found.")
    return job_payload(job)


@router.post("/{run_id}/abort", response_model=Dict[str, Any])
async def abort_solver_run(run_id: str, db: AsyncSession = Depends(get_db)):
    institution_id = db.info.get("institution_id")
    job = await request_cancel(db, institution_id, run_id) if isinstance(institution_id, int) else None
    if job is None:
        raise HTTPException(status_code=404, detail="Active solver run not found or already finished.")
    return job_payload(job)



@router.websocket("/{run_id}/stream")
async def websocket_solver_stream(websocket: WebSocket, run_id: str):
    from app.api.v1.solve_jobs import stream_solve_job
    await stream_solve_job(websocket, run_id)
