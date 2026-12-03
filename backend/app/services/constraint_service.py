import json
from typing import List, Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete
from fastapi import HTTPException, status
from backend.solver.custom_rules import parse_custom_rule
from app.services.constraint_context_service import NON_RELAXABLE_HARD_CONSTRAINT_CODES

from app.models.constraint_definition import ConstraintDefinition
from app.schemas.constraint import (
    ConstraintCreate, ConstraintUpdate, ConstraintLockToggle, ConstraintResponse, ConstraintSummaryStats
)

# ---------------------------------------------------------------------------
# Baseline 64 Rules Seed Definition
# ---------------------------------------------------------------------------
BASELINE_CONSTRAINTS: List[Dict[str, Any]] = [
    # --- Hard Constraints (HC-01 to HC-15) ---
    {
        "code": "HC-01",
        "name": "Room Exclusivity",
        "type": "HARD",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Physical rooms cannot be double-booked for different sections at the same time period.",
        "parameters": {"allow_combined_cohorts": True}
    },
    {
        "code": "HC-02",
        "name": "Faculty Exclusivity",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "No faculty member can be assigned to teach two different sections in the same period.",
        "parameters": {"normalize_name_keys": True}
    },
    {
        "code": "HC-03",
        "name": "Student Section Exclusivity",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "A student section cannot have more than one class scheduled in the same period.",
        "parameters": {}
    },
    {
        "code": "HC-04",
        "name": "Subject Frequency & Quotas",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Weekly contact hour requirements for every course in a section must be met exactly.",
        "parameters": {}
    },
    {
        "code": "HC-05",
        "name": "Venue Capacity Fit",
        "type": "HARD",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Assigned room seating capacity must meet or exceed section enrollment.",
        "parameters": {"margin_seats": 0}
    },
    {
        "code": "HC-06",
        "name": "Venue Type Match",
        "type": "HARD",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Practical labs must be assigned to Computer/GPU Labs; Theory lectures to Classrooms.",
        "parameters": {"allowed_lab_types": ["computer_lab", "gpu_lab", "project_lab"]}
    },
    {
        "code": "HC-07",
        "name": "Break & Lunch Protection",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Slots at 09:55-10:10 AM (Morning Break) and 12:40-13:40 PM (Lunch) are hard-blocked.",
        "parameters": {"morning_break": "09:55-10:10", "lunch_break": "12:40-13:40"}
    },
    {
        "code": "HC-08",
        "name": "Lab Consecutiveness & Lunch Guard",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Labs must be continuous. 3h labs start ONLY at P3 or P6 (never P4 crossing lunch).",
        "parameters": {"valid_3h_starts": [3, 6], "valid_2h_starts": [1, 3, 4, 6, 7]}
    },
    {
        "code": "HC-09",
        "name": "Minors & Honors Protection",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Global Minors/Honors slots are locked to Wednesday P7-P8 and Thursday P7-P8.",
        "parameters": {"primary_slot": {"day": "WED", "periods": [7, 8]}, "secondary_slot": {"day": "THU", "periods": [7, 8]}}
    },
    {
        "code": "HC-10",
        "name": "4th Year SL/EL Protection",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Year-4 SL/EL uses P1-P2 MON-SAT; other senior blank-morning cohorts retain the recorded HC-10 window.",
        "parameters": {"weekday_periods": [1, 2], "saturday_periods": [6, 7, 8]}
    },
    {
        "code": "HC-11",
        "name": "Leadership Morning Exclusion",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Deans, HoDs, Academic Leads, and Senior Professors have 0% teaching in P1-P2.",
        "parameters": {"excluded_periods": [1, 2], "roles": ["DEAN", "HOD", "ACADEMIC LEAD", "SENIOR PROF"]}
    },
    {
        "code": "HC-12",
        "name": "Section Weekly Quotas",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Year 2: 36 teaching slots/wk. Year 3: 45 slots/wk. Year 4: 39 slots/wk.",
        "parameters": {"year_2_quota": 36, "year_3_quota": 45, "year_4_quota": 39}
    },
    {
        "code": "HC-13",
        "name": "Combined Cohort Bundling",
        "type": "HARD",
        "category": "COMBINED_COHORT",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "The 26 official cross-branch combined classes must be scheduled simultaneously.",
        "parameters": {"total_directives": 26}
    },
    {
        "code": "HC-14",
        "name": "Mid-Week Library Placement",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "2nd Year sections receive exactly 1 Library slot/wk (Wednesday mid-day). 3rd/4th Yr: 0.",
        "parameters": {"year_2_slots": 1, "preferred_periods": [3, 4, 5]}
    },
    {
        "code": "HC-15",
        "name": "Wednesday P5 Counselling Lock",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Wednesday Period 5 (11:50-12:40 PM) is universally locked for Student Counselling.",
        "parameters": {"day": "WED", "period": 5}
    },

    # --- Soft Constraints (SC-01 to SC-12) ---
    {
        "code": "SC-01",
        "name": "Faculty Workload Equity",
        "type": "SOFT",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 50,
        "weight": 50,
        "is_active": True,
        "is_locked": False,
        "description": "Keep faculty weekly hours strictly within rank caps (Prof: 12h, Assoc: 14h, Asst: 16h, Contract: 26h).",
        "parameters": {"prof_max": 12, "assoc_max": 14, "asst_max": 16, "contract_max": 26}
    },
    {
        "code": "SC-02",
        "name": "Daily Faculty Fatigue",
        "type": "SOFT",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 30,
        "weight": 30,
        "is_active": True,
        "is_locked": False,
        "description": "Max 4-5 classes per day per teacher. Max 4 consecutive periods without break.",
        "parameters": {"max_daily_classes": 5, "max_consecutive_periods": 4}
    },
    {
        "code": "SC-03",
        "name": "Faculty Subject Preference (advisory)",
        "type": "SOFT",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 0,
        "weight": 0,
        "is_active": False,
        "is_locked": False,
        "description": "Not evaluated by the current solver. Saved preferences and competency ratings are advisory until approved ranking and qualification semantics are configured.",
        "parameters": {}
    },
    {
        "code": "SC-04",
        "name": "Theory Day Spreading (Shannon Entropy)",
        "type": "SOFT",
        "category": "TEMPORAL_LOCK",
        "default_weight": 20,
        "weight": 20,
        "is_active": True,
        "is_locked": False,
        "description": "Spread recurring lectures across alternating days (Mon-Wed-Fri). Target Shannon Entropy >= 0.75.",
        "parameters": {"min_entropy": 0.75}
    },
    {
        "code": "SC-05",
        "name": "Room Capacity Matching",
        "type": "SOFT",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 15,
        "weight": 15,
        "is_active": True,
        "is_locked": False,
        "description": "Penalize allocating large auditoriums (>100) to small sections (<40).",
        "parameters": {}
    },
    {
        "code": "SC-06",
        "name": "GPU Lab Suitability",
        "type": "SOFT",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 35,
        "weight": 35,
        "is_active": True,
        "is_locked": False,
        "description": "Route DL, CV, MLOps, and GenAI courses specifically to GPU Labs (AFTF-12..14).",
        "parameters": {"gpu_labs": ["AFTF-12", "AFTF-13", "AFTF-14"]}
    },
    {
        "code": "SC-07",
        "name": "Campus Block Locality",
        "type": "SOFT",
        "category": "BUILDING_TRANSIT",
        "default_weight": 40,
        "weight": 40,
        "is_active": True,
        "is_locked": False,
        "description": "Minimize inter-block 10-minute sprints between New Block (NB) and Applied Facilities (AF).",
        "parameters": {"zero_transit_target_pct": 70.0}
    },
    {
        "code": "SC-08",
        "name": "Anti-Homogenization",
        "type": "SOFT",
        "category": "TEMPORAL_LOCK",
        "default_weight": 30,
        "weight": 30,
        "is_active": True,
        "is_locked": False,
        "description": "Rotate lab start periods across sections to prevent venue congestion.",
        "parameters": {}
    },
    {
        "code": "SC-09",
        "name": "Diurnal Shift Alignment",
        "type": "SOFT",
        "category": "TEMPORAL_LOCK",
        "default_weight": 25,
        "weight": 25,
        "is_active": True,
        "is_locked": False,
        "description": "Schedule theory lectures in P3-P5 (~75% target); active sessions in P6-P8 (~73% target).",
        "parameters": {"morning_theory_target_pct": 75.0, "afternoon_active_target_pct": 73.0}
    },
    {
        "code": "SC-10",
        "name": "Tutorial Bookend Preference",
        "type": "SOFT",
        "category": "TEMPORAL_LOCK",
        "default_weight": 15,
        "weight": 15,
        "is_active": True,
        "is_locked": False,
        "description": "Place single-hour tutorials preferentially at Period 1 or Period 6.",
        "parameters": {"preferred_periods": [1, 6]}
    },
    {
        "code": "SC-11",
        "name": "Student Compactness",
        "type": "SOFT",
        "category": "SECTION_QUOTA",
        "default_weight": 20,
        "weight": 20,
        "is_active": True,
        "is_locked": False,
        "description": "Eliminate idle 1-hour 'Swiss-cheese' gaps in student daily schedules.",
        "parameters": {}
    },
    {
        "code": "SC-12",
        "name": "End-of-Day Quiet Hour",
        "type": "SOFT",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10,
        "weight": 10,
        "is_active": True,
        "is_locked": False,
        "description": "Prefer leaving Period 8 open where possible for student self-study or transit.",
        "parameters": {}
    },

    # --- Time Grid & Break Invariants (GRID-01 to GRID-12) ---
    {
        "code": "GRID-01",
        "name": "6 Operating Days / Week",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Monday through Saturday operating instructional days.",
        "parameters": {"days": ["MON", "TUE", "WED", "THU", "FRI", "SAT"]}
    },
    {
        "code": "GRID-02",
        "name": "8 Discrete Periods / Day",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Each day consists of 8 discrete decision periods (48 total slots/week per section).",
        "parameters": {"periods_per_day": 8, "weekly_total_slots": 48}
    },
    {
        "code": "GRID-03",
        "name": "Period 1 (08:15-09:05 AM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Early morning block. Reserved for SL/EL in Year 4; tutorials preferred.",
        "parameters": {"start": "08:15", "end": "09:05", "duration_mins": 50}
    },
    {
        "code": "GRID-04",
        "name": "Period 2 (09:05-09:55 AM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Second morning period. Precedes morning break.",
        "parameters": {"start": "09:05", "end": "09:55", "duration_mins": 50}
    },
    {
        "code": "GRID-05",
        "name": "Morning Break (09:55-10:10 AM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Mandatory 15-minute campus tea/coffee break. Standard teaching is forbidden.",
        "parameters": {"start": "09:55", "end": "10:10", "duration_mins": 15}
    },
    {
        "code": "GRID-06",
        "name": "Period 3 (10:10-11:00 AM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Morning peak start. Valid start for 3-hour practical labs.",
        "parameters": {"start": "10:10", "end": "11:00", "duration_mins": 50}
    },
    {
        "code": "GRID-07",
        "name": "Period 4 (11:00-11:50 AM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Mid-morning core theory lecture slot. Cannot start 3h labs.",
        "parameters": {"start": "11:00", "end": "11:50", "duration_mins": 50}
    },
    {
        "code": "GRID-08",
        "name": "Period 5 (11:50-12:40 PM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Late morning period. Wednesday P5 is locked for Counselling.",
        "parameters": {"start": "11:50", "end": "12:40", "duration_mins": 50}
    },
    {
        "code": "GRID-09",
        "name": "Lunch Interval (12:40-01:40 PM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Mandatory 60-minute institutional lunch break. Completely blocked.",
        "parameters": {"start": "12:40", "end": "13:40", "duration_mins": 60}
    },
    {
        "code": "GRID-10",
        "name": "Period 6 (01:40-02:30 PM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Afternoon active session start. Valid start for 3-hour practical labs.",
        "parameters": {"start": "13:40", "end": "14:30", "duration_mins": 50}
    },
    {
        "code": "GRID-11",
        "name": "Period 7 (02:30-03:15 PM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Afternoon period. Minors & Honors primary locked on Wed/Thu P7-P8.",
        "parameters": {"start": "14:30", "end": "15:15", "duration_mins": 45}
    },
    {
        "code": "GRID-12",
        "name": "Period 8 (03:15-04:05 PM)",
        "type": "HARD",
        "category": "TEMPORAL_LOCK",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Final afternoon period. Quiet hour preference for self-study/transit.",
        "parameters": {"start": "15:15", "end": "16:05", "duration_mins": 50}
    },

    # --- Faculty Cadre Workload Limits (CADRE-01 to CADRE-10) ---
    {
        "code": "CADRE-01",
        "name": "Professor Workload Cap (12h/wk)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "AICTE ceiling for Professors: max 12 teaching contact hours per week.",
        "parameters": {"max_hours_per_week": 12, "cadre": "Professor"}
    },
    {
        "code": "CADRE-02",
        "name": "Associate Professor Cap (14h/wk)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "AICTE ceiling for Associate Professors: max 14 teaching hours per week.",
        "parameters": {"max_hours_per_week": 14, "cadre": "Associate Professor"}
    },
    {
        "code": "CADRE-03",
        "name": "Assistant Professor Cap (16h/wk)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "AICTE ceiling for Assistant Professors: max 16 teaching hours per week.",
        "parameters": {"max_hours_per_week": 16, "cadre": "Assistant Professor"}
    },
    {
        "code": "CADRE-04",
        "name": "Contract Faculty Workload (18-26h)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Weekly teaching load range for Contract Faculty: 18 to 26 hours per week.",
        "parameters": {"min_hours": 18, "max_hours": 26, "cadre": "Contract Faculty"}
    },
    {
        "code": "CADRE-05",
        "name": "Teaching Associate Cap (18h/wk)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Teaching Associates maximum weekly load: 18 contact hours per week.",
        "parameters": {"max_hours_per_week": 18, "cadre": "Teaching Associate"}
    },
    {
        "code": "CADRE-06",
        "name": "Teaching Assistant Cap (20h/wk)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Teaching Assistants maximum weekly load: 20 contact hours per week.",
        "parameters": {"max_hours_per_week": 20, "cadre": "Teaching Assistant"}
    },
    {
        "code": "CADRE-07",
        "name": "Dean Admin Relief Cap (6h/wk)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Deans receive significant administrative relief: max 6 teaching hours per week.",
        "parameters": {"max_hours_per_week": 6, "cadre": "Dean"}
    },
    {
        "code": "CADRE-08",
        "name": "Associate Dean Admin Relief (6h/wk)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Associate Deans maximum weekly teaching load: 6 contact hours per week.",
        "parameters": {"max_hours_per_week": 6, "cadre": "Associate Dean"}
    },
    {
        "code": "CADRE-09",
        "name": "Head of Department (HoD) Cap (10h)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Department heads administrative relief cap: max 10 teaching hours per week.",
        "parameters": {"max_hours_per_week": 10, "cadre": "Head of Department"}
    },
    {
        "code": "CADRE-10",
        "name": "Academic Lead / Senior Prof (14h)",
        "type": "HARD",
        "category": "FACULTY_WORKLOAD",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Academic cluster leads maximum weekly teaching load: 14 hours per week.",
        "parameters": {"max_hours_per_week": 14, "cadre": "Academic Lead"}
    },

    # --- Section & Student Quotas (QUOTA-01 to QUOTA-05) ---
    {
        "code": "QUOTA-01",
        "name": "Year 2 Section Weekly Quota (36h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "2nd Year sections have exactly 36 teaching slots/week with a daily cap of 6 slots.",
        "parameters": {"weekly_quota": 36, "daily_cap": 6, "year": 2}
    },
    {
        "code": "QUOTA-02",
        "name": "Year 3 Section Weekly Quota (45h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "3rd Year sections have exactly 45 teaching slots/week with a daily cap of 8 slots.",
        "parameters": {"weekly_quota": 45, "daily_cap": 8, "year": 3}
    },
    {
        "code": "QUOTA-03",
        "name": "Year 4 Section Weekly Quota (39h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "4th Year sections have exactly 39 teaching slots/week with a daily cap of 7 slots.",
        "parameters": {"weekly_quota": 39, "daily_cap": 7, "year": 4}
    },
    {
        "code": "QUOTA-04",
        "name": "Year 2 Mid-Week Library Slot (1h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Year 2 sections receive exactly 1 Library slot/week placed mid-week (Wed P3-P5).",
        "parameters": {"slots_per_week": 1, "year": 2, "day": "WED", "allowed_periods": [3, 4, 5]}
    },
    {
        "code": "QUOTA-05",
        "name": "Year 3 & 4 Zero Library Policy",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "3rd and 4th Year cohorts do not receive scheduled library slots (0 hours).",
        "parameters": {"slots_per_week": 0, "years": [3, 4]}
    },

    # --- Venue & Campus Locality Rules (VENUE-01 to VENUE-05) ---
    {
        "code": "VENUE-01",
        "name": "24 Classrooms Allocation Policy",
        "type": "HARD",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "24 designated classrooms reserved exclusively for Theory & Math Tutorials.",
        "parameters": {"total_classrooms": 24, "room_types": ["classroom", "lecture_hall"]}
    },
    {
        "code": "VENUE-02",
        "name": "12 Computer Labs Allocation Policy",
        "type": "HARD",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "12 New Block Computer Labs (NB604..NB217) reserved for practical lab sessions.",
        "parameters": {"total_labs": 12, "room_type": "computer_lab"}
    },
    {
        "code": "VENUE-03",
        "name": "3 GPU Labs AI/DL Reservation",
        "type": "HARD",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "AFTF-12, AFTF-13, and AFTF-14 reserved exclusively for DL, CV, MLOps, and GenAI courses.",
        "parameters": {"gpu_labs": ["AFTF-12", "AFTF-13", "AFTF-14"]}
    },
    {
        "code": "VENUE-04",
        "name": "2 Project / Capstone Labs (AFF)",
        "type": "HARD",
        "category": "ROOM_EXCLUSIVITY",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "AFF-09 and AFF-10 dedicated to Final Year Capstone & Industry Project work.",
        "parameters": {"project_labs": ["AFF-09", "AFF-10"]}
    },
    {
        "code": "VENUE-05",
        "name": "Zero-Transit Campus Zoning Target",
        "type": "SOFT",
        "category": "BUILDING_TRANSIT",
        "default_weight": 40,
        "weight": 40,
        "is_active": True,
        "is_locked": False,
        "description": "At least 70% of student section-days must remain localized within 1 building block.",
        "parameters": {"target_zero_transit_pct": 70.0, "penalty_inter_block": 40}
    },

    # --- Pedagogical Course Typologies (TYPO-01 to TYPO-05) ---
    {
        "code": "TYPO-01",
        "name": "Core Comprehensive Typology (6h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Structure 2-2-2-2-4 (6 contact hours/wk): Data Structures, DBMS, OOP.",
        "parameters": {"structure": "2-2-2-2-4", "contact_hours": 6, "credits": 4}
    },
    {
        "code": "TYPO-02",
        "name": "Standard Applied Typology (5h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Structure 3-0-2-4 (5 contact hours/wk): Deep Learning, Computer Networks, Vision.",
        "parameters": {"structure": "3-0-2-4", "contact_hours": 5, "credits": 4}
    },
    {
        "code": "TYPO-03",
        "name": "Pure Theoretical Typology (4h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Structure 2-2-0-3 (4 contact hours/wk): Discrete Math, Theory of Computation.",
        "parameters": {"structure": "2-2-0-3", "contact_hours": 4, "credits": 3}
    },
    {
        "code": "TYPO-04",
        "name": "Professional Analytical Typology (3h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Structure 1-2-0-2 (3 contact hours/wk): Quantitative Aptitude & Logical Reasoning.",
        "parameters": {"structure": "1-2-0-2", "contact_hours": 3, "credits": 2}
    },
    {
        "code": "TYPO-05",
        "name": "Experiential Micro Typology (2h)",
        "type": "HARD",
        "category": "SECTION_QUOTA",
        "default_weight": 10000,
        "weight": 10000,
        "is_active": True,
        "is_locked": True,
        "description": "Structure 0-2-0-1 / 0-0-2-1 (2 contact hours/wk): IIC, IDP, Environmental Science.",
        "parameters": {"structure": "0-2-0-1", "contact_hours": 2, "credits": 1}
    }
]


