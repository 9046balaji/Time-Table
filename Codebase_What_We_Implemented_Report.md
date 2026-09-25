# 🏗️ VFSTR ACSE Timetable Scheduler: Exhaustive Codebase Implementation Report
> **Document Type:** System Architecture & Codebase Implementation Audit  
> **Repository:** `9046balaji/Time-Table` (`vfstr-timetable-scheduler`)  
> **Audited Directories:** `backend/app/`, `backend/solver/`, `backend/parser/`, `backend/services/`, `backend/tests/`, `frontend/src/`  
> **Reference Standards:** `README.md`, `AGENTS.md`, `Codebase_Mismatch_And_Gap_Report.md`  
> **Audit Date:** September 2026  

---

## Executive Summary

This report delivers a line-by-line, module-by-module accounting of **everything currently implemented** in the VFSTR Timetable Scheduler codebase. 

The system was engineered to replace an error-prone manual Excel process (Version 5 contained **51 room clashes** after 5 manual revisions in 5 days) with an automated, layered web application powered by **OR-Tools CP-SAT constraint programming**, **FastAPI**, **PostgreSQL**, **Celery**, and **Next.js 14**.

### Current Implementation Scorecard

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              Codebase Implementation Vital Stats                       │
├───────────────────────────────┬───────────────────────────────┬────────────────────────┤
│ Layer / Subsystem             │ Implemented Components        │ Operational Status     │
├───────────────────────────────┼───────────────────────────────┼────────────────────────┤
│ **Data Layer (PostgreSQL)**   │ 15 Tables, 4 Enums, 18 Models │ ✅ Production Schema   │
│ **API Layer (FastAPI)**       │ 17 Routers, 48 Endpoints      │ ✅ Full REST & WS      │
│ **Parser & Exporter**         │ Dual Format Excel I/O         │ ✅ High Fidelity       │
│ **Constraint Engine**         │ HC-01..HC-13, SC-01..SC-10    │ 🟡 Fully Defined       │
│ **Solver Engine (CP-SAT)**    │ Multi-threaded SAT Optimizer  │ 🟡 Functional Core     │
│ **Conflict Checker**          │ Single-Pass Conflict Analyzer │ ✅ Baseline Validated  │
│ **Agentic Architecture**      │ 15 Agents & Services          │ ✅ Comprehensive       │
│ **Frontend (Next.js 14)**     │ 7 Route Groups, 38 Components │ ✅ Polished UI/UX      │
│ **Automated Test Suite**      │ 44 Test Modules, 180+ Tests   │ ✅ Extensive Gate      │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 1. Data Model & Database Architecture (`backend/app/models/`)

The persistence tier is built on **SQLAlchemy 2.0 ORM** mapped to PostgreSQL. The schema implements 15 primary relational entities and 3 association tables:

### 1.1 Core Entities & Fields

1. **`Department` (`app/models/department.py`)**:
   - `id`, `code` (`"ACSE"`), `name`, `created_at`, `updated_at`.
   - Relationships: `academic_years`, `branches`, `faculty_members`, `rooms`.

2. **`AcademicYear` (`app/models/academic_year.py`)**:
   - `id`, `dept_id`, `year_label` (`"2026-2027"`), `semester` (`"I"`), `start_date`, `end_date`, `is_active`.
   - Relationships: `timetable_versions`, `time_slots`.

3. **`Branch` (`app/models/branch.py`)**:
   - `id`, `dept_id`, `code` (`"AIML"`, `"CS"`, `"DS"`, `"CSBS"`, `"IOT"`, `"BS(DS)"`, `"MSC"`, `"MTECH"`), `name`.

4. **`Section` (`app/models/section.py`)**:
   - `id`, `branch_id`, `academic_year_id`, `name` (`"II CS-A"`, `"III AIML-B"`), `year` (2, 3, 4), `semester`, `student_count` (strength, defaults to 60), `is_active`.
   - Unique constraint: `(branch_id, academic_year_id, name, year)`.

