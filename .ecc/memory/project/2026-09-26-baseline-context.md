---
title: "VFSTR ACSE Timetable Scheduler — System State and Architecture Baseline"
kind: "context"
schema: "ecc.memory.v1"
source_harness: "gemini"
target: "all"
tags: ["architecture", "onboarding", "cpsat", "neuro-symbolic", "concurrency"]
timestamp: "2026-09-26T11:46:00Z"
trust: "unreviewed"
---

# Project Operational Context: VFSTR ACSE Timetable Scheduler

## 1. Executive Summary & Objective
- **Institution**: Vignan's Foundation for Science, Technology & Research (VFSTR), Vadlamudi, AP, India.
- **Department**: School of Computing & Informatics — Department of Advanced Computer Science & Engineering (ACSE).
- **Core Mission**: Permanently replace the manual Excel-based timetable workflow (which suffered 5 revisions in 5 days and produced 51 physical room clashes in Version 5) with a zero-clash, constraint-solving, neuro-symbolic multi-agent web application.
- **Operational Scale**: 44 student sections (~2,360 students), ~80 faculty, 39 physical venues (24 classrooms, 12 computer labs, 3 GPU labs), 48 discrete time slots per week (6 days × 8 periods).

## 2. Core Architectural Pillars
1. **Mathematical Optimization**:
   - Engine: Google OR-Tools CP-SAT (Integer decision variables $x_{s, c, r, t} \in \{0, 1\}$, interval variables, no-overlap propagators).
   - Invariant Gate: `backend/solver/conflict_checker.py` (`ConflictChecker.detect()`) enforces 100% zero hard violations (HC-01 to HC-15) before database commit.
2. **Neuro-Symbolic Decision Layer**:
   - Fast System 1: Local Laya model (ModernBERT-large 421M, sub-35ms inference) for instant intent classification, conflict topological triage, and tool dispatch.
   - Deep System 2: Gemini 1.5 Pro / Claude 3.5 Sonnet fallback via LangGraph stateful checkpoints for complex multi-party dispute arbitration.
3. **High-Assurance Concurrency & Storage**:
   - Database: PostgreSQL 16 managed via SQLAlchemy 2.0 Async (`asyncpg`).
   - Deadlock Immunity: Canonical ascending row-level locking (`ORDER BY id ASC WITH FOR UPDATE`) in `backend/app/services/write_tools.py`.
   - Ingestion: High-throughput binary streaming (`asyncpg.copy_records_to_table`).
4. **Reactive User Interface**:
   - Framework: Next.js 14 App Router, TypeScript, TailwindCSS, lucide-react.
   - High-Density Grid: TanStack Virtual for 60 FPS rendering of 2,000+ schedule cells; dnd-kit for accessible drag-and-drop.
   - Real-Time Feedback: WebSockets for streaming solver progress and multi-agent negotiation traces.

## 3. Ground Truth Validation Gate
- Baseline Excel: `data/ACSE_TIMETABLE_V5.xlsx`.
- Validation Benchmark: `ConflictChecker.detect()` on V5 MUST detect **exactly 51 physical room clashes and 0 faculty clashes**.
- Automated Solver Output (AUTO-V6): MUST achieve **0 room clashes, 0 faculty clashes, and 0 section clashes**.

## 4. Key Active Entry Points
- API & Lifecycle: `backend/main.py`
- CP-SAT Solver Formulation: `backend/solver/csat_solver.py`
- Mathematical Verification Gate: `backend/solver/conflict_checker.py`
- Concurrency & Mutation Tools: `backend/app/services/write_tools.py`
- Multi-Agent Orchestration: `backend/app/services/multi_agent_scheduler.py`
- Emergency Leave Dispatcher: `backend/app/services/substitute_dispatcher.py`
- Interactive Dashboard UI: `frontend/src/app/page.tsx`
- Multi-Agent Console: `frontend/src/app/agent/page.tsx`
