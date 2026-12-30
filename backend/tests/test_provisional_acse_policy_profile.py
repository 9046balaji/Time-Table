"""Contract tests for the verification-only, non-authoritative ACSE profile."""
from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
import sys

import pytest

pytestmark = pytest.mark.integration


VALIDATOR_PATH = Path(__file__).resolve().parent / "fixtures/provisional_acse_policy_profile_20261117/profile_validator.py"
PROFILE_PATH = VALIDATOR_PATH.with_name("profile.json")
SPEC = importlib.util.spec_from_file_location("provisional_acse_policy_profile_validator", VALIDATOR_PATH)
assert SPEC is not None and SPEC.loader is not None
validator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = validator
SPEC.loader.exec_module(validator)


def test_profile_has_exact_topics_provenance_and_only_supported_candidates():
    profile = validator.load_profile()

    assert profile["profile_status"] == "DRAFT/UNAPPROVED"
    assert profile["scope"]["scope_status"] == "UNSET"
    assert profile["topics"]["LAB_SPAN"]["candidate_parameters"] == {
        "max_continuous_periods": 2,
    }
    assert profile["topics"]["MINORS"]["candidate_parameters"] == {
        "applicable": True,
        "weekdays": ["WED", "THU"],
        "periods": [7, 8],
    }
    assert all(
        profile["topics"][topic]["status"] == "UNSET"
        and profile["topics"][topic]["candidate_parameters"] is None
        for topic in set(validator.EXPECTED_TOPICS) - {"LAB_SPAN", "MINORS"}
    )
    assert all(entry["provenance"] for entry in profile["topics"].values())


def test_all_thirteen_topics_have_configurable_drafts_alternatives_and_test_only_fallbacks():
    profile = validator.load_profile()
    configurations = profile["topic_configurations"]

    assert set(configurations) == validator.EXPECTED_TOPICS
    for topic, configuration in configurations.items():
        assert configuration["blocking_placeholder"], topic
        assert configuration["confidence"], topic
        assert configuration["candidate_alternatives"], topic
        assert configuration["synthetic_test_fallback"]["fixture_only"] is True
        assert configuration["synthetic_test_fallback"]["reference"].startswith("backend/tests/")
        assert configuration["candidate_parameter_ref"] == (
            f"#/topics/{topic}/candidate_parameters"
            if profile["topics"][topic]["candidate_parameters"] is not None else None
        )

    # The recorded alternatives expose conflicts without choosing a real
    # policy; the source profile's academic scope remains unresolved.
    assert profile["scope"]["scope_status"] == "UNSET"
    assert profile["topics"]["SAT_P8"]["status"] == "UNSET"
    assert len(configurations["SAT_P8"]["candidate_alternatives"]) == 3
    assert len(configurations["BELL_TIMES"]["candidate_alternatives"]) == 3


def test_reusable_synthetic_scenario_requires_explicit_choices_and_cannot_publish():
    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    profile = validator.load_profile()
    selections = {topic: "UNSET" for topic in validator.EXPECTED_TOPICS}
    selections.update({
        "LAB_SPAN": "profile_candidate",
        "MINORS": "V7_AND_LOCKS_WED_THU",
        "COUNSELLING": "synthetic_test_fallback",
    })
    scenario = validator.build_synthetic_scenario(
        profile, selections, scenario_id="synthetic-lab-minors-check",
    )

    assert scenario.scenario_status == "SYNTHETIC_TEST_ONLY"
    assert scenario.authority_status == "NOT_APPROVED"
    assert scenario.solver_approved is False
    assert scenario.publishable is False
    assert set(scenario.unresolved_topics()) == validator.EXPECTED_TOPICS
    assert scenario.for_test("LAB_SPAN") == {"max_continuous_periods": 2}
    assert scenario.for_test("MINORS")["weekdays"] == ["WED", "THU"]
    assert scenario.for_test("COUNSELLING")["applicable"] is False
    assert not isinstance(scenario, ApprovedAcademicPolicySnapshot)
    with pytest.raises(validator.ProvisionalProfileError, match="cannot become approved"):
        scenario.as_approved_solver_snapshot()
    with pytest.raises(validator.ProvisionalProfileError, match="cannot become publishable"):
        scenario.as_publishable_result()
    with pytest.raises(validator.ProvisionalProfileError, match="explicitly UNSET"):
        scenario.for_test("YEAR3_SL")


def test_synthetic_scenario_rejects_missing_or_unapproved_identifier_choices():
    profile = validator.load_profile()
    selections = {topic: "UNSET" for topic in validator.EXPECTED_TOPICS}

    with pytest.raises(validator.ProvisionalProfileError, match="synthetic-"):
        validator.build_synthetic_scenario(profile, selections, scenario_id="real-run-123")
    with pytest.raises(validator.ProvisionalProfileError, match="all thirteen topics"):
        validator.build_synthetic_scenario(
            profile, {"LAB_SPAN": "profile_candidate"},
            scenario_id="synthetic-incomplete-scope",
        )
    with pytest.raises(validator.ProvisionalProfileError, match="no complete typed profile candidate"):
        invalid = dict(selections, LIBRARY="profile_candidate")
        validator.build_synthetic_scenario(
            profile, invalid, scenario_id="synthetic-library-gap",
        )


def test_provisional_profile_cannot_be_promoted_to_approved_solver_snapshot():
    profile = validator.load_profile()

    from app.services.academic_policy_compiler import ApprovedAcademicPolicySnapshot

    assert not isinstance(profile, ApprovedAcademicPolicySnapshot)
    with pytest.raises(validator.ProvisionalProfileError, match="never an approved solver snapshot"):
        validator.as_approved_solver_snapshot(profile)


@pytest.mark.parametrize("mutation", [
    lambda profile: profile.update(profile_status="APPROVED"),
    lambda profile: profile["topics"]["LIBRARY"].update(status="APPROVED"),
    lambda profile: profile["topics"]["LIBRARY"].update(
        status="DRAFT/UNAPPROVED", candidate_parameters={"required_periods_by_section": {"1": 1}}
    ),
    lambda profile: profile.update(approved_by="synthetic user"),
])
def test_profile_validation_rejects_authority_or_unsupported_candidate(mutation):
    profile = copy.deepcopy(validator.load_profile())
    mutation(profile)

    with pytest.raises(validator.ProvisionalProfileError):
        validator.validate_profile(profile, verify_sources=False)

