"""Explicit synthetic custom policies; never an ACSE approval or P05 certificate."""
import json
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.models.constraint_definition import ConstraintDefinition
from app.schemas.constraint import ConstraintUpdate
from app.services.constraint_service import ConstraintService
from app.services.constraint_service import _reject_nonrelaxable_hard_constraint_deactivation
from app.services.constraint_context_service import ConstraintContextService
from backend.solver.custom_rules import compile_active_custom_rules, UnsupportedCustomRuleError
from backend.solver.custom_rule_audit import evaluate_custom_rules
from backend.solver.conflict_checker import ConflictChecker
from backend.solver.csat_solver import CPSATSolver, SolverConfig


def record(code="SYNTH-BAN", category="HARD", parameters=None, **changes):
    value = {"code": code, "is_active": True, "is_custom": True, "type": category, "weight": 100,
        "parameters": parameters or {"kind": "ban_slot", "day": "MON", "period": 4}}
    value.update(changes)
    return value


def candidate(**changes):
    value = {"day": "MON", "period": 3, "span_periods": 1, "section": "SYNTH-A", "subject": "SYNTH101",
        "subject_type": "L", "faculty": "Dr Synthetic Instructor", "room": "SYNTH-R", "room_capacity": 80,
        "section_strength": 20}
    value.update(changes)
    return value


@pytest.fixture
def synthetic_custom_state(monkeypatch):
    def install(*records):
        monkeypatch.setattr(ConstraintContextService, "_tenant_caches", {1: {"constraints_by_code": {r["code"]: r for r in records}}})
    install()
    return install


@pytest.mark.no_db
@pytest.mark.parametrize("code", [f"HC-{number:02d}" for number in range(1, 16)])
def test_builtin_hard_constraint_cannot_be_deactivated_even_with_override(code):
    with pytest.raises(HTTPException, match="non-relaxable hard invariant"):
        _reject_nonrelaxable_hard_constraint_deactivation(code, False)


@pytest.mark.no_db
@pytest.mark.parametrize(("requested_type", "blocked"), [("SOFT", True), ("HARD\t ", False)])
def test_builtin_hard_constraint_type_cannot_be_softened(requested_type, blocked):
    if blocked:
        with pytest.raises(HTTPException, match="non-relaxable hard invariant"):
            _reject_nonrelaxable_hard_constraint_deactivation("HC-01", None, requested_type)
    else:
        _reject_nonrelaxable_hard_constraint_deactivation("HC-01", None, requested_type)


@pytest.mark.no_db
def test_disabled_legacy_hard_invariant_stays_active_in_solver_context(synthetic_custom_state):
    synthetic_custom_state({"code": "HC-07", "is_active": False})

    assert ConstraintContextService.is_constraint_active("HC-07") is True
    from backend.solver.constraints import ConstraintRules
    assert ConstraintRules.is_break_slot(3, "LUNCH") is True
    assert ConstraintRules.is_valid_lab_pair(1, 3) is False


@pytest.mark.no_db
def test_hard_deactivation_guard_does_not_block_custom_or_soft_rule_changes():
    _reject_nonrelaxable_hard_constraint_deactivation("CUSTOM-BAN", False)
    _reject_nonrelaxable_hard_constraint_deactivation("SC-02", False)


@pytest.mark.no_db
@pytest.mark.parametrize("changes", [
    {"parameters": {"kind": "invented_hard_rule"}},
    {"parameters": {"kind": "ban_slot", "day": "FUNDAY", "period": 4}},
    {"parameters": {"kind": "ban_slot", "day": "MON", "period": 17}},
    {"parameters": {"kind": "prefer_slot", "day": "MON", "period": 3}},
    {"weight": True}, {"type": "UNRECOGNIZED"},
])
def test_unsupported_active_records_are_not_silently_skipped(synthetic_custom_state, changes):
    synthetic_custom_state(record(**changes))
    with pytest.raises(UnsupportedCustomRuleError) as rejected:
        ConstraintContextService.get_active_custom_rules()
    assert rejected.value.codes == ["SYNTH-BAN"]
    with pytest.raises(UnsupportedCustomRuleError):
        ConflictChecker().detect([candidate()])


