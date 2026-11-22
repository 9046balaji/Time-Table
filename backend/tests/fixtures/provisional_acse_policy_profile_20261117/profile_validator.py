"""Fail-closed validation for the verification-only ACSE evidence profile.

This module is intentionally outside production packages. It validates a
review artifact; it cannot create or return an approved solver snapshot.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NoReturn
from dataclasses import dataclass


ROOT = Path(__file__).resolve().parents[4]
PROFILE_PATH = Path(__file__).with_name("profile.json")
EXPECTED_TOPICS = {
    "COUNSELLING", "YEAR3_SL", "YEAR4_SL", "CREDITS", "LIBRARY", "SAT_P8",
    "LAB_SPAN", "WEEKLY_QUOTAS", "MINORS", "GPU_ROOMS", "TAS", "RELIEF",
    "BELL_TIMES",
}
PROFILE_STATUSES = {"DRAFT/UNAPPROVED", "UNSET"}
NEVER_AUTHORITY_KEYS = {"approved", "approved_by", "approved_at", "approved_date", "approved_value", "is_approved"}


class ProvisionalProfileError(ValueError):
    """The profile is malformed or attempts to represent authority."""


@dataclass(frozen=True)
class SyntheticPolicyScenario:
    """Explicitly selected scenario values for test code only.

    The object intentionally has no mapping/get interface expected by the
    production policy compiler. Values are serialized internally and only
    returned by the explicit ``for_test`` accessor.
    """

    scenario_id: str
    profile_version: str
    _selection_json: str
    authority_status: str = "NOT_APPROVED"
    scenario_status: str = "SYNTHETIC_TEST_ONLY"
    solver_approved: bool = False
    publishable: bool = False

    def __post_init__(self) -> None:
        if (self.authority_status != "NOT_APPROVED"
                or self.scenario_status != "SYNTHETIC_TEST_ONLY"
                or self.solver_approved is not False
                or self.publishable is not False):
            raise ProvisionalProfileError("Synthetic scenario authority and publication flags are immutable false")

    def for_test(self, topic: str) -> Any:
        """Return a copy of an explicitly selected value for a test/simulation."""
        entry = json.loads(self._selection_json).get(topic.upper())
        if entry is None:
            raise ProvisionalProfileError(f"No explicit synthetic selection for {topic}")
        if entry["choice"] == "UNSET":
            raise ProvisionalProfileError(f"{topic} is explicitly UNSET in this synthetic scenario")
        return entry["value"]

    def unresolved_topics(self) -> list[str]:
        entries = json.loads(self._selection_json)
        # No selection path approves any topic, so every one remains
        # unresolved for institutional use, including profile candidates.
        return sorted(entries)

    def as_approved_solver_snapshot(self) -> NoReturn:
        raise ProvisionalProfileError("Synthetic scenarios cannot become approved solver snapshots")

    def as_publishable_result(self) -> NoReturn:
        raise ProvisionalProfileError("Synthetic scenarios cannot become publishable timetable results")


def build_synthetic_scenario(
    profile: Any, selections: dict[str, str], *, scenario_id: str,
) -> SyntheticPolicyScenario:
    """Select explicit draft alternatives/fallbacks without granting authority.

    Every P02 topic must be selected as ``profile_candidate``, a named
    ``candidate_alternative`` ID, ``synthetic_test_fallback``, or ``UNSET``.
    The resulting type cannot masquerade as the production snapshot class.
    """
    validated = validate_profile(profile)
    if not isinstance(scenario_id, str) or not scenario_id.startswith("synthetic-") or len(scenario_id) < 12:
        raise ProvisionalProfileError("Scenario ID must be explicitly synthetic (synthetic- prefix)")
    if not isinstance(selections, dict) or set(selections) != EXPECTED_TOPICS:
        raise ProvisionalProfileError("Select an explicit candidate, fallback or UNSET for all thirteen topics")
    normalized = {topic.upper(): choice for topic, choice in selections.items()}
    records: dict[str, dict[str, Any]] = {}
    for topic in sorted(EXPECTED_TOPICS):
        choice = normalized[topic]
        topic_record = validated["topics"][topic]
        configuration = validated["topic_configurations"][topic]
        if choice == "profile_candidate":
            value = topic_record["candidate_parameters"]
            if value is None:
                raise ProvisionalProfileError(f"{topic} has no complete typed profile candidate")
            source_status = "DRAFT/UNAPPROVED"
        elif choice == "synthetic_test_fallback":
            fallback = configuration["synthetic_test_fallback"]
            value = fallback.get("value")
            if value is None:
                raise ProvisionalProfileError(f"{topic} test fallback does not provide a value")
            source_status = "TEST_FIXTURE_ONLY_NOT_APPROVED"
        elif choice == "UNSET":
            value = None
            source_status = "UNSET"
        else:
            selected = next((item for item in configuration["candidate_alternatives"]
                             if item["id"] == choice), None)
            if selected is None:
                raise ProvisionalProfileError(f"Unknown candidate selection for {topic}: {choice}")
            value = selected["draft_candidate"]
            source_status = "DRAFT_ALTERNATIVE_NOT_APPROVED"
        records[topic] = {
            "choice": choice,
            "value": value,
            "authority_status": source_status,
            "provenance": topic_record["provenance"],
        }
    return SyntheticPolicyScenario(
        scenario_id=scenario_id,
        profile_version=str(validated["profile_version"]),
        _selection_json=json.dumps(records, sort_keys=True, separators=(",", ":")),
    )


def _walk(value: Any):
    if isinstance(value, dict):
        for key, nested in value.items():
            yield str(key).lower(), nested
            yield from _walk(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _walk(nested)


def validate_profile(profile: Any, *, verify_sources: bool = True) -> dict[str, Any]:
    if not isinstance(profile, dict):
        raise ProvisionalProfileError("Profile root must be an object")
    if profile.get("schema") != "vfstr.acse.provisional-policy-profile" or profile.get("schema_version") != 1:
        raise ProvisionalProfileError("Unsupported provisional profile schema")
    if profile.get("profile_status") != "DRAFT/UNAPPROVED":
        raise ProvisionalProfileError("A provisional profile must remain DRAFT/UNAPPROVED")
    if profile.get("source_authority_status") != "HISTORICAL_EVIDENCE_ONLY_NO_CURRENT_SIGNED_APPROVAL":
        raise ProvisionalProfileError("Historical evidence cannot represent current approval authority")
    forbidden = NEVER_AUTHORITY_KEYS.intersection(key for key, _ in _walk(profile))
    if forbidden:
        raise ProvisionalProfileError(f"Profile contains forbidden approval fields: {sorted(forbidden)}")

    scope = profile.get("scope")
    if not isinstance(scope, dict) or scope.get("scope_status") != "UNSET":
        raise ProvisionalProfileError("Institution/year/effective scope must remain explicitly UNSET")
    if any(scope.get(key) is not None for key in (
        "academic_year_id", "academic_year_label", "effective_from", "effective_to",
        "section_ids", "program_codes", "components",
    )):
        raise ProvisionalProfileError("Unapproved scope dimensions must not be populated")

    topics = profile.get("topics")
    if not isinstance(topics, dict) or set(topics) != EXPECTED_TOPICS:
        raise ProvisionalProfileError("Profile must contain exactly the thirteen registered P02 topics")
    candidates = []
    for topic, entry in topics.items():
        if not isinstance(entry, dict) or entry.get("status") not in PROFILE_STATUSES:
            raise ProvisionalProfileError(f"{topic} must be DRAFT/UNAPPROVED or UNSET")
        parameters = entry.get("candidate_parameters")
        if entry["status"] == "UNSET" and parameters is not None:
            raise ProvisionalProfileError(f"UNSET topic {topic} cannot carry candidate parameters")
        if entry["status"] == "DRAFT/UNAPPROVED":
            if not isinstance(parameters, dict):
                raise ProvisionalProfileError(f"Draft topic {topic} must identify its candidate parameter object")
            candidates.append((topic, parameters))
        if not isinstance(entry.get("provenance"), list) or not entry["provenance"]:
            raise ProvisionalProfileError(f"Topic {topic} must include source provenance")
        for source in entry["provenance"]:
            if not isinstance(source, dict) or not all(source.get(key) for key in ("file", "sheet", "cells", "meaning")):
                raise ProvisionalProfileError(f"Topic {topic} has incomplete source provenance")
            if verify_sources and not (ROOT / source["file"]).is_file():
                raise ProvisionalProfileError(f"Topic {topic} source file does not exist: {source['file']}")

    configurations = profile.get("topic_configurations")
    if not isinstance(configurations, dict) or set(configurations) != EXPECTED_TOPICS:
        raise ProvisionalProfileError("Every P02 topic needs an explicit draft configuration or blocking placeholder")
    for topic, configuration in configurations.items():
        if not isinstance(configuration, dict) or not configuration.get("state"):
            raise ProvisionalProfileError(f"Topic {topic} has no configuration state")
        if not configuration.get("blocking_placeholder"):
            raise ProvisionalProfileError(f"Topic {topic} must explain what blocks approval/use")
        if not configuration.get("confidence"):
            raise ProvisionalProfileError(f"Topic {topic} must state confidence and its limitation")
        fallback = configuration.get("synthetic_test_fallback")
        if not isinstance(fallback, dict) or fallback.get("fixture_only") is not True:
            raise ProvisionalProfileError(f"Topic {topic} must label synthetic fallback values as test-only")
        reference = str(fallback.get("reference", "")).split("::", 1)[0]
        if not reference or (verify_sources and not (ROOT / reference).is_file()):
            raise ProvisionalProfileError(f"Topic {topic} has an invalid synthetic fallback reference")
        alternatives = configuration.get("candidate_alternatives")
        if not isinstance(alternatives, list) or not alternatives:
            raise ProvisionalProfileError(f"Topic {topic} must record a named candidate or explicit alternative")
        topic_sources = topics[topic]["provenance"]
        for alternative in alternatives:
            if not isinstance(alternative, dict) or not all(
                alternative.get(key) for key in ("id", "draft_candidate", "source_cells", "interpretation")
            ):
                raise ProvisionalProfileError(f"Topic {topic} has an incomplete named alternative")
            cell_ref = str(alternative["source_cells"])
            if "!" in cell_ref:
                sheet, cells = cell_ref.rsplit("!", 1)
                has_source = any(src.get("sheet") == sheet and src.get("cells") == cells
                                 for src in topic_sources)
            else:
                has_source = any(src.get("cells") == cell_ref for src in topic_sources)
            if not has_source:
                raise ProvisionalProfileError(f"Topic {topic} alternative lacks exact workbook cell provenance: {cell_ref}")
        expected_ref = f"#/topics/{topic}/candidate_parameters" if topics[topic]["candidate_parameters"] is not None else None
        if configuration.get("candidate_parameter_ref") != expected_ref:
            raise ProvisionalProfileError(f"Topic {topic} candidate parameter reference does not match its approval state")

    if {topic for topic, _ in candidates} != {"LAB_SPAN", "MINORS"}:
        raise ProvisionalProfileError("Only the two explicitly evidence-supported candidates may be populated")
    # Ensure the candidates use P02's typed parameter shape. A schema-valid
    # proposal remains unapproved; this check is not policy execution evidence.
    from app.services.academic_policy_compiler import _validate_policy_parameters

    for topic, parameters in candidates:
        try:
            _validate_policy_parameters(topic, parameters)
        except Exception as exc:
            raise ProvisionalProfileError(f"Invalid candidate parameter shape for {topic}: {exc}") from exc
    return profile


def load_profile(path: Path = PROFILE_PATH, *, verify_sources: bool = True) -> dict[str, Any]:
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ProvisionalProfileError(f"Could not read provisional profile: {exc}") from exc
    return validate_profile(profile, verify_sources=verify_sources)


def as_approved_solver_snapshot(_profile: Any) -> NoReturn:
    """Profiles cannot authorize policy or be promoted to solver snapshots."""
    raise ProvisionalProfileError(
        "A verification-only provisional profile is never an approved solver snapshot; "
        "use the authenticated P02 approval workflow."
    )
