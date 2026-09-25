# Codebase Agent Architecture & Deep Capabilities Audit

**VFSTR ACSE Automated Timetable Scheduler — Autonomous Agent Subsystem**  
**Document Type:** Technical Architecture & Code Audit Report  
**Target Audience:** Enterprise Engineering Leads, System Architects, Research Scientists  
**Status:** Verified Against Active Codebase (September 2026)

---

## Executive Summary

The VFSTR Timetable Scheduler codebase hosts an advanced, multi-paradigm autonomous agent subsystem designed to solve the NP-hard university course timetabling problem, provide automated real-time repair of classroom conflicts, dispatch emergency substitutes, schedule mid-term/end-semester examinations, and ingest IoT physical room occupancy.

Unlike primitive chatbot agents that wrap prompt strings around generic Large Language Models, this codebase implements a **Deterministic Neuro-Symbolic Multi-Agent System**. Agents operate with strict mathematical constraint evaluators ([ConstraintRules](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/constraints.py)), formal conflict checkers ([ConflictChecker](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/conflict_checker.py)), Google OR-Tools CP-SAT combinatorial solvers ([CPSATSolver](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/csat_solver.py)), and transactional PostgreSQL write guards ([write_tools.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/write_tools.py)).

This audit report details the full architecture, internal mechanics, peer-to-peer negotiation dynamics, database persistence models, API surfaces, and frontend user interfaces of every agent in the repository.

---

## 1. System Inventory & File Map

The agent subsystem is organized cleanly across models, services, solvers, APIs, and frontend views:

```
Time_Table/
├── backend/
│   ├── app/
│   │   ├── models/
│   │   │   └── agent.py                  # AgentSession, AgentEvent, AgentAction, AgentDecision, ApprovalRequest, AgentRun
│   │   ├── services/
│   │   │   ├── agent_service.py          # Core Agent Engine, OODA Loop, Command Parsing, Simulation, Recovery
│   │   │   ├── multi_agent_scheduler.py  # 7-Agent Society + MasterArbiterAgent Peer Negotiation Loop
│   │   │   ├── multi_agent_consensus.py  # 3-Role (Architect, Solver, Validator) Consensus Engine
│   │   │   ├── substitute_dispatcher.py  # AICTE Workload-Ranked Emergency Substitution Dispatcher
│   │   │   ├── exam_scheduler_agent.py   # EC-01..EC-05 Mid-Term / End-Sem CP-SAT Exam Timetabler
│   │   │   ├── room_telemetry_agent.py   # SmartClass IoT / BLE Beacon Ingest & Ghost Booking Reclamation
│   │   │   ├── tool_registry.py          # 19 Read/Audit Tools & Snapshot Registry
│   │   │   ├── write_tools.py            # 5 High-Assurance Transactional Write Tools with Row Locking
│   │   │   └── agent_websocket_manager.py# Real-time WebSocket Event Streaming Hub
│   │   └── api/v1/
│   │       └── agent.py                  # 13+ REST Endpoints & WebSocket /stream/{session_id}
│   └── solver/
│       ├── csat_solver.py               # solve_local_repair() and full CP-SAT solver
│       └── conflict_checker.py          # Ground-truth mathematical violation detector
└── frontend/
    └── src/app/agent/
        └── page.tsx                     # Next.js 14 Agent Command Center (6 specialized tabs)
```

---

## 2. Core Agent Society & Multi-Agent Scheduler

The core timetable synthesis engine is implemented in [multi_agent_scheduler.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/multi_agent_scheduler.py). It models timetable synthesis as a collaborative multi-agent society consisting of **7 Domain-Specialized Agents** coordinated by a **Master Arbiter Agent**.

