# Visual Analytics, Charts & Metrics Architecture Plan
## VFSTR ACSE Automated Timetable Scheduler

---

## 1. Executive Summary & Architecture Vision

The VFSTR ACSE Automated Timetable Scheduler operates at enterprise academic scale:
- **44 Student Sections** (~2,360 Students across 4 academic years and 6 branches: CSE-Core, CSE-AIML, CSE-DS, CSE-CS, CSBS, IoT)
- **274 Faculty Members** across 11 academic cadres with strict AICTE teaching limits and administrative relief credits
- **58 Physical Venues** across 4 building blocks (Aryabhatta Bhavan / U-Block, Divisional Bhavan / H-Block, New Block, Central Campus, plus specialized GPU clusters AFTF-12..14)
- **5,004 Timetable Slot Entries** scheduled across 48 discrete periods/week (6 days × 8 periods)
- **15-Agent Multi-Agent Ecosystem** operating neuro-symbolic arbitration and Google OR-Tools CP-SAT constraint optimization

Currently, the frontend displays basic numeric KPI cards and custom HTML progress bars. Recharts (`recharts: ^2.12.7`) is already installed in `frontend/package.json` but has not yet been utilized.

This plan details a **comprehensive suite of 20+ interactive plots, charts, heatmaps, treemaps, and scatter visualizations** grounded 100% in real PostgreSQL database fields, structured across 5 core operational domains, and integrated into a new dedicated **University Analytics Command Center (`/analytics`)** as well as enhanced executive widgets on the main dashboard (`/`).

---

## 2. Master Catalog of Visualizations by Domain

```
┌────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                 5-Domain Visual Analytics Architecture                                 │
├─────────────────────┬─────────────────────┬──────────────────────┬────────────────────┬────────────────┤
│ 🏢 1. Physical Space│ 👨‍🏫 2. Faculty Load │ 📚 3. Curriculum &   │ 🎓 4. Student Flow │ ⚙️ 5. Solver &  │
│   & Venues          │   & Cadre Caps      │   Quotas             │   & Welfare        │   Multi-Agent  │
├─────────────────────┼─────────────────────┼──────────────────────┼────────────────────┼────────────────┤
│ • Scatter Capacity  │ • Grouped Bar: Load │ • Treemap: L-T-P     │ • Diurnal Rhythm   │ • Revision     │
│   Fit Band (Bubble) │   vs AICTE Caps     │   Curriculum Split   │   Demand Curve     │   Clash Step-  │
│ • 6x8 Room Heatmap  │ • Stacked Area: Day │ • Progress Bullet:   │ • "Swiss-Cheese"   │   Down (Line)  │
│ • Venue Type Donut  │   Teaching Fatigue  │   HC-12 Section Caps │   Idle Gap Index   │ • Constraint   │
│ • GPU Cluster Load  │ • Diurnal Curve     │ • Institutional Lock │ • Inter-Block      │   Radar (15+12)│
│ • IoT Telemetry vs  │   (HC-11 Leadership)│   Status Grid        │   Campus Transit   │ • CP-SAT Mip   │
│   Booked (Area)     │ • Multi-Axis Radar  │ • Spaced Repetition  │   Sankey / Bar     │   Convergence  │
└─────────────────────┴─────────────────────┴──────────────────────┴────────────────────┴────────────────┘
```

---

### Domain 1: Physical Space & Venue Utilization Analytics

#### 1.1 Venue Capacity vs. Section Size Scatter Fit Plot (Seat Efficiency Band)
* **Chart Type:** `ScatterChart` / `BubbleChart` (`Recharts`)
* **Purpose:** Identifies room-to-class fit efficiency, detecting wasted space (large auditoriums given to small sections) and overcrowded rooms.
* **X-Axis:** Section Enrolled Strength (35 to 80 students).
* **Y-Axis:** Physical Room Capacity (40 to 120 seats).
* **Visual Elements:**
  - **Ideal Fit Band (Green Corridor):** Shaded diagonal region where Room Capacity is between $1.0\times$ and $1.25\times$ section size (80%–100% fill efficiency).
  - **Wasted Space Zone (Upper-Left Amber):** Room capacity $> 1.5\times$ section size (e.g., 40 students in 100-seat room).
  - **Overcrowding Danger Zone (Lower-Right Red):** Room capacity $<$ section size.
  - **Bubble Color & Size:** Building block (Aryabhatta, Divisional, New Block, AFTF) and bubble size proportional to weekly hours booked.
  - **Interactive Tooltip:** Room code, section name, subject name, exact capacity surplus/deficit.
