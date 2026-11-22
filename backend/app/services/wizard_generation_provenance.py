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
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_STATUS = re.compile(r"^[A-Za-z0-9_-]{1,100}$")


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