def _reject_nonrelaxable_hard_constraint_deactivation(
    code: str, requested_active: Optional[bool], requested_type: Optional[str] = None,
) -> None:
    """Prevent API updates from relaxing a built-in hard invariant, even with lock override."""
    normalized_code = (code or "").strip().upper()
    # The canonical HC identifier, not mutable database flags, determines
    # whether this is an invariant. This also protects legacy rows whose
    # ``is_custom`` or ``type`` value was corrupted.
    if normalized_code in NON_RELAXABLE_HARD_CONSTRAINT_CODES and (
        requested_active is False
        or (requested_type is not None and requested_type.strip().upper() != "HARD")
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Constraint '{normalized_code}' is a non-relaxable hard invariant and cannot be disabled or changed from HARD type.",
        )


# ---------------------------------------------------------------------------
# Columns safe to select across Phase 1C and Phase 1D schemas
# ---------------------------------------------------------------------------
CONSTRAINT_SELECT_COLS = [
    ConstraintDefinition.id,
    ConstraintDefinition.code,
    ConstraintDefinition.name,
    ConstraintDefinition.type,
    ConstraintDefinition.category,
    ConstraintDefinition.default_weight,
    ConstraintDefinition.weight,
    ConstraintDefinition.is_active,
    ConstraintDefinition.is_locked,
    ConstraintDefinition.is_custom,
    ConstraintDefinition.description,
    ConstraintDefinition.parameters,
]


