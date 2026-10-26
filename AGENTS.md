# AGENTS.md — VFSTR ACSE Automated Timetable Scheduler

> **Universal Governing Specification for All AI Agents, Sub-Agents, Claude Sessions & Developer Tool Calls**  
> This file is the **supreme constitutional document** of the repository. Read this file **in full before writing any code, modifying any schema, running any solver task, or designing any UI component**.  
> Every agent spawned in this project inherits these rules and skill execution protocols unconditionally.

---

## 0. Project Identity & Operational Scale

| Attribute | Specification |
|---|---|
| **Project Name** | VFSTR ACSE Automated Timetable Scheduler |
| **Institution** | Vignan's Foundation for Science, Technology & Research (Deemed to be University), Vadlamudi, Guntur, AP, India |
| **Department** | School of Computing and Informatics — Department of Advanced Computer Science & Engineering (ACSE) |
| **Problem Statement** | Permanently replace the manual Excel-based timetabling process (which suffered 5 revisions in 5 days and produced **51 physical room clashes** in Version 5) with a zero-clash, constraint-solving, neuro-symbolic multi-agent web application. |
| **Ground Truth Baseline** | `data/ACSE_TIMETABLE_V5.xlsx` (10 sheets, 44 sections, 1,000 slots/week, exactly 51 room clashes, 0 faculty clashes). |
| **Operational Scale** | 44 Student Sections, ~2,360 Students, ~80 Faculty, 39 Physical Venues (24 Classrooms, 12 Computer Labs, 3 GPU Labs), 48 Discrete Time Slots/Week (6 Days × 8 Periods). |
| **Core Tech Stack** | **Frontend:** Next.js 14 (App Router) + TypeScript + TailwindCSS + shadcn/ui + TanStack Virtual + dnd-kit  <br/>**Backend:** FastAPI (Python 3.11+) + Uvicorn + SQLAlchemy Async (asyncpg) + PostgreSQL 16 + Redis 7  <br/>**Asynchronous Workers:** Celery 5.4+ with Redis broker and result backend  <br/>**Optimization Solvers:** Google OR-Tools CP-SAT (Lazy Clause Generation + CDCL + MIP cuts) + Hierarchical Decomposition  <br/>**Neuro-Symbolic Decision Layer:** Local Laya System 1 Model (ModernBERT-large 421M non-autoregressive) + Gemini 1.5 Pro / Claude 3.5 Sonnet System 2 LLMs  <br/>**Agent Protocols:** Model Context Protocol (MCP JSON-RPC 2.0) + LangGraph Durable Checkpoints + FIPA Contract Net Protocol |
| **Primary Reference Docs** | `README_VFSTR_TimetableScheduler.md`, `Enterprise_Deep_Web_Research_And_Industry_Benchmarks_Report.md`, `Codebase_Mismatch_And_Gap_Report.md`, `Database_Architecture_Concurrency_And_Optimization_Report.md` |

---

## 1. Mandatory AI Skill Directory & Automatic Invocation Rules

The agent environment possesses an extensive suite of specialized **Skills**. Whenever an AI agent operates on this project, it **MUST proactively identify and invoke the relevant skill** before performing work or creating code/plans.

### 1.1 Complete Skill Directory & Capability Matrix

