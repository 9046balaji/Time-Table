"""Consistent metrics at public generation and repair boundaries."""
from functools import wraps
from time import monotonic
from pydantic import BaseModel


class RepairOutcome(BaseModel):
    requested_solver: str = ""
    actual_executed_solver: str | None = None
    selection_reason: str = ""
    fallback_reason: str | None = None
    optimality_scope: str = "NONE"
    soft_penalty: int | float | str = "NOT_EVALUATED"
    soft_penalty_metric: str = "NOT_EVALUATED"
    soft_penalty_status: str = "NOT_EVALUATED"
    elapsed_seconds: float = 0.0


def measured(engine):
    def decorate(fn):
        @wraps(fn)
        def run(*args, **kwargs):
            start = monotonic()
            requested = engine
            if engine == "HIERARCHICAL":
                cfg = kwargs.get("config") or (args[8] if len(args)>8 else None)
                if kwargs.get("use_beam_search", getattr(cfg, "use_beam_search", False)):
                    requested = "BEAM"
                elif getattr(cfg, "solver_mode", None) == "two_stage":
                    requested = "TWO_STAGE"
            result = fn(*args, **kwargs)
            data = result if isinstance(result, dict) else vars(result)
            diag = data.get("solver_diagnostics") or {}
            actual = data.get("actual_executed_solver") or requested
            reason = data.get("fallback_reason") or diag.get("fallback_reason")
            if reason == "ROOM_OUTAGE":
                actual = data.get("actual_executed_solver")
            if requested == "TWO_STAGE" and not reason and any(
                    stage.get("lns_recovery") for stage in data.get("manifest", ())):
                reason = "NEIGHBORHOOD_RECOVERY"
            if data.get("status") == "NOT_EVALUATED" and not data.get("actual_executed_solver"):
                actual = None
            raw_sel_reason = (
                data.get("selection_reason")
                or diag.get("selection_reason")
                or (diag.get("dispatch") or {}).get("selection_reason")
            )
            if not raw_sel_reason:
                raw_sel_reason = "UNSPECIFIED_" + requested
            raw_soft_penalty = data.get("soft_penalty")
            is_numeric_penalty = isinstance(raw_soft_penalty, (int, float)) and not isinstance(raw_soft_penalty, bool)
            soft_penalty_val = raw_soft_penalty if is_numeric_penalty else "NOT_EVALUATED"
            soft_penalty_status = "MEASURED" if is_numeric_penalty else "NOT_EVALUATED"
            soft_penalty_metric = (
                data.get("soft_penalty_metric")
                or ("UNSPECIFIED" if is_numeric_penalty else "NOT_EVALUATED")
            )
            fields = dict(requested_solver=requested, actual_executed_solver=actual,
                          selection_reason=raw_sel_reason,
                          fallback_reason=reason, optimality_scope=data.get("optimality_scope") or "NONE",
                          soft_penalty=soft_penalty_val,
                          soft_penalty_metric=soft_penalty_metric,
                          soft_penalty_status=soft_penalty_status,
                          elapsed_seconds=monotonic()-start)
            for meta_key in ("raw_request", "resolved_mode", "parent_coordinator", "child_engines"):
                val = data.get(meta_key) if meta_key in data else (diag.get("dispatch") or {}).get(meta_key)
                if val is not None:
                    fields[meta_key] = val
            if isinstance(result, dict):
                result.update(fields)
                if engine in ("BEAM","HIERARCHICAL","TWO_STAGE"):
                    result.setdefault("solver_diagnostics",{}).update(fields)
                    result["solver_diagnostics"].setdefault("dispatch",{}).update(fields)
            else:
                for key,value in fields.items():
                    setattr(result,key,value)
            return result
        return run
    return decorate