```mermaid
graph TD
    User([User / Academic Dean]) -->|Natural Command / Scope| Arbiter[MasterArbiterAgent]
    
    subgraph "7-Agent Collaborative Society"
        Arbiter --> SCA[SectionCurriculumAgent<br/>Quotas, Credits, Anchors]
        Arbiter --> FWA[FacultyWorkloadAgent<br/>AICTE Caps, Fatigue, Prep]
        Arbiter --> VBA[VenueBlockAgent<br/>Physical Rooms, Lab Types]
        Arbiter --> TFA[TemporalFlowAgent<br/>Lunch, Breaks, 3h Labs]
        Arbiter --> SWA[StudentWelfareAgent<br/>Gap Hours, Daily Fatigue]
        Arbiter --> LTIA[LabTechInfraAgent<br/>GPU Lab Setup, Maintenance]
        Arbiter --> VA[ValidatorAgent<br/>Ground-Truth ConflictChecker]
    end

    SCA -.->|Critiques & Vetoes| Arbiter
    FWA -.->|Critiques & Vetoes| Arbiter
    VBA -.->|Critiques & Vetoes| Arbiter
    TFA -.->|Critiques & Vetoes| Arbiter
    SWA -.->|Critiques & Soft Penalties| Arbiter
    LTIA -.->|Critiques & Soft Penalties| Arbiter
    VA -.->|Ground-Truth VETO| Arbiter

    Arbiter -->|Dispute Detected| Repair[OR-Tools CP-SAT Local Repair]
    Repair -->|Updated Candidate Schedule| Arbiter
    Arbiter -->|Unanimous 7/7 Vote| DB[(PostgreSQL Timetable DB)]
```

### 2.1 The 7 Domain Agents

| Agent Name | Primary Mandate | Veto Power | Rules & Constraints Enforced |
|---|---|:---:|---|
| **SectionCurriculumAgent** | Section quotas, year levels, subject credits, library hours, cohort anchors | **YES** | Enforces 36 slots/wk for 2nd Year, 45 slots/wk for 3rd Year, 39 slots/wk for 4th Year. Enforces exactly 1 Library hour for 2nd Year (0 for 3rd/4th). Protects `MINORS/HONORS` to WED P7-P8 & THU P7-P8. Protects 4th Year `SL/EL` to P1-P2 MON-SAT & SAT P6-P8. |
| **FacultyWorkloadAgent** | Instructor workload caps, daily fatigue limits, and lecture preparation windows | **YES** | Enforces AICTE weekly caps (Prof: 12h, Assoc Prof: 14h, Asst Prof: 16h). Detects faculty daily overload (>5 classes/day). Audits continuous teaching stretches (>3 consecutive hours without break). |
| **VenueBlockAgent** | Physical room allocation, room types, lab capacity, and travel distances | **YES** | Enforces zero physical room double-booking. Validates lab room typing (computer labs 604-606, 611-617 vs GPU labs AFTF-12..14). Flags room capacity under-sizing relative to section strength. |
| **TemporalFlowAgent** | Time flow integrity, institutional breaks, lab consecutiveness | **YES** | Prohibits scheduling during Morning Break (09:55–10:10) and Lunch (12:40–13:40). Enforces that 2-hour and 3-hour lab sessions are strictly consecutive without interruptions. |
| **StudentWelfareAgent** | Student learning experience, idle gaps, daily academic load | **NO** (Soft) | Identifies erratic student schedules (e.g., >2 idle gap hours between classes on the same day). Flags uneven daily distribution (>7 hours on Monday, <3 hours on Friday). |
| **LabTechInfraAgent** | Lab maintenance, software turnover, machine reset windows | **NO** (Soft) | Audits consecutive heavy GPU lab usage (DL, CV, GENAI). Prohibits scheduling during Saturday afternoon server maintenance windows (SAT P7-P8). |
| **ValidatorAgent** | Independent ground-truth conflict verification | **YES** | Runs mathematical [ConflictChecker](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/conflict_checker.py) across all candidate slots. Verifies zero room clashes, zero faculty double-bookings, and zero student cohort clashes. |

