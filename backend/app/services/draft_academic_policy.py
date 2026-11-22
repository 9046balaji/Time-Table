"""Explicit historical policy candidates for non-publishable class drafts.

This service keeps unapproved historical alternatives in a type that cannot be
used as ``ApprovedAcademicPolicySnapshot``. It is not connected to the normal
policy compiler or solver route. A caller must opt into a fresh
class-coverage-only draft and must keep publication disabled.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NoReturn


PROFILE_SCHEMA = "vfstr.acse.provisional-policy-profile"
PROFILE_VERSION = 1
PROFILE_STATUS = "DRAFT/UNAPPROVED"
PROFILE_AUTHORITY = "HISTORICAL_EVIDENCE_ONLY_NO_CURRENT_SIGNED_APPROVAL"
TOPICS = frozenset({
    "COUNSELLING", "YEAR3_SL", "YEAR4_SL", "CREDITS", "LIBRARY", "SAT_P8",
    "LAB_SPAN", "WEEKLY_QUOTAS", "MINORS", "GPU_ROOMS", "TAS", "RELIEF",
    "BELL_TIMES",
})
_FORBIDDEN_AUTHORITY_KEYS = frozenset({
    "approved", "approved_by", "approved_at", "approved_date", "approved_value", "is_approved",
})


class DraftPolicyScenarioError(ValueError):
    """A candidate profile or explicit class-draft choice is invalid."""


def _canonical_json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise DraftPolicyScenarioError("Candidate profile must contain finite JSON values only") from exc


def _walk_keys(value: Any):
    if isinstance(value, Mapping):
        for key, nested in value.items():
            yield str(key).strip().lower()
            yield from _walk_keys(nested)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            yield from _walk_keys(nested)


def _clone_json(value: Any) -> Any:
    return json.loads(_canonical_json(value))


def _validate_profile(profile: Any) -> dict[str, Any]:
    if not isinstance(profile, Mapping):
        raise DraftPolicyScenarioError("Candidate profile root must be an object")
    result = _clone_json(dict(profile))
    if result.get("schema") != PROFILE_SCHEMA or result.get("schema_version") != PROFILE_VERSION:
        raise DraftPolicyScenarioError("Unsupported historical candidate profile schema")
    if result.get("profile_status") != PROFILE_STATUS:
        raise DraftPolicyScenarioError("Historical candidate profile must remain DRAFT/UNAPPROVED")
    if result.get("source_authority_status") != PROFILE_AUTHORITY:
        raise DraftPolicyScenarioError("Historical evidence cannot represent current approval authority")
    if _FORBIDDEN_AUTHORITY_KEYS.intersection(_walk_keys(result)):
        raise DraftPolicyScenarioError("Candidate profile contains a forbidden approval/authority field")

    scope = result.get("scope")
    if not isinstance(scope, Mapping) or scope.get("scope_status") != "UNSET":
        raise DraftPolicyScenarioError("Institution/semester scope must remain explicitly UNSET")
    if any(scope.get(key) is not None for key in (
        "institution_id", "academic_year_id", "academic_year_label", "effective_from",
        "effective_to", "section_ids", "program_codes", "components",
    )):
        raise DraftPolicyScenarioError("Unapproved scope dimensions cannot be populated")

    topics = result.get("topics")
    configurations = result.get("topic_configurations")
    if not isinstance(topics, Mapping) or set(topics) != TOPICS:
        raise DraftPolicyScenarioError("Profile must contain exactly all thirteen P02 topics")
    if not isinstance(configurations, Mapping) or set(configurations) != TOPICS:
        raise DraftPolicyScenarioError("Every P02 topic needs an explicit candidate configuration")
    for topic in TOPICS:
        topic_record = topics[topic]
        config = configurations[topic]
        if not isinstance(topic_record, Mapping) or topic_record.get("status") not in {"UNSET", PROFILE_STATUS}:
            raise DraftPolicyScenarioError(f"{topic} status must remain UNSET or DRAFT/UNAPPROVED")
        candidate = topic_record.get("candidate_parameters")
        if topic_record["status"] == "UNSET" and candidate is not None:
            raise DraftPolicyScenarioError(f"{topic} is UNSET but contains candidate parameters")
        if topic_record["status"] == PROFILE_STATUS and not isinstance(candidate, Mapping):
            raise DraftPolicyScenarioError(f"{topic} draft status requires a typed candidate object")
        if not isinstance(topic_record.get("provenance"), list) or not topic_record["provenance"]:
            raise DraftPolicyScenarioError(f"{topic} must include historical source provenance")
        for source in topic_record["provenance"]:
            if not isinstance(source, Mapping) or not all(source.get(key) for key in ("file", "sheet", "cells", "meaning")):
                raise DraftPolicyScenarioError(f"{topic} has incomplete historical provenance")
        if not isinstance(config, Mapping) or not config.get("blocking_placeholder") or not config.get("confidence"):
            raise DraftPolicyScenarioError(f"{topic} needs a blocker and confidence limitation")
        alternatives = config.get("candidate_alternatives")
        if not isinstance(alternatives, list) or not alternatives:
            raise DraftPolicyScenarioError(f"{topic} must include named candidate alternatives")
        ids: set[str] = set()
        for alternative in alternatives:
            if not isinstance(alternative, Mapping) or not all(
                alternative.get(key) for key in ("id", "draft_candidate", "source_cells", "interpretation")
            ):
                raise DraftPolicyScenarioError(f"{topic} has a malformed named alternative")
            identifier = str(alternative["id"])
            if identifier in ids:
                raise DraftPolicyScenarioError(f"{topic} alternative identifiers must be unique")
            ids.add(identifier)
        fallback = config.get("synthetic_test_fallback")
        if not isinstance(fallback, Mapping) or fallback.get("fixture_only") is not True:
            raise DraftPolicyScenarioError(f"{topic} test fallback must remain explicitly fixture-only")

    # The current evidence supports only these two typed profile candidates.
    populated = {topic for topic, record in topics.items() if record.get("candidate_parameters") is not None}
    if populated != {"LAB_SPAN", "MINORS"}:
        raise DraftPolicyScenarioError("Only LAB_SPAN and MINORS have typed historical profile candidates")
    return result


@dataclass(frozen=True)
class DraftAcademicPolicyScenario:
    """A non-authoritative, immutable selection of historical alternatives.

    This object intentionally has no ``get`` method and is not a mapping, so it
    cannot be mistaken for the production approved-policy snapshot. Every
    selected topic remains unapproved, including the two typed candidates.
    """

    scenario_id: str
    profile_version: str
    profile_sha256: str
    _selections_json: str
    authority_status: str = "NOT_APPROVED"
    scenario_status: str = "DRAFT_UNAPPROVED_CLASS_COVERAGE_ONLY"
    class_coverage_only: bool = True
    publishable: bool = False

    def __post_init__(self) -> None:
        if (self.authority_status != "NOT_APPROVED"
                or self.scenario_status != "DRAFT_UNAPPROVED_CLASS_COVERAGE_ONLY"
                or self.class_coverage_only is not True or self.publishable is not False):
            raise DraftPolicyScenarioError("Draft scenario authority and publication flags are immutable")

    def selection(self, topic: str) -> dict[str, Any]:
        key = topic.strip().upper()
        if key not in TOPICS:
            raise DraftPolicyScenarioError(f"Unknown policy topic: {topic}")
        entry = json.loads(self._selections_json).get(key)
        if entry is None:
            raise DraftPolicyScenarioError(f"No explicit selection for {key}")
        return _clone_json(entry)

    def parameters_for_class_coverage_draft(self, topic: str) -> dict[str, Any]:
        """Return an explicitly selected candidate value, never an approval.

        The caller must still keep this class-only and non-publishable. This
        accessor refuses UNSET and fixture-only choices.
        """
        item = self.selection(topic)
        if item["choice"] == "UNSET":
            raise DraftPolicyScenarioError(f"{topic} is explicitly UNSET in this candidate scenario")
        if item["authority_status"] == "TEST_FIXTURE_ONLY_NOT_APPROVED":
            raise DraftPolicyScenarioError(f"{topic} has only a test-fixture fallback")
        return _clone_json(item["parameters"])

    def explicitly_unset_topics(self) -> list[str]:
        values = json.loads(self._selections_json)
        return sorted(topic for topic, item in values.items() if item["choice"] == "UNSET")

    def unapproved_topics(self) -> list[str]:
        # Selection records are candidates only. Choosing an option never
        # represents owner approval or removes the need for P02 decisions.
        return sorted(json.loads(self._selections_json))

    def to_audit_dict(self) -> dict[str, Any]:
        return {
            "schema": "vfstr.acse.draft-policy-scenario",
            "schema_version": 1,
            "scenario_id": self.scenario_id,
            "profile_version": self.profile_version,
            "profile_sha256": self.profile_sha256,
            "scenario_status": self.scenario_status,
            "authority_status": self.authority_status,
            "class_coverage_only": True,
            "publishable": False,
            "scope_status": "UNSET",
            "explicitly_unset_topics": self.explicitly_unset_topics(),
            "unapproved_topics": self.unapproved_topics(),
            "selections": json.loads(self._selections_json),
        }

    def as_approved_solver_snapshot(self) -> NoReturn:
        raise DraftPolicyScenarioError("A draft candidate scenario cannot become an approved solver snapshot")

    def as_publishable_result(self) -> NoReturn:
        raise DraftPolicyScenarioError("A draft candidate scenario cannot become a publishable timetable")


def build_draft_academic_policy_scenario(
    profile: Any,
    selections: Mapping[str, str],
    *,
    scenario_id: str,
    class_coverage_only: bool,
    publishable: bool = False,
) -> DraftAcademicPolicyScenario:
    """Build a candidate scenario only for a fresh, non-publishable class draft.

    Every P02 topic must receive an explicit choice: ``profile_candidate``, a
    named alternative, or ``UNSET``. The test-fixture fallback is deliberately
    unavailable to this production-package service.
    """
    validated = _validate_profile(profile)
    if class_coverage_only is not True:
        raise DraftPolicyScenarioError("Historical candidates may only be selected for class-coverage-only drafts")
    if publishable is not False:
        raise DraftPolicyScenarioError("Historical candidate scenarios cannot be publishable")
    if not isinstance(scenario_id, str) or not scenario_id.startswith("candidate-draft-") or len(scenario_id) < 24:
        raise DraftPolicyScenarioError("Scenario ID must be explicit and use candidate-draft- prefix")
    if not isinstance(selections, Mapping) or {key.upper() for key in selections} != TOPICS:
        raise DraftPolicyScenarioError("Select an explicit choice for every one of the thirteen P02 topics")

    topics = validated["topics"]
    configurations = validated["topic_configurations"]
    selected: dict[str, dict[str, Any]] = {}
    for raw_topic, choice in selections.items():
        topic = raw_topic.strip().upper()
        if topic not in TOPICS or not isinstance(choice, str):
            raise DraftPolicyScenarioError("Each topic choice must be a known topic and string value")
        topic_record = topics[topic]
        config = configurations[topic]
        if choice == "UNSET":
            parameters = None
            authority = "UNSET"
            choice_evidence = {"source_cells": None, "interpretation": "No candidate selected; this topic remains unset."}
        elif choice == "profile_candidate":
            parameters = topic_record.get("candidate_parameters")
            if parameters is None:
                raise DraftPolicyScenarioError(f"{topic} has no typed profile candidate")
            authority = "DRAFT_UNAPPROVED_PROFILE_CANDIDATE"
            matching_alternative = next(
                (item for item in config["candidate_alternatives"]
                 if item.get("draft_candidate") == parameters),
                None,
            )
            choice_evidence = ({
                "source_cells": matching_alternative["source_cells"],
                "interpretation": matching_alternative["interpretation"],
            } if matching_alternative else {
                "source_cells": next(
                    (source.get("cells") for source in topic_record["provenance"] if source.get("cells")),
                    None,
                ),
                "interpretation": str(topic_record.get("conflict_or_gap") or "Typed profile candidate; inspect topic provenance and historical_observations."),
            })
        elif choice == "synthetic_test_fallback":
            raise DraftPolicyScenarioError(f"{topic} synthetic fallback is fixture-only and unavailable to production")
        else:
            alternatives = config["candidate_alternatives"]
            alternative = next((item for item in alternatives if item["id"] == choice), None)
            if alternative is None:
                raise DraftPolicyScenarioError(f"Unknown candidate choice for {topic}: {choice}")
            parameters = alternative["draft_candidate"]
            authority = "DRAFT_UNAPPROVED_HISTORICAL_ALTERNATIVE"
            choice_evidence = {
                "source_cells": alternative["source_cells"],
                "interpretation": alternative["interpretation"],
            }
        selected[topic] = {
            "choice": choice,
            "authority_status": authority,
            "parameters": _clone_json(parameters) if parameters is not None else None,
            "provenance": _clone_json(topic_record["provenance"]),
            "choice_evidence": _clone_json(choice_evidence),
            "assumptions": (
                [] if choice == "UNSET" else [str(choice_evidence["interpretation"])]
            ),
            "confidence": str(config["confidence"]),
            "blocking_placeholder": str(config["blocking_placeholder"]),
        }

    payload = _canonical_json(selected)
    profile_bytes = _canonical_json(validated).encode("utf-8")
    return DraftAcademicPolicyScenario(
        scenario_id=scenario_id,
        profile_version=str(validated.get("profile_version", "unknown")),
        profile_sha256=hashlib.sha256(profile_bytes).hexdigest(),
        _selections_json=payload,
    )


def build_fresh_class_coverage_draft_scenario(
    profile: Any,
    selections: Mapping[str, str],
    *,
    scenario_id: str,
    generation_mode: str,
    defer_room_assignment: bool,
    target_version_id: int | None = None,
    publish_if_complete: bool = False,
) -> DraftAcademicPolicyScenario:
    """Gate candidate-policy use behind a fresh, roomless, draft-only request.

    This deliberately does not authorize a solver call or persistence. It
    provides a narrow opt-in boundary for a route to consume candidate values
    while the normal signed-policy compiler remains responsible for ordinary
    solves and all publication paths.
    """
    if not isinstance(generation_mode, str) or generation_mode.strip().lower() != "fresh":
        raise DraftPolicyScenarioError("Candidate policy is available only for a fresh generation")
    if defer_room_assignment is not True:
        raise DraftPolicyScenarioError("Candidate policy requires explicit roomless class-coverage mode")
    if target_version_id is not None:
        raise DraftPolicyScenarioError("Candidate policy cannot replace or extend an existing version")
    if publish_if_complete is not False:
        raise DraftPolicyScenarioError("Candidate-policy drafts cannot request publication")
    return build_draft_academic_policy_scenario(
        profile,
        selections,
        scenario_id=scenario_id,
        class_coverage_only=True,
        publishable=False,
    )