* **Data Source:** PostgreSQL `rooms` (capacity, block, code) joined with `timetable_entries` and `sections` (strength, name).

#### 1.2 Interactive 6-Day × 8-Period Room Occupancy Matrix Heatmap
* **Chart Type:** 2D Heatmap Grid with SVG/Canvas gradient tiles + Recharts summary bar
* **Purpose:** Shows campus-wide venue congestion across all 48 discrete time slots (MON–SAT, Periods 1 through 8).
* **Visual Elements:**
  - Color intensity scale: 0–60% (Sub-optimal / Green), 61–85% (Optimal / Blue-Violet), 86–95% (High / Amber), 96–100% (Critical Peak / Red).
  - Highlights institutional peak periods (e.g., Wednesday Period 3 at 98% utilization).
  - **Drill-down on click:** Clicking any period tile opens a drawer displaying:
    - Exactly which rooms are occupied (with section & faculty).
    - Real-time inventory of **Free / Available Venues** for ad-hoc bookings or exam rescheduling.
* **Data Source:** Count of distinct occupied rooms per `time_slot_id` divided by total active rooms ($N=58$).

#### 1.3 Room Type & Building Block Allocation Distribution
* **Chart Type:** Stacked `BarChart` + Nested `PieChart` / Donut
* **Purpose:** Displays proportion of instructional hours delivered by venue category and campus location.
* **Categories:** Lecture Classrooms, Computer Programming Labs, High-GPU Compute Labs (AFTF-12..14), Seminar Halls.
* **Metrics:** Total hours scheduled/week, seat-hours delivered, block occupancy percentage.
* **Data Source:** `rooms.room_type`, `rooms.block`, `timetable_entries.span_periods`.

#### 1.4 High-GPU Compute Cluster Dedicated Load Monitor (AFTF-12..14)
* **Chart Type:** Multi-Line / Composed Area Chart
* **Purpose:** Specialized monitoring for high-density GPU infrastructure required for Deep Learning, Computer Vision, and Generative AI courses.
* **Metrics:** Weekly GPU hours scheduled vs max safe operating capacity (cooling and maintenance buffers per LabTechInfraAgent).
* **Data Source:** `rooms.gpu_capable = True`, subjects requiring GPU (`subjects.gpu_required = True`).

#### 1.5 Real-time IoT SmartClass Optical Telemetry: Scheduled vs Actual Headcount
* **Chart Type:** Double `AreaChart` with gradient fill
* **Purpose:** Ingests edge camera telemetry (filtered via 1D Kalman Filter $Q=0.1, R=5.0$ per RoomTelemetryAgent) and compares against scheduled enrollment.
* **Anomalies Detected:**
  - **Ghost Bookings:** Scheduled enrollment $> 50$, actual camera headcount $< 5$.
  - **Overcrowding Alerts:** Actual camera headcount $>$ rated room capacity.
* **Data Source:** `timetable_entries.section_id -> sections.strength` vs Kalman-filtered IoT telemetry feed.

---

### Domain 2: Faculty Workload, Cadre Caps & Fatigue Radar

#### 2.1 Cadre Workload vs. AICTE Weekly Caps (Compliance Bar Chart)
* **Chart Type:** Grouped / Composed `BarChart` with reference lines
* **Purpose:** Directly visualizes enforcement of AICTE norms and rank-based teaching ceilings:
  - **Professor:** 12 hrs/week max cap
  - **Associate Professor:** 14 hrs/week max cap
  - **Assistant Professor:** 16 hrs/week max cap
  - **Contract / Adjunct Faculty:** up to 26 hrs/week max cap
