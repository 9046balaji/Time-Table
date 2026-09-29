# VFSTR ACSE Timetable Scheduler — System Settings & Expansion Master Plan

> **Comprehensive Audit of Existing Settings & Architecture Expansion Roadmap**  
> *Institution: Vignan's Foundation for Science, Technology & Research (Deemed to be University)*  
> *Department: School of Computing & Informatics — Department of Advanced Computer Science & Engineering (ACSE)*

---

## 1. Audit of Currently Implemented Settings & Configurations

| Setting Domain | Existing Parameters in Codebase | Access Path / Component |
|---|---|---|
| **Coordinator Profile** | Lead Coordinator Name, Employee ID (`VF-ACSE-001`), Designation, Department, Email, Phone, Office Location | `frontend/src/app/settings/page.tsx` (`profile`) |
| **Academic Workload Policies** | Academic Year Label (`AY 2026-27`), Rank Caps (Professor 12h, Assoc 14h, Asst 16h), Max Daily Teaching (5h), Max Section Slots (40h) | `frontend/src/app/settings/page.tsx` (`academic`) |
| **Solver Engine Defaults** | Optimization Algorithm (`CP-SAT`), Time Limit (`120s`), Search Workers (`8 threads`), Preflight Barrier (`enabled`), Hard Penalty Weight (`10000`) | `frontend/src/app/settings/page.tsx` (`solver`) |
| **Master Data Configurations** | Faculty Dossiers (` relief_hours`, `cadre`, `max_hours`), Venues (`capacity`, `block`, `gpu_capable`), Subjects (`L-T-P`, `lecture_hours`), Sections | `frontend/src/app/configure/page.tsx`, `backend/app/api/v1/configure.py` |
| **Live Telemetry & IoT** | System Stream WebSocket toggle (`ws://...`), Sampling Interval (`1000ms`), Environmental Thresholds (Temp 24°C, GPU 85%), Reclaim Timeout | `frontend/src/lib/telemetryStore.ts`, `frontend/src/app/telemetry/page.tsx` |
| **Multi-Agent Consensus** | FIPA Contract Net Protocol thresholds, Laya System 1 ModernBERT Decision Confidence Gate (`0.70`), MasterArbiter Triage Rules | `backend/app/api/v1/agent.py`, `frontend/src/app/agent/page.tsx` |

---

## 2. Industry Benchmark & Gap Analysis

Based on enterprise university timetabling benchmarks (Celcat, TimeEdit, Scientia Enterprise, Unitime) and academic operational requirements, the following missing configuration domains have been identified:

```
┌────────────────────────────────────────────────────────────────────────┐
│                   5-Category Platform Expansion Plan                   │
├────────────────────────────────────────────────────────────────────────┤
│ 🎛️ Category A: Advanced Soft Constraint Weight Tuning & Presets        │
│ 🔔 Category B: Outbound Event Webhooks & WhatsApp Substitute Gateway  │
│ 📝 Category C: Exam Timetabling & Invigilation Duty Allocation        │
│ 🛠️ Category D: Room Blackout Windows & IoT Auto-Reclaim Thresholds    │
│ 👥 Category E: Role-Based Access Control (RBAC) & Custom Branding     │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Detailed Expansion Roadmap & Technical Architecture

### 🎛️ Category A: Soft Constraint Weight Tuning & Optimization Presets
- **Interactive Slider Matrix for SC-01 to SC-12**:
  - `SC-01 Workload Equity`: Weight slider (1 - 100, default: 50)
  - `SC-02 Daily Faculty Fatigue`: Weight slider (1 - 100, default: 30)
  - `SC-04 Theory Day Spreading`: Weight slider (1 - 100, default: 20)
  - `SC-06 GPU Lab Suitability`: Weight slider (1 - 100, default: 35)
  - `SC-07 Campus Block Locality`: Weight slider (1 - 100, default: 40)
  - `SC-11 Student Compactness`: Weight slider (1 - 100, default: 20)
- **Optimization Strategy Presets**:
  - ⚖️ **Balanced Mode**: Equalized weight vector for standard academic semester runs.
  - 👨‍🏫 **Faculty Welfare Mode**: Boosts SC-01 & SC-02 weights to 90; guarantees zero back-to-back 5h teaching.
  - 🏢 **Space Saturation Mode**: Boosts SC-05 & SC-07 weights to 90; maximizes room capacity fit & minimizes block transitions.
  - 🧠 **Student Rhythm Mode**: Boosts SC-04, SC-09 & SC-11 weights to 90; prioritizes diurnal theory-to-lab shifts and 0 idle gaps.
- **Neuro-Symbolic Confidence Threshold**: Adjustable Laya System 1 vs Deep Gemini System 2 routing threshold slider (0.50 - 0.95, default: 0.70).

### 🔔 Category B: Outbound Event Webhooks & Automated WhatsApp Substitute Dispatch
- **Outbound System Webhook Settings**:
  - Webhook Target URLs (e.g. `https://hooks.slack.com/services/...`, Discord, ERP Webhook).
  - Event Triggers: `SCHEDULE_MUTATION`, `HARD_VIOLATION_DETECTED`, `FACULTY_ABSENCE_LOGGED`, `SOLVER_COMPLETED`.
  - Secret Signature Token for HMAC-SHA256 payload verification.
