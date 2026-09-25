# Autonomous Agents & Google OR-Tools CP-SAT Interaction Audit: Functionality, Mechanics & Data Flow

**VFSTR ACSE Automated Timetable Scheduler — System Architecture Audit**  
**Document Type:** Technical Interaction Audit & Code Traceability Report  
**Focus:** Exact Integration Mechanics Between the Multi-Agent Subsystem and Google OR-Tools CP-SAT  
**Date:** September 2026  
**Status:** Verified Against Active Repository Code (`backend/app/services/multi_agent_scheduler.py`, `backend/solver/csat_solver.py`, `backend/app/services/exam_scheduler_agent.py`)

---

## Executive Summary

A common misconception in AI scheduling is that agents either replace mathematical solvers or operate as disconnected chatbot wrappers. In the VFSTR Timetable Scheduler codebase, the autonomous agents and **Google OR-Tools CP-SAT** are tightly integrated into a **Cooperative Supervisory Control Architecture**.

CP-SAT serves as the **combinatorial computation engine**, executing branch-and-bound constraint optimization, while the multi-agent society operates as an **institutional governance board**. The agents continuously supervise solver outputs, audit institutional compliance (curriculum quotas, AICTE faculty limits, venue fit, lunch/break flow), mediate peer disputes, trigger targeted solver repairs, and enforce a strict **7/7 unanimous consensus gate** before any timetable entry can be committed to PostgreSQL.

This report documents the exact interaction touchpoints, data contracts, execution loops, and functional capabilities connecting the agents with Google OR-Tools in the codebase today.

---

## 1. High-Level Interaction Architecture

The agent-solver ecosystem operates across four interconnected tiers:

```mermaid
graph TB
    subgraph "Tier 1: High-Level Orchestration and Commands"
        Operator["Academic Dean / Coordinator"] --> AgentService["AgentService<br/>backend/app/services/agent_service.py"]
        AgentService --> Arbiter["MasterArbiterAgent<br/>backend/app/services/multi_agent_scheduler.py"]
    end

    subgraph "Tier 2: Combinatorial Computation Engine"
        Arbiter <-->|"Triggers solve_local_repair"| Solver["CPSATSolver<br/>backend/solver/csat_solver.py"]
        ExamAgent["ExamSchedulerAgent<br/>backend/app/services/exam_scheduler_agent.py"] -->|"Native cp_model.CpModel"| ORTools["Google OR-Tools Engine"]
        Decomposer["HierarchicalDecomposer<br/>backend/app/solver/hierarchical_decomposer.py"] -->|"Intra-Year Micro-Solves"| Solver
    end

    subgraph "Tier 3: The 7-Agent Supervisory Audit Board"
        Solver -->|"Outputs Candidate Timetable"| SCA["SectionCurriculumAgent<br/>HC-09, HC-10, Quotas"]
        Solver -->|"Outputs Candidate Timetable"| FWA["FacultyWorkloadAgent<br/>HC-02, HC-11 AICTE, Fatigue"]
        Solver -->|"Outputs Candidate Timetable"| VBA["VenueBlockAgent<br/>HC-01, HC-05, HC-06 Labs"]
        Solver -->|"Outputs Candidate Timetable"| TFA["TemporalFlowAgent<br/>HC-07 Breaks, HC-08 Labs"]
        Solver -->|"Outputs Candidate Timetable"| SWA["StudentWelfareAgent<br/>SC-03 Gaps, SC-04 Fatigue"]
        Solver -->|"Outputs Candidate Timetable"| LTIA["LabTechInfraAgent<br/>GPU Lab Maintenance"]
        Solver -->|"Outputs Candidate Timetable"| VA["ValidatorAgent<br/>ConflictChecker Ground Truth"]
    end

    subgraph "Tier 4: Transactional Persistence and Guard"
        VA -->|"7/7 Unanimous Approval Required"| WriteTools["write_tools.py<br/>Row-Locking with_for_update"]
        WriteTools --> DB[("PostgreSQL Database<br/>timetable_entries")]
    end

    SCA -->|"Critiques and Veto Ballots"| Arbiter
    FWA -->|"Critiques and Veto Ballots"| Arbiter
    VBA -->|"Critiques and Veto Ballots"| Arbiter
    TFA -->|"Critiques and Veto Ballots"| Arbiter
    SWA -->|"Critiques and Veto Ballots"| Arbiter
    LTIA -->|"Critiques and Veto Ballots"| Arbiter
    VA -->|"Critiques and Veto Ballots"| Arbiter
```