async def _constraint_table_has_tenant_column(db: AsyncSession) -> bool:
    """Detect whether the target database has reached the tenant-schema migration."""
    from sqlalchemy import text

    dialect_name = db.get_bind().dialect.name
    if dialect_name == "sqlite":
        result = await db.execute(text("PRAGMA table_info(constraint_definitions)"))
        return any(row[1] == "institution_id" for row in result.all())
    if dialect_name == "postgresql":
        result = await db.execute(
            text("""
                SELECT EXISTS (
                    SELECT 1
                    FROM information_schema.columns
                    WHERE table_schema = current_schema()
                      AND table_name = 'constraint_definitions'
                      AND column_name = 'institution_id'
                )
            """)
        )
        return bool(result.scalar())
    raise RuntimeError(f"Unsupported database dialect for constraints: {dialect_name}")


class ConstraintService:
    """Service layer managing constraint definitions, dynamic weights, locks, and custom rules."""

    def __init__(self, db: AsyncSession):
        self.db = db

    def _institution_id(self) -> int:
        from app.core.tenant_context import current_institution_id
        institution_id = self.db.info.get("institution_id") or current_institution_id()
        if type(institution_id) is not int or institution_id < 1:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="An authenticated institution context is required for constraint operations.",
            )
        return institution_id

    @classmethod
    async def seed_baseline_constraints(cls, db: AsyncSession) -> int:
        """Seeds baseline rules into DB for the active tenant if not already present, and syncs descriptions."""
        from sqlalchemy import text
        try:
            from app.core.tenant_context import current_institution_id
            from app.services.constraint_context_service import ConstraintContextService

            institution_id = db.info.get("institution_id") or current_institution_id()
            if type(institution_id) is not int or institution_id < 1:
                raise RuntimeError("Constraint seeding requires an authenticated institution context")
            has_tenant_column = await _constraint_table_has_tenant_column(db)
            count_stmt = select(func.count(ConstraintDefinition.id)).where(
                ConstraintDefinition.is_custom.is_(False)
            )
            if has_tenant_column:
                count_stmt = count_stmt.where(ConstraintDefinition.institution_id == institution_id)
            result = await db.execute(count_stmt)
            count = result.scalar() or 0
            if count == 0:
                for item in BASELINE_CONSTRAINTS:
                    if has_tenant_column:
                        insert_sql = text("""
                            INSERT INTO constraint_definitions (institution_id, code, name, type, category, default_weight, weight, is_active, is_locked, is_custom, description, parameters, created_at, updated_at)
                            VALUES (:institution_id, :code, :name, :type, :category, :default_weight, :weight, :is_active, :is_locked, false, :description, :parameters, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                        """)
                    else:
                        insert_sql = text("""
                            INSERT INTO constraint_definitions (code, name, type, category, default_weight, weight, is_active, is_locked, is_custom, description, parameters, created_at, updated_at)
                            VALUES (:code, :name, :type, :category, :default_weight, :weight, :is_active, :is_locked, false, :description, :parameters, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                        """)
                    parameters = {
                        "code": item["code"],
                        "name": item["name"],
                        "type": item["type"],
                        "category": item["category"],
                        "default_weight": item["default_weight"],
                        "weight": item["weight"],
                        "is_active": item["is_active"],
                        "is_locked": item["is_locked"],
                        "description": item["description"],
                        "parameters": json.dumps(item.get("parameters", {})),
                    }
                    if has_tenant_column:
                        parameters["institution_id"] = institution_id
                    await db.execute(insert_sql, parameters)
                await db.commit()
                await ConstraintContextService.invalidate_cache_shared(institution_id)
                return len(BASELINE_CONSTRAINTS)
            else:
                # Synchronize friendly names and plain-English descriptions if existing records have older titles
                existing_stmt = select(
                    ConstraintDefinition.id,
                    ConstraintDefinition.code,
                    ConstraintDefinition.name,
                    ConstraintDefinition.description,
                ).where(ConstraintDefinition.is_custom == False)
                if has_tenant_column:
                    existing_stmt = existing_stmt.where(ConstraintDefinition.institution_id == institution_id)
                res = await db.execute(existing_stmt)
                existing_rules = {r.code: r for r in res.all()}
                updated = False
                baseline_map = {b["code"]: b for b in BASELINE_CONSTRAINTS}
                for code, baseline_item in baseline_map.items():
                    if code in existing_rules:
                        row = existing_rules[code]
                        if row.name != baseline_item["name"] or row.description != baseline_item["description"]:
                            upd_stmt = (
                                update(ConstraintDefinition)
                                .where(ConstraintDefinition.id == row.id)
                                .values(name=baseline_item["name"], description=baseline_item["description"])
                            )
                            if has_tenant_column:
                                upd_stmt = upd_stmt.where(ConstraintDefinition.institution_id == institution_id)
                            await db.execute(upd_stmt)
                            updated = True
                if updated:
                    await db.commit()
                    await ConstraintContextService.invalidate_cache_shared(institution_id)
            return count
        except Exception as exc:
            await db.rollback()
            import logging
            logging.getLogger(__name__).warning("[ConstraintService] Schema unmigrated or baseline sync skipped: %s", exc)
            return 0

    async def ensure_baseline_seeded(self) -> None:
        """Seeds baseline 64 rules into DB if not already present."""
        await self.seed_baseline_constraints(self.db)

    async def _sync_soft_weights_to_settings(self, institution_id: int, weight_updates: Dict[str, int]) -> None:
        """Keep SystemSetting.soft_constraint_weights aligned when SC-XX rules change."""
        if not weight_updates:
            return
        try:
            from app.models.system_setting import SystemSetting
            from app.services.configure_service import ConfigureService
            stmt = select(SystemSetting).where(
                SystemSetting.institution_id == institution_id,
                SystemSetting.key == "global_settings",
            )
            setting = (await self.db.execute(stmt)).scalar_one_or_none()
            if setting and isinstance(setting.value, dict):
                current_weights = setting.value.get("soft_constraint_weights")
                if isinstance(current_weights, dict):
                    next_weights = dict(current_weights)
                    changed = False
                    for label in list(next_weights.keys()):
                        prefix = str(label).strip().split()[0].upper()
                        if prefix in weight_updates:
                            next_weights[label] = int(weight_updates[prefix])
                            changed = True
                    if changed:
                        updated_value = dict(setting.value)
                        updated_value["soft_constraint_weights"] = next_weights
                        setting.value = updated_value
            ConfigureService._SETTINGS_CACHE_BY_TENANT.pop(institution_id, None)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("Failed syncing soft weights back to system_settings: %s", exc)

    async def _tenant_filter(self):
        institution_id = self._institution_id()
        has_tenant_column = await _constraint_table_has_tenant_column(self.db)
        return institution_id, has_tenant_column

    async def list_constraints(
        self,
        type_filter: Optional[str] = None,
        category: Optional[str] = None,
        is_active: Optional[bool] = None,
        is_locked: Optional[bool] = None,
        search: Optional[str] = None,
    ) -> List[ConstraintResponse]:
        """Lists all constraints matching optional filter parameters for the current tenant."""
        await self.ensure_baseline_seeded()
        institution_id, has_tenant_column = await self._tenant_filter()
        query = select(*CONSTRAINT_SELECT_COLS).order_by(ConstraintDefinition.code.asc())
        if has_tenant_column:
            query = query.where(ConstraintDefinition.institution_id == institution_id)

        if type_filter:
            query = query.where(ConstraintDefinition.type == type_filter.upper())
        if category:
            query = query.where(ConstraintDefinition.category == category.upper())
        if is_active is not None:
            query = query.where(ConstraintDefinition.is_active == is_active)
        if is_locked is not None:
            query = query.where(ConstraintDefinition.is_locked == is_locked)
        if search:
            s_norm = f"%{search.strip()}%"
            query = query.where(
                ConstraintDefinition.code.ilike(s_norm)
                | ConstraintDefinition.name.ilike(s_norm)
                | ConstraintDefinition.description.ilike(s_norm)
            )

        res = await self.db.execute(query)
        records = res.all()

        output = []
        for r in records:
            params = {}
            if r.parameters:
                try:
                    params = json.loads(r.parameters)
                except Exception:
                    params = {}
            output.append(
                ConstraintResponse(
                    id=r.id,
                    code=r.code,
                    name=r.name,
                    type=r.type,
                    category=r.category,
                    default_weight=r.default_weight,
                    weight=r.weight,
                    is_active=r.is_active,
                    is_locked=r.is_locked,
                    is_custom=r.is_custom,
                    description=r.description,
                    parameters=params,
                )
            )
        return output

    async def get_summary_stats(self) -> ConstraintSummaryStats:
        """Returns high-level statistics for constraint rules."""
        await self.ensure_baseline_seeded()
        institution_id, has_tenant_column = await self._tenant_filter()
        stmt = select(
            ConstraintDefinition.id,
            ConstraintDefinition.type,
            ConstraintDefinition.is_active,
            ConstraintDefinition.is_locked,
            ConstraintDefinition.is_custom,
        )
        if has_tenant_column:
            stmt = stmt.where(ConstraintDefinition.institution_id == institution_id)
        res = await self.db.execute(stmt)
        records = res.all()

        return ConstraintSummaryStats(
            total_count=len(records),
            hard_count=sum(1 for r in records if r.type == "HARD"),
            soft_count=sum(1 for r in records if r.type == "SOFT"),
            active_count=sum(1 for r in records if r.is_active),
            locked_count=sum(1 for r in records if r.is_locked),
            custom_count=sum(1 for r in records if r.is_custom),
        )

    async def get_constraint(self, code: str) -> ConstraintResponse:
        """Gets single constraint details by code within the current tenant."""
        await self.ensure_baseline_seeded()
        institution_id, has_tenant_column = await self._tenant_filter()
        stmt = select(*CONSTRAINT_SELECT_COLS).where(ConstraintDefinition.code == code.upper())
        if has_tenant_column:
            stmt = stmt.where(ConstraintDefinition.institution_id == institution_id)
        res = await self.db.execute(stmt)
        r = res.first()
        if not r:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Constraint '{code}' not found.")

        params = {}
        if r.parameters:
            try:
                params = json.loads(r.parameters)
            except Exception:
                params = {}

        return ConstraintResponse(
            id=r.id,
            code=r.code,
            name=r.name,
            type=r.type,
            category=r.category,
            default_weight=r.default_weight,
            weight=r.weight,
            is_active=r.is_active,
            is_locked=r.is_locked,
            is_custom=r.is_custom,
            description=r.description,
            parameters=params,
        )

    async def update_constraint(self, code: str, payload: ConstraintUpdate) -> ConstraintResponse:
        """Updates constraint parameters/status/weight with strict tenant & lock checks."""
        institution_id, has_tenant_column = await self._tenant_filter()
        stmt = select(*CONSTRAINT_SELECT_COLS).where(ConstraintDefinition.code == code.upper())
        if has_tenant_column:
            stmt = stmt.where(ConstraintDefinition.institution_id == institution_id)
        res = await self.db.execute(stmt)
        r = res.first()
        if not r:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Constraint '{code}' not found.")

        _reject_nonrelaxable_hard_constraint_deactivation(
            r.code, payload.is_active, payload.type,
        )

        # Enforcement of Lock Mechanism:
        if r.is_locked and not payload.override_lock:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Constraint '{r.code}' ({r.name}) is LOCKED as an institutional invariant. "
                       f"You must explicitly unlock the rule or pass 'override_lock=true' to edit."
            )

        if payload.type is not None and payload.type.strip().upper() not in {"HARD", "SOFT"}:
            raise HTTPException(status_code=422, detail="Constraint type must be HARD or SOFT.")

        if r.is_custom and (payload.is_active if payload.is_active is not None else r.is_active):
            try:
                effective_parameters = payload.parameters if payload.parameters is not None else json.loads(r.parameters or "{}")
            except (ValueError, TypeError) as exc:
                raise HTTPException(status_code=422, detail="Stored custom-rule parameters are invalid; supply a supported rule or deactivate it") from exc
            self.validate_custom_rule(
                payload.type if payload.type is not None else r.type,
                payload.weight if payload.weight is not None else r.weight,
                effective_parameters,
            )
        elif payload.parameters is not None:
            if not isinstance(payload.parameters, dict):
                raise HTTPException(status_code=422, detail="Constraint parameters must be a JSON object.")

        update_vals: Dict[str, Any] = {}
        if payload.name is not None:
            update_vals["name"] = payload.name
        if payload.type is not None:
            update_vals["type"] = payload.type.upper()
        if payload.category is not None:
            update_vals["category"] = payload.category.upper()
        if payload.weight is not None:
            update_vals["weight"] = payload.weight
        if payload.is_active is not None:
            update_vals["is_active"] = payload.is_active
        if payload.description is not None:
            update_vals["description"] = payload.description
        if payload.parameters is not None:
            update_vals["parameters"] = json.dumps(payload.parameters)

        if update_vals:
            upd_stmt = (
                update(ConstraintDefinition)
                .where(ConstraintDefinition.id == r.id)
                .values(**update_vals)
            )
            if has_tenant_column:
                upd_stmt = upd_stmt.where(ConstraintDefinition.institution_id == institution_id)
            await self.db.execute(upd_stmt)
            if not r.is_custom and r.code.upper().startswith("SC-") and payload.weight is not None:
                await self._sync_soft_weights_to_settings(institution_id, {r.code.upper(): int(payload.weight)})
            await self.db.commit()

        from app.services.constraint_context_service import ConstraintContextService
        await ConstraintContextService.invalidate_cache_shared(institution_id)

        return await self.get_constraint(r.code)

    async def toggle_lock(self, code: str, payload: ConstraintLockToggle) -> ConstraintResponse:
        """Toggles lock status (is_locked) for a constraint."""
        institution_id, has_tenant_column = await self._tenant_filter()
        stmt = select(*CONSTRAINT_SELECT_COLS).where(ConstraintDefinition.code == code.upper())
        if has_tenant_column:
            stmt = stmt.where(ConstraintDefinition.institution_id == institution_id)
        res = await self.db.execute(stmt)
        r = res.first()
        if not r:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Constraint '{code}' not found.")
        if not payload.is_locked and r.code in NON_RELAXABLE_HARD_CONSTRAINT_CODES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Institutional hard constraint '{r.code}' cannot be unlocked.",
            )

        upd_stmt = (
            update(ConstraintDefinition)
            .where(ConstraintDefinition.id == r.id)
            .values(is_locked=payload.is_locked)
        )
        if has_tenant_column:
            upd_stmt = upd_stmt.where(ConstraintDefinition.institution_id == institution_id)
        await self.db.execute(upd_stmt)
        if has_tenant_column:
            from app.models.audit_log import AuditLog
            self.db.add(AuditLog(
                institution_id=institution_id,
                action="CONSTRAINT_LOCK_TOGGLE",
                entity_type="constraint_definitions",
                entity_id=r.code,
                old_values={"is_locked": bool(r.is_locked)},
                new_values={"is_locked": bool(payload.is_locked), "reason": payload.reason},
            ))
        await self.db.commit()

        from app.services.constraint_context_service import ConstraintContextService
        await ConstraintContextService.invalidate_cache_shared(institution_id)

        return await self.get_constraint(r.code)

    async def create_custom_constraint(self, payload: ConstraintCreate) -> ConstraintResponse:
        """Registers a new user-defined custom constraint."""
        self.validate_custom_rule(payload.type, payload.weight, payload.parameters or {})
        from sqlalchemy import text

        await self.ensure_baseline_seeded()
        institution_id, has_tenant_column = await self._tenant_filter()
        code_upper = payload.code.strip().upper()
        if not code_upper.startswith("CUSTOM-") and not code_upper.startswith("HC-") and not code_upper.startswith("SC-"):
            code_upper = f"CUSTOM-{code_upper}"
        if len(code_upper) > 20:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Constraint code must be at most 20 characters after its prefix is applied.",
            )

        exists_stmt = select(ConstraintDefinition.id).where(ConstraintDefinition.code == code_upper)
        if has_tenant_column:
            exists_stmt = exists_stmt.where(ConstraintDefinition.institution_id == institution_id)
        res = await self.db.execute(exists_stmt)
        if res.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Constraint with code '{code_upper}' already exists."
            )

        if has_tenant_column:
            insert_sql = text("""
                INSERT INTO constraint_definitions (institution_id, code, name, type, category, default_weight, weight, is_active, is_locked, is_custom, description, parameters, created_at, updated_at)
                VALUES (:institution_id, :code, :name, :type, :category, :default_weight, :weight, :is_active, :is_locked, true, :description, :parameters, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """)
        else:
            insert_sql = text("""
                INSERT INTO constraint_definitions (code, name, type, category, default_weight, weight, is_active, is_locked, is_custom, description, parameters, created_at, updated_at)
                VALUES (:code, :name, :type, :category, :default_weight, :weight, :is_active, :is_locked, true, :description, :parameters, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """)
        parameters = {
            "code": code_upper,
            "name": payload.name,
            "type": payload.type.upper(),
            "category": payload.category.upper(),
            "default_weight": payload.default_weight,
            "weight": payload.weight,
            "is_active": payload.is_active,
            "is_locked": payload.is_locked,
            "description": payload.description,
            "parameters": json.dumps(payload.parameters or {}),
        }
        if has_tenant_column:
            parameters["institution_id"] = institution_id
        await self.db.execute(insert_sql, parameters)
        await self.db.commit()

        from app.services.constraint_context_service import ConstraintContextService
        await ConstraintContextService.invalidate_cache_shared(institution_id)

        return await self.get_constraint(code_upper)

    @staticmethod
    def validate_custom_rule(rule_type: str, weight: int, parameters: dict) -> None:
        try:
            parse_custom_rule(rule_type, weight, parameters)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    async def delete_custom_constraint(self, code: str) -> None:
        """Deletes a custom user-defined constraint."""
        institution_id, has_tenant_column = await self._tenant_filter()
        stmt = select(*CONSTRAINT_SELECT_COLS).where(ConstraintDefinition.code == code.upper())
        if has_tenant_column:
            stmt = stmt.where(ConstraintDefinition.institution_id == institution_id)
        res = await self.db.execute(stmt)
        r = res.first()
        if not r:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Constraint '{code}' not found.")

        if r.is_locked:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot delete locked constraint '{r.code}'. Unlock it first."
            )
        if not r.is_custom:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Baseline system constraint '{r.code}' cannot be deleted. You may deactivate it instead."
            )

        del_stmt = delete(ConstraintDefinition).where(ConstraintDefinition.id == r.id)
        if has_tenant_column:
            del_stmt = del_stmt.where(ConstraintDefinition.institution_id == institution_id)
        await self.db.execute(del_stmt)
        await self.db.commit()

        from app.services.constraint_context_service import ConstraintContextService
        await ConstraintContextService.invalidate_cache_shared(institution_id)

    async def reset_to_baseline(self) -> List[ConstraintResponse]:
        """Resets current tenant's baseline constraints to default weights, active status, and locks, preserving custom rules."""
        institution_id, has_tenant_column = await self._tenant_filter()
        del_stmt = delete(ConstraintDefinition).where(ConstraintDefinition.is_custom.is_(False))
        if has_tenant_column:
            del_stmt = del_stmt.where(ConstraintDefinition.institution_id == institution_id)
        await self.db.execute(del_stmt)
        await self.db.commit()
        await self.ensure_baseline_seeded()
        baseline_soft = {
            item["code"].upper(): int(item["default_weight"])
            for item in BASELINE_CONSTRAINTS
            if str(item.get("code", "")).upper().startswith("SC-")
        }
        await self._sync_soft_weights_to_settings(institution_id, baseline_soft)
        await self.db.commit()

        from app.services.constraint_context_service import ConstraintContextService
        await ConstraintContextService.invalidate_cache_shared(institution_id)

        return await self.list_constraints()

    @staticmethod
    def classify_enforcement_mode(code: str, *, is_custom: bool = False) -> str:
        """Honest classification of catalog rows matching constraint-effect-coverage.md."""
        upper = str(code or "").strip().upper()
        if is_custom:
            return "EXECUTABLE_CUSTOM"
        if upper == "SC-03":
            return "ADVISORY"
        if upper.startswith("HC-"):
            return "EXECUTABLE_HARD"
        if upper.startswith("SC-"):
            return "EXECUTABLE_SOFT"
        if upper in {"QUOTA-01", "QUOTA-02", "QUOTA-03"}:
            return "EXECUTABLE_SOFT"
        return "REFERENCE_METADATA"

    async def get_constraint_impact(self, code: str) -> Dict[str, Any]:
        """Return tenant-scoped entity counts and honest enforcement_mode for a constraint code."""
        from app.models.faculty import Faculty
        from app.models.room import Room
        from app.models.section import Section

        constraint = await self.get_constraint(code)
        institution_id, _ = await self._tenant_filter()
        enforcement_mode = self.classify_enforcement_mode(
            constraint.code, is_custom=bool(constraint.is_custom)
        )
        sec_count = (
            await self.db.execute(
                select(func.count(Section.id)).where(
                    Section.institution_id == institution_id, Section.is_active == True
                )
            )
        ).scalar() or 0
        fac_count = (
            await self.db.execute(
                select(func.count(Faculty.id)).where(Faculty.institution_id == institution_id)
            )
        ).scalar() or 0
        room_count = (
            await self.db.execute(
                select(func.count(Room.id)).where(Room.institution_id == institution_id)
            )
        ).scalar() or 0
        return {
            "code": constraint.code,
            "enforcement_mode": enforcement_mode,
            "is_active": bool(constraint.is_active),
            "affected_sections": int(sec_count),
            "affected_faculty": int(fac_count),
            "affected_rooms": int(room_count),
        }