| Skill Name | Primary Domain | When and How the Agent MUST Use It |
|---|---|---|
| **`ui-ux-pro-max`** | UI/UX Design & Styling | **MANDATORY before creating or editing ANY `.tsx`, `.css`, or component.** Run at least 3 queries: `style`, `ux`, and `chart` / `nextjs`. |
| **`apple-design`** | Apple HIG UI/UX Design & Craft | Review, critique, and elevate UI/UX against Apple's Human Interface Guidelines (123 HIG pages). Use for craft review, Liquid Glass/glassmorphism, typography, spatial layout, and WCAG/HIG accessibility. |
| **`awesome-design-md`** | Enterprise Design Systems | Use when designing modern web pages, components, dashboards, or modals in the visual style of world-class SaaS (Stripe, Linear, Supabase, Vercel). |
| **`autoplan`** | Automated Comprehensive Plan Review | Run before executing major refactors or multi-file architectural changes. Sequentially triggers CEO, Design, Eng, and DX reviews with auto-decisions. |
| **`plan-ceo-review`** | Strategic & Product Review | Invoke when making product decisions, prioritizing features, or aligning with executive stakeholder goals (HoD, Dean, Timetable Committee). |
| **`plan-eng-review`** | Engineering Feasibility Review | Invoke when evaluating algorithm complexity, database schema changes, concurrency patterns, or system bottlenecks. |
| **`plan-design-review`** | UI/UX Architectural Review | Invoke before committing to UI mockups, interaction flows, layout grids, or accessibility standards. |
| **`plan-devex-review`** | Developer Experience Audit | Invoke when assessing API design, typing consistency, test ergonomics, or tooling configuration. |
| **`deep-research-verification`** | Rigorous Multi-Source Fact Checking | **MANDATORY when verifying technical documentation, academic standards, library APIs, or algorithms.** Follows the 3-Source Rule and Anti-Hallucination Protocol. |
| **`investigate`** | Systematic Root-Cause Debugging | **MANDATORY when investigating test failures, solver infeasibility, database deadlocks, or parser bugs.** Disallows guessing; requires disciplined hypothesis testing. |
| **`ml-best-practices`** | Machine Learning & Statistical Modeling | **MANDATORY when evaluating or training decision models, clustering, regression, calibration (ECE, Brier Score), or RLCD.** |
| **`gemini-api-dev`** | Google Gemini API & Multimodal SDK | Use when integrating Gemini 1.5 Pro / Flash models for conversational agents, structured function calling, or multimodal schedule vision audit. |
| **`gemini-interactions-api`** | Multi-Turn Agents & Tools | Use when constructing multi-turn agent conversations, background research loops, or agent tool calling. |
| **`gemini-live-api-dev`** | Real-Time Bidirectional Streaming | Use when building live audio/speech interfaces or low-latency bidirectional WebSocket agent interaction. |
| **`qa` / `qa-only`** | End-to-End Quality Assurance | Use to systematically QA test the web application, execute user journeys, and automatically locate and repair browser or API bugs. |
| **`health`** | Code Quality & Architecture Audit | Use to generate a high-level health report of the repository, code structure, typing health, and test coverage. |
| **`devex-review`** | Live Developer Ergonomics Audit | Use to audit endpoint usability, error messages, logging clarity, and environment setup friction. |
| **`design-review`** | Visual Design & Accessibility QA | Use to inspect UI components for visual hierarchy, padding consistency, contrast ratios, and AI-generated design slop. |
| **`diagram`** | Visual Architecture & Workflows | Use to generate production-quality architectural diagrams, Mermaid charts, and Excalidraw triplets (SVG + PNG + editable `.excalidraw`). |
| **`review`** | Pre-Landing Pull Request Review | **MANDATORY before merging branches or finalizing major task blocks.** Conducts a disciplined PR code review. |
| **`ship` / `land-and-deploy`** | Automated Shipping & CI/CD | Use to automate the full ship workflow: test suite execution, diff review, version bumping, changelog update, and PR creation. |
| **`careful` / `guard`** | Destructive Command Safety | Enforces safety guardrails before executing potentially destructive shell commands (e.g., dropping DB tables, bulk deletions). |
| **`freeze` / `unfreeze`** | Workspace Edit Boundaries | Restricts file edits to a designated directory (e.g., `backend/solver/` or `frontend/`) during isolated refactoring tasks. |
| **`make-pdf`** | Publication-Quality Document Render | Use to compile markdown reports, timetable matrices, or faculty allocation sheets into professional PDFs. |
| **`antigravity-guide` & `agy-customizations`** | AGY Customization & Extensibility | Reference when configuring agent hooks, slash commands, or creating custom workspace skills. |

