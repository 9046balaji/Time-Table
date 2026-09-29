# VFSTR ACSE Timetable Scheduler — System Settings & Project Expansion Master Plan

> **Comprehensive Audit of Existing Settings, Codebase Feature Inventory, Web Research Benchmarks & Implementation Plan**  
> *Institution: Vignan's Foundation for Science, Technology & Research (Deemed to be University)*  
> *Department: School of Computing & Informatics — Department of Advanced Computer Science & Engineering (ACSE)*

---

## 1. Complete Audit of Currently Implemented Settings & Configurations

Below is the exhaustive inventory of all settings, configuration parameters, and management controls currently active in the VFSTR ACSE Timetable Scheduler codebase:

### 1.1 Backend Environment & Core System Settings (`backend/app/core/config.py`)
- **`PROJECT_NAME`**: `"VFSTR ACSE Timetable Scheduler"`
- **`VERSION`**: `"1.0.0"`
- **`API_V1_STR`**: `"/api/v1"`
- **`POSTGRES_SERVER` / `POSTGRES_PORT` / `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD`**: Database connection parameters (`asyncpg` pool).
- **`REDIS_URL`**: Cache and Celery message broker endpoint (`redis://...`).
- **`SECRET_KEY` / `ALGORITHM` / `ACCESS_TOKEN_EXPIRE_MINUTES`**: JWT Authentication tokens (`HS256`, 11520 min expire).
- **`ALLOWED_ORIGINS`**: CORS policy whitelist (`http://localhost:3000`, `http://localhost:80`, `http://127.0.0.1`).

### 1.2 Interactive System Settings Page (`frontend/src/app/settings/page.tsx`)
1. **Coordinator Profile (`profile`)**:
   - Coordinator Name, Employee ID (`VF-ACSE-001`), Designation, Email, Phone, Office Location.
2. **Academic Workload Policies (`academic`)**:
   - Academic Year Label (`AY 2026-27`), AICTE Faculty Rank Caps (Prof 12h, Assoc 14h, Asst 16h), Max Daily Teaching Cap (5h), Max Weekly Section Slots (40h).
3. **CP-SAT Solver Parameters & Constraint Weights (`solver`)**:
   - Optimization Engine (`CP-SAT`), Time Limit (`120s`), Search Workers (`8 threads`), Preflight Verification (`enabled`), Hard Constraint Violation Penalty (`10000`).
   - Dynamic Soft Constraint Weights (SC-01 to SC-12):
     - `SC-01 Workload Equity` (default: 50)
     - `SC-02 Daily Faculty Fatigue` (default: 30)
     - `SC-04 Theory Day Spreading` (default: 20)
     - `SC-06 GPU Lab Suitability` (default: 35)
     - `SC-07 Campus Block Locality` (default: 40)
     - `SC-11 Student Compactness` (default: 20)
   - Strategy Presets: *Balanced*, *Faculty Welfare*, *Space Efficiency*, *Student Rhythm*.
4. **Outbound Webhooks & WhatsApp Gateway (`webhooks`)**:
   - Webhook Target URL (`https://hooks.slack.com/services/...`), HMAC Signature Secret, Target Event Selectors (`SCHEDULE_MUTATION`, `HARD_VIOLATION_DETECTED`, `FACULTY_ABSENCE_LOGGED`, `SOLVER_COMPLETED`).
   - WhatsApp Substitute Dispatcher: API Auth Token, Sender Phone Number, Auto-Cascade Timeout (15 mins), Max Emergency Substitute Duties/Week (2 duties).
5. **Exam Timetabling Shift Rules (`exam`)**:
   - Shift Timing (Morning 09:30–12:30 / Afternoon 14:00–17:00), Max 1 Exam/Cohort/Day toggle, 50% Staggered Seating Density Ratio, Max Invigilation Duties/Faculty (4/cycle).
6. **SmartClass IoT Telemetry & Maintenance (`telemetry`)**:
   - Optical Noise 1D Kalman Filter ($Q=0.1, R=5.0$), Ghost Booking Auto-Reclaim Timeout (15 mins), GPU Lab Thermal Maintenance Windows (Wed P7-P8).

---

## 2. Project Feature Audit & Gap Analysis

Based on an exhaustive scan of backend routers (`backend/app/api/v1/`), database schemas (`backend/app/models/`), solver constraints (`backend/solver/`), and frontend views (`frontend/src/app/`), the following system capabilities exist and potential expansions have been identified:

```
┌────────────────────────────────────────────────────────────────────────┐
│                      Current Architecture vs Gap Matrix                │
├───────────────────────┬────────────────────────────────────────────────┤
│ Existing Capability   │ Identified Expansion Opportunities             │
├───────────────────────┼────────────────────────────────────────────────┤
│ 44 Section Matrix     │ Student Elective Choice Optimization           │
│ CP-SAT Local Repair   │ Interactive "What-If" Scenario Comparator      │
│ ConflictChecker Gate  │ Real-Time Live Conflict Sandbox                │
│ 15-Agent Multi-Agent  │ Autonomous WhatsApp Leave Dispatch Pipeline    │
│ Analytics Treemap/Map │ Interactive Room Utilization Heatmap Simulator │
│ PDF / Excel Export    │ Student & Faculty iCal / Outlook Calendar Feed │
└───────────────────────┴────────────────────────────────────────────────┘
```

---

## 3. Web Research Findings & Industry Standards

Web research across leading enterprise university timetabling solutions (Scientia Enterprise, TimeEdit, CELCAT, FET, UniTime) highlights key industry standards:

1. **"What-If" Scenario Simulation**:
   - Ability to clone an existing timetable master state, tweak room capacities, faculty availability, or soft constraint weights, and run side-by-side solver comparisons before committing to production.
2. **Automated Faculty Leave & Substitute Dispatch**:
   - Instant substitute matching using AICTE workload capacity and course competency, triggering interactive multi-channel alerts (WhatsApp / SMS) with automated cascade fallback.
3. **iCal / Outlook Personal Calendar Subscriptions**:
   - Direct standard WebCal / iCal URL generation (`/api/v1/calendar/faculty/{id}.ics`) allowing professors and students to subscribe to their schedule directly in Google Calendar, Apple Calendar, or Outlook.
4. **Student Elective Course Selection & Partitioning**:
   - Optimization of open-elective track combinations (e.g., Minors & Honors tracks) to minimize student enrollment clashes across departments.
5. **IoT Smart Room Occupancy Auto-Reclaim**:
   - Integration with optical headcount sensors or Wi-Fi AP density to automatically reclaim un-utilized booked classrooms after a 15-minute grace period.

---

## 4. Master Expansion Plan & Architecture

```mermaid
graph TB
    subgraph "Frontend Experience Layer"
        UI_Settings["/settings (Enhanced 6-Tab Panel)"]
        UI_WhatIf["/what-if (Scenario Sandbox & Diff Viewer)"]
        UI_Substitute["/substitute (WhatsApp Dispatch Center)"]
        UI_Calendar["/calendar (iCal Feed Generator)"]
    end

    subgraph "Backend FastAPI & Service Layer"
        API_Config["/api/v1/configure (Dynamic Settings Service)"]
        API_WhatIf["/api/v1/scenario (What-If Solver Engine)"]
        API_Dispatch["/api/v1/substitute (WhatsApp Twilio Service)"]
        API_iCal["/api/v1/calendar (.ics Generator)"]
    end

    subgraph "Persisted Data & Solver Core"
        DB_Settings["PostgreSQL system_settings Table"]
        DB_Scenarios["PostgreSQL schedule_scenarios Table"]
        CPSAT_Engine["Google OR-Tools CP-SAT Solver"]
    end

    UI_Settings --> API_Config --> DB_Settings
    UI_WhatIf --> API_WhatIf --> CPSAT_Engine
    UI_Substitute --> API_Dispatch
    UI_Calendar --> API_iCal
```

---

## 5. Phased Implementation Roadmap

### Phase 1: Database Persistence for System Settings
- Migration for `system_settings` table to replace in-memory cache with durable PostgreSQL storage.
- Backend service logic sync with `ConfigureService`.

### Phase 2: What-If Scenario Sandbox Engine (`/api/v1/scenario`)
- Endpoint to create scenario snapshots (`POST /api/v1/scenario/create`).
- Parallel CP-SAT solver execution comparing baseline vs target parameters.
- Differential visual grid viewer component.

### Phase 3: WhatsApp Interactive Leave & Substitute Dispatch (`/api/v1/substitute`)
- Twilio WhatsApp Webhook listener for faculty responses (`ACCEPTED` / `DECLINED`).
- Automated waterfall dispatch algorithm.

### Phase 4: Standard iCal / WebCal Export (`/api/v1/calendar`)
- RFC 5545 iCalendar generation for sections and faculty.
- Tokenized subscription feed URLs for mobile integration.

---

## 6. Verification & Quality Assurance Strategy
1. **TypeScript Type Safety**: 100% strict compliance (`npm run type-check`).
2. **Backend Test Suite**: Full `pytest` integration tests covering configuration endpoints, scenario creation, and calendar formatting.
3. **Solver Verification**: Absolute enforcement of HC-01 through HC-15 (0 room clashes, 0 faculty clashes).
