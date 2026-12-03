"""Hash and lock generated timetable rows for publication-time drift checks."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.timetable import TimetableEntry
from app.models.timetable_entry_faculty import TimetableEntryFaculty
from backend.solver.diagnostics import canonical_snapshot_sha256


TIMETABLE_OUTPUT_SNAPSHOT_KEY = "timetable_output_snapshot_v1"
_ADVISORY_LOCK_NAMESPACE = 82719412
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


async def lock_timetable_output_version(
    session: AsyncSession,
    *,
    institution_id: int,
    version_id: int,
) -> None:
    """Serialize output writes and publish verification for one version."""
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("institution_id must be a positive integer")
    if type(version_id) is not int or version_id < 1:
        raise ValueError("version_id must be a positive integer")
    dialect = getattr(getattr(session, "bind", None), "dialect", None)
    if getattr(dialect, "name", None) == "postgresql":
        await session.execute(
            text("SELECT pg_catalog.pg_advisory_xact_lock(:namespace, :version_id)"),
            {"namespace": _ADVISORY_LOCK_NAMESPACE, "version_id": version_id},
        )


async def build_timetable_output_snapshot(
    session: AsyncSession,
    *,
    institution_id: int,
    version_id: int,
) -> dict[str, Any]:
    """Hash the exact persisted entry and faculty-link rows for a version."""
    entry_rows = (await session.execute(
        select(
            TimetableEntry.id,
            TimetableEntry.institution_id,
            TimetableEntry.timetable_version_id,
            TimetableEntry.section_id,
            TimetableEntry.subject_id,
            TimetableEntry.room_id,
            TimetableEntry.time_slot_id,
            TimetableEntry.faculty_ids,
            TimetableEntry.entry_type,
            TimetableEntry.is_global_sync,
            TimetableEntry.span_periods,
            TimetableEntry.raw_subject_text,
            TimetableEntry.raw_room_text,
            TimetableEntry.version_token,
        ).where(
            TimetableEntry.institution_id == institution_id,
            TimetableEntry.timetable_version_id == version_id,
        ).order_by(TimetableEntry.id)
    )).mappings().all()
    faculty_rows = (await session.execute(
        select(
            TimetableEntryFaculty.id,
            TimetableEntryFaculty.institution_id,
            TimetableEntryFaculty.timetable_entry_id,
            TimetableEntryFaculty.faculty_id,
            TimetableEntryFaculty.role_type,
        ).join(
            TimetableEntry,
            (TimetableEntry.id == TimetableEntryFaculty.timetable_entry_id)
            & (TimetableEntry.institution_id == TimetableEntryFaculty.institution_id),
        ).where(
            TimetableEntryFaculty.institution_id == institution_id,
            TimetableEntry.timetable_version_id == version_id,
        ).order_by(
            TimetableEntryFaculty.timetable_entry_id,
            TimetableEntryFaculty.faculty_id,
            TimetableEntryFaculty.id,
        )
    )).mappings().all()

    material = {
        "institution_id": institution_id,
        "version_id": version_id,
        "entries": [dict(row) for row in entry_rows],
        "faculty_assignments": [dict(row) for row in faculty_rows],
    }
    payload = {
        "schema_version": 1,
        "status": "HASHED",
        "institution_id": institution_id,
        "version_id": version_id,
        "entry_count": len(entry_rows),
        "faculty_assignment_count": len(faculty_rows),
        "output_sha256": canonical_snapshot_sha256(material),
    }
    return {**payload, "snapshot_sha256": canonical_snapshot_sha256(payload)}


def verify_timetable_output_snapshot(
    snapshot: Any,
    *,
    institution_id: int,
    version_id: int,
) -> bool:
    if not isinstance(snapshot, Mapping):
        return False
    digest = snapshot.get("snapshot_sha256")
    output_digest = snapshot.get("output_sha256")
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        return False
    if not isinstance(output_digest, str) or not _SHA256.fullmatch(output_digest):
        return False
    if snapshot.get("schema_version") != 1 or snapshot.get("status") != "HASHED":
        return False
    if snapshot.get("institution_id") != institution_id or snapshot.get("version_id") != version_id:
        return False
    for key in ("entry_count", "faculty_assignment_count"):
        value = snapshot.get(key)
        if type(value) is not int or value < 0:
            return False
    payload = {key: value for key, value in snapshot.items() if key != "snapshot_sha256"}
    return digest == canonical_snapshot_sha256(payload)


async def assert_timetable_output_matches_snapshot(
    session: AsyncSession,
    *,
    institution_id: int,
    version_id: int,
    snapshot: Any,
) -> None:
    if not verify_timetable_output_snapshot(
        snapshot, institution_id=institution_id, version_id=version_id,
    ):
        raise HTTPException(
            status_code=422,
            detail="TIMETABLE_OUTPUT_SNAPSHOT_TAMPERED: The persisted output integrity manifest is invalid or bound to another version.",
        )
    await lock_timetable_output_version(
        session, institution_id=institution_id, version_id=version_id,
    )
    current = await build_timetable_output_snapshot(
        session, institution_id=institution_id, version_id=version_id,
    )
    if current["output_sha256"] != snapshot.get("output_sha256"):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "TIMETABLE_OUTPUT_STALE",
                "message": "The persisted timetable entries or faculty links changed after generation. Regenerate or review the version before publishing.",
                "bound_output_sha256": snapshot.get("output_sha256"),
                "current_output_sha256": current["output_sha256"],
            },
        )
