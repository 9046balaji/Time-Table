"""Store only allowlisted dispatch values. Callers own the transaction."""
import logging
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert

from app.models.solver_execution import SolverExecution as Row
from backend.solver.dispatch_outcome import RepairOutcome

log = logging.getLogger(__name__)


async def record_execution(db, result, *, solver_status, validation_status, persistence_status,
                           path="wizard", execution_id=None, attempt=1):
    try:
        tenant = db.info.get("institution_id")
        if type(tenant) is not int or tenant <= 0:
            return None
        raw_fields = RepairOutcome.model_validate(result).model_dump()
        if not raw_fields["requested_solver"] or not raw_fields["selection_reason"] or "elapsed_seconds" not in result:
            return None
        allowed_cols = set(Row.__table__.columns.keys())
        fields = {k: v for k, v in raw_fields.items() if k in allowed_cols}
        key = dict(institution_id=tenant, execution_id=execution_id or uuid4(), attempt=attempt, path=path)
        values = dict(**key, **fields, solver_status=solver_status, validation_status=validation_status,
                      persistence_status=persistence_status)
        async with db.begin_nested():
            pg = db.get_bind().dialect.name == "postgresql"
            if pg:
                previous = await db.scalar(text("SHOW lock_timeout"))
                await db.execute(text("SET LOCAL lock_timeout = '100ms'"))
            statement = insert(Row).values(**values).on_conflict_do_nothing().returning(Row.execution_id)
            written = await db.scalar(statement)
            if written is None:
                existing = (await db.execute(select(Row.__table__).filter_by(**key))).mappings().one()
                if any(existing[k] != value for k, value in values.items()):
                    raise ValueError("Conflicting telemetry retry")
            if pg:
                await db.execute(text("SELECT set_config('lock_timeout', :previous, true)"), {"previous": previous})
        return key["execution_id"]
    except Exception as exc:
        log.warning("Solver telemetry unavailable (%s)", type(exc).__name__)
        return None


async def list_executions(db, *, limit=50, execution_id=None, solver=None, status=None,
                          since=None, until=None, cursor=None):
    from sqlalchemy import and_, or_, tuple_
    from datetime import datetime
    from uuid import UUID
    from fastapi import HTTPException
    tenant = db.info.get("institution_id")
    if type(tenant) is not int or tenant <= 0:
        raise HTTPException(403, "Tenant scope required")
    q = select(Row.__table__).where(Row.institution_id == tenant)
    if execution_id:
        q = q.where(Row.execution_id == execution_id)
    if solver:
        q = q.where(Row.actual_executed_solver == solver)
    if status:
        q = q.where(Row.solver_status == status)
    if since:
        q = q.where(Row.recorded_at >= since)
    if until:
        q = q.where(Row.recorded_at < until)
    if cursor:
        try:
            stamp, uid, attempt, path = cursor.split("|", 3)
            stamp = datetime.fromisoformat(stamp)
            if stamp.tzinfo is None:
                raise ValueError
            tail = tuple_(Row.execution_id, Row.attempt, Row.path) > (UUID(uid), int(attempt), path)
        except ValueError:
            raise HTTPException(422, "Invalid telemetry cursor") from None
        q = q.where(or_(Row.recorded_at < stamp, and_(Row.recorded_at == stamp, tail)))
    rows = (await db.execute(q.order_by(Row.recorded_at.desc(), Row.execution_id, Row.attempt, Row.path)
                             .limit(limit + 1))).mappings().all()
    if execution_id and not rows:
        raise HTTPException(404, "Execution unavailable")
    next_cursor = None
    if len(rows) > limit:
        r = rows[limit-1]
        next_cursor = f"{r.recorded_at.isoformat()}|{r.execution_id}|{r.attempt}|{r.path}"
    return {"items": [dict(r) for r in rows[:limit]], "next_cursor": next_cursor}
