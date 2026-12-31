# Decision support and model governance

Use a deterministic check for every proposed timetable change. A classifier can suggest a workflow. It cannot establish room availability, approve a policy or publish a version.

## Decision paths

| Component | Evidence level | Input and result |
| --- | --- | --- |
| [Laya service](https://github.com/9046balaji/Time-Table/blob/main/backend/app/services/laya_service.py) | Implemented, optional | Calls `LAYA_SERVICE_URL` (`LAYA_REQUEST_TIMEOUT_S`, default `5.0s`) for `classify_intent()`, `evaluate_repair_risk()`, and `select_best_substitute()`. Rule-based `_fallback_intent()` activates when unavailable. Local checkpoint directory `models/laya-typed-decisions/` is present outside Git. |
| [Agent review](https://github.com/9046balaji/Time-Table/blob/main/backend/app/services/multi_agent_scheduler.py) | Implemented | 7 domain agents (`SectionCurriculumAgent` with hard veto power, `FacultyWorkloadAgent`, `VenueBlockAgent`, `TemporalFlowAgent`, `StudentWelfareAgent`, `LabTechInfraAgent`, `ValidatorAgent`) orchestrated by `MasterArbiterAgent`. Requires unanimous `APPROVE` and `VALIDATED` status (line 1450); agent exceptions fail closed (line 1251). |
| [Adaptive repair](https://github.com/9046balaji/Time-Table/blob/main/backend/solver/adaptive_lns_rl.py) | Experimental (MAB active, neural inactive) | Online Multi-Armed Bandit roulette-wheel over 5 destroy (`ROOM_NEIGHBORHOOD_DESTROY`, `FACULTY_ROTATION_DESTROY`, `TEMPORAL_WINDOW_SHIFT`, `WORST_PENALTY_DESTROY`, `CONFLICT_CORE_MUS_DESTROY`) and 2 repair (`CPSAT_BOUNDED_REPAIR`, `GREEDY_BEST_FIT_INSERT`) operators (`MAX_UNFROZEN=6`, `DECAY_LAMBDA=0.85`, `MIN_WEIGHT=1.0`, rewards `+10/+5/+1/-2`). `NeuLNSPolicyNetwork` (`16->32->16->5+1`) is not loaded (`policy_net=None`; no verified checkpoint configured). |
| [Neural warm starts](https://github.com/9046balaji/Time-Table/blob/main/backend/solver/neural_warm_start.py) | Experimental, disabled by default | `BipartiteGraphMessagePassing` (`in_dim=16`, `hidden_dim=32`, fixed `num_slots=48` hardcoded to `MON`–`SAT` × periods `1`–`8`, 1 message-passing step implemented) predicts slot and room affinity logits. Disabled unless `GNN_REMOTE_WARM_START_ENABLED=true` and `GNN_REMOTE_CHECKPOINT_PATH` is set. Does **not** dynamically adapt to non-48-slot grids (such as a 5×6 = 30-slot institution). Normal path emits deterministic hints only. |

The Compose Laya profile names the CPU service. Both CPU and GPU instances are protected. Check the selected inference path and fallback reason before interpreting a score. An unavailable router can produce a rule-based intent. Other tasks need their own failure handling. Avoid routing institutional content to an external model without authorization.

## Evaluate a proposal

For a substitute or room disruption, review curriculum coverage, workload and venue critiques together. Preserve vetoes and require unanimous agreement where the repair path requires it. Run independent checks on the resulting entries. Escalate a repeated or rejected proposal to the coordinator.

## Promote a model

1. Record the model identifier, checkpoint digest, feature schema, inference configuration and code revision. Document training data provenance and permitted use. Keep evaluation terms or institutions out of training.
2. Compare with a deterministic baseline on identical snapshots and budgets. Measure valid coverage, hard violations, time to first feasible result, moved classes and fallback frequency.
3. For confidence decisions, compare predicted probability bands with observed correctness. Recalibrate against approved labeled samples before setting a threshold.
4. Monitor changes in missing features, score distribution and rejection rates by cohort. If quality drops, stop using the affected recommendation and route decisions to review.

Use **integrated** only after tracing an executed application path, **validated** after a defined acceptance test and **production-approved** after operational sign-off. Planned work has no implementation evidence. This reference assigns no production approval.
