# ADR-0001: Adopt Google OR-Tools CP-SAT as Primary Optimization Engine

**Date**: 2026-09-15  
**Status**: accepted  
**Deciders**: System Architect, Solver Lead, Research Lead  

## Context
The Department of Advanced Computer Science and Engineering (ACSE) at VFSTR manages 44 student sections (~2,360 students), ~80 faculty, and 39 physical venues across 48 discrete weekly time slots. The manual Excel scheduling workflow produced Version 5 with 51 physical room clashes and required 5 revisions in 5 days. Timetable scheduling is NP-hard with non-linear multi-interval constraints (e.g., 2h/3h lab continuity, lunch blocks, diurnal shifts, leadership exemptions). We require an optimization engine capable of proving mathematical optimality or zero-clash feasibility within strict execution time limits.

## Decision
We adopt **Google OR-Tools CP-SAT** as the core constraint programming solver. Constraints are modeled natively using integer decision variables, interval variables (`NewIntervalVar`), and resource non-overlap constraints (`AddNoOverlap`). Mathematical conflict verification is delegated to a standalone zero-dependency validator (`ConflictChecker`).

## Alternatives Considered

### Alternative 1: Genetic Algorithms / Evolutionary Heuristics (NSGA-II)
- **Pros**: Easy to implement; naturally suited for multi-objective exploration.
- **Cons**: Stochastic nature cannot guarantee zero hard violations; prone to local optima; inability to prove mathematical infeasibility.
- **Why not**: Institutional timetabling has zero tolerance for room or faculty double-bookings (HC-01, HC-02). A genetic algorithm might leave 1 or 2 subtle clashes undetected.

### Alternative 2: Mixed-Integer Linear Programming (MILP via HiGHS / Gurobi)
- **Pros**: Strong mathematical relaxation bounds; global optimality proofs.
- **Cons**: Laboratory block consecutiveness (2–3 consecutive slots) and no-overlap constraints explode into millions of big-M linearization constraints, severely degrading solver throughput. Commercial solvers (Gurobi/CPLEX) also impose prohibitive licensing costs.
- **Why not**: CP-SAT combines SAT conflict-driven clause learning (CDCL) with MIP cuts and interval propagators, outperforming pure MILP on discrete scheduling benchmarks by 10x–50x while being completely open-source (Apache 2.0).

## Consequences

### Positive
- Zero hard constraint violations guaranteed via deterministic SAT solving.
- Native support for cumulative resource scheduling, intervals, and optional intervals.
- Open-source, highly performant C++ backend with robust Python bindings.
- Multi-threaded search capability natively parallelizes across CPU cores.

### Negative
- Non-linear objectives must be mapped to integer weights and linear sums.
- Constraint debugging requires disciplined conflict extraction (IIS / core extraction) when infeasibility occurs.

### Risks & Mitigations
- **Risk**: Over-constrained scenarios causing solver timeout or infeasibility without explanation.  
  **Mitigation**: Implement hierarchical decomposition (solving cohort by cohort or tier by tier) and run `ConflictChecker.detect()` on partial solutions to pinpoint unsatisfiable subsets immediately.
