"""Typed, non-canonical identity binding for roomless class-only drafts.

This is intentionally separate from TeachingSession: no venue, faculty role,
calendar recurrence, or approval is implied by a class-period placement.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class RoomlessClassPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entry_id: int = Field(gt=0)
    institution_id: int = Field(gt=0)
    section_id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    section_subject_id: int = Field(gt=0)
    component_type: str = Field(pattern=r"^(L|T|P)$")
    time_slot_id: int = Field(gt=0)
    day: str = Field(min_length=1, max_length=16)
    period: int = Field(gt=0)


class RoomlessClassPlacementSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: str = "roomless-class-placement/1"
    acceptance_profile: str = "PROVISIONAL_CLASS_COVERAGE_ONLY"
    time_basis: str = "LEGACY_TIME_SLOT_IDENTITY_ONLY"
    room_assignment_status: str = "OUT_OF_SCOPE"
    staffing_status: str = "UNVERIFIED"
    publishable: bool = False
    placements: list[RoomlessClassPlacement]
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def unique_row_identities(self):
        if not self.placements:
            raise ValueError("roomless placement snapshot must contain at least one row")
        for attr in ("entry_id",):
            values = [getattr(p, attr) for p in self.placements]
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate {attr} in roomless placement snapshot")
        keys = [(p.section_id, p.time_slot_id) for p in self.placements]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate section/time-slot placement")
        tenants = {p.institution_id for p in self.placements}
        if len(tenants) != 1:
            raise ValueError("roomless placements must belong to one institution")
        return self


def _canonical_digest(placements: list[dict[str, Any]]) -> str:
    raw = json.dumps(placements, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_roomless_class_placement_snapshot(pairs: list[tuple[Any, Any]]) -> dict[str, Any]:
    """Bind persisted rows to exact source section-subject + period identities.

    Each pair is `(TimetableEntry, original_candidate_dict)`, after DB flush.
    No source identity is guessed and physical/staffing fields must be absent.
    """
    placements: list[dict[str, Any]] = []
    for row, candidate in pairs:
        if getattr(row, "room_id", None) is not None or getattr(row, "faculty_ids", None) is not None:
            raise ValueError("roomless placement rows must have no physical room or faculty assignment")
        entry_id = getattr(row, "id", None)
        institution_id = getattr(row, "institution_id", None)
        section_id = getattr(row, "section_id", None)
        subject_id = getattr(row, "subject_id", None)
        time_slot_id = getattr(row, "time_slot_id", None)
        source_id = candidate.get("section_subject_record_id")
        activity = str(candidate.get("activity_type") or candidate.get("entry_type") or "").upper()
        day = str(candidate.get("day") or "").upper()
        period = candidate.get("period")
        if any(value is None for value in (entry_id, institution_id, section_id, subject_id, time_slot_id, source_id, period)):
            raise ValueError("roomless placement is missing persisted or source identity")
        if activity not in {"L", "T", "P"}:
            raise ValueError("roomless placement has an unsupported component type")
        if not day or int(period) <= 0:
            raise ValueError("roomless placement has invalid day/period identity")
        placements.append({
            "entry_id": int(entry_id), "institution_id": int(institution_id),
            "section_id": int(section_id), "subject_id": int(subject_id),
            "section_subject_id": int(source_id), "component_type": activity,
            "time_slot_id": int(time_slot_id), "day": day, "period": int(period),
        })
    placements.sort(key=lambda p: (p["section_id"], p["time_slot_id"], p["entry_id"]))
    snapshot = {
        "schema_version": "roomless-class-placement/1",
        "acceptance_profile": "PROVISIONAL_CLASS_COVERAGE_ONLY",
        "time_basis": "LEGACY_TIME_SLOT_IDENTITY_ONLY",
        "room_assignment_status": "OUT_OF_SCOPE",
        "staffing_status": "UNVERIFIED",
        "publishable": False,
        "placements": placements,
        "sha256": _canonical_digest(placements),
    }
    return RoomlessClassPlacementSnapshot.model_validate(snapshot).model_dump(mode="json")


def verify_roomless_class_placement_snapshot(snapshot: Any, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate digest and exact row parity; return a typed JSON-safe snapshot."""
    typed = RoomlessClassPlacementSnapshot.model_validate(snapshot)
    placements = [item.model_dump(mode="json") for item in typed.placements]
    if _canonical_digest(placements) != typed.sha256:
        raise ValueError("roomless placement snapshot digest mismatch")
    by_id = {int(row["id"]): row for row in rows if row.get("id") is not None}
    if len(by_id) != len(rows) or len(by_id) != len(placements):
        raise ValueError("roomless placement snapshot row count mismatch")
    for item in placements:
        row = by_id.get(item["entry_id"])
        if row is None:
            raise ValueError("roomless placement references a missing persisted row")
        for field in ("institution_id", "section_id", "subject_id", "time_slot_id", "day", "period"):
            if row.get(field) != item[field]:
                raise ValueError(f"roomless placement {field} mismatch")
        if row.get("room_id") is not None or row.get("faculty_ids"):
            raise ValueError("persisted row violates roomless/staffing-unverified profile")
    return typed.model_dump(mode="json")


def slice_roomless_class_placement_snapshot(snapshot: dict[str, Any], section_ids: set[int]) -> dict[str, Any] | None:
    """Create a digest-valid section slice for the timetable read API."""
    typed = RoomlessClassPlacementSnapshot.model_validate(snapshot)
    placements = [p.model_dump(mode="json") for p in typed.placements if p.section_id in section_ids]
    if not placements:
        return None
    payload = typed.model_dump(mode="json")
    payload["placements"] = placements
    payload["sha256"] = _canonical_digest(placements)
    # A section-specific read may contain only one institution and still obey
    # the original structural identity constraints.
    return RoomlessClassPlacementSnapshot.model_validate(payload).model_dump(mode="json")
