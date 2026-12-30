"""Typed, non-canonical identity binding for provisional roomless drafts.

This is intentionally separate from TeachingSession. Optional faculty IDs are
source-mapped assignment evidence only; they do not imply policy approval,
availability/workload validation, calendar recurrence, or publishability.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator


# Preserve the solver's activity identity, including aliases, in the digest.
PlacementComponent = Literal[
    "L", "T", "P", "LIBRARY", "LIB", "SL_EL", "SL", "MINORS", "HONORS", "M_H",
    "COUNSELLING", "MENTORING", "CRT", "OE", "OPEN_ELECTIVE", "IKS", "NPTEL",
    "MOOC", "IIC", "IDP",
]
_COMPONENTS = frozenset(get_args(PlacementComponent))


class RoomlessClassPlacement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    entry_id: int = Field(gt=0)
    institution_id: int = Field(gt=0)
    section_id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    section_subject_id: int = Field(gt=0)
    component_type: PlacementComponent
    time_slot_id: int = Field(gt=0)
    day: str = Field(min_length=1, max_length=16)
    period: int = Field(gt=0)
    faculty_ids: list[int] | None = Field(default=None, min_length=1)


class RoomlessClassPlacementSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["roomless-class-placement/1"] = "roomless-class-placement/1"
    acceptance_profile: Literal["PROVISIONAL_CLASS_COVERAGE_ONLY"] = "PROVISIONAL_CLASS_COVERAGE_ONLY"
    time_basis: Literal["LEGACY_TIME_SLOT_IDENTITY_ONLY"] = "LEGACY_TIME_SLOT_IDENTITY_ONLY"
    room_assignment_status: Literal["OUT_OF_SCOPE"] = "OUT_OF_SCOPE"
    staffing_status: Literal["UNVERIFIED"] = "UNVERIFIED"
    publishable: Literal[False] = False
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
        coordinates = [(p.section_id, p.day.strip().upper(), p.period) for p in self.placements]
        if len(coordinates) != len(set(coordinates)):
            raise ValueError("duplicate section/day/period placement")
        tenants = {p.institution_id for p in self.placements}
        if len(tenants) != 1:
            raise ValueError("roomless placements must belong to one institution")
        return self


def _canonical_digest(placements: list[dict[str, Any]]) -> str:
    raw = json.dumps(placements, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_roomless_class_placement_snapshot(
    pairs: list[tuple[Any, Any]], *, allow_faculty_assignments: bool = False,
) -> dict[str, Any]:
    """Bind persisted rows to exact source and period identities.

    Each pair is `(TimetableEntry, original_candidate_dict)`, after DB flush.
    No source identity is guessed. Faculty IDs are included only when explicitly
    enabled and are covered by the same digest as the placement identities.
    """
    placements: list[dict[str, Any]] = []
    for row, candidate in pairs:
        if getattr(row, "room_id", None) is not None:
            raise ValueError("roomless placement rows must have no physical room assignment")
        faculty_ids = getattr(row, "faculty_ids", None)
        if faculty_ids and not allow_faculty_assignments:
            raise ValueError("roomless placement rows must have no faculty assignment")
        entry_id = getattr(row, "id", None)
        institution_id = getattr(row, "institution_id", None)
        section_id = getattr(row, "section_id", None)
        subject_id = getattr(row, "subject_id", None)
        time_slot_id = getattr(row, "time_slot_id", None)
        # Bind the candidate's solver identities to the actual rows flushed by
        # this generation transaction. Without these comparisons a candidate
        # could carry a valid-looking source component ID while referring to a
        # different persisted section/course/period.
        # CP-SAT's public ``section_id`` may be the human-readable selected
        # section key. ``section_record_id`` is the stable database identity
        # intended for persistence parity checks.
        candidate_section_id = candidate.get("section_record_id")
        if candidate_section_id is None:
            candidate_section_id = candidate.get("section_id")
        candidate_subject_id = candidate.get("subject_record_id")
        if candidate_subject_id is None:
            candidate_subject_id = candidate.get("subject_id")
        for field, candidate_value, persisted_value in (
            ("section_id", candidate_section_id, section_id),
            ("subject_id", candidate_subject_id, subject_id),
            ("time_slot_id", candidate.get("time_slot_id"), time_slot_id),
        ):
            if candidate_value is None:
                raise ValueError(f"roomless placement candidate is missing {field}")
            try:
                candidate_value = int(candidate_value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"roomless placement candidate has invalid {field}") from exc
            if persisted_value is None or candidate_value != int(persisted_value):
                raise ValueError(f"roomless placement candidate {field} does not match persisted row")
        source_id = candidate.get("section_subject_record_id")
        activity = str(candidate.get("activity_type", candidate.get("entry_type")) or "").upper()
        day = str(candidate.get("day") or "").upper()
        period = candidate.get("period")
        if any(value is None for value in (entry_id, institution_id, section_id, subject_id, time_slot_id, source_id, period)):
            raise ValueError("roomless placement is missing persisted or source identity")
        if activity not in _COMPONENTS:
            raise ValueError("roomless placement has an unsupported component type")
        if not day or int(period) <= 0:
            raise ValueError("roomless placement has invalid day/period identity")
        placement = {
            "entry_id": int(entry_id), "institution_id": int(institution_id),
            "section_id": int(section_id), "subject_id": int(subject_id),
            "section_subject_id": int(source_id), "component_type": activity,
            "time_slot_id": int(time_slot_id), "day": day, "period": int(period),
        }
        if faculty_ids:
            placement["faculty_ids"] = [int(value) for value in faculty_ids]
        placements.append(placement)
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
    placements = [item.model_dump(mode="json", exclude_none=True) for item in typed.placements]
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
        if row.get("room_id") is not None:
            raise ValueError("persisted row violates roomless class-placement profile")
        actual_faculty = row.get("faculty_ids")
        expected_faculty = item.get("faculty_ids")
        actual_faculty = (
            [int(value) for value in actual_faculty]
            if isinstance(actual_faculty, list) and actual_faculty
            else None
        )
        if actual_faculty != expected_faculty:
            raise ValueError("persisted row faculty assignment does not match placement snapshot")
    return typed.model_dump(mode="json")


def slice_roomless_class_placement_snapshot(snapshot: dict[str, Any], section_ids: set[int]) -> dict[str, Any] | None:
    """Create a digest-valid section slice for the timetable read API."""
    typed = RoomlessClassPlacementSnapshot.model_validate(snapshot)
    placements = [p.model_dump(mode="json", exclude_none=True) for p in typed.placements if p.section_id in section_ids]
    if not placements:
        return None
    payload = typed.model_dump(mode="json")
    payload["placements"] = placements
    payload["sha256"] = _canonical_digest(placements)
    # A section-specific read may contain only one institution and still obey
    # the original structural identity constraints.
    return RoomlessClassPlacementSnapshot.model_validate(payload).model_dump(mode="json")
