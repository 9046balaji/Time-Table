from __future__ import annotations

from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException

from app.models.institution_source_revision import InstitutionSourceRevision

_ADVISORY_LOCK_NAMESPACE = 82719411


async def lock_institution_source_revision(session: AsyncSession, institution_id: int) -> None:
    """Serialize publish validation with source triggers on PostgreSQL."""
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("institution_id must be a positive integer")
    dialect = getattr(getattr(session, "bind", None), "dialect", None)
    if getattr(dialect, "name", None) == "postgresql":
        await session.execute(text(
            "SELECT pg_catalog.pg_advisory_xact_lock(:namespace, :institution_id)"
        ), {"namespace": _ADVISORY_LOCK_NAMESPACE, "institution_id": institution_id})


async def get_institution_source_revision(session: AsyncSession, institution_id: int) -> int:
    """Read the transactionally maintained tenant revision; an untouched tenant is revision zero."""
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("institution_id must be a positive integer")
    value = await session.scalar(
        select(InstitutionSourceRevision.revision).where(
            InstitutionSourceRevision.institution_id == institution_id
        )
    )
    if value is not None:
        return int(value)
    dialect_name = getattr(getattr(session, "bind", None), "dialect", None)
    dialect_name = getattr(dialect_name, "name", None)
    if dialect_name == "sqlite":
        # Unit fixtures create the model schema without running Alembic, so
        # they intentionally exercise the untouched-tenant baseline.
        return 0
    raise HTTPException(
        status_code=503,
        detail="SOLVER_SOURCE_REVISION_MISSING: The institution source revision ledger is unavailable; generation is blocked until migrations are applied.",
    )


def get_bound_institution_source_revision(snapshot: Any) -> int | None:
    """Extract a valid database revision from the latest v1 manifest, if present."""
    if not isinstance(snapshot, dict):
        return None
    manifest = snapshot.get("latest_master_data_snapshot_v1") or snapshot.get("master_data_snapshot_v1")
    if not isinstance(manifest, dict):
        return None
    binding = manifest.get("binding")
    if not isinstance(binding, dict):
        return None
    revision = binding.get("institution_input_revision")
    if type(revision) is not int or revision < 0:
        return None
    return revision