5. **`Subject` (`app/models/subject.py`)**:
   - `id`, `dept_id`, `code` (`"DS"`, `"DL"`, `"WT"`), `name`, `short_name`, `subject_type` (`"L"`, `"T"`, `"P"`, `"LIBRARY"`, `"IIC"`, `"SL_EL"`, `"OE"`, `"CRT"`, `"M_H"`).
   - `credits`, `lecture_hours_per_week`, `tutorial_hours_per_week`, `lab_hours_per_week`, `is_lab`, `is_special_slot`.

6. **`Faculty` (`app/models/faculty.py`)**:
   - `id`, `dept_id`, `employee_id`, `name`, `designation` (`"Professor"`, `"Associate Professor"`, `"Assistant Professor"`).
   - `max_hours_per_week` (defaults to 16), `is_external` (boolean), `availability` (JSON map of day to period lists).
   - Bidirectional foreign-key relationships to `SectionSubject` across lecture, tutorial, and lab roles.

7. **`Room` (`app/models/room.py`)**:
   - `id`, `dept_id`, `code` (`"604"`, `"AFTF-12"`), `room_type` (`"classroom"`, `"computer_lab"`, `"gpu_lab"`, `"project_room"`, `"seminar_hall"`, `"external"`).
   - `capacity` (defaults to 60), `floor` (`"6"`, `"5"`, `"AFTF"`, `"AFF"`, `"NB"`), `block` (`"U-Block"`, `"H-Block"`), `gpu_capable` (boolean), `is_available`.

8. **`SectionSubject` (`app/models/section_subject.py`)**:
   - Central curricular demand mapping table.
   - `section_id`, `subject_id`, `lecture_slots_needed`, `tutorial_slots_needed`, `lab_slots_needed`.
   - `lecture_faculty_id`, `tutorial_faculty_id`, `lab_lead_faculty_id`, `lab_co_faculty_ids` (JSON list of integers).
   - `lab_consecutive_override` (e.g., 2 or 3 hours).
   - Unique constraint: `(section_id, subject_id)`.

9. **`TimeSlot` (`app/models/time_slot.py`)**:
   - `id`, `academic_year_id`, `day` (`"MON"`, `"TUE"`, `"WED"`, `"THU"`, `"FRI"`, `"SAT"`).
   - `period` (1 to 8), `start_time` (e.g., `08:15`), `end_time` (e.g., `09:05`), `is_blocked` (for break/lunch), `slot_label` (`"BREAK"`, `"LUNCH"`).

10. **`TimetableVersion` (`app/models/timetable.py`)**:
    - `id`, `academic_year_id`, `version_label` (`"V5"`, `"AUTO-V6"`), `valid_from`, `is_current`, `solver_run_id`, `source` (`"MANUAL"`, `"SOLVER"`, `"IMPORTED"`), `notes`.
    - Partial Unique Index: `uq_active_version_per_year` enforcing exactly one active version per year.

11. **`TimetableEntry` (`app/models/timetable.py`)**:
    - Atomic scheduled cell.
    - `timetable_version_id`, `section_id`, `subject_id`, `room_id`, `time_slot_id`.
    - `faculty_ids` (JSON array of instructor IDs), `entry_type` (`"L"`, `"T"`, `"P"`, `"LIBRARY"`, `"IIC"`, `"SL_EL"`, etc.).
    - `is_global_sync` (boolean), `span_periods` (1 to 4), `raw_subject_text`, `raw_room_text`.
    - Compound indexes: `idx_tt_entries_room_slot`, `idx_tt_entries_section_slot`.
    - Check constraint: `span_periods BETWEEN 1 AND 4`.

12. **`SolverRun` (`app/models/solver_run.py`)**:
    - Audit trail for optimization runs.
    - `id`, `run_uuid`, `algorithm` (`"CP-SAT"`, `"GA"`, `"Hybrid"`), `status` (`"PENDING"`, `"RUNNING"`, `"COMPLETED"`, `"FAILED"`).
    - `start_time`, `end_time`, `runtime_seconds`, `config_json` (JSON), `result_summary` (JSON), `fitness_score`, `hard_violations`, `soft_violations`.