@pytest.mark.no_db
def test_inactive_legacy_record_is_not_executable_and_hash_is_deterministic(synthetic_custom_state):
    bad = record(parameters={"kind": "unsupported"}, is_active=False)
    assert compile_active_custom_rules([bad]) == []
    first = compile_active_custom_rules([record()])[0]
    reordered = record(parameters={"period": 4, "day": "MON", "kind": "ban_slot"})
    assert first.configuration_hash == compile_active_custom_rules([reordered])[0].configuration_hash
    assert first.configuration_hash != compile_active_custom_rules([record(parameters={"kind": "ban_slot", "day": "TUE", "period": 4})])[0].configuration_hash


@pytest.mark.no_db
def test_ban_checks_second_occupied_period_independently(synthetic_custom_state):
    synthetic_custom_state(record())
    good = ConflictChecker().detect([candidate()])
    assert good.custom_rule_evidence[0]["status"] == "PASS"
    forged = candidate(span_periods=2, solver_status="OPTIMAL", solver_says_valid=True)
    report = ConflictChecker().detect([forged])
    assert report.custom_rule_violations == 1 and report.is_valid is False
    evidence = report.custom_rule_evidence[0]
    assert evidence["evaluated_items_count"] == 2
    assert evidence["details"][0]["period"] == 4
    matrix = ConflictChecker().generate_constraint_satisfaction_matrix([forged])
    assert matrix["rules"]["CUSTOM_RULE:SYNTH-BAN"]["status"] == "FAIL"
    assert matrix["is_valid"] is False
    assert matrix["rules"]["HC-15"]["status"] == "NOT_EVALUATED"


@pytest.mark.no_db
@pytest.mark.parametrize("capacity,expected", [(100, "PASS"), (40, "FAIL"), (None, "NOT_EVALUATED"), (True, "NOT_EVALUATED")])
def test_capacity_requires_actual_metadata(synthetic_custom_state, capacity, expected):
    synthetic_custom_state(record("SYNTH-CAP", parameters={"kind": "minimum_room_capacity", "minimum_capacity": 70}))
    rows = [candidate(room_capacity=capacity)]
    report = ConflictChecker().detect(rows)
    evidence = report.custom_rule_evidence[0]
    assert evidence["status"] == expected
    if expected == "NOT_EVALUATED":
        assert evidence["unevaluated_items_count"] == 1
        assert report.is_valid is False
        assert ConflictChecker().generate_constraint_satisfaction_matrix(rows)["is_valid"] is False


@pytest.mark.no_db
@pytest.mark.parametrize("changes", [{"day": "UNKNOWN"}, {"span_periods": 0}, {"period": None}, {"period": 16, "span_periods": 2}])
def test_invalid_coordinates_or_span_never_pass_custom_hard_rule(synthetic_custom_state, changes):
    synthetic_custom_state(record())
    evidence = evaluate_custom_rules([candidate(**changes)], ConstraintContextService.get_compiled_custom_rules())[0]
    assert evidence["status"] == "NOT_EVALUATED" and evidence["unevaluated_items_count"] == 1


@pytest.mark.no_db
def test_empty_candidate_and_soft_preference_have_truthful_evidence(synthetic_custom_state):
    synthetic_custom_state(record(), record("SYNTH-PREFER", "SOFT", {"kind": "prefer_slot", "day": "TUE", "period": 3}))
    report = ConflictChecker().detect([])
    assert report.is_valid is False and report.custom_rule_unevaluated_items == 1
    rows = [candidate(day="WED")]
    report = ConflictChecker().detect(rows)
    assert report.custom_rule_violations == 0
    preference = next(r for r in report.custom_rule_evidence if r["category"] == "SOFT")
    assert preference["weighted_preference_penalty"] == 100
    assert preference["status"] == "FAIL"  # a preference miss, never a hard veto


@pytest.mark.no_db
def test_real_small_cpsat_obeys_compiled_ban_then_independent_audit(synthetic_custom_state):
    synthetic_custom_state(record(parameters={"kind": "ban_slot", "day": "MON", "period": 3}))
    result = CPSATSolver(SolverConfig(timeout_seconds=5, use_hierarchical=False)).solve(
        [{"id": 1, "name": "SYNTH-A"}], [{"section_id": 1, "subject_id": 101, "total_slots_needed": 1}],
        [{"id": 1, "code": "SYNTH-R", "room_type": "classroom", "capacity": 80}],
        [{"id": 1, "day": "MON", "period": 3, "is_blocked": False}, {"id": 2, "day": "TUE", "period": 3, "is_blocked": False}],
        warm_start_hints=[{"section_id": -1}],
    )
    assert result["status"] in {"OPTIMAL", "FEASIBLE"}
    assert result["entries"][0]["day"] == "TUE"
    evidence = evaluate_custom_rules(result["entries"], ConstraintContextService.get_compiled_custom_rules())
    assert evidence[0]["status"] == "PASS"