- **WhatsApp Substitute Dispatcher Settings**:
  - Twilio / WhatsApp Business API Auth Token & Sender Phone Number.
  - Auto-Cascade Timeout (15 mins per candidate before auto-dispatching to next eligible instructor).
  - Maximum Substitute Duties Cap per Faculty (e.g., max 2 emergency substitute periods/week).
- **Notification Drawer Notification Filters**: Severity-based badges (Critical, Alert, Info) and category filtering.

### 📝 Category C: Exam Timetabling & Invigilation Module
- **Exam Session Window Config**:
  - Morning Shift (09:30 - 12:30) vs Afternoon Shift (14:00 - 17:00).
  - Max 1 exam per student cohort per day constraint toggle.
- **Staggered Seating Spacing Grid**:
  - Seating Density Ratio (50% capacity cap for exam sessions).
  - Cross-branch alternating desk assignment rules.
- **Invigilator Duty Equity**:
  - Max invigilation slots per faculty member per exam cycle (e.g., 4 duties/week).
  - Relief credit deduction from regular teaching quota.

### 🛠️ Category D: Venue Maintenance Blackout Windows & IoT Auto-Reclaim
- **Recurring Maintenance Blackout Scheduler**:
  - Per-Block or Per-Room maintenance window locker (e.g. AFTF GPU Labs locked Wednesday P7-P8 for driver upgrades & thermal cooling).
  - Computer Labs OS image deployment blackout (Saturday P6-P8).
- **SmartClass IoT Telemetry Fine-Tuning**:
  - Optical Noise Filtering Discrete Kalman Filter ($Q$ noise variance, $R$ measurement variance).
  - Ghost Booking Auto-Reclaim Timeout (15 mins threshold: if headcount $<5$ for 15 mins during booked period, flag room as free).

### 👥 Category E: RBAC & Institutional Branding Settings
- **Role-Based Access Control (RBAC) Switcher**:
  - 👑 **Timetable Coordinator**: Full read/write, solver run trigger, manual lock overrides.
  - 🏛️ **Head of Department (HoD)**: Workload approval, substitute dispatch confirmation, analytical report export.
  - 👨‍🏫 **Faculty Member**: Read-only personal schedule, subject preference submission, emergency leave request.
  - 🎓 **Student**: Read-only section view, iCal subscription feed creation.
- **Visual Branding & Theme Controls**:
  - Theme Selector: *VFSTR Classic Navy/Purple*, *Sleek Glassmorphic Dark*, *High-Contrast Academic Light*.
  - Institution Watermark Text & Custom Stamp configuration for PDF exports.

---

## 4. Implementation Phasing & Milestones

```mermaid
gantt
    title VFSTR ACSE Scheduler Implementation Phasing
    dateFormat  YYYY-MM-DD
    section Phase 1: Settings UI Expansion
    Soft Constraint Weight Sliders      :p1a, 2026-09-30, 2d
    Webhook & WhatsApp Config Form     :p1b, 2026-10-01, 2d
    section Phase 2: Backend APIs & Engines
    Dynamic Weight Solver Integration  :p2a, 2026-10-02, 3d
    Outbound Webhook Dispatcher        :p2b, 2026-10-04, 2d
    Exam Timetabling CP-SAT Engine     :p2c, 2026-10-05, 3d
    section Phase 3: Verification & Polish
    Full E2E Test Suite & Re-build     :p3a, 2026-10-07, 2d
```

---

## 5. Summary of Recommended Immediate Actions
1. **Expand `frontend/src/app/settings/page.tsx`**: Add tabs for **Constraint Weights**, **Notifications & Webhooks**, **Exam Rules**, and **Branding/Theme**.
2. **Expose Settings Backend Endpoints**: Add `/api/v1/configure/settings` GET and POST endpoints in FastAPI to persist system configuration parameters in PostgreSQL.
3. **Connect Soft Constraint Weights to CP-SAT Solver**: Pass dynamic weights from DB into `backend/solver/constraints.py`.
