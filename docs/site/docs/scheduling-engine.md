# How generation works

A timetable must cover teaching demand while keeping shared resources available for every assigned period. Optimization ranks legal alternatives. Coverage, conflict detection and release eligibility answer different questions.

## From academic records to variables

Start with section and subject requirements, instructor allocations, room eligibility, approved rules, locked entries and the effective time grid. Preserve the source revision and the exact input snapshot with the run. Sorting dictionary keys and sets during snapshot construction makes comparisons meaningful when input order changes.

In the [Boolean model](https://github.com/9046balaji/Time-Table/blob/main/backend/solver/csat_solver.py#L2725), `x[s,c,r,t]` represents a section, subject, room and slot choice. Actual CP-SAT variable families constructed in `csat_solver.py` include:

- `x_{s_id}_{sub_id}_{r_id}_{t_id}` (line 2725) — primary assignment Boolean variable.
- `start_{s_id}_{sub_id}_{r_id}_{lab_day}_{p1}` (line 3475) and `single_start_{...}` (line 3544) — contiguous multi-period and single-period practical start indicators.
- `has_lab_*`, `has_th_*`, `same_day_*` (lines 3622–3628) — cross-modality same-day lab and theory isolation.
- `sec_fatigue_*` (line 3180) — consecutive-period fatigue slack.
- `act_*` (line 4172), `u_*`, `v_*`, `hole_*` (line 4228), `p4_sandwich_*` (line 4243), `empty_first_hour_*`, `empty_p3_anchor_*`, `morning_contig_*` (lines 4266–4312) — daily activity, hole/gap linearization, and morning-anchor slack variables.

The teaching allocation connects choices to instructors. A selected assignment consumes capacity in each affected resource's timetable. For an ordinary exclusive room, the sum of choices using that room in a slot must be at most one. Combined teaching and virtual activities require their own resource rules.

A practical spanning consecutive periods needs a legal start. The model links start indicators to occupied periods. For example, three isolated free periods can satisfy a count of three but cannot host a three-period block. Check eligible starts before increasing the time limit.

## Hard rules and cost

Room eligibility, instructor availability, section collisions and fixed commitments restrict choices. `csat_solver.py` and `conflict_checker.py` reference hard constraints `HC-01` through `HC-15` (including room conflict `HC-01`, faculty conflict `HC-02`, section conflict `HC-03`, subject frequency `HC-04`, capacity/room-type pruning `HC-05`/`HC-06`, multi-period lab isolation & continuity `HC-07`/`HC-08`, Minors/Honors global window `HC-09`, senior morning blank/consecutive faculty limits `HC-10`, leadership morning exclusion `HC-11`, library study hours `HC-14`, mentoring/counselling lock `HC-15`) and soft constraints `SC-01` through `SC-12` (including weekly workload cap `SC-01`, theory/lab day spreading `SC-04`, capacity fit & home-room anchor `SC-05`, GPU lab suitability `SC-06`, building locality `SC-07`, anti-homogenization `SC-08`, diurnal alignment `SC-09`, end-of-day quiet hour `SC-12`).

Key numeric penalties configured in `csat_solver.py`: `hard_penalty_weight=10000`, schedule hole `1500` (periods 3–5) / `800` (other), lab-only faculty in lecture `1000`, cross-building theory roaming `600`, foreign classroom `350`, math tutorial in lab `100`, non-GPU lab for AI/DL `int(w_sc06 * 0.70)`, and Period 8 quiet hour `50`.

Check the effective rule configuration before treating a preference as mandatory. Increasing a weight changes candidate ranking and can shift gaps to another group. Compare objective values only for the same demand, constraints and weights. An apparent improvement after losing a required class is a coverage regression.

## Choosing a formulation

The [strategy selector](https://github.com/9046balaji/Time-Table/blob/main/backend/solver/strategy_selector.py) uses `FLAT_BINARY_VAR_BUDGET = 250_000` and `MIN_VIABLE_STAGE_BUDGET_SECONDS = 1.5` to separate recommendations from compatibility checks. Once `assignments * usable_slots * rooms` exceeds the flat budget, it never falls back to `FLAT` even when `stage_budget_tight=True`. Record the selected strategy and fallback reason as well as the requested mode.

- **Flat CP-SAT** considers choices together. The selector compares an estimate of Boolean variables with its flat budget. A small problem can benefit from keeping all shared resources visible.
- **Hierarchical solving** stages groups of sections. Earlier allocations reduce later options. The budget estimate uses individual stages above 20 sections and pairs for smaller groups. A tight stage budget can leave later groups incomplete. Inspect the first stage that loses demand.
- **Two-stage solving** assigns global times and faculty first, then assigns physical rooms. Pool capacity in the first stage cannot guarantee an exact room match. The second stage can retry separated classroom and lab pools as a combined dual-use pool. Custom rules or locks affect eligibility.
- **Hybrid intervals** require an explicit compatible selection. Check practical span, dynamic rules, availability and blocked slots. Beam search requires the hierarchical path. Do not assume every solver module participates in a run.

## Read the outcome

[Certification](https://github.com/9046balaji/Time-Table/blob/main/backend/solver/csat_solver.py#L21-L29) preserves an optimal result only with finite, equal objective and bound. A gap-tolerance result becomes feasible. A feasible incumbent establishes a candidate for the modeled problem. It offers no proof that all institutional demand reached that model.

Distinguish a proven infeasible model from a timeout without a solution. For infeasibility, trace a missing activity from required hours through instructor windows, room eligibility, legal block starts and locks. For a timeout, compare model size and stage consumption before changing the budget. Preserve an incomplete result for diagnosis.

## Repair a disruption

For a room closure, identify entries in the affected window and their competing resources. Keep locked assignments fixed. Local large neighborhood search reconsiders a subset of assignments to limit disruption. Compare moved entries and remaining demand with the original. A local failure may require a wider authorized solve. Recheck conflicts across the boundary, including instructors teaching outside the repaired department.

## Publication

![Decision path from approved inputs to an active timetable](generated/release.svg)

Arrows label decisions. The green box is the released state. A return arrow means the coordinator must correct inputs and request a new candidate.

The [publication service](https://github.com/9046balaji/Time-Table/blob/main/backend/app/services/version_lifecycle_service.py#L808-L1100) checks snapshots and, for bound v1 output, source revision and output integrity. It can reject a blocked session contract, provisional room coverage, missing physical rooms, empty output or insufficient section coverage. It checks hard violations and can reject a candidate on independent validation. Preserve the exact rejection code. A source revision mismatch requires regeneration against current data.

## Benchmark a change

Use an isolated synthetic snapshot. Record revision, input hash, strategy, seed, worker count, work cap and wall deadline. Run baseline and candidate with one worker and repeat with a second calendar. Compare required versus assigned demand, independent violations, bound, objective, moves and elapsed time. Report timeouts and partial runs alongside successful ones. Check assignment hashes before claiming repeatability.
