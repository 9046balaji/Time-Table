"""Small PostgreSQL-specific constraint helpers used by tenant models."""

from __future__ import annotations

from typing import Iterable

from sqlalchemy import ForeignKeyConstraint
from sqlalchemy.ext.compiler import compiles


class TenantSetNullForeignKeyConstraint(ForeignKeyConstraint):
    """Composite tenant FK that nulls only nullable relationship columns.

    PostgreSQL 15+ supports a column list for ``ON DELETE SET NULL``. SQLAlchemy
does not currently model that list separately from the FK column list, so this
constraint records it and renders the supported PostgreSQL syntax explicitly.
SQLite cannot express selective SET NULL for a composite FK, so its metadata
schema uses RESTRICT: deleting the parent is blocked rather than nulling the
non-null tenant key. This is a safe local-test equivalent, though it is stricter
than PostgreSQL's detach-on-delete behavior.
    """

    def __init__(self, *args, set_null_columns: Iterable[str], **kwargs):
        columns = tuple(set_null_columns)
        if not columns:
            raise ValueError("set_null_columns must contain at least one column")
        if kwargs.get("ondelete") not in (None, "SET NULL"):
            raise ValueError("TenantSetNullForeignKeyConstraint requires ON DELETE SET NULL")
        kwargs["ondelete"] = "SET NULL"
        self.set_null_columns = columns
        super().__init__(*args, **kwargs)


@compiles(TenantSetNullForeignKeyConstraint, "postgresql")
def _compile_tenant_set_null_postgresql(element, compiler, **kw):
    statement = compiler.visit_foreign_key_constraint(element, **kw)
    action = "ON DELETE SET NULL"
    if action not in statement:
        raise ValueError("Tenant set-null FK did not render an ON DELETE SET NULL action")
    columns = ", ".join(element.set_null_columns)
    return statement.replace(action, f"{action} ({columns})", 1)


@compiles(TenantSetNullForeignKeyConstraint, "sqlite")
def _compile_tenant_set_null_sqlite(element, compiler, **kw):
    statement = compiler.visit_foreign_key_constraint(element, **kw)
    action = "ON DELETE SET NULL"
    if action not in statement:
        raise ValueError("Tenant set-null FK did not render an ON DELETE SET NULL action")
    return statement.replace(action, "ON DELETE RESTRICT", 1)