* **Visual Elements:**
  - Bar 1: Average Assigned Teaching Hours.
  - Bar 2: Administrative Relief Hours ($R_{\text{admin}}$ for Deans, HoDs, Program Chairs).
  - Reference Line: Strict AICTE Cadre Ceiling.
  - Status Badge: 0 Overload Violations (100% compliance).
* **Data Source:** `faculty.designation`, `faculty.cadre`, `faculty.relief_hours`, `faculty.max_hours_per_week` aggregated against `timetable_entries.faculty_ids`.

#### 2.2 Faculty Daily Teaching Fatigue Distribution
* **Chart Type:** Stacked `BarChart` / Density Area
* **Purpose:** Monitors SC-02 soft constraint enforcement (maximum 4–5 classes per day per instructor to prevent cognitive burnout).
* **Bins:** Light Day (1–2 hrs), Moderate Day (3–4 hrs), Heavy Day (5 hrs), Overload Day ($> 5$ hrs).
* **Breakdown:** Day-of-week distribution (MON through SAT) to ensure teaching is evenly distributed rather than front-loaded on Mondays/Tuesdays.
* **Data Source:** Daily count of period slots per `faculty_id` across `timetable_entries`.

#### 2.3 Faculty Diurnal Teaching Curve & HC-11 Leadership Morning Exclusion
* **Chart Type:** Multi-Line Chart (`LineChart`)
* **Purpose:** Validates pedagogical diurnal distribution and proves **HC-11 Zero-Teaching Gate**:
  - Senior Professors, Deans, and HoDs have **0.0% teaching in Periods 1 & 2 (08:15–09:55 AM)**.
  - Assistant Professors handle early morning foundational tutorials and programming labs.
  - Core senior faculty lectures peak during prime cognitive hours (Periods 3 to 5).
* **Lines:** Cadre-wise percentage of faculty actively teaching at each period (P1 to P8).
* **Data Source:** `faculty.designation` correlated with `time_slots.period`.

#### 2.4 Faculty Multi-Attribute Balance Radar (Competency & Well-Being)
* **Chart Type:** `RadarChart` with filled translucent polygon
* **Purpose:** Holistic audit of department teaching conditions across 6 balanced axes:
  1. *Curriculum Subject Competency Alignment* (Top-2 preference match rate - SC-03)
  2. *AICTE Cap Adherence* (Margin to maximum weekly hours)
  3. *Daily Fatigue Distribution* (Evenness of daily hours - SC-02)
  4. *Spaced Repetition Compliance* (Theory day spreading - SC-04)
  5. *Campus Transit Friction* (Inter-block travel minimization - SC-07)
  6. *Back-to-Back Lecture Moderation* (Absence of $>3$ consecutive hours)
* **Data Source:** Computed penalty metrics from `backend/solver/constraints.py` and `clash_report`.

#### 2.5 Top Faculty Teaching Load Leaderboard
* **Chart Type:** Horizontal `BarChart` with cadre-colored bars
* **Purpose:** Instant administrative visibility into highest teaching allocations, ensuring equity across the ~274 faculty members.
* **Data Source:** Top 15 faculty ordered by scheduled teaching hours.

---

### Domain 3: Curriculum Structure & Section Academic Quotas

#### 3.1 Curriculum L-T-P Composition Treemap / Multi-Bar
* **Chart Type:** `Treemap` + Stacked Percentage Bar
* **Purpose:** Shows the institutional balance between Lecture (L), Tutorial (T), and Practical Lab (P) credits across all 110 courses and 6 branches.
* **Visual Elements:**
  - Proportional rectangles for Lecture Hours (3h core theory), Tutorial Hours (1h problem solving), and Lab Hours (2h/3h practicals).
  - Non-core credit slice: Library, Student Counselling, CRT (Campus Recruitment Training), Minors/Honors, and SL/EL (Self-Learning / Experiential Learning).
