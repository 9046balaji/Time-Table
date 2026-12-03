"""Hash-only provenance envelope for timetable-version snapshots.

The canonical P04 session contract is not available on the legacy wizard path
because current calendar dates, IDs, and component links are not all
authoritative. This helper preserves the hashes/statuses that the route has
already measured, without copying solver inputs or pretending that a digest is
an immutable master-data version or an academic approval.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from backend.solver.diagnostics import canonical_snapshot_sha256


GENERATION_PROVENANCE_KEY = "generation_provenance_v1"
MASTER_DATA_SNAPSHOT_KEY = "master_data_snapshot_v1"
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_STATUS = re.compile(r"^[A-Za-z0-9_-]{1,100}$")

_MASTER_DATA_GROUPS: dict[str, tuple[str, ...]] = {
    "section_demand": ("section_inputs", "course_inputs"),
    "faculty_and_availability": (
        "faculty_subject_map", "faculty_weekly_caps", "faculty_daily_caps",
        "faculty_availability", "faculty_cadres", "faculty_subject_preferences",
        "leadership_faculty_names", "blocked_faculty_slots",
    ),
    "rooms_and_profiles": ("room_inputs", "blocked_room_slots"),
    "subject_profiles_and_assignments": ("course_inputs", "faculty_subject_map", "combined_groups"),
    "policy_and_constraints": (
        "approved_policy_sha256", "solver_config", "max_classes_per_teacher_per_day",
        "locked_sections", "active_custom_rules", "warm_start_hints",
    ),
    "incremental_baseline": (
        "incremental_baseline_status", "incremental_target_version_id",
        "incremental_baseline_sha256",
    ),
    # The solver's own certificate hashes profiles/rules loaded inside the
    # solver boundary which are not all materialized by the wizard API layer.
    "solver_boundary_profiles": ("solver_certificate_sha256",),
}


def _digest(value: Any) -> str | None:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        return None
    return value.lower()


def _status(value: Any) -> str:
    if not isinstance(value, str):
        return "unavailable"
    cleaned = value.strip()
    if not cleaned:
        return "unavailable"
    return cleaned if _STATUS.fullmatch(cleaned) else "unavailable_noncanonical_status"


def _nonnegative_count(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        count = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return count if count >= 0 else None


def build_wizard_generation_provenance(
    solver_diagnostics: Any,
) -> dict[str, Any]:
    """Extract and integrity-check only safe hashes/statuses from diagnostics.

    The output is suitable for a new ``TimetableVersion.constraint_config_snapshot``
    under ``generation_provenance_v1``. It intentionally excludes institution
    IDs, source rows, solver inputs, room/faculty names, and request contents.
    """
    diagnostics = solver_diagnostics if isinstance(solver_diagnostics, Mapping) else {}
    raw = diagnostics.get("api_provenance")
    if not isinstance(raw, Mapping):
        return {
            "schema_version": 1,
            "status": "UNAVAILABLE",
            "integrity_status": "NOT_CHECKED",
            "reason": "api_provenance_missing",
            "api_provenance_sha256": None,
            "request": {"status": "unavailable", "validated_request_sha256": None},
            "policy": {"status": "unavailable", "policy_sha256": None},
            "calendar": {
                "status": "unavailable", "calendar_sha256": None,
                "teaching_slot_count": None, "blocked_interval_count": None,
            },
            "source": {
                "status": "unavailable", "solver_input_sha256": None,
                "derived_solver_input_sha256": None,
                "snapshot_id_status": "unavailable",
            },
        }

    raw_payload = dict(raw)
    declared_digest = _digest(raw_payload.pop("provenance_sha256", None))
    computed_digest = canonical_snapshot_sha256(raw_payload)
    integrity_status = "VERIFIED" if declared_digest == computed_digest else "INVALID"

    def section(name: str) -> Mapping[str, Any]:
        value = raw.get(name)
        return value if isinstance(value, Mapping) else {}

    request = section("request")
    policy = section("policy")
    calendar = section("calendar")
    source = section("source")
    tenant = section("tenant")

    safe_provenance = {
        "schema_version": 1,
        "status": "HASHED_PROVENANCE_AVAILABLE" if integrity_status == "VERIFIED" else "PROVENANCE_UNVERIFIED",
        "integrity_status": integrity_status,
        "reason": None if integrity_status == "VERIFIED" else "api_provenance_digest_mismatch",
        "api_provenance_sha256": declared_digest if integrity_status == "VERIFIED" else None,
        "tenant_status": _status(tenant.get("status")),
        "request": {
            "status": _status(request.get("status")),
            "validated_request_sha256": _digest(request.get("validated_request_sha256")),
        },
        "policy": {
            "status": _status(policy.get("status")),
            "policy_sha256": _digest(policy.get("policy_sha256")),
            "authority_status": _status(policy.get("institutional_authority_status")),
        },
        "calendar": {
            "status": _status(calendar.get("status")),
            "calendar_sha256": _digest(calendar.get("calendar_sha256")),
            "teaching_slot_count": _nonnegative_count(calendar.get("teaching_slot_count")),
            "blocked_interval_count": _nonnegative_count(calendar.get("blocked_interval_count")),
        },
        "source": {
            "status": _status(source.get("status")),
            "solver_input_sha256": _digest(source.get("solver_input_sha256")),
            "derived_solver_input_sha256": _digest(source.get("derived_solver_input_sha256")),
            "snapshot_id_status": _status(source.get("snapshot_id_status")),
        },
    }
    return safe_provenance


def add_wizard_generation_provenance(
    constraint_config_snapshot: Mapping[str, Any] | None,
    solver_diagnostics: Any,
) -> dict[str, Any]:
    """Return a copied new-version snapshot with the safe provenance envelope.

    Callers should use this only when constructing a new version. Existing
    version snapshots are protected/immutable and must not be rewritten through
    this helper during incremental generation.
    """
    if constraint_config_snapshot is None:
        snapshot: dict[str, Any] = {}
    elif isinstance(constraint_config_snapshot, Mapping):
        snapshot = deepcopy(dict(constraint_config_snapshot))
    else:
        raise TypeError("constraint_config_snapshot must be a mapping or None")
    snapshot[GENERATION_PROVENANCE_KEY] = build_wizard_generation_provenance(solver_diagnostics)
    return snapshot


def build_master_data_snapshot(
    solver_source_snapshot: Any,
    *,
    job_id: str | None = None,
    version_id: int | None = None,
    solver_certificate_sha256: str | None = None,
    source_revision: str | None = None,
) -> dict[str, Any]:
    """Build a privacy-preserving, hash-only manifest of solver master inputs.

    Source row values are never copied into a version. Each manifest group is
    hashed independently for useful audit attribution, while ``source_sha256``
    binds the complete pre-solver source payload. The root digest binds those
    hashes to the optional durable job, timetable version, and solver input
    certificate digest. This is an integrity envelope, not a digital signature.
    """
    source = solver_source_snapshot if isinstance(solver_source_snapshot, Mapping) else {}
    certificate_digest = _digest(solver_certificate_sha256)
    grouped_source = dict(source)
    if certificate_digest:
        grouped_source["solver_certificate_sha256"] = certificate_digest
    groups: dict[str, dict[str, Any]] = {}
    unavailable: list[str] = []
    for group_name, fields in _MASTER_DATA_GROUPS.items():
        material = {field: grouped_source[field] for field in fields if field in grouped_source}
        if not material:
            unavailable.append(group_name)
            groups[group_name] = {
                "status": "UNAVAILABLE",
                "source_fields": [],
                "sha256": None,
            }
            continue
        groups[group_name] = {
            "status": "HASHED",
            "source_fields": sorted(material),
            "sha256": canonical_snapshot_sha256(material),
        }

    try:
        source_digest = canonical_snapshot_sha256(source) if source else None
    except Exception:
        source_digest = None
    if source_digest is None:
        unavailable.append("complete_solver_source")

    normalized_job_id = job_id.strip() if isinstance(job_id, str) else None
    if normalized_job_id and len(normalized_job_id) > 128:
        normalized_job_id = None
    normalized_version_id = version_id if type(version_id) is int and version_id > 0 else None
    institution_input_revision = source.get("institution_input_revision")
    if type(institution_input_revision) is not int or institution_input_revision < 0:
        institution_input_revision = None
    normalized_revision = source_revision.strip() if isinstance(source_revision, str) else None
    if (not normalized_revision or len(normalized_revision) > 160
            or not re.fullmatch(r"[A-Za-z0-9._:/;+\-=]{1,160}", normalized_revision)):
        normalized_revision = None
    base = {
        "schema_version": 1,
        "status": "HASHED" if source_digest else "UNAVAILABLE",
        "source_sha256": source_digest,
        "groups": groups,
        "unavailable_groups": sorted(set(unavailable)),
        "binding": {
            "job_id": normalized_job_id,
            "version_id": normalized_version_id,
            "solver_certificate_sha256": certificate_digest,
            "certificate_status": "BOUND" if certificate_digest else "UNAVAILABLE",
            "source_revision": normalized_revision,
            "source_revision_status": "AVAILABLE_FROM_BUILD_ENV" if normalized_revision else "UNAVAILABLE",
            "institution_input_revision": institution_input_revision,
            "institution_input_revision_status": "BOUND" if institution_input_revision is not None else "UNAVAILABLE",
        },
    }
    return {**base, "snapshot_sha256": canonical_snapshot_sha256(base)}


def add_master_data_snapshot(
    constraint_config_snapshot: Mapping[str, Any] | None,
    solver_source_snapshot: Any,
    *,
    job_id: str | None = None,
    version_id: int | None = None,
    solver_certificate_sha256: str | None = None,
    source_revision: str | None = None,
) -> dict[str, Any]:
    """Copy a constraint snapshot and attach a hash-only master-data manifest."""
    if constraint_config_snapshot is None:
        snapshot: dict[str, Any] = {}
    elif isinstance(constraint_config_snapshot, Mapping):
        snapshot = deepcopy(dict(constraint_config_snapshot))
    else:
        raise TypeError("constraint_config_snapshot must be a mapping or None")
    snapshot[MASTER_DATA_SNAPSHOT_KEY] = build_master_data_snapshot(
        solver_source_snapshot,
        job_id=job_id,
        version_id=version_id,
        solver_certificate_sha256=solver_certificate_sha256,
        source_revision=source_revision,
    )
    return snapshot


def add_incremental_policy_update(
    constraint_config_snapshot: Mapping[str, Any] | None,
    *,
    solver_run_id: int,
    policy_sha256: str,
    policy_provenance: str,
    academic_year_id: int,
) -> dict[str, Any]:
    """Append new-run policy evidence without rewriting the version's baseline snapshot."""
    if type(solver_run_id) is not int or solver_run_id < 1:
        raise ValueError("solver_run_id must be a positive integer")
    if type(academic_year_id) is not int or academic_year_id < 1:
        raise ValueError("academic_year_id must be a positive integer")
    digest = _digest(policy_sha256)
    if digest is None:
        raise ValueError("policy_sha256 must be a SHA-256 digest")
    if not isinstance(policy_provenance, str) or not _STATUS.fullmatch(policy_provenance):
        raise ValueError("policy_provenance must be a canonical status token")
    if constraint_config_snapshot is None:
        snapshot: dict[str, Any] = {}
    elif isinstance(constraint_config_snapshot, Mapping):
        snapshot = deepcopy(dict(constraint_config_snapshot))
    else:
        raise TypeError("constraint_config_snapshot must be a mapping or None")
    history = snapshot.get("incremental_policy_updates")
    history = list(history) if isinstance(history, list) else []
    history.append({
        "solver_run_id": solver_run_id,
        "approved_policy_sha256": digest,
        "approved_policy_provenance": policy_provenance,
        "academic_year_id": academic_year_id,
    })
    snapshot["incremental_policy_updates"] = history
    return snapshot