@pytest.mark.asyncio
async def test_legacy_activation_rejected_and_deactivation_supported(async_db_session, monkeypatch):
    db = async_db_session
    bad = ConstraintDefinition(code="CUSTOM-LEGACY", name="Synthetic legacy", type="HARD", category="CUSTOM",
        weight=100, default_weight=100, is_active=False, is_locked=False, is_custom=True, parameters="{bad json")
    db.add(bad)
    await db.commit()
    with pytest.raises(HTTPException) as invalid:
        await ConstraintService(db).update_constraint(bad.code, ConstraintUpdate(is_active=True))
    assert invalid.value.status_code == 422
    refreshed = (await db.execute(select(ConstraintDefinition).where(ConstraintDefinition.id == bad.id))).scalar_one()
    assert refreshed.is_active is False
    # A raw legacy/imported active row must block context load and remove an old cache.
    bad.is_active = True
    await db.commit()
    monkeypatch.setattr(ConstraintContextService, "_tenant_caches", {1: {"constraints_by_code": {}}})
    with pytest.raises(RuntimeError):
        await ConstraintContextService.refresh_if_needed(db, force=True)
    assert 1 not in ConstraintContextService._tenant_caches
    assert (await ConstraintService(db).update_constraint(bad.code, ConstraintUpdate(is_active=False))).is_active is False


@pytest.mark.asyncio
async def test_unsupported_typed_legacy_hard_rule_blocks_refresh(async_db_session, monkeypatch):
    db = async_db_session
    db.add(ConstraintDefinition(code="CUSTOM-UNKNOWN", name="Synthetic unsupported", type="HARD", category="CUSTOM",
        weight=100, default_weight=100, is_active=True, is_locked=False, is_custom=True, parameters=json.dumps({"kind": "not_implemented"})))
    await db.commit()
    monkeypatch.setattr(ConstraintContextService, "_tenant_caches", {})
    with pytest.raises(RuntimeError) as error:
        await ConstraintContextService.refresh_if_needed(db, force=True)
    assert "Could not load solver context" in str(error.value)


@pytest.mark.asyncio
async def test_foreign_tenant_bad_rule_cannot_poison_context(async_db_session, monkeypatch):
    from app.models.institution import Institution
    from sqlalchemy import insert
    db = async_db_session
    db.add(Institution(id=2, name="Synthetic other tenant", short_name="SYNTH-OTHER"))
    await db.flush()
    await db.execute(insert(ConstraintDefinition).values(institution_id=2, code="CUSTOM-FOREIGN",
        name="Other tenant unsupported", type="HARD", category="CUSTOM", weight=100, default_weight=100,
        is_active=True, is_locked=False, is_custom=True, parameters=json.dumps({"kind": "unsupported"})))
    await db.commit()
    monkeypatch.setattr(ConstraintContextService, "_tenant_caches", {})
    await ConstraintContextService.refresh_if_needed(db, force=True)
    assert ConstraintContextService.get_compiled_custom_rules() == []
    assert "CUSTOM-FOREIGN" not in ConstraintContextService._tenant_caches[1]["constraints_by_code"]


@pytest.mark.asyncio
async def test_rule_storage_failure_is_not_an_empty_configuration(async_db_session, monkeypatch):
    db = async_db_session
    execute = db.execute
    async def failed_definitions(statement, *args, **kwargs):
        if any(item.get("entity") is ConstraintDefinition for item in getattr(statement, "column_descriptions", [])):
            raise RuntimeError("Synthetic constraint-store outage")
        return await execute(statement, *args, **kwargs)
    monkeypatch.setattr(db, "execute", failed_definitions)
    monkeypatch.setattr(ConstraintContextService, "_tenant_caches", {1: {"constraints_by_code": {}}})
    with pytest.raises(RuntimeError):
        await ConstraintContextService.refresh_if_needed(db, force=True)
    assert 1 not in ConstraintContextService._tenant_caches
