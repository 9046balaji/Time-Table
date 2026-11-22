# P09: Interval solver correctness boundary

## Status

Verified for this bounded opt-in slice by the focused P09 test module (8 passed). The default Boolean CP-SAT path remains unchanged and remains the default.

## Decision

The interval formulation fails closed when a positive demand cannot be represented as an integer number of continuous tasks, or when no room satisfies its type and capacity filter. A zero demand creates no task. These checks prevent silent truncation, fabricated tasks, and fallback assignment to incompatible rooms.

The interval solver remains opt-in through the existing `HYBRID`, `HYBRID_INTERVAL`, or `INTERVAL` algorithm setting. A small matched synthetic instance is exercised through both formulations and each result is checked independently with `ConflictChecker`.

## Scope and evidence limits

This slice does not establish full feature parity between interval and Boolean formulations. It does not establish performance improvement. It does not certify all institutional hard or soft constraints, combined cohorts, blocked resources, warm-start behavior, or production curriculum inputs on the interval path. Further parity work needs a broader matched fixture corpus and independent checks for each declared constraint family.