* **Data Source:** `subjects.lecture_hours`, `subjects.tutorial_hours`, `subjects.lab_hours`, `subjects.slot_type`.

#### 3.2 HC-12 Weekly Section Quota Compliance Tracker
* **Chart Type:** Bullet / Target Progress Bars with threshold markers
* **Purpose:** Verifies strict mathematical satisfaction of HC-12 section weekly caps:
  - **2nd Year Cohorts:** Exactly 36 teaching slots/week ($\le 6$ slots/day)
  - **3rd Year Cohorts:** Exactly 45 teaching slots/week ($\le 8$ slots/day)
  - **4th Year Cohorts:** Exactly 39 teaching slots/week ($\le 7$ slots/day)
* **Visual Elements:** Target reference line at exact quota; green indicator showing 100% compliance across all 44 sections.
* **Data Source:** Grouped count of `timetable_entries` by `section_id` and `sections.year_level`.

#### 3.3 Institutional Protected Slot Locks Matrix (Compliance Grid)
* **Chart Type:** Mini Status Matrix & Badge Indicators
* **Purpose:** Guarantees zero schedule drift on protected institutional windows:
  - **HC-07:** Morning Break (09:55–10:10) & Lunch Break (12:40–13:40) = 0 classes scheduled.
  - **HC-09:** Wednesday & Thursday Periods 7–8 locked for Minors/Honors.
  - **HC-10:** 4th Year Periods 1–2 MON–SAT & Saturday P6–P8 locked for SL/EL & CRT.
  - **HC-14:** 2nd Year Mid-Week Library placement (Wednesday P3–P5, 1 slot/week).
  - **HC-15:** Wednesday Period 5 locked for Student Mentoring & Counselling.
* **Data Source:** Direct query on `timetable_entries` at protected `time_slot_id` locations.

#### 3.4 Spaced Repetition Theory Day Spreading Distribution
* **Chart Type:** Clustered `BarChart`
* **Purpose:** Audits SC-04 soft constraint (alternating day placement like Mon-Wed-Fri vs clumping theory on consecutive days).
* **Data Source:** Day intervals between recurring subject slots within each section.

---

### Domain 4: Student Welfare, Cognitive Rhythm & Campus Transit

#### 4.1 Diurnal Cognitive Flow Curve
* **Chart Type:** Smooth `AreaChart` with layered gradient curves
* **Purpose:** Visualizes student cognitive load across the 8 periods of the academic day:
  - **Morning Core Theory Peak (P3–P5):** High cognitive load courses (Algorithms, Theory of Computation, Deep Learning, Cryptography).
  - **Afternoon Hands-On Peak (P6–P8):** Kinesthetic and active learning (Computer Programming Labs, Engineering Projects, Tutorials).
  - **Early Morning Freshness (P1–P2):** Foundational courses or 4th-Year Self-Learning.
* **Data Source:** `timetable_entries.entry_type` ("L" vs "P" vs "T") aggregated across periods P1 to P8.

#### 4.2 Student Schedule "Swiss-Cheese" Idle Gap Index
* **Chart Type:** `BarChart` comparing V5 Baseline vs V6 AUTO Solver
* **Purpose:** Tracks isolated 1-hour idle gaps where students have no class between lectures (SC-11).
* **Metric:** Total idle gap hours per week across all 44 sections.
* **Benchmark:** V5 manual schedule had 42 idle student gaps; AI solver compacts schedules to 0 unwanted gaps.
* **Data Source:** Daily slot continuity analysis per section in `timetable_entries`.

#### 4.3 Inter-Block Campus Transit Sprint Burden
* **Chart Type:** Flow Bar / Chord Transition Matrix
* **Purpose:** Measures physical student and faculty transitions between campus zones (Aryabhatta Bhavan / U-Block vs Divisional Bhavan / H-Block vs Applied Facilities AFTF).
* **Rule Checked (SC-07):** Inter-block transitions must be separated by lunch break (12:40–13:40) or minimum 15-minute passing period, preventing sprint clashes across campus.
* **Data Source:** Sequence of `rooms.block` for consecutive periods for each section and faculty member.