### 1.2 Mandatory AI Skill Invocation Rules
1. **Never guess an algorithm or library behavior**: If uncertain about OR-Tools, ModernBERT, PostgreSQL locking, or Celery configurations, invoke `deep-research-verification` or perform targeted web search.
2. **Never write UI code in a vacuum**: Any frontend task modifying `.tsx` or `.css` must consult `ui-ux-pro-max`, `apple-design`, and `awesome-design-md` first.
3. **Never push code without testing**: Run `pytest` and `npm run type-check` before declaring any task complete. Use `investigate` immediately if tests fail.
4. **Never skip architectural validation**: Before altering database models or solver constraints, invoke `plan-eng-review` or document an Architecture Decision Record (ADR).

---

## 2. Agent Roles & Operational Responsibilities

Agents operating in this repository take on specialized personas based on the task domain:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        4 Developer Agent Personas                      │
├─────────────────────┬──────────────────────────────────────────────────┤
│ 🏗️ ARCHITECT        │ System topology, PostgreSQL schema, ADRs, APIs   │
│ 🎨 DESIGNER         │ Next.js 14, tokens.css, WCAG AA, UI components   │
│ ⚙️ SOLVER           │ CP-SAT, interval tasks, constraints, math bounds │
│ 🧪 VALIDATOR        │ Conflict checker, pytest suite, V5 51-clash gate │
└─────────────────────┴──────────────────────────────────────────────────┘
```

### 2.1 🏗️ Role A — `ARCHITECT`
* **Activates when:** Designing system topology, database schemas, API contracts, Docker compose services, or cross-cutting boundaries.
* **Responsibilities:**
  - Own `README_VFSTR_TimetableScheduler.md` and keep all architecture reports synchronized with code.
  - Enforce layered isolation: `UI (Next.js) → API (FastAPI) → Solver (CP-SAT/Celery) → DB (PostgreSQL)`.
  - Maintain the 15 normalized PostgreSQL tables and ensure all migrations are managed via Alembic.
  - Produce Architecture Decision Records (ADRs) in `docs/decisions/` for any irreversible technical choice.
* **Must NOT:** Write UI JSX/CSS, write low-level solver equations, or bypass ADRs for schema changes.

### 2.2 🎨 Role B — `DESIGNER`
* **Activates when:** Modifying frontend pages, components, layouts, charts, or stylesheets.
* **Responsibilities:**
  - **Always consult `ui-ux-pro-max` and `awesome-design-md`** before writing visual components.
  - Use tokens strictly from `design-system/tokens.css` (never hardcode arbitrary hex colors).
  - Enforce WCAG 2.1 AA accessibility (minimum 4.5:1 text contrast, visible focus rings, ARIA labels).
  - Ensure TimetableGrid supports responsive views (collapses to an accordion list below 768px).
* **Must NOT:** Use inline `style={{}}` (except for dynamic grid spans/coordinates), use `!important`, or introduce arbitrary colors.

### 2.3 ⚙️ Role C — `SOLVER`
* **Activates when:** Working in `backend/solver/`, `backend/tasks/`, or writing constraint optimization logic.
* **Responsibilities:**
  - Implement all 15 Hard Constraints (HC-01 to HC-15) and 12 Soft Constraints (SC-01 to SC-12).
  - Model tasks using native **Interval Variables (`NewIntervalVar`)** and **Resource Non-Overlap (`AddNoOverlap`)** rather than flat Boolean tensors.
  - Keep constraint definitions centralized in `backend/solver/constraints.py`.
  - Enforce section quotas: Yr 2: 36 slots/wk ($\le 6$/day), Yr 3: 45 slots/wk ($\le 8$/day), Yr 4: 39 slots/wk ($\le 7$/day).
  - Record every solver run in the `solver_runs` database table with start, end, fitness, and violation telemetry.
  - Stream intermediate progress via WebSockets (`/api/v1/solve/{run_id}/stream`).
* **Must NOT:**
  - Return a timetable with ANY hard constraint violations (HC-01, HC-02, HC-03, HC-07, etc.).
  - Block the FastAPI async event loop (always dispatch solver jobs to Celery workers).
  - Re-introduce the fatal static $\le 5$ daily teaching cap bug.
  - Allow 3-hour labs to cross the institutional lunch break (12:40–13:40).

### 2.4 🧪 Role D — `VALIDATOR`
* **Activates when:** Writing tests, running the conflict checker, reviewing PRs, or verifying generated schedules.
* **Responsibilities:**
  - Enforce the **51 Room Clash Baseline Gate**: Parsing `data/ACSE_TIMETABLE_V5.xlsx` must detect **exactly 51 room clashes and 0 faculty clashes**.
  - Maintain required test coverage gates:
    - Constraint unit tests: 100% (every constraint must have violation detection tests).
    - Excel parser tests: $\ge 90\%$.
    - API endpoint integration tests: $\ge 80\%$.
    - Solver output validation: 100% (must pass `ConflictChecker.detect()` before writing to DB).
  - Run the full test suite (`pytest backend/tests/ -v --tb=short`) before approving merges.
* **Must NOT:** Merge code that fails baseline clash counts, skip negative test cases, or ignore lint/type errors.

---

## 3. The 15-Agent Autonomous Society Architecture

In addition to developer roles, the platform runs an autonomous **15-Agent Multi-Agent Ecosystem** operating as a deterministic, neuro-symbolic society:

```mermaid
graph TB
    subgraph "Perceptual & Telemetry Layer"
        A12["RoomTelemetryAgent<br/>IoT Vision & Headcount Ingest"]
        A10["SubstituteDispatcher<br/>Emergency Leave & WhatsApp Dispatch"]
    end

    subgraph "Domain Constraint Evaluation Agents (Peer Audits)"
        A1["SectionCurriculumAgent<br/>Quotas, Credits, SL/EL, Minors"]
        A2["FacultyWorkloadAgent<br/>AICTE Caps, Cadres, Fatigue"]
        A3["VenueBlockAgent<br/>3D Transit, GPU Labs, ADA"]
        A4["TemporalFlowAgent<br/>Diurnal Rhythm, Spaced Repetition"]
        A5["StudentWelfareAgent<br/>Cognitive Fatigue, Commuter Buffers"]
        A6["LabTechInfraAgent<br/>Maintenance Webhooks, GPU Rest"]
    end

    subgraph "Arbitration & Decision Layer"
        A8["MasterArbiterAgent<br/>Topological Conflict Triage"]
        Laya["Laya System 1 Decision Model<br/>ModernBERT-large 421M (Sub-35ms)"]
        A9["MultiAgentConsensusEngine<br/>Architect, Solver, Validator Multisig"]
    end

    subgraph "Execution & Persistence Layer"
        A7["ValidatorAgent<br/>ConflictChecker Mathematical Gate"]
        CPSAT["Google OR-Tools CP-SAT<br/>solve_local_repair() & Macro Solver"]
        A15["write_tools.py<br/>Deadlock-Free Row Locks & asyncpg COPY"]
        A14["ToolRegistry / MCP Gateway<br/>JSON-RPC 2.0 Standard Microservices"]
        A13["AgentService<br/>OODA Loop & LangGraph Checkpointer"]
    end

    A12 --> A13
    A10 --> A13
    A13 --> A1 & A2 & A3 & A4 & A5 & A6
    A1 & A2 & A3 & A4 & A5 & A6 --> A8
    A8 <--> Laya
    A8 --> A9
    A9 --> A7
    A7 --> CPSAT
    CPSAT --> A15
    A15 --> A14