### 2.2 Peer Critique & Data Structures

Each domain agent implements two standard class methods:
1. `audit(slots: List[Dict[str, Any]]) -> List[AgentCritique]`: Evaluates candidate entries and returns structured issues.
2. `cast_vote(slots: List[Dict[str, Any]]) -> AgentVote`: Evaluates audit findings, classifies hard vetoes, and issues an `APPROVE` or `REJECT` ballot.

```python
@dataclass
class AgentCritique:
    agent_name: str
    rule_id: str
    severity: str  # "HARD_VETO" | "SOFT_PENALTY"
    message: str
    suggested_action: Optional[str] = None
    affected_slot: Optional[Dict[str, Any]] = None

@dataclass
class AgentVote:
    agent_name: str
    vote: str  # "APPROVE" | "REJECT"
    has_veto_power: bool
    violations_detected: int
    rationale: str
    metrics: Dict[str, Any] = field(default_factory=dict)
```

### 2.3 MasterArbiterAgent Negotiation Loop

The [MasterArbiterAgent](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/multi_agent_scheduler.py#L476) executes up to `max_negotiation_rounds` (default: 5) to converge on a conflict-free timetable:
1. **Stage 1 — Anchoring & Scope Isolation**: Loads baseline entries from database for target version (e.g., Version 5 or 12). Filters by target scope (`ALL`, `II_AIML`, `III_YEAR`, or specific section names). Locks cohort anchors (Minors/Honors and SL/EL).
2. **Stage 2 — Collaborative Peer Audits**: Iterates through rounds 1 to 5. Concurrently collects critiques from all 6 specialized agents.
3. **Stage 3 — Dispute Resolution via Local CP-SAT Solver**:
   - Gathers all `HARD_VETO` critiques.
   - Extracts disrupted room codes and faculty names using regex or slot metadata.
   - Invokes `CPSATSolver.solve_local_repair(current_entries, available_rooms, disrupted_room_code, disrupted_faculty_name, priority_level="P1_CRITICAL")`.
   - Replaces affected entries with the solver's minimal-displacement repair and logs a `REPAIR_COMPLETE` event.
4. **Stage 4 — Unanimous 7/7 Consensus Gate**:
   - Collects final ballots from all 7 agents, including the independent [ValidatorAgent](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/multi_agent_scheduler.py#L628).
   - Enforces the invariant: **A timetable cannot be approved or published without a 100% unanimous vote (7/7 APPROVE)**.
   - Persists decision traces into `AgentSession`, `AgentEvent`, and `AgentDecision` tables and broadcasts updates over WebSockets.

---

## 3. Specialized Autonomous Services

### 3.1 AICTE Workload-Ranked Substitute Dispatcher

Located in [substitute_dispatcher.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/substitute_dispatcher.py), the `SubstituteDispatcher` acts as an autonomous faculty replacement engine when an instructor reports sick or on leave:

- **Impact Detection** (`find_impacted_slots`): Queries all timetable entries assigned to the absent instructor across a target academic day.
- **Candidate Evaluation & AICTE Workload Ranking** (`find_candidate_substitutes`):
  - Filters out any faculty member already teaching at `(day, period)` (**HC-02 zero double-booking**).
  - Calculates each candidate's existing weekly teaching load and compares against statutory AICTE rank caps:
    - **Professor**: Max 12 hours/week
    - **Associate Professor**: Max 14 hours/week
    - **Assistant Professor / Sr Asst Prof**: Max 16 hours/week
  - Enforces daily fatigue caps (max 5 classes/day).
  - Rewards subject domain competency (whether the candidate already teaches this subject to other sections).
  - Computes a composite qualification score:
    $$\text{Score} = (1.0 - \text{UtilizationRatio}) \times 40 + (\text{HasSubjectCompetency} \times 35) + (\text{AvailableDailyHours} \times 25)$$
- **Safe Dispatch Execution** (`dispatch_substitute_assignment`):
  - Uses [assign_faculty_to_entry](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/write_tools.py#L364) to update both the JSON `faculty_ids` array and the relational `timetable_entry_faculty` join table.
  - Automatically records an audit action in [AgentAction](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/models/agent.py) with before-and-after clash metrics.

### 3.2 Exam Scheduler Agent

Located in [exam_scheduler_agent.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/exam_scheduler_agent.py), the `ExamSchedulerAgent` formulates mid-term and semester-end exam scheduling as a mathematical CP-SAT problem:

- **Constraints Enforced**:
  - **EC-01 (Cohort Spread)**: Exactly 1 exam per student cohort per day.
  - **EC-02 (Session Partitioning)**: Sessions partitioned into Morning (09:30–12:30) and Afternoon (14:00–17:00).
  - **EC-03 (Cheating Prevention Spacing)**: Enforces an effective capacity of $0.5 \times \text{RoomCapacity}$ (50% seating factor), ensuring alternating student placement.
  - **EC-04 (Invigilator Duty Rotation)**: Non-clashing invigilator assignment balanced across faculty.
  - **EC-05 (Conflict of Interest)**: Faculty members are strictly prohibited from invigilating exams for their own subjects.
- **Solver Formulation**:
  - Decision variables $X_{t, d, s, r} \in \{0, 1\}$ for each exam task $t$, exam date $d$, session $s$, and room $r$.
  - Generates full conflict-free exam schedules within 5–15 seconds of OR-Tools execution.

### 3.3 SmartClass IoT Room Telemetry Agent

Located in [room_telemetry_agent.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/room_telemetry_agent.py), the `RoomTelemetryAgent` bridges the virtual timetable with physical campus reality:

- **Edge Vision & BLE Ingestion** (`record_sensor_telemetry`): Ingests real-time occupancy readings from camera feeds or Bluetooth beacons (`room_code`, `detected_headcount`, `confidence`, `sensor_type`).
- **Utilization & Anomaly Audit** (`audit_room_utilization`): Compares scheduled timetable bookings against live headcounts:
  - **Ghost Booking Detection**: Classroom scheduled on timetable, but edge sensor detects $< 5$ students.
  - **Overcrowding Anomaly**: Detected headcount exceeds physical room seating capacity.
- **Automated Room Reclamation** (`reclaim_ghost_booked_room`):
  - Emits an urgent notice to the Department Timetable Coordinator.
  - Reclaims the unused classroom and marks it immediately available for remedial tutoring or seminar reservations.

---

## 4. Operational Loop, Natural Language Parsing & Recovery

The high-level agent coordinator is implemented in [agent_service.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/agent_service.py). It manages the **OODA Loop (Observe-Orient-Decide-Act)** and session lifecycles.

```mermaid
sequenceDiagram
    autonumber
    actor Admin as Academic Admin
    participant Service as AgentService
    participant Parser as Natural Command Parser
    participant Reg as ToolRegistry
    participant Solver as CPSATSolver
    participant Write as write_tools
    participant DB as PostgreSQL DB
    participant WS as WebSocket Manager

    Admin->>Service: Send Command ("Fix Room 604 clash on MON P3")
    Service->>Parser: parse_natural_command(text)
    Parser-->>Service: Structured Intent (TARGET_ROOM=604, ACTION=REPAIR)
    
    rect rgb(240, 248, 255)
        note over Service, Reg: OBSERVE & ORIENT
        Service->>Reg: get_version_timetable() + detect_conflicts()
        Reg-->>Service: Current schedule & 51 baseline clashes
    end

    rect rgb(255, 245, 238)
        note over Service, Solver: DECIDE
        Service->>Solver: solve_local_repair(disrupted_room="604")
        Solver-->>Service: Minimal-displacement candidate entries
        Service->>DB: Save ApprovalRequest (requires_human=True)
        Service->>WS: Broadcast PROPOSED_REPAIR event
    end

    Admin->>Service: Approve Repair (decision="APPROVE")
    
    rect rgb(240, 255, 240)
        note over Service, Write: ACT (High-Assurance Mutation)
        Service->>Write: apply_timetable_change(candidate_entries)
        Write->>DB: Snapshot baseline to schedule_snapshots table
        Write->>DB: Acquire row locks (with_for_update) & write entries
        Write->>Reg: ConflictChecker.detect(verify_entries)
        alt Violations increased?
            Write->>DB: Transaction Rollback!
        else Violations reduced or equal?
            Write->>DB: Transaction Commit!
        end
        Service->>WS: Broadcast MUTATION_COMMITTED
    end
```

### 4.1 Natural Language Intent Parsing

`parse_natural_command()` uses pattern-matching regex and lexical extraction to parse administrator directives into structured tool commands:
- Detects operations: `AUDIT`, `SIMULATE_FAILURE`, `REPAIR_ROOM`, `DISPATCH_SUBSTITUTE`, `EXAM_SCHEDULE`, `RUN_SYNTHESIS`.
- Extracts entities: Room codes (`604`, `AFTF-12`), Days (`MON`..`SAT`), Periods (`1`..`8`), Faculty names (`Dr. M. Sailaja`), and Section names (`II_AIML_A`).

### 4.2 State Recovery & Dead Session Healing

To guarantee enterprise robustness against unhandled server restarts:
- `recover_dead_sessions()`: Scans the database at server startup for any `AgentSession` stuck in active states (`running`, `repairing`, `evaluating`) without recent updates (>5 minutes).
- Automatically resets them to `failed` or `recovered`, logs an audit incident, and prevents zombie background threads.

---

## 5. Tool Registry & High-Assurance Write Engine

The codebase strictly decouples **Read/Observation Tools** from **Write/Mutation Tools** to ensure an auditable blast radius.

### 5.1 Read & Audit Tools ([tool_registry.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/tool_registry.py))

The `ToolRegistry` exposes 19 deterministic query tools:
1. `get_rooms`: Fetches all classroom and lab records.
2. `get_faculty`: Fetches all instructors and rank metadata.
3. `get_sections`: Fetches all 44 academic sections.
4. `get_subjects`: Fetches credit hours, L/T/P distribution, and lab flags.
5. `get_timetable_version`: Retrieves version metadata and active status.
6. `detect_conflicts`: Evaluates [ConflictChecker](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/conflict_checker.py) ground-truth clashes.
7. `audit_section_quotas`: Validates 36h/45h/39h section quotas.
8. `audit_faculty_workload`: Validates AICTE rank-hour caps.
9. `audit_room_utilization`: Checks venue capacity vs. enrollment.
10. `audit_lab_continuity`: Checks 2h and 3h lab consecutive blocks.
11. `audit_break_protection`: Checks lunch (12:40–13:40) and break blocks.
12. `audit_minors_honors`: Validates WED P7-P8 & THU P7-P8 locks.
13. `audit_4th_year_slel`: Validates 4th year SL/EL locks.
14. `audit_library_hours`: Validates 1h for 2nd Year, 0h for 3rd/4th Year.
15. `get_faculty_free_slots`: Finds open teaching slots for an instructor.
16. `get_room_free_slots`: Finds open periods for a classroom or lab.
17. `save_schedule_snapshot`: Persists JSON schedule states for point-in-time recovery.
18. `log_action`: Writes structured logs to the `agent_actions` table.
19. `get_session_snapshots`: Retrieves historical state snapshots for rollback.

### 5.2 Transactional Write Engine ([write_tools.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/write_tools.py))

Every mutation to the timetable passes through [write_tools.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/write_tools.py). This module enforces a **Fail-Safe Mutation Invariant**:

```
Pre-Mutation Conflict Check (before_violations)
  ↓
Snapshot Schedule to DB (`schedule_snapshots`)
  ↓
Acquire Database Row Locks (`with_for_update()`)
  ↓
Apply Proposed Mutations to TimetableEntry & Join Tables
  ↓
Re-Query Entire Timetable through Service Read Path
  ↓
Post-Mutation Ground-Truth Conflict Check (after_violations)
  ↓
IF after_violations > before_violations:
    ROLLBACK TRANSACTION! Raise Exception.
ELSE:
    COMMIT TRANSACTION! Log Action & Emit WebSocket Event.
```

The 5 transactional write tools are:
1. `apply_timetable_change`: Persists batch candidate entries onto existing rows.
2. `publish_schedule`: Creates a new immutable `TimetableVersion` (strictly refused if hard violations $>0$).
3. `assign_faculty_to_entry`: Replaces instructors on a slot (strictly refused if any instructor becomes double-booked).
4. `create_timetable_entry`: Inserts a brand new class slot (strictly refused if placement creates a clash).
5. `delete_timetable_entry`: Deletes a slot while cleaning up `timetable_entry_faculty` join rows.

---

## 6. Persistence Models & Database Schemas

The agent subsystem is backed by 6 relational tables defined in [backend/app/models/agent.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/models/agent.py):

| Table Name | Primary Purpose | Key Columns |
|---|---|---|
| `agent_sessions` | Tracks conversational and autonomous execution sessions | `id`, `session_token`, `status`, `target_version_id`, `current_step`, `summary`, `context` (JSONB) |
| `agent_events` | Granular audit trail of every agent action and message | `id`, `session_id`, `event_type`, `source`, `severity`, `summary`, `payload` (JSONB), `created_at` |
| `agent_actions` | Execution log of tool calls, runtimes, and I/O | `id`, `session_id`, `tool_name`, `inputs` (JSONB), `outputs` (JSONB), `execution_time_ms` |
| `agent_decisions` | Formal rationale for every scheduling choice | `id`, `session_id`, `decision_type`, `reason_code`, `selected_option`, `risk_level`, `rationale` |
| `approval_requests` | Human-in-the-loop governance requests | `id`, `session_id`, `action_type`, `status` (PENDING/APPROVED/REJECTED), `proposed_payload`, `requires_human` |
| `agent_runs` | Performance tracking for multi-agent synthesis runs | `id`, `session_id`, `algorithm`, `total_violations`, `runtime_seconds`, `is_unanimous`, `vote_metrics` |

---

## 7. API Surfaces & WebSocket Streaming

The FastAPI router in [backend/app/api/v1/agent.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/api/v1/agent.py) exposes 13 REST endpoints and 1 real-time WebSocket connection:

### 7.1 REST Endpoints

- `POST /api/v1/agent/session`: Initializes a new agent session.
- `GET /api/v1/agent/session/{session_id}`: Retrieves session state, history, and context.
- `POST /api/v1/agent/command`: Sends a natural language or structured directive to the agent.
- `POST /api/v1/agent/multi-agent-synthesis`: Triggers full 7-agent collaborative synthesis loop.
- `POST /api/v1/agent/multi-agent-consensus`: Executes 3-role (Architect, Solver, Validator) consensus.
- `POST /api/v1/agent/substitute/impact`: Finds all slots impacted by an absent instructor.
- `POST /api/v1/agent/substitute/candidates`: Computes AICTE workload-ranked replacement candidates.
- `POST /api/v1/agent/substitute/dispatch`: Commits a verified faculty substitution.
- `POST /api/v1/agent/exam/generate`: Generates mid-term / end-sem exam timetables with 50% spacing.
- `POST /api/v1/agent/telemetry/ingest`: Ingests IoT vision / BLE headcount readings.
- `GET /api/v1/agent/telemetry/audit`: Audits live venue utilization and flags ghost bookings.
- `POST /api/v1/agent/simulate-failure`: Injects synthetic room equipment or power failures.
- `POST /api/v1/agent/decision/{approval_id}`: Approves or rejects a pending human-in-the-loop repair.

### 7.2 Real-Time WebSocket Streaming

- `WS /api/v1/agent/stream/{session_id}`: Powered by `AgentWebSocketManager`. As the agent executes multi-round negotiations, CP-SAT local repairs, or substitute dispatches, it pushes real-time JSON frames to the frontend client:
  ```json
  {
    "type": "AGENT_EVENT",
    "event_type": "ROUND_AUDIT",
    "summary": "Round 1 complete: 51 critiques, 4 hard vetoes across 7 agents.",
    "stage": "ROUND_1_PEER_CRITIQUE",
    "round": 1
  }
  ```

---

## 8. Frontend Integration: The Agent Command Center

The Next.js 14 agent console is implemented in [frontend/src/app/agent/page.tsx](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/frontend/src/app/agent/page.tsx). It provides an operator dashboard split into 6 functional tabs:

1. **Synthesis Tab**: Controls the 7-agent collaborative scheduler. Allows selecting academic year scopes (`ALL`, `II_AIML`, `III_YEAR`, `IV_YEAR`), configuring max negotiation rounds, entering custom directives, displaying live peer critique streams, and visualizing unanimous voting ballots.
2. **Simulation Tab**: Allows testing system resilience by simulating venue outages (e.g., "Room 604 projector failure"). Shows before-and-after clash counts, proposed local repairs, and a 1-click `[Approve & Apply to Database]` button.
3. **Substitute Tab**: Emergency leave dispatcher interface. Selects an absent instructor and day, visualizes affected teaching periods, displays ranked substitute candidates with AICTE workload bars, and dispatches replacements.
4. **Exam Tab**: Mid-term and end-sem exam timetabler. Configures exam start dates, duration, spacing factors (default: 0.5 for cheating prevention), generates conflict-free schedules, and visualizes room allocations.
5. **Telemetry Tab**: SmartClass IoT live monitor. Simulates edge vision camera readings, identifies ghost bookings (reserved rooms with $<5$ students), and features a 1-click `[Reclaim Venue]` action.
6. **Pareto Tab**: Multi-objective trade-off explorer comparing schedules across hard violation counts, faculty travel distance, and student gap distribution.

---

## 9. Code Quality & Architecture Strengths

1. **Zero Hallucination Writes**: Unlike LLM agents that generate hallucinated JSON schedules, all mutations in this codebase are computed by deterministic CP-SAT solvers and verified by ground-truth conflict checkers before writing to PostgreSQL.
2. **Atomic Row-Level Locking**: [write_tools.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/write_tools.py#L131) uses `.with_for_update()`, preventing race conditions during concurrent multi-user or multi-agent timetable edits.
3. **Comprehensive Audit Logging**: Every tool call, event, decision rationale, and schedule snapshot is permanently stored in PostgreSQL relational tables.
4. **Domain-Specific Constraints**: Integrates institutional VFSTR rules (Minors/Honors Wednesday/Thursday locks, 4th Year SL/EL blocks, AICTE faculty workload caps).
5. **Real-Time Human-in-the-Loop Feedback**: Operators can watch negotiations unfold live via WebSockets and retain final veto authority over critical repairs.

---

## 10. Audit Conclusion

The VFSTR timetable agent subsystem is an exceptionally well-engineered, mathematically grounded neuro-symbolic platform. It successfully bridges academic domain constraints with deterministic combinatorial solvers and auditable database transactions. 

The next report, **[Enterprise Multi-Agent Gap Analysis Report](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/Enterprise_Multi_Agent_Gap_Analysis_Report.md)**, benchmarks this system against enterprise production standards (LangGraph, CrewAI, AutoGen, Model Context Protocol, distributed task queues, and semantic LLM reasoning) to highlight architectural gaps and production readiness limitations.
