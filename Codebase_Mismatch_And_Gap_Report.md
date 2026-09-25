# 🔍 VFSTR ACSE Timetable Scheduler: Codebase Mismatch & Discrepancy Report
> **Document Type:** Institutional Forensic Gap Analysis & Mathematical Discrepancy Audit  
> **Source Documents Analyzed:**  
> 1. `VFSTR_Timetable_Master_Pattern_Report.md` (45+ Master Patterns, 11 Cadres, 26 Joint Cohorts, 39 Venues)  
> 2. `VFSTR_Timetable_Advanced_Patterns_And_Temporal_Rules_Report.md` (Executive Exclusions, Lab Start Invariants, Diurnal Shift)  
> 3. `VFSTR_Timetable_Complete_Micro_Patterns_And_Venue_Audit.md` (Tutorial Decoupling, Campus Zoning, Counselling, Empty Hours)  
> **Audited Codebase Targets:** `backend/solver/constraints.py`, `backend/solver/csat_solver.py`, `backend/parser/excel_parser.py`, `backend/app/models/`, `backend/solver/conflict_checker.py`  
> **Audit Date:** September 2026  

---

## Executive Summary & Discrepancy Heatmap

A rigorous, line-by-line comparative audit was conducted between the **empirical realities** discovered across the 23 official workbook sheets and the **current implementation** in the codebase. 