---

### Domain 5: Solver Convergence, Clash Reduction & Multi-Agent Telemetry

#### 5.1 Timetable Revision Clash Step-Down Trajectory
* **Chart Type:** Step-Down `LineChart` / Area
* **Purpose:** Historical visualization of timetable quality improvement:
  - Manual Excel Revision V1: **67 room clashes**
  - Manual Excel Revision V2: **58 room clashes**
  - Manual Excel Revision V3: **51 room clashes**
  - Manual Excel Revision V4: **51 room clashes**
  - Manual Excel Baseline V5: **51 room clashes**
  - Automated CP-SAT Solver V6: **0 room clashes, 0 faculty clashes (100% Clash-Free)**
* **Data Source:** `timetable_versions` and `clash_reports` historical logs.

#### 5.2 15 Hard + 12 Soft Constraint Compliance Radar
* **Chart Type:** Dual-layer `RadarChart`
* **Purpose:** Complete mathematical health check of the active timetable:
  - Layer 1 (Outer Ring): All 15 Hard Constraints (HC-01 to HC-15) at 100% compliance.
  - Layer 2 (Inner Ring): 12 Soft Constraints (SC-01 to SC-12) satisfaction scores (0% to 100%).
* **Data Source:** Constraint verification telemetry from `ConflictChecker.detect()` and `backend/solver/constraints.py`.

#### 5.3 CP-SAT Solver Objective Convergence & Bound Trajectory
* **Chart Type:** Dual `LineChart` (Best Integer Objective vs. Best LP Bound)
* **Purpose:** Shows OR-Tools CP-SAT solving dynamics:
  - Lazy clause generation progress, CDCL conflict resolution, and MIP cut tightening over time (seconds).
* **Data Source:** `solver_runs` table (`fitness_score`, `runtime_seconds`, `generation_count`).

#### 5.4 15-Agent Multi-Agent Consensus & OODA Loop Telemetry
* **Chart Type:** Donut Chart + Action Timeline
* **Purpose:** Visualizes multi-agent society interactions:
  - Distribution of peer audit decisions across SectionCurriculumAgent, FacultyWorkloadAgent, VenueBlockAgent, TemporalFlowAgent, StudentWelfareAgent, MasterArbiterAgent.
  - Multisig consensus approvals (Architect, Solver, Validator).
* **Data Source:** `agent_sessions`, `agent_events`, `agent_decisions`, `agent_runs`.

---

## 3. Frontend Architecture & Page Structure

### 3.1 New Dedicated Route: `/analytics` (University Analytics Command Center)
A state-of-the-art analytics dashboard built with Next.js 14 App Router:

```
frontend/src/app/analytics/
├── page.tsx                     # Main Analytics Command Center (Multi-Tab UI)
├── loading.tsx                  # Skeleton loaders matching chart dimensions
└── error.tsx                    # Error boundary
```

#### Page Layout & Tabbed Navigation:
1. **Header Filter Bar:**
   - **Timetable Version Selector:** Dropdown showing all active versions (e.g., V5 Baseline vs V6 AUTO).
   - **Cohort / Branch Filter:** "All Branches", "CSE-AIML", "CSE-Core", "CSE-DS", "CSE-CS", "CSBS & IoT".
   - **Academic Year Filter:** "All Years", "2nd Year", "3rd Year", "4th Year".
   - **Export Report Button:** Generates publication-ready PDF / CSV export of analytics.
2. **Top Operational KPI Summary Ribbon:**
   - Total Students Enrolled (~2,360)
   - Active Faculty Pool (274)
   - Venue Occupancy Efficiency (78.4%)
   - AICTE Compliance Rate (100%)
   - Zero-Clash Gate (0 Hard Violations)
