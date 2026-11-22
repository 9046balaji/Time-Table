"""Candidate-only P02 policy scenarios never imply academic approval."""

import copy
import json
from pathlib import Path

import pytest

from backend.app.services.draft_academic_policy import (
    DraftPolicyScenarioError,
    build_fresh_class_coverage_draft_scenario,
    build_draft_academic_policy_scenario,
)


pytestmark = pytest.mark.no_db
PROFILE_PATH = Path(__file__).parent / "fixtures/provisional_acse_policy_profile_20261117/profile.json"


def _profile():
    return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))


def _choices():
    return {
        "COUNSELLING": "V7_OBSERVED_FLOATING",
        "YEAR3_SL": "DATABASE_RAW_COMPONENTS",
        "YEAR4_SL": "V7_EXPLICIT_SL_ONLY",
        "CREDITS": "WEEKLY_CONTACT_ONLY",
        "LIBRARY": "RAW_22LB001_ONLY",
        "SAT_P8": "V7_GLOBAL_ALLOW",
        "LAB_SPAN": "profile_candidate",
        "WEEKLY_QUOTAS": "APPROVED_COMPONENT_SUM",
        "MINORS": "profile_candidate",
        "GPU_ROOMS": "GPU_LIKE_USAGE",
        "TAS": "TA_WEEKLY_CAP",
        "RELIEF": "ROLE_CAP_AFTER_RELIEF",
        "BELL_TIMES": "DATABASE_TIME_SLOTS",
    }


def _build(profile=None, choices=None, **overrides):
    args = {
        "profile": profile if profile is not None else _profile(),
        "selections": choices if choices is not None else _choices(),
        "scenario_id": "candidate-draft-recovery-review-01",
        "class_coverage_only": True,
        "publishable": False,
    }
    args.update(overrides)
    return build_draft_academic_policy_scenario(**args)


def test_draft_scenario_keeps_all_topics_unapproved_and_scope_unset():
    scenario = _build()

    assert scenario.scenario_status == "DRAFT_UNAPPROVED_CLASS_COVERAGE_ONLY"
    assert scenario.authority_status == "NOT_APPROVED"
    assert scenario.class_coverage_only is True
    assert scenario.publishable is False
    assert scenario.explicitly_unset_topics() == []
    assert len(scenario.unapproved_topics()) == 13

    audit = scenario.to_audit_dict()
    assert audit["scope_status"] == "UNSET"
    assert audit["publishable"] is False
    assert audit["scenario_status"] == "DRAFT_UNAPPROVED_CLASS_COVERAGE_ONLY"
    assert audit["selections"]["MINORS"]["authority_status"] == "DRAFT_UNAPPROVED_PROFILE_CANDIDATE"
    assert audit["selections"]["MINORS"]["choice_evidence"]["source_cells"] == "A10:I10"
    assert audit["selections"]["MINORS"]["choice_evidence"]["interpretation"]
    assert audit["selections"]["MINORS"]["assumptions"]
    assert len(audit["profile_sha256"]) == 64


def test_named_alternative_and_profile_candidate_are_accessible_only_as_draft_parameters():
    scenario = _build()

    minors = scenario.parameters_for_class_coverage_draft("minors")
    assert minors == {"applicable": True, "weekdays": ["WED", "THU"], "periods": [7, 8]}
    minors["weekdays"].append("MON")
    assert scenario.parameters_for_class_coverage_draft("MINORS")["weekdays"] == ["WED", "THU"]
    assert scenario.parameters_for_class_coverage_draft("SAT_P8")["blocked"] is False
    with pytest.raises(DraftPolicyScenarioError, match="cannot become an approved"):
        scenario.as_approved_solver_snapshot()
    with pytest.raises(DraftPolicyScenarioError, match="cannot become a publishable"):
        scenario.as_publishable_result()


def test_unset_topic_is_reported_and_cannot_supply_solver_parameters():
    choices = _choices()
    choices["COUNSELLING"] = "UNSET"
    scenario = _build(choices=choices)

    assert scenario.explicitly_unset_topics() == ["COUNSELLING"]
    assert scenario.to_audit_dict()["selections"]["COUNSELLING"]["assumptions"] == []
    with pytest.raises(DraftPolicyScenarioError, match="explicitly UNSET"):
        scenario.parameters_for_class_coverage_draft("COUNSELLING")


@pytest.mark.parametrize("override, message", [
    ({"class_coverage_only": False}, "class-coverage-only drafts"),
    ({"publishable": True}, "cannot be publishable"),
    ({"scenario_id": "semester-2026"}, "candidate-draft- prefix"),
])
def test_scenario_rejects_wrong_scope_authority_or_identity(override, message):
    with pytest.raises(DraftPolicyScenarioError, match=message):
        _build(**override)


def test_fresh_class_coverage_entrypoint_requires_roomless_nonpublishable_fresh_request():
    scenario = build_fresh_class_coverage_draft_scenario(
        _profile(), _choices(), scenario_id="candidate-draft-recovery-review-01",
        generation_mode="fresh", defer_room_assignment=True,
        target_version_id=None, publish_if_complete=False,
    )
    assert scenario.class_coverage_only is True
    assert scenario.publishable is False

    for override, message in (
        ({"generation_mode": "incremental"}, "fresh generation"),
        ({"defer_room_assignment": False}, "roomless class-coverage mode"),
        ({"target_version_id": 17}, "existing version"),
        ({"publish_if_complete": True}, "cannot request publication"),
    ):
        args = {
            "profile": _profile(), "selections": _choices(),
            "scenario_id": "candidate-draft-recovery-review-01",
            "generation_mode": "fresh", "defer_room_assignment": True,
            "target_version_id": None, "publish_if_complete": False,
        }
        args.update(override)
        with pytest.raises(DraftPolicyScenarioError, match=message):
            build_fresh_class_coverage_draft_scenario(**args)


def test_every_policy_topic_requires_an_explicit_named_choice():
    choices = _choices()
    choices.pop("GPU_ROOMS")
    with pytest.raises(DraftPolicyScenarioError, match="every one of the thirteen"):
        _build(choices=choices)

    choices = _choices()
    choices["GPU_ROOMS"] = "invented_room_policy"
    with pytest.raises(DraftPolicyScenarioError, match="Unknown candidate choice"):
        _build(choices=choices)


def test_test_fixture_fallbacks_cannot_be_selected_in_production_candidate_service():
    choices = _choices()
    choices["COUNSELLING"] = "synthetic_test_fallback"
    with pytest.raises(DraftPolicyScenarioError, match="fixture-only"):
        _build(choices=choices)


@pytest.mark.parametrize("mutation, message", [
    (lambda profile: profile.update(profile_status="APPROVED"), "must remain DRAFT/UNAPPROVED"),
    (lambda profile: profile["scope"].update(academic_year_id=2026), "scope dimensions"),
    (lambda profile: profile["topics"]["LIBRARY"].update(approved_by="user"), "forbidden approval"),
])
def test_profile_cannot_claim_approval_or_fill_unset_scope(mutation, message):
    profile = copy.deepcopy(_profile())
    mutation(profile)

    with pytest.raises(DraftPolicyScenarioError, match=message):
        _build(profile=profile)