---

## 2. Deep Code Trace: Where and How Agents Invoke OR-Tools

### 2.1 Touchpoint 1: `MasterArbiterAgent` Local Repair Loop
* **File & Line**: [`backend/app/services/multi_agent_scheduler.py:L584-L615`](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/multi_agent_scheduler.py#L584)
* **Mechanics**:
  During multi-agent synthesis, `MasterArbiterAgent` executes up to 5 rounds of peer negotiations. Whenever specialized agents issue `HARD_VETO` critiques, the Arbiter directly commands CP-SAT to execute a localized, minimal-displacement repair:

```python
# Code snippet from backend/app/services/multi_agent_scheduler.py
if hard_vetoes:
    self._log_event(
        self.AGENT_NAME, "VenueBlockAgent", "DISPUTE_RESOLUTION",
        f"Resolving {len(hard_vetoes)} hard conflicts via targeted local repair."
    )
    rooms = await ToolRegistry.get_rooms(self.db)
    solver = CPSATSolver()  # Instantiates Google OR-Tools Solver wrapper

    # Extracts disrupted entities from the agent critique
    first_conflict = hard_vetoes[0]
    disrupted_room = None
    disrupted_fac = None
    if first_conflict.affected_slot:
        disrupted_room = first_conflict.affected_slot.get("room")
        disrupted_fac = first_conflict.affected_slot.get("faculty")

    # Executes local CP-SAT repair
    repair_result = solver.solve_local_repair(
        current_entries=candidate_entries,
        available_rooms=rooms,
        disrupted_room_code=disrupted_room,
        disrupted_faculty_name=disrupted_fac,
        priority_level="P1_CRITICAL"
    )
    if repair_result and repair_result.get("entries"):
        candidate_entries = repair_result["entries"]
```

---

### 2.2 Touchpoint 2: `ExamSchedulerAgent` Native CP-SAT Modeling
* **File & Line**: [`backend/app/services/exam_scheduler_agent.py:L14-L185`](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/exam_scheduler_agent.py#L14)
* **Mechanics**:
  Unlike other agents that evaluate existing entries, `ExamSchedulerAgent` natively imports `ortools.sat.python.cp_model` and formulates an entire mathematical programming model from scratch:
  1. **Decision Variables**: $X_{t, d, s, r} \in \{0, 1\}$ for each exam task $t$, exam date $d$, session $s$ (Morning/Afternoon), and room $r$.
  2. **EC-01 (Cohort Spread)**: Exactly 1 exam per student cohort per day:
     $$\forall \text{sec}, \forall d: \quad \sum_{t \in \text{Tasks}(\text{sec})} \sum_s \sum_r X_{t, d, s, r} \le 1$$
  3. **EC-03 (Cheating Prevention Spacing)**: Enforces alternating seating by scaling room capacity to 50%:
     $$\text{EffectiveCapacity}(r) = 0.5 \times \text{Capacity}(r)$$
  4. **EC-05 (Invigilator Conflict of Interest)**: Faculty members are barred from invigilating exams for their own subjects.
  5. **Solver Execution**: Calls `cp_model.CpSolver().Solve(model)`, hydrates the solution, and commits it to the database.

---

### 2.3 Touchpoint 3: `HierarchicalDecomposer` Multi-Phase Micro-Solvers
* **File & Line**: [`backend/app/solver/hierarchical_decomposer.py:L69-L88`](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/solver/hierarchical_decomposer.py#L69)
* **Mechanics**:
  Solves large institutional workloads by decomposing the timetable hierarchically:
  1. **Phase 1**: Extracts and freezes global cohort anchors (Minors/Honors Wednesday/Thursday P7-P8, 4th-Year SL/EL, and shared AFTF GPU labs).
  2. **Phase 2**: Instantiates `CPSATSolver` and runs sequential micro-solvers for Year 2, Year 3, and Year 4.
  3. **Cumulative Context**: Each micro-solve freezes previously assigned slots into a cumulative reservation matrix to prevent inter-year clashes.

---

### 2.4 Touchpoint 4: `AgentService` Simulation Engine
* **File & Line**: [`backend/app/services/agent_service.py:L180-L245`](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/agent_service.py#L180)
* **Mechanics**:
  When an operator runs a simulation (e.g., synthetic failure of Room 604), `AgentService.simulate_room_failure()` passes the failure parameters into `CPSATSolver.solve_local_repair()`, evaluates the delta, and creates an `ApprovalRequest` record for human sign-off.

---

## 3. The Supervisory Audit & Feedback Loop

The 6 domain-specialized agents do not solve the math; they evaluate the mathematical schedule generated by CP-SAT against institutional regulations. The `ValidatorAgent` acts as the 7th and final ground-truth gatekeeper, running the mathematical conflict checker before any database write can occur. Together, all **7 agents** cast binding votes in the unanimous consensus gate.

### 3.1 Data Structures: Critiques and Ballots
Every agent exchanges structured data defined in [multi_agent_scheduler.py:L22-L40](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/multi_agent_scheduler.py#L22):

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

### 3.2 Individual Agent Responsibilities Over CP-SAT

| Agent Name | Constraints Audited on CP-SAT Output | Veto Power? | Action When Violation Detected |
|---|---|:---:|---|
| **`SectionCurriculumAgent`** | Section weekly quotas (36h/45h/39h), exactly 1 Library hour for 2nd Year, `MINORS/HONORS` locked to WED/THU P7-P8, 4th Year `SL/EL` locked to P1-P2. | **YES** | Emits `HARD_VETO`. Forces `MasterArbiterAgent` to unfreeze curriculum anchors and re-solve. |
| **`FacultyWorkloadAgent`** | AICTE weekly caps (Prof: 12h, Assoc: 14h, Asst: 16h), daily fatigue ($\le 5$ classes/day), back-to-back lecture limits. | **YES** | Emits `HARD_VETO`. Flags double-booked or overloaded instructors, forcing CP-SAT to swap faculty. |
| **`VenueBlockAgent`** | Room double-bookings (HC-01), room capacity fit (HC-05), room type compatibility (HC-06: GPU labs vs computer labs vs classrooms). | **YES** | Emits `HARD_VETO`. Identifies colliding rooms and passes them to `solve_local_repair()`. |
| **`TemporalFlowAgent`** | Protection of morning break (09:55–10:10) and lunch (12:40–13:40); consecutiveness of 2h and 3h laboratory sessions (HC-08). | **YES** | Emits `HARD_VETO`. Prohibits any class crossing break boundaries. |
| **`StudentWelfareAgent`** | Student idle gaps ($>2$ empty hours between classes), daily load balance across Monday–Saturday (SC-03, SC-04). | **NO** (Soft) | Emits `SOFT_PENALTY`. Influences multi-objective trade-offs without halting the solver. |
| **`LabTechInfraAgent`** | GPU server maintenance windows (Saturday afternoon SAT P7-P8), consecutive heavy lab turnover (SC-07). | **NO** (Soft) | Emits `SOFT_PENALTY`. Recommends moving heavy AI/DL labs away from maintenance blocks. |
| **`ValidatorAgent`** | Ground-truth mathematical conflict detection via [ConflictChecker](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/conflict_checker.py). | **YES** | Absolute final gatekeeper. If any hard clash exists, casts `REJECT`, halting database writes. |

---

## 4. The Unanimous 7/7 Consensus Gate

Under [multi_agent_scheduler.py:L645-L654](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/multi_agent_scheduler.py#L645), the codebase implements an ironclad governance gate:

$$\text{CanPublish} \iff \bigwedge_{i=1}^{7} \left( \text{Vote}(\text{Agent}_i) == \text{"APPROVE"} \right) \quad \land \quad \text{HardViolations} == 0$$

```python
# The Unanimous Consensus Check in multi_agent_scheduler.py
final_votes = [
    vote_curriculum, vote_faculty, vote_venue, vote_temporal,
    vote_welfare, vote_infra, vote_validator
]
unanimous = all(v.vote == "APPROVE" for v in final_votes)

if unanimous:
    # 7/7 Unanimous Approval: Persist and publish
    sess.summary = "Multi-Agent Collaborative Consensus APPROVED: Unanimous 7/7 agents voted APPROVE."
    dec.selected_option = "PUBLISH_MASTER_TIMETABLE"
else:
    # Any single veto halts publication
    rejected_agents = [v.agent_name for v in final_votes if v.vote == 'REJECT']
    sess.summary = f"Multi-Agent Consensus HELD: Rejected by {rejected_agents}."
    dec.selected_option = "HOLD_FOR_REVIEW"
```

---

## 5. Interaction Bottlenecks in the Current Codebase

While the architecture is conceptually sound, an in-depth audit reveals **4 major interaction bottlenecks**:

1. **Unidirectional Feedback (No Mathematical Explanations)**:
   When CP-SAT generates an imperfect schedule, the agents only see the resulting slot assignments. CP-SAT cannot communicate *why* it placed a class sub-optimally (e.g., *"I had to place Section C in Room 605 because Room 604 was oversubscribed by 4 hours"*).
2. **Arbitrary Conflict Selection in Negotiation Loop**:
   In `MasterArbiterAgent`, dispute resolution selects `hard_vetoes[0]` arbitrarily. If `hard_vetoes[0]` is a symptom rather than the root cause, the local repair fails to unlock other constraints, forcing the loop to exhaust all 5 rounds.
3. **Sequential Intra-Year Starvation in Hierarchical Solving**:
   `HierarchicalDecomposer` solves Year 2, then Year 3, then Year 4 sequentially. Year 2 often consumes all high-capacity GPU lab slots, leaving subsequent years with infeasible venue requirements.
4. **Synchronous Single-Threaded Audit Execution**:
   All 7 agents execute their audits sequentially inside a single Python thread. For 1,000 slots, running 7 sequential audits across 5 negotiation rounds introduces noticeable latency (~8–15 seconds of CPU time).

---

## 6. Summary: Current Interaction Status

| Dimension | Current Interaction Reality |
|---|---|
| **Direct Solver Calls** | `MasterArbiterAgent`, `ExamSchedulerAgent`, `AgentService`, and `HierarchicalDecomposer` directly instantiate and run CP-SAT. |
| **Supervisory Oversight** | The 6 Domain Agents audit CP-SAT output against institutional constraints and hold veto authority. |
| **Ground-Truth Verification** | `ValidatorAgent` runs mathematical conflict checking before any schedule can be saved. |
| **Governance Rule** | **100% Unanimous 7/7 Signed Ballot** is required to publish a timetable. |
| **Primary Limitation** | Feedback is currently unidirectional and heuristic; dispute selection is blind (`hard_vetoes[0]`). |

To explore how to solve these bottlenecks using 2026 Distributed Constraint Satisfaction and Agentic Operations Research techniques, read the accompanying blueprint:  
**[Agent & CP-SAT Advanced Optimization & Improvement Report](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/Agent_CPSAT_Advanced_Optimization_And_Improvement_Report.md)**.