3. **Tab 1: Space & Venues (`/analytics?tab=space`):**
   - Venue Capacity vs Section Size Scatter Fit Band (Bubble chart)
   - 6-Day × 8-Period Room Occupancy Matrix Heatmap (Interactive slot drilldown)
   - Building Block & Room Type Allocation (Stacked Bar & Donut)
   - High-GPU Compute Cluster Load Monitor (AFTF-12..14)
   - IoT SmartClass Telemetry: Scheduled vs Actual Headcount (Kalman filter)
4. **Tab 2: Faculty & Workload (`/analytics?tab=faculty`):**
   - Cadre Workload vs AICTE Weekly Caps (Grouped Bar with relief hours)
   - Daily Faculty Teaching Fatigue Distribution (Stacked area)
   - Diurnal Teaching Curve & HC-11 Leadership Morning Exclusion (Line chart)
   - Faculty Multi-Attribute Balance Radar (6 axes)
   - Top Faculty Teaching Load Leaderboard (Horizontal bar)
5. **Tab 3: Curriculum & Quotas (`/analytics?tab=curriculum`):**
   - Curriculum L-T-P Composition Treemap
   - HC-12 Weekly Section Quota Compliance Tracker (Bullet bars)
   - Institutional Protected Slot Locks Matrix (Grid)
   - Spaced Repetition Theory Day Spreading Distribution
6. **Tab 4: Student Welfare & Transit (`/analytics?tab=welfare`):**
   - Diurnal Cognitive Demand vs Delivery Curve
   - Student Schedule "Swiss-Cheese" Idle Gap Index (Comparison bar)
   - Inter-Block Campus Transit Sprint Burden
7. **Tab 5: Solver & Multi-Agent Telemetry (`/analytics?tab=solver`):**
   - Revision Clash Step-Down Trajectory (V1 → V5 → V6 AUTO)
   - 15 Hard + 12 Soft Constraint Compliance Radar
   - CP-SAT Solver Objective Convergence & Bound Trajectory
   - 15-Agent Multi-Agent Consensus Distribution (Donut & timeline)

---

### 3.2 Enhanced Root Dashboard (`/`) Upgrades
The main dashboard page (`frontend/src/app/page.tsx`) will be upgraded with modern Recharts components replacing static progress bars:
- Replace basic clash breakdown with interactive Day-Wise Clash Distribution (Recharts `BarChart` with hover tooltips).
- Add executive Space Utilization & Seat Fit mini-scatter widget.
- Add Faculty Cadre Workload overview bar.
- Add Quick Link to the full `/analytics` Command Center.

---

### 3.3 Visual & Design Token Guidelines (Strict AGENTS.md Compliance)
- **Palette Tokens:** Exclusively use tokens from `design-system/tokens.css`:
  - Primary Blue: `#1E40AF` / `#3B82F6` (Lecture theory, Core sections)
  - Secondary Violet: `#7C3AED` / `#8B5CF6` (Practical labs, AI/ML accent)
  - Success Emerald: `#059669` / `#10B981` (0-clash compliance, optimal fit)
  - Warning Amber: `#D97706` / `#F59E0B` (High utilization, near cap)
  - Danger Crimson: `#DC2626` / `#EF4444` (Clashes, capacity deficit)
- **Responsive Layout:** Every chart wrapped in Recharts `<ResponsiveContainer width="100%" height={320}>`.
- **Accessibility (WCAG 2.1 AA):** Minimum 4.5:1 text contrast on dark/light modes, visible focus indicators, accessible SVG tooltips with aria-labels.

---

## 4. Backend Analytics API Specification

To ensure sub-50ms render times and zero mock data, a dedicated FastAPI analytics router will be implemented at `backend/app/api/v1/analytics.py`:

| Endpoint | HTTP Method | Query Params | Description |
|---|:---:|---|---|
| `/api/v1/analytics/overview` | `GET` | `version_id: int` | Top KPI metrics ribbon (enrollment, seat efficiency, compliance, clash counts). |
| `/api/v1/analytics/space` | `GET` | `version_id: int, block?: str` | Scatter fit data, 6x8 period occupancy heatmap, room type counts, GPU load. |
| `/api/v1/analytics/faculty` | `GET` | `version_id: int, cadre?: str` | Cadre workload vs AICTE caps, daily fatigue histogram, diurnal curve, top faculty load. |
| `/api/v1/analytics/curriculum` | `GET` | `version_id: int, year?: int` | L-T-P breakdown, HC-12 section weekly quota compliance, protected slot locks. |
| `/api/v1/analytics/welfare` | `GET` | `version_id: int` | Diurnal cognitive demand curve, Swiss-cheese idle gap index, inter-block transit count. |
| `/api/v1/analytics/solver` | `GET` | `version_id: int` | Revision clash trajectory, 15 HC + 12 SC radar scores, solver convergence points. |

### Caching & Concurrency Architecture
- **PostgreSQL Async Queries:** All queries execute using SQLAlchemy async with indexed joins on `time_slots`, `rooms`, `faculty`, and `timetable_entries`.
- **Redis L1 Cache (TTL: 10 seconds):** Aggregated chart JSON payloads are cached in Redis keyed by `analytics:{domain}:{version_id}:{params}`.
- **Cache Invalidation:** Any mutation to `timetable_entries` (drag-and-drop, solver completion, excel import) instantly invalidates `analytics:*` cache keys.

---

## 5. Detailed Component Hierarchy

```
frontend/src/components/analytics/
├── AnalyticsHeader.tsx             # Version switcher, filters, export button, live badge
├── MetricRibbon.tsx                # 5 key operational KPI summary cards
├── Space/
│   ├── VenueCapacityScatter.tsx    # Scatter fit plot with optimal green corridor band
│   ├── PeriodOccupancyHeatmap.tsx  # 6x8 interactive heatmap with free-venue drawer
│   ├── RoomTypeDistribution.tsx    # Stacked bar & donut breakdown
│   ├── GpuClusterLoadMonitor.tsx   # AFTF-12..14 compute utilization
│   └── IoTTelemetryArea.tsx        # Scheduled vs Kalman-filtered camera headcount
├── Faculty/
│   ├── FacultyAicteCapChart.tsx    # Grouped bar chart with AICTE reference caps
│   ├── FacultyFatigueHistogram.tsx # Daily hours distribution (SC-02)
│   ├── DiurnalTeachingCurve.tsx    # Period-wise cadre teaching density (HC-11)
│   ├── FacultyRadarScore.tsx       # 6-axis multi-attribute balance radar
│   └── TopFacultyLeaderboard.tsx   # Top 15 teaching hours horizontal bar
├── Curriculum/
│   ├── CurriculumLtpTreemap.tsx    # L-T-P lecture/tutorial/practical breakdown
│   ├── SectionQuotaTracker.tsx     # HC-12 36h/45h/39h bullet progress bars
│   ├── ProtectedSlotMatrix.tsx     # Minors/Honors, SL/EL, Counselling locks
│   └── SpacedRepetitionChart.tsx   # Theory day spreading distribution
├── Welfare/
│   ├── DiurnalCognitiveFlow.tsx    # Core theory peak vs afternoon hands-on
│   ├── SwissCheeseGapIndex.tsx     # Student idle gap comparison
│   └── CampusTransitBurden.tsx     # Inter-block transition load
└── Solver/
    ├── RevisionClashTrajectory.tsx # V1 to V6 clash step-down chart
    ├── ConstraintRadarChart.tsx    # 15 Hard + 12 Soft constraint compliance radar
    ├── SolverConvergenceChart.tsx  # CP-SAT objective vs bound timeline
    └── AgentConsensusDonut.tsx     # 15-Agent society multisig decisions
```

---

## 6. Implementation Roadmap & Execution Phases