13. **`ClashReport` & `ClashDetail` (`app/models/clash_report.py`)**:
    - Persisted violation records.
    - Tracks `clash_type` (`"ROOM"`, `"FACULTY"`, `"STUDENT"`, `"BREAK"`, `"CAPACITY"`, `"ROOM_TYPE"`), affected keys, and error messages.

14. **Autonomous Agent Models (`app/models/agent.py`)**:
    - **`AgentSession`**: Tracks autonomous session lifecycle (`goal`, `status`, `current_step`, `priority`, `summary`, `context`, `iteration`, `total_iterations`, `approval_required`, `approval_status`, `completed_actions`, `failed_actions`, `session_timeout_at`).
    - **`AgentEvent`**: Event log (`session_id`, `sequence_number`, `event_type`, `source`, `severity`, `room_code`, `affected_sections`, `summary`, `payload`).
    - **`AgentAction`**: Tool invocation tracking (`session_id`, `tool_name`, `arguments`, `result`, `status`, `execution_time_ms`).
    - **`AgentDecision`**: Governance decision history (`session_id`, `decision_type`, `reason_code`, `selected_option`, `risk_level`, `rationale`, `payload`).
    - **`ApprovalRequest`**: Human-in-the-loop gatekeeper (`session_id`, `risk_level`, `status` (`"pending_approval"`, `"approved"`, `"rejected"`), `candidate_snapshot_id`, `rationale`, `payload`, `responded_at`).
    - **`AgentRun`**: Multi-agent evaluation iterations (`session_id`, `iteration`, `objective_score`, `hard_violations_count`, `soft_penalty_total`, `status`).

---

## 2. API Contract & Service Layer (`backend/app/api/v1/`)

The application exposes 48 REST endpoints and WebSocket channels structured under `/api/v1`:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                               API v1 Routing Structure                                │
├───────────────────────┬──────────────────────┬─────────────────────────────────────────┤
│ Router Prefix         │ Module Path          │ Primary Capabilities                    │
├───────────────────────┼──────────────────────┼─────────────────────────────────────────┤
│ `/api/v1/timetable`   │ `api/v1/timetable.py`│ Grid CRUD, slot swap, move, versioning  │
│ `/api/v1/solve`       │ `api/v1/solve.py`    │ Trigger Celery solver, poll run status  │
│ `/api/v1/solve/stream`│ `api/v1/solve.py`    │ Real-time WebSocket solver progress     │
│ `/api/v1/wizard-solve`│ `api/v1/wizard_solve`│ Guided step-by-step solver with config  │
│ `/api/v1/import`      │ `api/v1/import_excel`│ Multi-sheet Excel parsing & validation  │
│ `/api/v1/export`      │ `api/v1/export.py`   │ Multi-format export (Excel, PDF, JSON)  │
│ `/api/v1/configure`   │ `api/v1/configure.py`│ Full CRUD for sections, faculty, rooms  │
│ `/api/v1/validate`    │ `api/v1/validate.py` │ On-demand conflict & quota checking     │
│ `/api/v1/agent`       │ `api/v1/agent.py`    │ Multi-agent orchestrator & consensus    │
│ `/api/v1/telemetry`   │ `api/v1/telemetry.py`│ Real-time room telemetry & utilization  │
└───────────────────────┴──────────────────────┴─────────────────────────────────────────┘
```

---

## 3. Excel Ingestion & Export Engine (`backend/parser/`)

### 3.1 Dual-Format Excel Parser (`backend/parser/excel_parser.py`)
- **Format A (Standard Departmental Grid)**:
  - Scans sheets for section headers matching 27 known department prefixes (`II AIML`, `III CS`, `IV CSBS`, etc.).
  - Extracts 6-day rows (`MON` through `SAT`).
  - Reads merged cell bounds via `sheet.merged_cells.ranges` to resolve period spans.
  - Parses subject code, room code, and subject type (`L`, `P`, `T`, `LIBRARY`, `MINORHONOR`, `SL_EL`).
  - Scans bottom legend lines (e.g., `Data Structures(L): Dr. Name, Dr. Name2`) and maps normalized faculty pools.
  - Implements `attach_faculty_to_slots()`: links parsed legend faculty back onto individual slot records.
- **Format B (4th Year Per-Section Format)**:
  - Auto-detected when sheet names match `sec1` through `sec19`.
  - Scans horizontal headers for default room codes (e.g., `(NB608)` or `(AFTF-13)`).
  - Handles embedded room overrides in bracket notation `[604]` or `(604)`.
  - Extracts class teacher names and course codes.

### 3.2 High-Fidelity Excel Exporter (`backend/parser/excel_exporter.py`)
- Re-generates exact institutional Excel workbooks matching the official V5 formatting:
  - Creates individual section tabs with academic year metadata headers.
  - **Horizontal Lab Cell Merging**: Merges continuous lab slots across 2–3 periods (`ws.merge_cells`) using openpyxl.
  - Color-codes cells using institutional hex fills:
    - Lecture: `--slot-lecture` (`#DBEAFE`)
    - Lab: `--slot-lab` (`#EDE9FE`)
    - Tutorial: `--slot-tutorial` (`#D1FAE5`)
    - Library: `--slot-library` (`#FEF3C7`)
    - Clash: `--slot-clash` (`#FEE2E2`)
  - Appends formatted faculty allocation legends and room inventories below the grid.

