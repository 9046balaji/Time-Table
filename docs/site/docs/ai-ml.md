# AI/ML & Multi-Agent Architecture

**Evidence:** `repo://backend/app/services/laya_service.py#L1-L90`, `repo://backend/app/services/multi_agent_scheduler.py#L1-L90`, `repo://docker-compose.yml#L94`
**Scope:** Static source inspection and local model artifact check. No inference or external LLM call was executed.

## Laya Decision Engine (System 1)

- **Model:** `convaiinnovations/laya-typed-decisions` (ModernBERT-large backbone, 421M parameters)
- **Local weights verified:** `models/laya-typed-decisions/model.safetensors` (`842,609,220` bytes) alongside `rl_agent_config.json`, `encoder/`, and `tokenizer/`.
- **Service architecture (`backend/app/services/laya_service.py`):**
  - `RemoteLayaRouter` proxies HTTP `/predict` requests with `follow_redirects=False` and validated `http`/`https` schemes, reading timeout from `LAYA_REQUEST_TIMEOUT_S` (default `5.0s`).
  - `LayaDecisionEngine` is a singleton providing `classify_intent()`, `evaluate_repair_risk()`, and `select_best_substitute()`, with bounded caches (`_MAX_CACHE_SIZE = 1024`) and reconnect cooldown (`15.0s`).
  - Module docstring documents calibration caution: out-of-the-box `ECE = 0.213` (Brier `0.062`); probability thresholds require local labeled calibration before production gating.
  - Hard configuration rule: `USE_TF=0` must be set before importing `transformers` or `laya`; keep choice questions to `<= 16` options with `<= 60` char descriptions.

> **Drift note (important):** Commit `e103cc4d` switched the default Laya Compose service from GPU to CPU. `docker-compose.yml` line 94 defines **`vfstr_laya_cpu`**, whereas `AGENTS.md`, `RELEASE_CHECKLIST.md`, and `docs/architecture/decisions/0001-architecture-as-code.md` still mention only `vfstr_laya_gpu`. Both names must be treated as protected until updated explicitly.

## AI/ML Maturity & Responsibility Matrix

| Component | Module | Status | Deterministic Boundary |
| --- | --- | --- | --- |
| Laya System 1 Router | `backend/app/services/laya_service.py` | Implemented (profile-gated `laya`; calibration required) | Rule fallback if unreachable; cannot bypass hard constraints |
| Multi-Agent Consensus | `backend/app/services/multi_agent_scheduler.py` | Implemented (`AgentVote`, `AgentCritique`, SHA-256 loop hash) | Hard vetoes enforced deterministically |
| Disruption Simulator | `backend/app/services/mission_simulator.py` | Implemented | Stress-tests rooms/labs/faculty without mutating live data |
| Exam Scheduler Agent | `backend/app/services/exam_scheduler_agent.py` | Implemented | Separate exam constraint rules |
| Adaptive LNS-RL & Neural Warm Start | `backend/solver/{adaptive_lns_rl,neural_warm_start}.py` | Experimental | Optional accelerators; independent validation authoritative |

## Multi-Agent Scheduler Types

In `backend/app/services/multi_agent_scheduler.py`:

- `hash_schedule_state(entries)` produces a deterministic SHA-256 fingerprint of sorted `(day, period, room, section, faculty, subject)` tuples to prove A-B oscillation loops.
- Defines `AgentCritique` (`severity`: `HARD_VETO` or `SOFT_PENALTY`) and `AgentVote`.
- Imports `ConflictChecker`, `CPSATSolver`, and optional `ConflictPriorityRanker`, `AgentNegotiatedLNS`, and `SolverConflictExplainer` with graceful fallback.
- Governance invariant: deterministic hard constraints and independent validation always override model or agent outputs.

Back to [Overview](index.md).