```
┌────────────────────────────────────────────────────────────────────────┐
│                        Execution Roadmap Phases                        │
├─────────┬──────────────────────────────────────────────────────────────┤
│ Phase 1 │ Backend Analytics Aggregation Service & Endpoints            │
│         │ (PostgreSQL SQL queries + Redis cache + FastAPI routes)      │
├─────────┼──────────────────────────────────────────────────────────────┤
│ Phase 2 │ Core Recharts Component Suite                                │
│         │ (Scatter, Heatmap, Grouped Bar, Radar, Treemap, Area)        │
├─────────┼──────────────────────────────────────────────────────────────┤
│ Phase 3 │ Dedicated University Analytics Command Center (`/analytics`) │
│         │ (Tab navigation, interactive filters, free venue drawer)     │
├─────────┼──────────────────────────────────────────────────────────────┤
│ Phase 4 │ Executive Dashboard Upgrades (`/`)                           │
│         │ (Replace legacy HTML bars with interactive Recharts widgets) │
├─────────┼──────────────────────────────────────────────────────────────┤
│ Phase 5 │ Verification & QA Gates                                      │
│         │ (Pytest suite, TypeScript check, WCAG AA visual inspection)  │
└─────────┴──────────────────────────────────────────────────────────────┘
```

### Phase 1: Backend Analytics API Layer
1. Create `backend/app/services/analytics_service.py` with high-performance SQL aggregation methods for space, faculty, curriculum, welfare, and solver domains.
2. Create `backend/app/api/v1/analytics.py` registering all 6 REST endpoints.
3. Wire the analytics router into `backend/app/api/v1/router.py`.
4. Add Redis caching with 10s TTL and cache invalidation hooks on timetable mutations.

### Phase 2: Frontend Chart Component Suite
1. Build reusable Recharts base wrapper components (`CustomTooltip`, `ChartCard`, `LegendPill`) using design tokens.
2. Implement Domain 1 Venue components (`VenueCapacityScatter`, `PeriodOccupancyHeatmap`, `RoomTypeDistribution`, `GpuClusterLoadMonitor`).
3. Implement Domain 2 Faculty components (`FacultyAicteCapChart`, `FacultyFatigueHistogram`, `DiurnalTeachingCurve`, `FacultyRadarScore`).
4. Implement Domain 3 Curriculum components (`CurriculumLtpTreemap`, `SectionQuotaTracker`, `ProtectedSlotMatrix`).
5. Implement Domain 4 Welfare components (`DiurnalCognitiveFlow`, `SwissCheeseGapIndex`, `CampusTransitBurden`).
6. Implement Domain 5 Solver components (`RevisionClashTrajectory`, `ConstraintRadarChart`, `SolverConvergenceChart`).

### Phase 3: Dedicated Analytics Command Center (`/analytics`)
1. Create `frontend/src/app/analytics/page.tsx` with responsive multi-tab layout and URL query sync (`?tab=space`, etc.).
2. Add global filter controls: Version selector, Branch selector, Year level filter.
3. Integrate the interactive Free Venue Inspector drawer when clicking any slot in the 6×8 period heatmap.
4. Add quick PDF / Excel export trigger for analytical reports.

### Phase 4: Executive Dashboard Integration (`/`)
1. Upgrade `frontend/src/app/page.tsx` to feature top-level executive visualizations:
   - Modernized Day-Wise Clash Distribution (Recharts `BarChart`).
   - Space Occupancy & Fit Summary widget.
   - Faculty AICTE Cadre Cap compliance overview.
   - Direct button navigating to the full `/analytics` Command Center.

### Phase 5: Verification & Quality Assurance
1. **Backend Integration Tests:** `pytest backend/tests/test_analytics.py` validating that all 6 endpoints return HTTP 200 with 100% valid data structure.
2. **Frontend Type Check:** `npm run type-check` in `frontend/` ensuring 0 TypeScript errors.
3. **Accessibility Audit:** Verify minimum 4.5:1 text contrast, ARIA labels on all SVG charts, and responsive behavior down to 360px mobile viewports.

---

## 7. Immediate Next Steps & User Confirmation
This complete architectural plan is ready for review. Upon user approval, implementation will proceed systematically starting with **Phase 1 (Backend Analytics API Layer)** followed by **Phase 2 & 3 (Frontend Recharts Components & `/analytics` Command Center)**.