### 3.3 Text Normalization Suite (`backend/parser/normalizer.py`)
- Normalizes faculty names: removes titles (`Dr.`, `Mr.`, `Mrs.`, `Prof.`), trims spaces, collapses internal dots.
- Room normalization: resolves typo `UFTF-13` $\rightarrow$ `AFTF-13`, strips locks `AFTF-12(U-BLOCK LOCK)` $\rightarrow$ `AFTF-12`.
- Subject normalization: maps 40+ long course titles to standard acronyms via `SUBJECT_TITLE_TO_CODE`.

---

## 4. Constraint Rules & Validation Architecture (`backend/solver/constraints.py`)

Constraint logic is centralized in the `ConstraintRules` class, governing 13 Hard Constraints and 10 Soft Constraints:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              Implemented Constraint Matrix                             │
├─────────┬─────────────────────────────────────┬────────────────────────────────────────┤
│ ID      │ Constraint Description              │ Implemented Logic / Helper Method      │
├─────────┼─────────────────────────────────────┼────────────────────────────────────────┤
│ **HC-01**│ Room Conflict                       │ $\le 1$ class per room per slot        │
│ **HC-02**│ Faculty Double-Booking              │ $\le 1$ class per faculty per slot     │
│ **HC-03**│ Student Cohort Conflict             │ $\le 1$ class per section per slot     │
│ **HC-04**│ Subject Frequency                   │ Exact total slots allocated per course │
│ **HC-05**│ Room Capacity Match                 │ $\text{Room Capacity} \ge \text{Size}$ │
│ **HC-06**│ Room Type Compatibility             │ Labs in Lab rooms, Lectures in Classrms│
│ **HC-07**│ Break & Lunch Protection            │ 09:55-10:10 & 12:40-13:40 blocked      │
│ **HC-08**│ Lab Consecutiveness & Break Guard   │ 2-3 consecutive periods, no break split│
│ **HC-09**│ Faculty Daily Teaching Cap          │ $\le 5$ classes/day per teacher        │
│ **HC-10**│ Continuous Teaching Limit           │ $\le 4$ continuous teaching periods    │
│ **HC-11**│ Faculty Rank Workload Cap           │ Prof $\le 12$, Assoc $\le 14$, Asst $\le 16$ │
│ **HC-12**│ Minors/Honors Global Slot Lock      │ Wed P7-P8 & Thu P7-P8 cohort block only│
│ **HC-13**│ 4th Year SL/EL Fixed Block          │ P1-P2 Mon-Sat or Sat P6-P8 only        │
├─────────┼─────────────────────────────────────┼────────────────────────────────────────┤
│ **SC-01**│ Faculty Idle Windows Minimization   │ Penalizes gaps between teaching hours  │
│ **SC-02**│ Faculty Preferred Subjects          │ Prioritizes top 1st & 2nd choices      │
│ **SC-03**│ Lab Distribution Across Week        │ Distributes labs evenly across days    │
│ **SC-04**│ Library Period Mid-Day Placement    │ 2nd Year 1h in P4 or P5, 0h for 3rd/4th│
│ **SC-05**│ Room Capacity Fit                   │ Penalizes allocating 120-seat to 30 std│
│ **SC-06**│ GPU Lab Suitability                 │ DL, CV, MLOP prioritized to AFTF-12..14│
│ **SC-07**│ Section Quota Enforcement           │ 2nd Yr=36h, 3rd Yr=45h, 4th Yr=39h     │
│ **SC-08**│ Daily Teaching Spread               │ Spreads subject hours across days      │
│ **SC-09**│ Campus Block Transit Minimization   │ Penalizes consecutive inter-block moves│
│ **SC-10**│ Anti-Homogenization Rotation        │ Rotates preferred slots across sections│
└─────────┴─────────────────────────────────────┴────────────────────────────────────────┘
```

---

## 5. Constraint Programming Optimizer (`backend/solver/csat_solver.py`)

The primary mathematical optimization engine uses **Google OR-Tools CP-SAT**:
1. **Decision Variable Matrix**:
   - $x[s, sub, r, t] \in \{0, 1\}$: Boolean indicator whether Section $s$, Subject $sub$, Room $r$, and TimeSlot $t$ is active.
2. **Domain Pruning**:
   - Skips Saturday for laboratory sessions.
   - Restricts Minors/Honors subjects strictly to Wednesday/Thursday Periods 7–8.
   - Enforces 4th Year SL/EL domains (Period 1–2 or Saturday afternoon).
   - Prunes 2nd Year regular teaching from Periods 7–8.
   - Restricts self-directed subjects to `VIRTUAL_LIBRARY` room.
3. **Hard Constraint Implementations**:
   - HC-01: `model.AddAtMostOne(r_vars)` for all room-slot buckets.
   - HC-02: `model.AddAtMostOne(f_vars)` for all faculty-slot buckets.
   - HC-03: `model.AddAtMostOne(s_vars)` for all section-slot buckets.
   - HC-04: `model.Add(sum(all_sub_vars) == needed)`.
   - HC-08: Lab start frequency + implication chaining (`model.Add(v2 == 1).OnlyEnforceIf(v1)`).
4. **Multi-Objective Cost Formulation**:
   - Schedule compacting: prefers earlier periods modulated by section index.
   - Section-period diversity rotation: cycles preferred lab start periods `[1, 3, 6, 4, 7]` across sections to prevent departmental congestion.
   - GPU lab bonus: `-15` cost incentive for pairing GPU subjects with GPU venues.
   - Capacity fit penalty: `+8` penalty for allocating oversized venues.
5. **Operational Tuning**:
   - Multi-threaded search: 8 parallel search workers (`num_search_workers = 8`).
   - Warm-start support: accepts `warm_start_hints` to prime solver search.
   - Streaming progress: `LiveSolutionCallback` broadcasts intermediate solutions via WebSockets.

---

## 6. Conflict Checker & Incremental Validator (`backend/solver/`)

### 6.1 Full Conflict Checker (`backend/solver/conflict_checker.py`)
- Independent, standalone conflict analyzer.
- **Single-Pass Bucket Indexing**:
  - Partitions slots into `room_map[(day, period, room)]`, `faculty_map[(day, period, fac_id)]`, and `section_map[(day, period, section)]`.
- **Deduplication & Joint-Section Classification**:
  - Distinguishes physical room clashes (different subjects) from legitimate joint-section classes (same subject code).
  - Normalizes faculty identity via `faculty_identity_key()` to prevent spelling discrepancies from masking double-bookings.
- **Baseline Verification**:
  - Validates the official V5 workbook and correctly isolates the **51 physical room clashes**.

### 6.2 O(1) Incremental Drag-and-Drop Validator (`backend/solver/incremental_validator.py`)
- In-memory hash-map index enabling instantaneous (< 1ms) collision checking when an administrator moves or swaps cells in the interactive UI workbench.

---

## 7. Multi-Agent Ecosystem (`backend/app/services/`)

The application features 6 specialized autonomous background agents:
1. **`MultiAgentScheduler` (`services/multi_agent_scheduler.py`)**: Hierarchical timetable decomposition across departments and years.
2. **`MultiAgentConsensus` (`services/multi_agent_consensus.py`)**: Multi-stakeholder voting on proposed timetable modifications.
3. **`SubstituteDispatcher` (`services/substitute_dispatcher.py`)**: Real-time faculty leave handling and automated qualified substitute matching.
4. **`ExamSchedulerAgent` (`services/exam_scheduler_agent.py`)**: Conflict-free invigilation and hall allocation engine.
5. **`RoomTelemetryAgent` (`services/room_telemetry_agent.py`)**: Real-time room occupancy and sensor telemetry tracking.
6. **`CalendarSyncService` (`services/calendar_sync_service.py`)**: Google Calendar / iCal timetable synchronization.

---

## 8. Frontend UI / UX Workbench (`frontend/src/`)

Built with **Next.js 14 App Router**, **TypeScript**, and **Vanilla CSS tokens** (compliant with `AGENTS.md` and WCAG 2.1 AA):
- **Dashboard (`/`)**: Academic stats row, clash summary card (51 baseline clashes), version timeline, and solver quick-actions.
- **Schedule Workbench (`/schedule`)**:
  - Interactive 6-day $\times$ 8-period `TimetableGrid`.
  - Left navigation tree: Year $\rightarrow$ Branch $\rightarrow$ Section.
  - Distinct slot styling: Lecture (`#DBEAFE`), Lab (`#EDE9FE`), Tutorial (`#D1FAE5`), Library (`#FEF3C7`).
  - Clash highlighting with red left border (`4px solid var(--color-danger)`) and interactive clash inspector drawer.
  - Multi-view toggles: Section View, Faculty Schedule View, Room Schedule View.
