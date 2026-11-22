# P04 decision note: explicit resource binding input shape

- **Date:** 2026-11-18
- **Phase:** P04 — Session/wizard binding
- **Status:** Implemented in the pure legacy-candidate adapter; canonical wizard input remains fail-closed and disabled.

## Finding

The adapter previously treated `resource_ids` as any iterable and converted each element with `str()`. A scalar string such as `"projector-1"` was therefore accepted as a sequence of individual characters, and malformed values such as `None` could become string identities. This silently changed the resource identity while constructing the canonical teaching session.

## Decision and change

`resource_ids` / `resourceIds` must now be a list or tuple of non-empty strings. Values are trimmed at the boundary; duplicate IDs are rejected. Missing resources still map to an empty tuple, as permitted by the existing contract. The adapter does not infer resources, resolve authority, or enable any legacy route.

## Evidence

`backend/tests/test_p04_legacy_candidate_adapter.py::test_adapter_requires_resource_ids_to_be_explicit_unique_string_sequences` verifies that trimmed explicit lists survive and scalar strings, null elements, blank IDs, and duplicates fail closed. Focused result: **1 passed** using the `heart` Conda environment and the repository's local-only pytest configuration. No database, Docker service, solver route, or Laya service was used.

## Boundary

This change prevents a malformed resource representation from being accepted by the adapter. It does not validate resource IDs against an authoritative resource registry, prove hardware suitability, integrate the adapter into wizard generation, or certify P04 end-to-end acceptance.