def append_master_data_snapshot_history(
    constraint_config_snapshot: Mapping[str, Any] | None,
    current_snapshot: Mapping[str, Any],
) -> dict[str, Any]:
    """Record the latest incremental solve manifest while retaining every prior digest."""
    if not verify_master_data_snapshot(current_snapshot):
        raise ValueError("current master-data snapshot must have a valid digest")
    if constraint_config_snapshot is None:
        snapshot: dict[str, Any] = {}
    elif isinstance(constraint_config_snapshot, Mapping):
        snapshot = deepcopy(dict(constraint_config_snapshot))
    else:
        raise TypeError("constraint_config_snapshot must be a mapping or None")

    history = snapshot.get("master_data_snapshot_history_v1")
    if isinstance(history, list):
        normalized_history = deepcopy(history)
    else:
        normalized_history = []
        baseline = snapshot.get(MASTER_DATA_SNAPSHOT_KEY)
        latest = snapshot.get("latest_master_data_snapshot_v1")
        for previous in (baseline, latest):
            if (isinstance(previous, Mapping)
                    and verify_master_data_snapshot(previous)
                    and all(item.get("snapshot_sha256") != previous.get("snapshot_sha256")
                            for item in normalized_history if isinstance(item, Mapping))):
                normalized_history.append(deepcopy(dict(previous)))

    if not any(
        isinstance(item, Mapping)
        and item.get("snapshot_sha256") == current_snapshot.get("snapshot_sha256")
        for item in normalized_history
    ):
        normalized_history.append(deepcopy(dict(current_snapshot)))
    snapshot["master_data_snapshot_history_v1"] = normalized_history
    snapshot["master_data_snapshot_history_sha256"] = canonical_snapshot_sha256([
        item.get("snapshot_sha256") for item in normalized_history if isinstance(item, Mapping)
    ])
    snapshot["latest_master_data_snapshot_v1"] = deepcopy(dict(current_snapshot))
    return snapshot


