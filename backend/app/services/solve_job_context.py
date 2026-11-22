"""Trusted worker-local logical solve-job identity used by commit hooks."""
from contextvars import ContextVar, Token
from typing import Optional

_solve_job_id: ContextVar[Optional[str]] = ContextVar("solve_job_id", default=None)
_solve_job_attempt: ContextVar[Optional[int]] = ContextVar("solve_job_attempt", default=None)


def current_solve_job_id() -> Optional[str]:
    return _solve_job_id.get()


def current_solve_job_attempt() -> Optional[int]:
    return _solve_job_attempt.get()


def set_solve_job_id(job_id: str, attempt: Optional[int] = None) -> tuple[Token, Token]:
    if not isinstance(job_id, str) or not job_id:
        raise ValueError("A valid durable solve job identity is required")
    if attempt is not None and (type(attempt) is not int or attempt < 1):
        raise ValueError("A valid durable solve job attempt is required")
    return _solve_job_id.set(job_id), _solve_job_attempt.set(attempt)


def reset_solve_job_id(tokens: tuple[Token, Token]) -> None:
    job_token, attempt_token = tokens
    _solve_job_id.reset(job_token)
    _solve_job_attempt.reset(attempt_token)
