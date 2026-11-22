# ADR: reject unsupported active custom rules and independently audit supported rules

Date: 2026-11-16. Role: SOLVER/VALIDATOR. Status: bounded P05 implementation; full P05 remains open.

Current CP-SAT consumes three typed custom rule kinds: HARD ban_slot, HARD minimum_room_capacity and SOFT prefer_slot. The context accessor silently skips legacy records that fail parsing, so a declared active hard rule may have no effect. The independent checker does not audit these custom rules. Fix those two boundaries without changing the approved academic semantics or P06 dispatch lifecycle.

Introduce a versioned typed custom-rule compilation result containing rule identity, category, normalized parameters and a deterministic configuration digest. Unsupported/malformed active custom records fail compilation; they are never interpreted as empty policy. Inactive records are not executable. Active malformed constraint JSON or failure to load constraint definitions aborts context loading. Database reads are explicitly institution-scoped as well as protected by PostgreSQL RLS. Configuration errors must propagate through generation as failure.

The independent custom-rule evaluator reads candidate assignments, not CP-SAT variables, objective values or solver status. HARD ban_slot checks each occupied period, including an entry's multi-period span. HARD minimum_room_capacity requires actual candidate capacity metadata; missing/invalid metadata produces NOT_EVALUATED, not PASS. Rule checks have identity, configuration digest, evaluated/unevaluated counts and concrete witnesses. The normal checker report and full matrix include these hard failures/unknowns in their acceptance boundaries. Soft preference evidence is reported separately and cannot override hard vetoes.

This contract is deliberately limited to the existing explicit MON–SAT/P1–P8 custom-rule schemas. Arbitrary calendars, complete teaching sessions, approved P02 policy snapshots and academic HC09/12/13/14/15 interpretation remain P03/P04/full P05 work. Stored legacy custom settings are not relabelled academically approved. Synthetic tests exercise these defined semantics only, with real candidate evaluation and small CP-SAT fixtures. No actual ACSE decision is invented; pending hard-rule evaluations remain blocking.

Do not replace canonical period/calendar work with this bounded span projection. The evaluator rejects invalid spans/coordinates and reports missing capacity; explicit timetable/policy snapshot persistence and full-candidate route parity remain later acceptance requirements. Runtime fallback to an empty rule set on a compilation error is forbidden.

Named plan-eng-review/investigate/review skills were absent from the available catalog. This ADR, source/caller inspection, focused hypotheses and independent negative fixtures provide manual architectural/debugging discipline; skill execution is not claimed.
