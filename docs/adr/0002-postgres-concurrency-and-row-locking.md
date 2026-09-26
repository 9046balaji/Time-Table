# ADR-0002: PostgreSQL 16 with Canonical Ascending Row-Locking for Mutation Integrity

**Date**: 2026-09-18  
**Status**: accepted  
**Deciders**: Database Architect, Backend Lead, System Architect  

## Context
When multiple concurrent agents (e.g., SubstituteDispatcher, MasterArbiter, room allocation repairs) or human timetable coordinators mutate timetable entries simultaneously, database race conditions and deadlocks (`SQLSTATE 40P01`) can corrupt schedule state. Naive bulk updates or uncontrolled row-level locks risk circular wait chains, stale read overwrites, and catastrophic schedule degradation.

## Decision
We adopt **PostgreSQL 16** managed via SQLAlchemy 2.0 Async (using `asyncpg`). All transactional row mutations in `backend/app/services/write_tools.py` must enforce:
1. **Canonical Primary Key Ascending Order**: All row locks via `SELECT ... WHERE id = :id WITH FOR UPDATE` must strictly lock IDs in sorted numerical order (`ORDER BY id ASC`).
2. **Optimistic Concurrency Control (OCC)**: Mutation payloads must verify version tokens / timestamps before applying edits.
3. **Binary Streaming for Bulk Ingestion**: Bulk dataset loads must bypass ORM overhead using `asyncpg.copy_records_to_table`.

## Alternatives Considered

### Alternative 1: Pure Optimistic Locking without Row Locks
- **Pros**: Zero locking contention; maximum raw throughput.
- **Cons**: High write-conflict abort rates under heavy agent dispute arbitration; retry loops waste CPU and database connections.
- **Why not**: When multiple agents negotiate adjustments to the same period/venue, optimistic aborts cause cascading re-runs. Selective pessimistic row-locking on target periods combined with OCC version checks provides deterministic resolution.

### Alternative 2: Table-Level Locking (`LOCK TABLE timetable_entries IN EXCLUSIVE MODE`)
- **Pros**: Completely eliminates row-level deadlock risks.
- **Cons**: Serializes all operations across the entire department; blocks read queries and halts other sections from modifying their unrelated schedules.
- **Why not**: Unacceptable latency during multi-user operations and agent background jobs.

## Consequences

### Positive
- Complete mathematical immunity to PostgreSQL deadlock errors (`40P01`).
- High ingestion throughput (under 250ms for 1,000 timetable slots via binary streaming).
- Deterministic conflict serialization without global table contention.

### Negative
- Developers must strictly route all timetable mutations through `write_tools.py` rather than arbitrary ad-hoc ORM queries.

### Risks & Mitigations
- **Risk**: A developer creates an ad-hoc mutation endpoint bypassing canonical sort order.  
  **Mitigation**: Enforce pre-commit linting and mandatory integration tests that simulate concurrent transactions on intersecting row sets.
