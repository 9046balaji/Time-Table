"""Guardrails for the college-policy candidate preparation script."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.no_db


def _seed_script_ast():
    path = Path(__file__).resolve().parents[1] / "scripts" / "seed_college_academic_policy.py"
    return ast.parse(path.read_text(encoding="utf-8"))


def test_policy_seed_script_never_generates_review_or_approval_events():
    tree = _seed_script_ast()
    generated_actions = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    assert "decide" not in generated_actions


def test_policy_seed_script_does_not_assign_academic_year_bounds():
    tree = _seed_script_ast()
    assigned_attributes = {
        node.targets[0].attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Assign)
        and node.targets
        and isinstance(node.targets[0], ast.Attribute)
    }
    assert "start_date" not in assigned_attributes
    assert "end_date" not in assigned_attributes


def test_policy_seed_script_defaults_to_read_only_proposal_mode():
    tree = _seed_script_ast()
    seed_function = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef)
                         and node.name == "seed_college_policy")
    create_proposals_default = {
        argument.arg: default
        for argument, default in zip(seed_function.args.kwonlyargs, seed_function.args.kw_defaults)
    }["create_proposals"]
    assert isinstance(create_proposals_default, ast.Constant)
    assert create_proposals_default.value is False
    # The CLI option is the only route that sets create_proposals=True.
    assignments = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                   and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument"]
    proposal_flag = next(node for node in assignments
                         if any(isinstance(arg, ast.Constant) and arg.value == "--create-proposals"
                                for arg in node.args))
    assert any(keyword.arg == "action" and isinstance(keyword.value, ast.Constant)
               and keyword.value.value == "store_true" for keyword in proposal_flag.keywords)


def test_known_legacy_seed_signature_is_reported_and_blocked_from_compilation(monkeypatch):
    from app.services import academic_policy_compiler
    from app.services.academic_policy_service import (
        AcademicPolicyService, policy_approval_provenance_status,
    )

    version = SimpleNamespace(
        institution_id=1,
        proposer_user_id=11,
        rule_version="vfstr-acse-college-v1.1",
        source_authority="VFSTR ACSE Academic Council & AICTE Norms",
        proposal_reason="Approved collegiate policy for topic COUNSELLING with exact demand parity",
    )
    events = [
        SimpleNamespace(action="REVIEWED", actor_role="HOD", actor_user_id=12,
                        source_evidence="VFSTR ACSE Academic Committee Minutes 2026"),
        SimpleNamespace(action="APPROVED", actor_role="ADMIN", actor_user_id=13,
                        source_evidence="VFSTR Academic Regulations & AICTE Norms 2026"),
    ]
    assert policy_approval_provenance_status(version, events) == (
        "AUTOMATED_SEED_PLACEHOLDERS_REQUIRE_OWNER_VERIFICATION"
    )
    monkeypatch.setattr(AcademicPolicyService, "_verify_history", lambda *_args: None)
    with pytest.raises(academic_policy_compiler.IncompleteAcademicPolicy, match="automated seed script"):
        academic_policy_compiler._verify_policy_chain(version, events)


def test_owner_evidence_chain_is_not_misclassified_as_legacy_seed():
    from app.services.academic_policy_service import policy_approval_provenance_status

    version = SimpleNamespace(
        rule_version="owner-v1", source_authority="ACSE Committee Resolution 42",
        proposal_reason="Candidate for owner review",
    )
    events = [SimpleNamespace(action="APPROVED", source_evidence="Resolution 42, page 3")]
    assert policy_approval_provenance_status(version, events) == (
        "RECORDED_EVENT_CHAIN_EXTERNAL_EVIDENCE_NOT_VERIFIED"
    )