```

### Detailed Agent Profiles

1. **`SectionCurriculumAgent`**: Enforces weekly section quotas (Yr 2: 36h, Yr 3: 45h, Yr 4: 39h), library placement, Wednesday/Thursday P7-P8 Minors/Honors locks, and 4th Year P1-P2 SL/EL locks.
2. **`FacultyWorkloadAgent`**: Audits 11 academic cadres, administrative relief credits ($W_{\text{base}} - R_{\text{admin}}$), contract faculty limits (up to 26h), AICTE weekly caps, and max 5h daily fatigue.
3. **`VenueBlockAgent`**: Evaluates room suitability, GPU requirements (AFTF-12..14 for DL/CV/MLOP), capacity fit, and campus building transitions (New Block vs. Applied Facilities).
4. **`TemporalFlowAgent`**: Evaluates diurnal pedagogical shifts (P3–P5 morning core theory peak, P6–P8 afternoon active sessions) and spaces recurring subjects evenly across the week.
5. **`StudentWelfareAgent`**: Monitors cumulative student cognitive fatigue, prevents back-to-back quantitative theory lectures, and guarantees adequate lunch spacing.
6. **`LabTechInfraAgent`**: Manages laboratory hardware constraints, protects scheduled IT maintenance windows, and models thermal rest cycles for high-density GPU labs.
7. **`ValidatorAgent`**: The absolute mathematical integrity gate. Evaluates candidate schedules using [ConflictChecker](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/solver/conflict_checker.py). Holds unconditional veto power over all other agents.
8. **`MasterArbiterAgent`**: Resolves inter-agent disputes. Employs topological conflict dependency analysis paired with the **local Laya System 1 decision engine (~33ms)** to triage the root-cause conflict before triggering targeted CP-SAT local repairs.
9. **`MultiAgentConsensusEngine`**: Coordinates multi-role consensus voting (Architect, Solver, Validator) with tamper-evident audit logs and structured decision records (`AgentDecision`).
10. **`SubstituteDispatcher`**: Autonomous faculty leave dispatcher. Detects impacted class periods, evaluates replacement instructors by AICTE workload and subject competency, and dispatches interactive WhatsApp/SMS confirmation requests.
11. **`ExamSchedulerAgent`**: CP-SAT powered examination scheduler enforcing 1 exam/cohort/day, morning/afternoon partitioning, 50% physical seating spacing, and invigilator duty equity.
12. **`RoomTelemetryAgent`**: SmartClass IoT venue monitor. Ingests edge camera headcounts, filters optical noise using a **1D Discrete Kalman Filter ($Q=0.1, R=5.0$)**, and detects ghost bookings or overcrowding.
13. **`AgentService`**: High-level orchestrator managing the OODA Loop (Observe-Orient-Decide-Act), conversational sessions, and durable state checkpoints via LangGraph.
14. **`ToolRegistry`**: Exposes deterministic query and audit tools wrapped in **Model Context Protocol (MCP) JSON-RPC 2.0** interfaces for secure agent execution.
15. **`write_tools.py`**: High-assurance mutation gate. Enforces strict canonical ascending ID ordering for **PostgreSQL deadlock immunity (`40P01`)**, pre-lock validation, OCC version tokens, and binary streaming bulk inserts (`asyncpg.copy_records_to_table`).

---

## 4. Empirical Ground-Truth Constraints & Operational Invariants

Every agent and solver run must enforce the empirical rules discovered across the 23 official workbook sheets:

### 4.1 Hard Constraints (HC-01 to HC-15) — Zero Tolerance

| Code | Constraint Name | Mathematical Formulation / Rule | Solver Action |
|---|---|---|:---:|
| **HC-01** | Room Exclusivity | $\forall r \notin \text{Virtual}, \forall t: \sum_{s, c} x_{s, c, r, t} \le 1$ *(except declared joint cohorts)* | NEVER relax |
| **HC-02** | Faculty Exclusivity | $\forall f, \forall t: \sum_{(s, c) \in \text{Assigned}(f)} \sum_r x_{s, c, r, t} \le 1$ | NEVER relax |
| **HC-03** | Section Exclusivity | $\forall s, \forall t: \sum_{c, r} x_{s, c, r, t} \le 1$ | NEVER relax |
| **HC-04** | Subject Frequency | $\forall s, \forall c: \sum_{r, t} x_{s, c, r, t} == \text{SlotsNeeded}(c)$ | NEVER relax |
| **HC-05** | Venue Capacity Fit | $\forall (s, c, r, t) \text{ assigned}: \text{Capacity}(r) \ge \text{Enrollment}(s)$ | Relax last resort |
| **HC-06** | Venue Type Match | Labs $\rightarrow$ `LAB_ROOMS`; Theory $\rightarrow$ `CLASSROOM_ROOMS`; Programming Tutorials $\rightarrow$ `LAB_ROOMS` allowed. | Relax last resort |
| **HC-07** | Break / Lunch Block | Slots at 09:55–10:10 (Morning Break) and 12:40–13:40 (Lunch) are completely blocked. | NEVER relax |
| **HC-08** | Lab Consecutiveness & Lunch Guard | 2h and 3h practical sessions must be continuous in the same room. **3-hour labs can ONLY start at Period 3 or Period 6.** Cannot start at Period 4 (splitting across lunch is strictly forbidden). | NEVER relax |
| **HC-09** | Minors / Honors Protection | Global Minors/Honors slots locked strictly to **Wednesday P7-P8 and Thursday P7-P8**. | NEVER relax |
| **HC-10** | 4th Year SL/EL Protection | 4th-Year Self-Learning / Experiential Learning locked strictly to **P1-P2 MON–SAT** and Saturday afternoon P6-P8. Regular subjects banned from P1-P2 in 4th year. | NEVER relax |
| **HC-11** | Leadership Morning Exclusion | Deans, HoDs, Academic Leads, and Senior Professors have **0.0% teaching in P1-P2 (08:15–09:55 AM)**. Must be scheduled at Period 3 or later ($\ge P3$). | NEVER relax |
| **HC-12** | Section Weekly Quotas | **2nd Year:** exactly 36 teaching slots/wk (6/day, cap $\le 6$).  <br/>**3rd Year:** exactly 45 teaching slots/wk (7.5/day, cap $\le 8$).  <br/>**4th Year:** exactly 39 teaching slots/wk (6.5/day, cap $\le 7$). | NEVER relax |
| **HC-13** | Combined Cohort Bundling | 26 official cross-branch combined classes (e.g., II CSBS + II DS-A in NB607) must be scheduled together using shared assignment variables. | NEVER relax |
| **HC-14** | Mid-Week Library Placement | 2nd Year receives exactly 1 Library slot/wk, placed mid-week (Wednesday 39.3%) and mid-day (Periods 3, 4, or 5). 3rd and 4th years receive 0 Library slots. | NEVER relax |
| **HC-15** | Wednesday P5 Counselling | **Wednesday Period 5 (11:50–12:40)** is universally locked for Student Mentoring & Counselling. | NEVER relax |

### 4.2 Soft Constraints (SC-01 to SC-12) — Multi-Objective Optimization

| Code | Preference Name | Target Metric | Weight |
|---|---|---|:---:|
| **SC-01** | Faculty Workload Equity | Keep faculty within rank caps (Prof: 12h, Assoc: 14h, Asst: 16h, Contract: up to 26h). | 50 |
| **SC-02** | Daily Faculty Fatigue | Maximum 4–5 classes per day per instructor. | 30 |
| **SC-03** | Faculty Subject Preference | Match faculty to their top 2 preferred courses. | 25 |
| **SC-04** | Theory Day Spreading | Spread recurring lectures across alternating days (e.g., Mon-Wed-Fri). | 20 |
| **SC-05** | Room Capacity Matching | Penalize allocating large auditoriums ($>100$) to small sections ($<40$). | 15 |
| **SC-06** | GPU Lab Suitability | Prefer AFTF-12..14 for Deep Learning, Computer Vision, and Generative AI. | 35 |
| **SC-07** | Campus Block Locality | Minimize inter-block transitions between New Block and Applied Facilities; decouple moves by lunch. | 40 |
| **SC-08** | Anti-Homogenization | Rotate lab start periods across sections (`[1, 3, 6, 4, 7]`) to prevent venue congestion. | 30 |
| **SC-09** | Diurnal Shift Alignment | Schedule theory lectures in P3–P5 (core focus); schedule labs/tutorials in P6–P8 and P1–P2. | 25 |
| **SC-10** | Tutorial Bookend Preference | Place single-hour tutorials preferentially at Period 1 (35.7%) or Period 6 (34.5%). | 15 |
| **SC-11** | Student Compactness | Avoid idle "Swiss-cheese" 1-hour gaps in student daily schedules. | 20 |
| **SC-12** | End-of-Day Quiet Hour | Prefer leaving Period 8 open where possible for student self-study or transit. | 10 |

---

## 5. Neuro-Symbolic AI & Decision Architecture

The system operates a dual-speed cognitive architecture:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        Neuro-Symbolic Architecture                     │
├────────────────────────────────────────────────────────────────────────┤
│ 1. Fast System 1 Path (~33 ms):                                        │
│    User Input / Agent Conflict -> Local Laya ModernBERT-large 421M     │
│    -> Evaluates typed decision (Confidence >= 0.70)                   │
│    -> Direct Tool Call / Fast CP-SAT Local Repair                      │
│                                                                        │
│ 2. Deep System 2 Path (800-2500 ms):                                   │
│    If Laya Confidence < 0.70 or Ambiguous Multi-Step Command           │
│    -> Route to Gemini 1.5 Pro / Claude 3.5 Sonnet                      │
│    -> Multi-Turn OODA Loop + LangGraph State Checkpoint                │
│    -> Human-in-the-Loop Approval Request if High Risk                  │
└────────────────────────────────────────────────────────────────────────┘
```