def verify_master_data_snapshot(snapshot: Any) -> bool:
    """Verify a hash-only source manifest without mutation; legacy absence is handled by callers."""
    if not isinstance(snapshot, Mapping):
        return False
    declared_digest = _digest(snapshot.get("snapshot_sha256"))
    groups = snapshot.get("groups")
    binding = snapshot.get("binding")
    if declared_digest is None or not isinstance(groups, Mapping) or not isinstance(binding, Mapping):
        return False
    if set(groups) != set(_MASTER_DATA_GROUPS):
        return False
    payload = {key: value for key, value in snapshot.items() if key != "snapshot_sha256"}
    try:
        if declared_digest != canonical_snapshot_sha256(payload):
            return False
        unavailable = snapshot.get("unavailable_groups")
        if (not isinstance(unavailable, list)
                or any(item not in {*_MASTER_DATA_GROUPS, "complete_solver_source"} for item in unavailable)
                or unavailable != sorted(set(unavailable))):
            return False
        for name, item in groups.items():
            if not isinstance(item, Mapping) or item.get("status") not in {"HASHED", "UNAVAILABLE"}:
                return False
            fields = item.get("source_fields")
            if not isinstance(fields, list) or fields != sorted(set(fields)):
                return False
            if item.get("status") == "HASHED":
                if _digest(item.get("sha256")) is None or not fields:
                    return False
                if name in unavailable:
                    return False
            if item.get("status") == "UNAVAILABLE" and item.get("sha256") is not None:
                return False
            if item.get("status") == "UNAVAILABLE" and name not in unavailable:
                return False
        if snapshot.get("status") not in {"HASHED", "UNAVAILABLE"}:
            return False
        if snapshot.get("status") == "HASHED" and _digest(snapshot.get("source_sha256")) is None:
            return False
        if snapshot.get("status") == "UNAVAILABLE" and snapshot.get("source_sha256") is not None:
            return False
        job_id = binding.get("job_id")
        version_id = binding.get("version_id")
        if job_id is not None and (not isinstance(job_id, str) or not job_id or len(job_id) > 128):
            return False
        if version_id is not None and (type(version_id) is not int or version_id < 1):
            return False
        certificate = binding.get("solver_certificate_sha256")
        if certificate is not None and _digest(certificate) is None:
            return False
        if binding.get("certificate_status") != ("BOUND" if certificate else "UNAVAILABLE"):
            return False
        revision = binding.get("source_revision")
        if revision is not None and (
                not isinstance(revision, str)
                or not re.fullmatch(r"[A-Za-z0-9._:/;+\-=]{1,160}", revision)):
            return False
        if binding.get("source_revision_status") != (
                "AVAILABLE_FROM_BUILD_ENV" if revision else "UNAVAILABLE"):
            return False
        institution_revision = binding.get("institution_input_revision")
        # New v1 manifests must always bind to the database ledger. Historical
        # snapshots without a v1 manifest remain a lifecycle-level legacy
        # compatibility case; a declared v1 manifest without this binding is
        # not publishable.
        if type(institution_revision) is not int or institution_revision < 0:
            return False
        if binding.get("institution_input_revision_status") != "BOUND":
            return False
        return True
    except Exception:
        return False


