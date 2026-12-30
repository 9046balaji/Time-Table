"""Expanded Hypothesis property-based tests for tenant isolation & demand invariants."""

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import given, strategies as st

from app.core.tenant_context import (
    current_institution_id,
    reset_current_institution_id,
    set_current_institution_id,
)
from app.services.assignment_demand_validation import (
    MAX_COMPONENT_SLOTS,
    invalid_assignment_demand_components,
)
from solver.demand_ledger import DemandItem, canonical_component_identity


@given(st.lists(st.integers(min_value=1, max_value=10_000), min_size=1, max_size=20))
def test_tenant_context_stack_restores_cleanly(ids):
    baseline = current_institution_id()
    tokens = []
    try:
        for inst_id in ids:
            tokens.append(set_current_institution_id(inst_id))
            assert current_institution_id() == inst_id
    finally:
        for tok in reversed(tokens):
            reset_current_institution_id(tok)
    assert current_institution_id() == baseline


@given(st.one_of(st.integers(max_value=0), st.booleans(), st.text(), st.none()))
def test_tenant_context_rejects_invalid_ids(bad_id):
    with pytest.raises(ValueError):
        set_current_institution_id(bad_id)  # type: ignore[arg-type]


@given(
    lec=st.integers(min_value=0, max_value=MAX_COMPONENT_SLOTS),
    tut=st.integers(min_value=0, max_value=MAX_COMPONENT_SLOTS),
    lab=st.integers(min_value=0, max_value=MAX_COMPONENT_SLOTS),
)
def test_valid_demand_components_always_accepted(lec, tut, lab):
    record = {
        "lecture_slots_needed": lec,
        "tutorial_slots_needed": tut,
        "lab_slots_needed": lab,
    }
    assert invalid_assignment_demand_components(record) == {}


@given(
    bad_val=st.one_of(
        st.integers(max_value=-1),
        st.integers(min_value=MAX_COMPONENT_SLOTS + 1),
        st.booleans(),
        st.none(),
    ),
    field_idx=st.integers(min_value=0, max_value=2),
)
def test_out_of_bounds_demand_component_flagged(bad_val, field_idx):
    fields = ["lecture_slots_needed", "tutorial_slots_needed", "lab_slots_needed"]
    record = {f: 1 for f in fields}
    target = fields[field_idx]
    record[target] = bad_val
    invalid = invalid_assignment_demand_components(record)
    assert target in invalid
    assert len(invalid) == 1


@given(
    demand=st.integers(min_value=1, max_value=48),
    assigned=st.integers(min_value=0, max_value=48),
)
def test_demand_item_conservation_and_completion_rate(demand, assigned):
    item = DemandItem(
        institution_id=1,
        section_id=10,
        section_name="SEC-A",
        year_level=2,
        subject_id=20,
        subject_code="CS101",
        subject_name="Algorithms",
        activity_type="L",
        raw_required_periods=demand,
        normalized_solver_demand=demand,
        normalization_reason="base",
        assigned_periods=assigned,
    )
    assert item.is_fully_scheduled is (assigned == demand)
    if assigned <= demand:
        assert 0.0 <= item.completion_rate <= 100.0


@given(
    sid=st.integers(min_value=1, max_value=100_000),
    code=st.text(min_size=1, max_size=12),
    kind=st.sampled_from(["l", "L", "t", "T", "p", "P", "sl_el", "LIB", "IDP"]),
)
def test_canonical_component_identity_idempotent(sid, code, kind):
    sid1, code1, kind1, _ = canonical_component_identity(sid, code, kind)
    sid2, code2, kind2, _ = canonical_component_identity(sid1, code1, kind1)
    assert (sid1, code1, kind1) == (sid2, code2, kind2)