### 5.1 Local Laya System 1 Model Guidelines
* Model weights reside in `models/laya-typed-decisions/` (`config.json`, `model.safetensors`, 842 MB).
* Fixed input token budget: `max_len = 1024`, `head_max_len = 256`.
* Criteria compaction rule: Choice lists must contain $\le 16$ candidate labels with labels $\le 60$ characters to stay within the 256-token classification head budget.
* Calibrated confidence threshold: If top label probability $\ge 0.70$, execute directly; if $< 0.70$, escalate to System 2.

---

## 6. High-Performance Database & Concurrency Rules

### 6.1 Deadlock Prevention Algorithm (`40P01`)
When acquiring row-level locks on `timetable_entries` in [write_tools.py](file:///c:/Users/ggvfj/Downloads/All%20Projects/Time_Table/backend/app/services/write_tools.py):
1. **Always pre-validate in memory**: Run `ConflictChecker().detect()` *before* opening a transaction or acquiring locks.
2. **Sort IDs canonically**:
   ```python
   sorted_ids = sorted([int(m["id"]) for m in mutations])
   stmt = (
       select(TimetableEntry)
       .where(TimetableEntry.id.in_(sorted_ids))
       .where(TimetableEntry.timetable_version_id == version_id)
       .order_by(TimetableEntry.id.asc())
       .with_for_update()
   )
   ```
3. **Verify OCC tokens**: Check `entry.version_token == expected_version` to prevent lost updates from concurrent human or agent edits.

### 6.2 High-Speed Bulk Persistence
* When publishing a full timetable version (~1,000 slots and ~2,000 faculty links), bypass the ORM layer and stream records using the PostgreSQL binary `COPY` protocol via `asyncpg.copy_records_to_table()` to complete writes in $< 15\text{ ms}$.

### 6.3 Redis Caching & Invalidation
* Wrap Redis cache keys with version hash tags: `timetable:{version_id}:section:{section_id}` to guarantee keys map to the same Redis Cluster slot for atomic multi-key invalidation.

---

## 7. Calendar Synchronization & Communication Protocols

### 7.1 RFC 5545 / RFC 5546 (iTIP) Exception Synchronization
* Master semester schedule events use a persistent `UID` and `RRULE:FREQ=WEEKLY;BYDAY=...`.
* When an emergency substitution or room relocation occurs for a single lecture:
  - Emit an exception `VEVENT` with the **identical `UID`**.
  - Set `RECURRENCE-ID:YYYYMMDDTHHMMSSZ` matching the original start time of the modified occurrence.
  - Increment `SEQUENCE` by 1.
  - Google Calendar, Outlook, and Apple Calendar will update **only that single date** without altering the rest of the recurring semester schedule.

### 7.2 WhatsApp Business API Dispatch
* `SubstituteDispatcher` sends interactive template messages with Quick Reply buttons (`sub_accept_{entry_id}_{faculty_id}` and `sub_decline_{entry_id}_{faculty_id}`).
* Webhook endpoints return `HTTP 200 OK` immediately, delegating validation and assignment to background Celery tasks.

---

## 8. Statutory Accreditation Norms (AICTE, NBA, NAAC)

* **AICTE Workload Compliance**:
  - Assistant Professor: 16 hours/week direct teaching contact.
  - Associate Professor: 14 hours/week direct teaching contact.
  - Professor: 12–14 hours/week direct teaching contact.
  - Total institutional engagement: 40 hours/week (including research, mentoring, and administrative duties).
* **NBA Criterion 5 (Faculty-Student Ratio & Laboratory Verification)**:
  - Undergraduate engineering requires SFR $\le 25:1$ (3-year accreditation) or $\le 15:1$ (6-year Tier-1 accreditation).
  - Multi-faculty laboratory co-teaching (2–3 instructors for 60 students) must be explicitly recorded in `timetable_entry_faculties` with `role_type` (`LEAD`, `CO_INSTRUCTOR`) to count toward NBA contact hours.
* **NAAC Evidence-Based Audit**:
  - Requires immutable versioning (`timetable_versions`) and cryptographic hash signing for all published schedules to ensure non-repudiation during inspections.

---

## 9. Universal Agent Commandments

### What Agents Must ALWAYS Do:
1. **Declare your active role** (`ARCHITECT`, `DESIGNER`, `SOLVER`, `VALIDATOR`) at the start of any major task block.
2. **Consult the Skill Directory**: Automatically invoke the appropriate skill (`ui-ux-pro-max`, `deep-research-verification`, `investigate`, `autoplan`, etc.) before executing domain tasks.
3. **Verify against V5 baseline**: Maintain 0 hard violations on generated schedules and confirm exactly 51 room clashes on raw V5 input.
4. **Use canonical ID ordering**: Always sort row IDs in ascending numerical order when acquiring row locks.
5. **Run the validation pipeline**: Ensure `pytest backend/tests/ -v --tb=short` and `npm run type-check` pass before completing any task.

### What Agents Must NEVER Do:
- ❌ Delete, corrupt, or truncate `AGENTS.md` or `README_VFSTR_TimetableScheduler.md`.
- ❌ Hardcode arbitrary hex colors outside `design-system/tokens.css`.
- ❌ Re-introduce the fatal static $\le 5$ daily teaching cap bug in the solver.
- ❌ Allow 3-hour laboratory sessions to span across the 12:40–13:40 institutional lunch break.
- ❌ Run solver routines synchronously inside FastAPI request threads (always dispatch to Celery).
- ❌ Write unverified timetable records to PostgreSQL without passing `ConflictChecker.detect()`.
- ❌ Use `any` type in TypeScript (use `unknown` and narrow).
- ❌ Push code with failing tests or unresolved linter errors.

---

*AGENTS.md — VFSTR ACSE Automated Timetable Scheduler — Version 2.0 (Enterprise Specification)*  
*Maintained by: Core Architecture Team | Verified against Active Repository Codebase (September 2026)*