- **Solver Panel**: Algorithm picker (`CP-SAT` / `GA`), timeout sliders, live generation counter, and WebSocket fitness chart.
- **Import Wizard (`/import`)**: Drag-and-drop Excel upload, sheet selection, parsing progress bars, and pre-import clash diagnostics.
- **Export Hub (`/export`)**: Instant generation of section Excel sheets, faculty master files, and printable PDFs.
- **Data Configuration (`/configure`)**: CRUD interfaces for Sections, Faculty workloads, Rooms, and Subject mappings.

---

## 9. Test Suite & Verification Infrastructure (`backend/tests/`)

The codebase contains **44 test modules** covering:
- Unit tests for all constraints (`test_constraints.py`)
- Dual-format parser verification (`test_parser.py`)
- Solver feasibility and optimization benchmark (`test_solver.py`, `test_solver_benchmark.py`)
- Incremental validator tests (`test_incremental_validator.py`)
- End-to-end API integration tests (`test_api_routes.py`, `test_layered_api.py`)
- Full system e2e test suite (`test_e2e_timetable_suite.py`)
- Agent consensus, substitution, and telemetry tests (`test_multi_agent_*.py`, `test_substitute_dispatcher.py`)

---

## Conclusion

The existing codebase is structurally sound, featuring a layered architecture, a functional OR-Tools CP-SAT solver, comprehensive Excel parsing and export capabilities, and a responsive Next.js frontend. 

However, as detailed in the companion **Mismatch & Gap Report**, significant discrepancies exist between the idealized assumptions in the code and the empirical reality uncovered in the 3 forensic pattern reports.
