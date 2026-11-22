# P04 decision note: verify persisted faculty identity on readback

- **Date:** 2026-11-18
- **Phase:** P04 — Session/wizard binding
- **Status:** Implemented in canonical expanded-row readback validation.

## Finding

Canonical teaching sessions require explicit faculty assignments, and the expanded legacy projection writes faculty IDs on each per-section/per-period row. Readback previously compared faculty IDs only when the field happened to be present, and converted values with `int()`. A missing field was therefore treated as sufficient evidence, while fractional or zero-padded values could normalize to a different persisted identity.

## Decision and change

Canonical readback now requires `faculty_ids` on every projected legacy row and accepts only a list or tuple of positive canonical integer IDs. Booleans, fractional numbers, zero-padded strings, scalar strings, and absent/null values fail closed. Exact ID values and order must match the canonical row projection. This validation does not create or infer faculty assignments and does not enable wizard input.

## Evidence

`backend/tests/test_p04_legacy_candidate_adapter.py::test_expanded_readback_requires_exact_canonical_persisted_faculty_ids` tests absent, fractional, zero-padded, boolean, and scalar-string identities against a bound expanded snapshot. The existing round-trip regression continues to verify that a valid joint session restores its component, section membership, occupied periods, and LEAD/CO_INSTRUCTOR roles. These are synthetic pure-adapter checks; no live database, Docker service, solver, or Laya service was used.

## Boundary

This closes the faculty-identity readback gap for the canonical sidecar bridge. It does not prove real-semester faculty qualification or approval, and it does not integrate the adapter into wizard generation or change the fail-closed legacy route gate.