def build_period_config_snapshot(
    *,
    institution_id: int,
    academic_year_id: int,
    shift_code: str,
    calendar_status: str,
    teaching_slots: Any,
    blocked_intervals: Any,
) -> dict[str, Any]:
    """Create a hash-bound, version-safe snapshot of the exact calendar used by the solver."""
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("institution_id must be a positive integer")
    if type(academic_year_id) is not int or academic_year_id < 1:
        raise ValueError("academic_year_id must be a positive integer")
    normalized_shift = str(shift_code or "").strip().upper()
    if not normalized_shift or len(normalized_shift) > 20:
        raise ValueError("shift_code must contain 1 to 20 characters")
    if not isinstance(teaching_slots, list) or not teaching_slots:
        raise ValueError("a non-empty teaching slot list is required for a calendar snapshot")
    if not isinstance(blocked_intervals, list):
        raise ValueError("blocked_intervals must be a list")

    def normalized_rows(rows: list[Any]) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, Mapping):
                raise ValueError("calendar snapshot rows must be mappings")
            row_shift = str(row.get("shift_id") or normalized_shift).strip().upper()
            if row_shift != normalized_shift:
                raise ValueError("calendar snapshot contains a slot from a different shift")
            if "coordinate_span" in row:
                span = row["coordinate_span"]
                if type(span) is not int or not 1 <= span <= 16:
                    raise ValueError("calendar coordinate_span must be an integer between 1 and 16")
            item = {
                key: row[key]
                for key in (
                    "id", "day", "period", "slot_name", "interval_type",
                    "start_time", "end_time", "start_minutes", "end_minutes",
                    "duration_minutes", "is_blocked", "coordinate_span",
                )
                if key in row
            }
            item["shift_id"] = normalized_shift
            output.append(item)
        return output

    base = {
        "schema_version": 1,
        "institution_id": institution_id,
        "academic_year_id": academic_year_id,
        "shift_code": normalized_shift,
        "calendar_status": _status(calendar_status),
        "teaching_slots": normalized_rows(teaching_slots),
        "blocked_intervals": normalized_rows(blocked_intervals),
    }
    return {**base, "snapshot_sha256": canonical_snapshot_sha256(base)}