While the codebase implements the standard constraints defined in the original `README.md` (HC-01 to HC-10), **15 critical structural mismatches, mathematical defects, and institutional blindspots** were identified. If left uncorrected, these gaps will cause the solver to produce schedules that are **either mathematically infeasible or institutionally unacceptable** to university leadership.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              Codebase Discrepancy Heatmap                              │
├─────┬───────────────────────────────────────────┬──────────────┬───────────────────────┤
│ Ref │ Discrepancy Domain                        │ Severity     │ System Impact         │
├─────┼───────────────────────────────────────────┼──────────────┼───────────────────────┤
│ G01 │ Multi-Tiered Faculty Cadres (11 vs 3)     │ 🔴 CRITICAL  │ Overload / Workload   │
│ G02 │ Executive / Dean Morning Exclusion (≥P3)  │ 🔴 CRITICAL  │ Institutional Veto    │
│ G03 │ Combined Cohort Synchronisation (26 pairs)│ 🔴 FATAL     │ Solver Infeasibility  │
│ G04 │ Section Daily Teaching Cap Bug (≤5 h/day) │ 🔴 FATAL     │ 3rd/4th Yr Infeasible │
│ G05 │ Lab Starting Period Invariants & Lunch Bug│ 🟠 HIGH      │ Break/Lunch Violations│
│ G06 │ Tutorial vs Lab Venue Exclusion Bug       │ 🟠 HIGH      │ Banned from Comp Labs │
│ G07 │ Excel Date Parsing Range Corruption Bug   │ 🟠 HIGH      │ Data Ingestion Crash  │
│ G08 │ Monday Room Table Column Shift (+1 col)   │ 🟠 HIGH      │ Misaligned Periods    │
│ G09 │ Campus Block Zero-Transit & Lunch Decouple│ 🟡 MEDIUM    │ Inter-Block Sprints   │
│ G10 │ Wednesday Period 5 Counselling Anchor     │ 🟡 MEDIUM    │ Mentor Double-Booking │
│ G11 │ Mid-Week Library Placement Invariant      │ 🟡 MEDIUM    │ Pedagogical Violation │
│ G12 │ Diurnal Pedagogical Inversion in Solver   │ 🟡 MEDIUM    │ Inverted Daily Rhythm │
│ G13 │ Student Empty Hours Swiss-Cheese Gaps    │ 🟡 MEDIUM    │ Fragmented Schedules  │
│ G14 │ Multi-Faculty Lab TA Integration Gap      │ 🟡 MEDIUM    │ Staffing Imbalance    │
│ G15 │ Monday Zero-Classes Anomaly Handling      │ 🟢 LOW       │ Incomplete Ingestion  │
└─────┴───────────────────────────────────────────┴──────────────┴───────────────────────┘
```

---

## Detailed Forensic Gap Analysis

---

### GAP 01: Multi-Tiered Faculty Cadres & Administrative Relief vs Codebase's 3 Hardcoded Ranks
* **Severity:** 🔴 **CRITICAL** (Institutional Policy Breach)
* **Empirical Reality (`Master Pattern Report §1.1 – §1.3`)**:
  - Faculty workload at VFSTR is partitioned across **11 distinct academic and administrative cadres**:
    1. *Dean & Top Leadership*: 4–6 h/wk
    2. *Special Cadre (ERA)*: 6–8 h/wk
    3. *Head of Department (HoD)*: 8–10 h/wk
    4. *Academic Lead / Special Cadre (CAP)*: 12–14 h/wk
    5. *Associate Professor*: 12–14 h/wk
    6. *Asst. Prof. Senior Level (Admin Duties)*: 14–16 h/wk
    7. *Asst. Prof. Senior Level (Regular)*: 16–18 h/wk
    8. *Assistant Professor (Regular)*: 16–18 h/wk
    9. *Asst. Prof. (Contract)*: 16–18 h/wk (actual average: 18.5h, pushed up to 26h)
    10. *Teaching Associate*: 16–18 h/wk (actual average: 18.8h, max: 22h)
    11. *Teaching Assistant / Programmer*: 18–20 h/wk
  - Prescribed workload is governed by administrative relief formulation:
    $$W_{\text{prescribed}} = W_{\text{base}} - R_{\text{admin}}$$
    Where $R_{\text{admin}}$ is 12h for Deans, 8h for HoDs, 4h for Academic Leads, and 2h for BoS chairs.
* **Codebase Implementation**:
  - `backend/solver/constraints.py` lines 27–32:
    ```python
    FACULTY_RANK_MAX_HOURS: Dict[str, int] = {
        "Professor": 12,
        "Associate Professor": 14,
        "Assistant Professor": 16,
        "Default": 16,
    }
    ```
  - `backend/app/models/faculty.py` lines 12–13:
    ```python
    designation = Column(String(50), default="Assistant Professor", nullable=False)
    max_hours_per_week = Column(Integer, default=16, nullable=False)
    ```
* **Specific Discrepancy & Impact**:
  1. The codebase only recognizes 3 generic designations (`Professor`, `Associate Professor`, `Assistant Professor`).
  2. It has **no concept of administrative relief credits** ($R_{\text{admin}}$). A Dean who is an Assistant Professor or Associate Professor by base rank would be assigned 14–16 hours by the solver instead of their 4–6 hour institutional cap!
  3. HoDs (prescribed 8–10h) are treated as regular faculty (14–16h).
  4. Contract faculty and Teaching Associates (who carry the heaviest load, up to 26h) have no representation or customized threshold.

---

### GAP 02: Executive & Leadership Morning Exclusion (≥ Period 3) vs Zero Solver Domain Pruning
* **Severity:** 🔴 **CRITICAL** (Administrative Veto)
* **Empirical Reality (`Advanced Patterns Report §1.1 – §1.3`)**:
  - Deans, HoDs, Academic Leads, and Senior Professors have **0.0% of their teaching in Period 1 and Period 2 (08:15 – 09:55 AM)** across all 44 sections in Version 5.
  - Examples:
    - *Dr. D. Venkatesulu (Dean R&D)*: Only teaches Periods 3 and 4. Zero P1-P2.
    - *Dr. M. Nirupama Bhat (HoD - CS/DS)*: Teaches exclusively in Period 4. Zero P1-P2.
    - *Dr. B. Jyostna Devi (HoD - AIML)*: Only teaches Periods 3 and 4. Zero P1-P2.
    - *Dr. Eva Patel (Academic Lead)*: Teaches exclusively in Period 4. Zero P1-P2.
    - *Prof. P. L. N. Varma (Senior Prof)*: Only teaches Periods 3 and 4. Zero P1-P2.
  - Institutional Reason: University executive briefings, deanery syncs, HoD meetings, and discipline rounds occur between 08:15 and 10:00 AM.
* **Codebase Implementation**:
  - `backend/solver/csat_solver.py` lines 187–238:
    - Pruning logic checks Saturday labs, Minors/Honors, 4th Year SL/EL, and 2nd Year P7-P8.
    - **There is ZERO domain pruning or constraint for faculty designation, rank, or administrative role in Periods 1 and 2!**
* **Specific Discrepancy & Impact**:
  - The CP-SAT solver will freely assign the Dean of R&D or an HoD to teach Period 1 at 08:15 AM.
  - Any timetable produced with a Dean or HoD in Period 1 will be **instantly rejected** by university executive leadership during review.

---

### GAP 03: Combined Cohort Entanglement vs Solver's Room Clash Infeasibility
* **Severity:** 🔴 **FATAL** (Mathematical Infeasibility in CP-SAT)
* **Empirical Reality (`Master Pattern Report §4.1 – §4.3`)**:
  - The department mandates **26 explicit cross-branch combined classes** where two or three separate section cohorts are taught together in the same room by the same faculty at the exact same time:
    - *Example 1*: `II CSBS` + `II DS-A` combined in `NB607` for *Discrete Mathematical Structures*.
    - *Example 2*: `III AIML-A` + `III AIML-B` combined in `AFTF-12` for *AI Elective*.
    - *Example 3*: Triple-section merger: `II CS-A` + `II CS-B` + `II CS-C` combined for Open Elective.
* **Codebase Implementation**:
  - `backend/solver/csat_solver.py` lines 240–245:
    ```python
    # HC-01: Room Conflict (At most 1 class per room per slot)
    for (r_id, t_id), r_vars in vars_by_room_slot.items():
        if len(r_vars) > 1:
            model.AddAtMostOne(r_vars)
    ```
  - `vars_by_room_slot[(r_id, t_id)]` collects decision variables for **all sections** requesting room `r_id` at slot `t_id`.
* **Specific Discrepancy & Impact**:
  - `model.AddAtMostOne(r_vars)` strictly forces that **at most ONE section can occupy a room in any given period**.
  - If the solver is instructed to schedule a combined class for Section A and Section B in Room 607:
    - Setting $x_{A, \text{DMS}, 607, t} = 1$ and $x_{B, \text{DMS}, 607, t} = 1$ causes $1 + 1 = 2 \le 1$, which is **IMPOSSIBLE**!
  - `HC-01` makes the solver return `INFEASIBLE`.
  - While `conflict_checker.py` lines 225–236 includes a heuristic to tolerate joint sections during analysis, **the CP-SAT optimizer itself cannot generate them** without crashing or timing out on infeasibility!

---

### GAP 04: The Fatal Section Daily Teaching Cap Bug (`≤ 5` h/day)
* **Severity:** 🔴 **FATAL** (Prevents Solving 3rd and 4th Year Timetables)
* **Empirical Reality (`Master Pattern Report §5.1` & `AGENTS.md`)**:
  - Section teaching quotas per week:
    - **2nd Year**: exactly **36 teaching slots/week** ($36 / 6 = 6.0$ classes/day).
    - **3rd Year**: exactly **45 teaching slots/week** ($45 / 6 = 7.5$ classes/day; almost every day has 7 or 8 classes!).
    - **4th Year**: exactly **39 teaching slots/week** ($39 / 6 = 6.5$ classes/day; 6 to 7 classes/day).
* **Codebase Implementation**:
  - `backend/solver/csat_solver.py` lines 258–262:
    ```python
    # Section daily teaching cap (max 5 teaching hours per day, excluding SL/EL & Library)
    for (s_id, day), sec_daily_teaching_vars in vars_by_sec_day_teaching.items():
        if sec_daily_teaching_vars:
            model.Add(sum(sec_daily_teaching_vars) <= 5)
    ```
* **Specific Discrepancy & Impact**:
  - `csat_solver.py` hardcodes a maximum cap of **$\le 5$ teaching hours per day** for EVERY section across all academic years!
  - Across a 6-day week (MON–SAT), the maximum number of teaching slots possible under this constraint is:
    $$\text{Max Slots} = 5 \times 6 = 30 \text{ slots/week}$$
  - A 3rd Year section requiring **45 teaching slots** will demand $\sum \text{vars} == 45$. But the daily constraint restricts $\sum \text{vars} \le 30$.
  - Result: **The solver is mathematically incapable of solving ANY 3rd Year or 4th Year timetable.** It will immediately declare the model `INFEASIBLE`!

---

### GAP 05: Laboratory Starting Period Invariants & The 3-Hour Lunch Boundary Bug
* **Severity:** 🟠 **HIGH** (Schedule Correctness Defect)
* **Empirical Reality (`Advanced Patterns Report §2.1 – §2.3`)**:
  - Labs can **ONLY start at Period 1, Period 3, Period 4, Period 6, or Period 7**.
  - Labs **NEVER start at Period 2, Period 5, or Period 8** (0 instances out of 681 active lab sessions):
    - *Period 2 start*: runs into Morning Break (09:55–10:10).
    - *Period 5 start*: runs into Lunch Break (12:40–13:40).
    - *Period 8 start*: day ends (only 1 hour remaining).
* **Codebase Implementation**:
  - `backend/solver/csat_solver.py` lines 229–231 & 300–324:
    - Variables are created for all periods $t \in \{1..8\}$.
    - Start variables are indexed for $p \in \{1, 3, 4, 6, 7\}$.
    - Implication chaining enforces consecutiveness:
      ```python
      if effective_c_slots >= 2:
          model.Add(v2 == 1).OnlyEnforceIf(v1)
      if effective_c_slots >= 3:
          t3_id = f"{day}_{p1 + 2}"
          v3 = x.get((s_id, sub_id, r_id, t3_id))
          if v3 is not None:
              model.Add(v3 == 1).OnlyEnforceIf(v1)
      ```
* **Specific Discrepancy & Impact**:
  1. **Domain Pruning Omission**: While start variables are collected for $\{1, 3, 4, 6, 7\}$, the solver does NOT prune individual lab decision variables for $p \in \{2, 5, 8\}$ upfront.
  2. **The 3-Hour Lunch Boundary Bug**:
     - If a 3-hour lab starts at **Period 4** ($p_1 = 4$):
       - $p_1 = 4$ (11:00 – 11:50 AM)
       - $p_2 = 5$ (11:50 AM – 12:40 PM)
       - $p_3 = p_1 + 2 = 6$ (13:40 – 14:30 PM)
     - Period 5 ends at 12:40 PM. Lunch is 12:40 to 13:40 PM. Period 6 begins at 13:40 PM.
     - The solver chains $v(P4) \rightarrow v(P5) \rightarrow v(P6)$, scheduling a single lab that is **split in half across the 60-minute lunch break**!
     - University regulations strictly forbid split lab experiments across lunch. A 3-hour lab can only start at Period 3 (spanning P3, P4, P5 before lunch) or Period 6 (spanning P6, P7, P8 after lunch).

---

### GAP 06: Tutorial vs Lab Decoupling & Erroneous Room Pool Exclusion
* **Severity:** 🟠 **HIGH** (Resource Allocation Error)
* **Empirical Reality (`Micro Patterns Report §2.1 – §2.2`)**:
  - Tutorials are **1-hour single sessions** (unlike 2–3 hour continuous labs).
  - Tutorials have a **dual-venue personality**:
    - *Theoretical/Math Tutorials* (DMS, MFCS, P&S): Held in regular classrooms (`NB607`, `NB614`).
    - *Programming Tutorials* (DS, OOP, DBMS): Held in **Computer Labs (`L`)** (`NB601`, `NB611`, `NB606`, `NB612`) so students have terminals to test code snippets with TA guidance.
  - Tutorials exhibit a **Bookend Distribution**: 70.2% occur at **Period 1 (35.7%)** and **Period 6 (34.5%)**.
* **Codebase Implementation**:
  - `backend/solver/csat_solver.py` lines 157–162:
    ```python
    elif is_lab:
        room_pool = [r for r in rooms if r.get("room_type") in ("lab", "computer_lab", "gpu_lab")] or rooms
    elif sub_type in ("L", "T"):
        room_pool = [r for r in rooms if r.get("room_type") not in ("lab", "computer_lab", "gpu_lab")] or rooms
    ```
* **Specific Discrepancy & Impact**:
  1. `csat_solver.py` **strictly bans tutorials from being held in computer labs**!
     (`room_type not in ("lab", "computer_lab", "gpu_lab")`).
  2. This forces programming tutorials into standard classrooms without computers, violating pedagogical practice.
  3. It artificially bloats classroom demand during morning periods while leaving computer labs sitting empty.
  4. The solver has zero preference for placing tutorials at the P1/P6 bookends.

---

### GAP 07: Excel Date Parsing Corruption (Unrecovered Datetime Objects)
* **Severity:** 🟠 **HIGH** (Data Pipeline Vulnerability)
* **Empirical Reality (`Master Pattern Report §1.1`)**:
  - In `Section wise Faculty Allotment for 26 - 27 I Semester 01.09.2026 (2).xlsx` (specifically sheet `Faculty Allocation`), workload ranges like `4-6`, `8-10`, `12-14`, and `14-16` were corrupted by Excel's automated date conversion into `datetime.datetime` objects:
    - `"4-6"` $\rightarrow$ `datetime(2026, 4, 6)`
    - `"8-10"` $\rightarrow$ `datetime(2026, 8, 10)`
    - `"12-14"` $\rightarrow$ `datetime(2026, 12, 14)`
* **Codebase Implementation**:
  - `backend/parser/excel_parser.py`:
    - Searches for string patterns and uses `re.split` and string conversions.
    - Zero `datetime` detection or handling.
* **Specific Discrepancy & Impact**:
  - When `openpyxl` with `data_only=True` loads these cells, it returns Python `datetime.datetime` objects.
  - Calling `.strip()`, `.upper()`, or converting to integers without recovering `.day` and `.month` results in `AttributeError`, unhandled exceptions, or garbage numbers (e.g., year 2026 treated as workload hours!).

---

### GAP 08: Monday Room Table Column Shift (+1 Column Offset)
* **Severity:** 🟠 **HIGH** (Parser Data Misalignment)
* **Empirical Reality (`Master Pattern Report §6.3`)**:
  - In `ROOMS TIME TABLE.xlsx`, the sheet `MONDAY` contains an extra Column 3 labeled `LAB/ROOM`:
    - `Col 1`: FLOOR
    - `Col 2`: ROOM NO.
    - `Col 3`: LAB/ROOM
    - `Col 4`: Period 1 (08:15–09:05)
    - `Col 5`: Period 2 (09:05–09:55)
  - Sheets `TUESDAY` through `SATURDAY` do **NOT** have Column 3:
    - `Col 1`: FLOOR
    - `Col 2`: ROOM NO.
    - `Col 3`: Period 1 (08:15–09:05)
    - `Col 4`: Period 2 (09:05–09:55)
* **Codebase Implementation**:
  - `backend/parser/excel_parser.py` lines 95–99:
    ```python
    COL_PERIOD_MAP = {
        2: 1, 3: 2,
        5: 3, 6: 4, 7: 5,
        9: 6, 10: 7, 11: 8
    }
    ```
* **Specific Discrepancy & Impact**:
  - `COL_PERIOD_MAP` is statically hardcoded!
  - Parsing `ROOMS TIME TABLE.xlsx` with this fixed mapping causes an **off-by-one period error on Monday**:
    - Column 3 (`LAB/ROOM` text) is parsed as Period 2!
    - Period 1 in Column 4 is skipped!
    - Every subsequent period on Monday is shifted by 1 hour.

---

### GAP 09: Campus Block Zero-Transit & Lunch Decoupling Invariants
* **Severity:** 🟡 **MEDIUM** (Logistics & Student Experience)
* **Empirical Reality (`Micro Patterns Report §3.1`)**:
  - The campus is split between **New Block (NB)** and **Applied Facilities (AF)**.
  - **72.2% of all student section-days have ZERO inter-block transit** (students stay in NB or AF for the entire day).
  - When inter-block transit occurs (27.8%), it is **strictly decoupled by Lunch**:
    - *Morning*: New Block $\rightarrow$ *Lunch (12:40–13:40)* $\rightarrow$ *Afternoon*: Applied Facilities.
  - Students are **never forced to sprint between New Block and Applied Facilities during a 10-minute break**.
* **Codebase Implementation**:
  - `backend/solver/csat_solver.py` lines 403–407:
    ```python
    # SC-09: Campus Building Block Locality
    r_blk = str(r_meta.get("block") or "").upper()
    if "U-BLOCK" in r_blk or "U_BLOCK" in r_blk:
        cost -= 5
    ```
  - `backend/solver/constraints.py` lines 189–235 contains an audit function `calculate_block_transit_score()`, but it is **only run post-hoc**, not embedded in the solver!
* **Specific Discrepancy & Impact**:
  - In `csat_solver.py`, block locality is reduced to a flat 5-point bonus for U-Block rooms.
  - The solver does not track consecutive room transitions between $t$ and $t+1$.
  - It can place Section II AIML-A in `NB607` at Period 4, and in `AFTF-12` at Period 5, forcing 70 students to sprint between buildings during class changeover.

---

### GAP 10: Wednesday Period 5 Counselling Anchor
* **Severity:** 🟡 **MEDIUM** (Pastoral Care & Mentoring Disruption)
* **Empirical Reality (`Micro Patterns Report §5.1`)**:
  - **Wednesday Period 5 (11:50 AM – 12:40 PM)** is universally anchored across all departments and cohorts for Student Counselling & Mentoring.
  - Faculty members act as proctors/mentors to their assigned student batches.
* **Codebase Implementation**:
  - Grepping the entire backend repository reveals **zero references** to `counselling` or `mentoring`.
* **Specific Discrepancy & Impact**:
  - The solver treats Wednesday Period 5 as an open teaching period.
  - It assigns regular lectures during Wednesday P5, preventing faculty from conducting mandatory student counseling.

---

### GAP 11: Mid-Week Library Placement & Quota Invariants
* **Severity:** 🟡 **MEDIUM** (Curricular Quota Violation)
* **Empirical Reality (`Master Pattern Report §5.1` & `Micro Patterns Report §4.1`)**:
  - **2nd Year**: Exactly **1 Library slot/week**, strictly placed mid-week (Wednesday absorbs 39.3%) and mid-day (89.3% in Periods 3, 4, or 5).
  - **3rd and 4th Year**: Exactly **0 Library slots/week**.
* **Codebase Implementation**:
  - `backend/solver/constraints.py` lines 267–298 provides `validate_library_allocation()`, but it is only a validation method.
  - In `csat_solver.py`, library slots are handled as generic self-directed subjects without strict day/period targeting.
* **Specific Discrepancy & Impact**:
  - The solver can place 2nd-year library slots at Period 1 or Period 8 on Saturday, defeating the pedagogical purpose of a mid-week cognitive rest period.

---

### GAP 12: Diurnal Pedagogical Inversion in Solver Objective Function
* **Severity:** 🟡 **MEDIUM** (Pedagogical Quality Degradation)
* **Empirical Reality (`Advanced Patterns Report §4.1`)**:
  - **Morning Peak (P3–P5: 10:10 – 12:40)**: **75.3% of all slots are Theory Lectures** (high-focus engineering content).
  - **Afternoon (P6–P8: 13:40 – 16:05)**: Theory lectures collapse to only **26.3%**; **73.7% are Labs, Tutorials, and CRT** (active learning to counteract post-lunch fatigue).
  - **Early Morning (P1–P2: 08:15 – 09:55)**: 52.9% are hands-on labs, tutorials, or self-learning.
* **Codebase Implementation**:
  - `backend/solver/csat_solver.py` lines 388–394:
    ```python
    # For non-lab (theory/tutorial):
    day_order = ["MON", "TUE", "WED", "THU", "FRI", "SAT"]
    day_idx = day_order.index(t_day) if t_day in day_order else 3
    preferred_day_idx = (sec_idx * 2) % len(day_order)
    day_cost = abs(day_idx - preferred_day_idx) * 3
    cost = p_num * 8 + day_cost
    ```
* **Specific Discrepancy & Impact**:
  - Notice that `cost = p_num * 8 + day_cost`.
  - Because $p_{\text{num}}$ has a positive multiplier ($+8$), **Period 1 and Period 2 have the LOWEST cost** ($8$ and $16$), while Period 4 and Period 5 have HIGH costs ($32$ and $40$).
  - The solver's objective function **actively encourages theory lectures to fill Period 1 and Period 2 FIRST**!
  - This is the exact **inverse** of institutional practice, where P1-P2 are reserved for active sessions and leadership exclusions, while P3-P5 host the core lecture peak!

---

### GAP 13: Student Empty Hours Fragmentation (Swiss-Cheese Timetables)
* **Severity:** 🟡 **MEDIUM** (Student Satisfaction)
* **Empirical Reality (`Micro Patterns Report §4.1 – §4.2`)**:
  - Student empty periods are concentrated at **Period 8 (265 empty section-slots)** as an End-of-Day Quiet Hour, and **Period 2 (205 empty slots)** as a deliberate morning gap.
  - Middle periods (P3, P4, P5, P6) are dense: only 0.8% to 5.5% are empty.
* **Codebase Implementation**:
  - `csat_solver.py` has no constraint or penalty for idle windows in student section schedules.
* **Specific Discrepancy & Impact**:
  - Students can be assigned classes at P1, left idle at P3 and P4, and assigned again at P5 and P7, creating fragmented, Swiss-cheese schedules.

---

### GAP 14: Multi-Faculty Laboratory Staffing & Teaching Assistant Integration
* **Severity:** 🟡 **MEDIUM** (Operational Staffing Deficit)
* **Empirical Reality (`Master Pattern Report §2.5`)**:
  - 60 laboratory courses mandate **2 to 3 co-instructors** (1 Professor/Lead + 1 Asst Prof + 1 TA) to maintain a $\le 25:1$ student-to-teacher ratio for 60–72 students.
  - There are **59 Teaching Assistants** cataloged in the `Teaching Assistants` sheet.
* **Codebase Implementation**:
  - `SectionSubject` model supports `lab_co_faculty_ids` (JSON), and `csat_solver.py` reads `co_faculty`.
  - However, the ingestion parser and seed scripts do not parse the `Teaching Assistants` sheet from the allotment workbook, leaving the co-faculty pools incomplete.
* **Specific Discrepancy & Impact**:
  - TAs are not scheduled in the solver, resulting in lab sessions appearing under-staffed with only 1 primary instructor.

---

### GAP 15: Monday Zero-Classes Anomaly in Rooms Timetable
* **Severity:** 🟢 **LOW** (Baseline Data Ingestion Quirk)
* **Empirical Reality (`Master Pattern Report §6.3`)**:
  - In `ROOMS TIME TABLE.xlsx`, **Year 2 sections have 0 classes scheduled on Monday**.
  - This was an omission in the manual drafting of that spreadsheet.
* **Codebase Implementation**:
  - If a user uploads `ROOMS TIME TABLE.xlsx` expecting full 6-day coverage, the parser ingests it without warning, leaving Year 2 students with a 0-class Monday.
* **Specific Discrepancy & Impact**:
  - Lack of heuristic anomaly detection in the import wizard to alert administrators to missing day schedules.

---

## Summary Matrix: Empirical Reality vs Active Codebase

| Feature / Domain Pattern | Empirical Reality (from 3 Reports) | Codebase Status | Architectural Remediation Required |
|---|---|---|---|
| **Faculty Cadres** | 11 cadres, administrative relief credits ($W_{\text{base}} - R_{\text{admin}}$), contract overload up to 26h. | 3 generic ranks, hardcoded max hours (12, 14, 16). | Add `cadre`, `admin_role`, `relief_hours` to `Faculty` model & constraints. |
| **Dean Morning Exclusion** | 0.0% P1-P2 teaching for Deans, HoDs, Leads, Senior Profs ($\ge P3$). | Unconstrained; Deans can be assigned P1-P2. | Add domain pruning in `csat_solver.py` for leadership cadres. |
| **Combined Cohorts** | 26 explicit multi-section merged classes in same room/slot. | `HC-01` `AddAtMostOne` enforces strictly 1 section/room (causes Infeasibility). | Implement joint cohort bundling variables in CP-SAT solver. |
| **Section Daily Cap** | 2nd Yr = 6/day, 3rd Yr = 7.5/day (up to 8), 4th Yr = 6.5/day. | Hardcoded `sum(daily_vars) <= 5` for ALL sections (Fatal bug). | Parameterize daily cap by year: 2nd Yr=6, 3rd Yr=8, 4th Yr=7. |
| **Lab Start Invariants** | Start only at $\{1, 3, 4, 6, 7\}$, never 2, 5, 8. 3h labs cannot start at P4. | Start vars filtered, but domain not pruned; 3h lab at P4 crosses lunch. | Prune P2, P5, P8; forbid 3h lab starting at P4. |
| **Tutorial Decoupling** | 1h duration, dual-venue (Math=Classroom, Code=Lab), P1/P6 bookends. | Solver bans tutorials from labs; lumped under theory cost. | Allow labs for programming tutorials; add P1/P6 preference. |
| **Date Parsing Bug** | Ranges (`4-6`, `8-10`) converted to `datetime` by Excel. | Unhandled; parser crashes or corrupts hours. | Add datetime-to-range recovery function in `excel_parser.py`. |
| **Monday Column Shift** | Sheet MONDAY has extra col 3 (`LAB/ROOM`), shifting periods by +1. | Hardcoded `COL_PERIOD_MAP` causes off-by-one on Monday. | Dynamic header detection matching time strings across sheets. |
| **Campus Block Locality** | 72.2% zero-transit; transitions decoupled by lunch. | Naive flat `-5` U-Block bonus; no transition tracking. | Add consecutive period block transition penalty in CP-SAT objective. |
| **Wednesday P5 Counselling**| Universally locked mentor slot across cohorts. | Completely missing from codebase. | Add blocked slot constraint for mentors on Wednesday P5. |
| **Mid-Week Library** | 2nd Yr = 1h mid-week P3-P5; 3rd/4th Yr = 0h. | Post-hoc validation only; solver treats as generic subject. | Add hard quota: 1h for 2nd Yr (P3-P5), 0h for 3rd/4th Yr. |
| **Diurnal Shift** | Theory peak P3-P5 (75.3%); Active peak P6-P8 (73.7%). | Cost `p_num * 8` pushes theory to P1-P2 (Inverted). | Invert objective: P3-P5 bonus for theory, P6-P8 bonus for active. |
| **Student Idle Gaps** | Empty slots concentrated at P8 quiet hour & P2 gap. | No compactness constraint; creates Swiss-cheese gaps. | Add student schedule compactness penalty in objective. |
| **Multi-Faculty TAs** | 60 labs require 2–3 co-instructors; 59 TAs available. | Model supports co-faculty, but TAs sheet not ingested. | Ingest TAs sheet and map onto co-faculty pools. |
| **Monday Anomaly** | 0 Year 2 classes on Monday in rooms timetable. | Silently ingested without warning. | Add preflight sanity checks in `excel_parser.py`. |
