"""Request and task-local institution identity.

Only authenticated dependencies or trusted task arguments may set this value.
It is copied into nested async tasks, but never inferred from request data.
"""
from contextvars import ContextVar, Token
from typing import Optional

_institution_id: ContextVar[Optional[int]] = ContextVar("institution_id", default=None)


def current_institution_id() -> Optional[int]:
    return _institution_id.get()


def set_current_institution_id(institution_id: int) -> Token:
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("A valid authenticated institution ID is required")
    return _institution_id.set(institution_id)


def reset_current_institution_id(token: Token) -> None:
    _institution_id.reset(token)