def build_multi_shift_period_config_snapshot(
    *,
    institution_id: int,
    academic_year_id: int,
    calendar_status: str,
    shift_calendars: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Create a v2 snapshot keyed by shift without flattening overlapping coordinates.

    This is a storage/provenance format only. Callers must keep mixed-shift
    generation disabled until solver, readiness, persistence and export paths
    consume the shift dimension end to end.
    """
    if type(institution_id) is not int or institution_id < 1:
        raise ValueError("institution_id must be a positive integer")
    if type(academic_year_id) is not int or academic_year_id < 1:
        raise ValueError("academic_year_id must be a positive integer")
    if not isinstance(shift_calendars, Mapping) or not shift_calendars:
        raise ValueError("at least one shift calendar is required")

    normalized: dict[str, dict[str, Any]] = {}
    for raw_shift, calendar in shift_calendars.items():
        shift = str(raw_shift or "").strip().upper()
        if not shift or len(shift) > 20:
            raise ValueError("shift codes must contain 1 to 20 characters")
        if shift in normalized:
            raise ValueError(f"duplicate normalized shift code: {shift}")
        if not isinstance(calendar, Mapping):
            raise ValueError(f"calendar for shift {shift} must be a mapping")
        # Reuse the v1 row validation and canonical normalization. The inner
        # digest is discarded because the v2 outer digest binds the entire map.
        one_shift = build_period_config_snapshot(
            institution_id=institution_id,
            academic_year_id=academic_year_id,
            shift_code=shift,
            calendar_status=calendar_status,
            teaching_slots=calendar.get("teaching_slots"),
            blocked_intervals=calendar.get("blocked_intervals", []),
        )
        normalized[shift] = {
            "teaching_slots": one_shift["teaching_slots"],
            "blocked_intervals": one_shift["blocked_intervals"],
        }

    base = {
        "schema_version": 2,
        "institution_id": institution_id,
        "academic_year_id": academic_year_id,
        "calendar_status": _status(calendar_status),
        "shift_calendars": {shift: normalized[shift] for shift in sorted(normalized)},
    }
    return {**base, "snapshot_sha256": canonical_snapshot_sha256(base)}


def verify_period_config_snapshot(snapshot: Any) -> bool:
    """Verify the canonical digest on a persisted calendar snapshot without mutating it."""
    if not isinstance(snapshot, Mapping):
        return False
    declared_digest = _digest(snapshot.get("snapshot_sha256"))
    if declared_digest is None:
        return False
    payload = {key: value for key, value in snapshot.items() if key != "snapshot_sha256"}
    try:
        if declared_digest != canonical_snapshot_sha256(payload):
            return False
        schema_version = payload.get("schema_version", 1)
        if schema_version == 1:
            # Keep historical v1 validation behavior; the digest binds its
            # flat shift_code/teaching_slots/blocked_intervals payload.
            return True
        if schema_version != 2:
            return False
        calendars = payload.get("shift_calendars")
        if not isinstance(calendars, Mapping) or not calendars:
            return False
        for raw_shift, calendar in calendars.items():
            shift = str(raw_shift or "").strip().upper()
            if not shift or len(shift) > 20 or shift != raw_shift:
                return False
            if not isinstance(calendar, Mapping):
                return False
            teaching = calendar.get("teaching_slots")
            blocked = calendar.get("blocked_intervals")
            if not isinstance(teaching, list) or not teaching or not isinstance(blocked, list):
                return False
            for rows in (teaching, blocked):
                for row in rows:
                    if not isinstance(row, Mapping) or str(row.get("shift_id") or "").strip().upper() != shift:
                        return False
        return True
    except Exception:
        return False
