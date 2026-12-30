# Scheduling Engine & Solvers

**Evidence:** `repo://backend/solver/csat_solver.py#L20-L55`
**Scope:** Static source inspection and offline AST dependency graph benchmark (CodeWiki `2.0.0`, later removed after evaluation). No solver run or timetable publication was executed.

## Verified Inventory & AST Graph Metrics

- **Solver modules:** **51** Python files in `backend/solver/` (excluding `__init__.py`)
- **Core engine dependency:** `ortools==9.15.6755` (`backend/requirements.txt`)
- **Recorded offline CodeWiki AST benchmark on `backend/solver/`** (2.212s, zero LLM calls):
  - **52** files covered (includes package init)
  - **664** extracted components (`163` functions, `95` classes, `404` methods, `2` file nodes)
  - **95** leaf nodes
  - **923** dependency edges

> **Status note:** `docs/architecture/README.md` was refreshed on `2026-12-30` from 43 to 51 solver modules.

## Status Certification Truthfulness

In `backend/solver/csat_solver.py` (`_certify_cp_status`, lines 20-29):

- Returns `("OPTIMAL", "GLOBAL_OPTIMAL")` **only** when `status == "OPTIMAL"`, both `objective` and `bound` are finite, and `objective == bound`.
- Downgrades tolerance-gap terminations (`objective != bound`) to `("FEASIBLE", "WITHIN_GAP_TOLERANCE")`.
- Downgrades missing or non-finite bounds to `("FEASIBLE", "FEASIBLE_INCUMBENT")`.

## Core Solver Module Map (`backend/solver/`, 51 modules)

| Module | Role | Status |
| --- | --- | --- |
| `csat_solver.py` | Hierarchical Google OR-Tools CP-SAT solver (`ortools==9.15.6755`) | Primary generator |
| `conflict_checker.py` | Independent `O(N)` physical-room, faculty, and section overlap detector | Authoritative validator |
| `incremental_validator.py` | `ScheduleIndexStore` inverted index for interactive move/swap checks | Production UI gate |
| `lns_repair_solver.py` | Localized Large Neighborhood Search CP-SAT repair | Targeted repair |
| `hybrid_cpsat_solver.py` | Hybrid CP-SAT orchestration wrapper | Alternative / hybrid |
| `genetic_algorithm.py`, `beam_search.py`, `benders_decomposer.py` | Metaheuristic / decomposition solvers | Experimental |
| `adaptive_lns_rl.py`, `neural_warm_start.py` | RL-assisted LNS and warm-start accelerators | Experimental (fallback-guarded) |

## Status Certification Truth Table (`_certify_cp_status`)

| Raw CP-SAT Status | Condition | Returned `(status, certification)` |
| --- | --- | --- |
| `OPTIMAL` | Finite `objective` and `bound`, `objective == bound` | `("OPTIMAL", "GLOBAL_OPTIMAL")` |
| `OPTIMAL` | Finite `objective` and `bound`, `objective != bound` | `("FEASIBLE", "WITHIN_GAP_TOLERANCE")` |
| `OPTIMAL` | Missing or non-finite `objective` / `bound` | `("FEASIBLE", "FEASIBLE_INCUMBENT")` |
| `FEASIBLE` | Any incumbent solution | `("FEASIBLE", "FEASIBLE_INCUMBENT")` |
| Other (`UNKNOWN`, `INFEASIBLE`) | No proven solution | `(status, "NONE")` |

## Recorded Benchmark Highlights (`docs/review1_evidence/BASELINE_COMPARISON.csv`)

- **II-AIML (12 sec, 492 periods):** Hierarchical CP-SAT reached `492/492` (`FEASIBLE`) in `29.483s` (soft penalty `2,460`, `99.1%` morning) vs. flat baseline `53.002s` (soft penalty `8,640`, `65.3%` morning).
- **MON LAB 2 Outage (12 sec, 492 periods):** Localized LNS repair recovered `492/492` (`OPTIMAL`, `0.0%` gap) in `0.0095s` with `0.48%` disruption vs. naive global re-solve timing out (`UNKNOWN`, `37.648s`).
- **Full ACSE Snapshot (44 sec, 1,620 periods):** Hierarchical CP-SAT (90s) achieved `1,486/1,620` (`91.73%`, `PARTIAL`, `0` clashes) vs. flat baseline `0/1,620` (`UNKNOWN`). Complete 44-section approved-input generation remains a release gate.

## Deterministic Input Snapshotting

`_canonical_snapshot_value()` converts dictionaries (sorted keys), sets/frozensets (canonical sorted JSON order), lists/tuples, paths (POSIX), and Pydantic models into deterministic JSON-compatible payloads. `_write_hierarchical_solver_input_snapshot()` is disabled unless both an explicit path and a synthetic fixture classification are set, preventing accidental persistence of production personal data.

Back to [Overview](index.md).
