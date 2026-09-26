# ADR-0005: Hexagonal Architecture (Ports & Adapters) for Solver and Dispatch Decoupling

**Date**: 2026-09-24  
**Status**: accepted  
**Deciders**: System Architect, Backend Lead, QA Lead  

## Context
The timetable system coordinates multiple complex sub-systems: CP-SAT mathematical optimization, Laya local BERT inference, PostgreSQL persistence, Celery background workers, Redis pub/sub, WebSocket streaming, and WhatsApp/SMS notification gateways. If domain scheduling logic is tightly coupled to ORM models or FastAPI request objects, testing requires heavyweight database containers, solver engines cannot be swapped or tested in isolation, and notification channels cannot be mocked easily.

## Decision
We structure the backend following **Hexagonal Architecture (Ports & Adapters)** principles:
1. **Core Domain**: Pure mathematical representations of schedules, slot coordinates, conflict invariants, and constraint rules (`backend/solver/constraints.py`, `conflict_checker.py`). The domain model has zero imports of FastAPI, SQLAlchemy, or external APIs.
2. **Inbound Ports & Adapters**: REST controllers (`backend/app/api/v1/`), Celery task runners (`backend/app/tasks/`), and WebSocket handlers translate external protocols into application use-case commands.
3. **Outbound Ports & Adapters**: 
   - `TimetableRepositoryPort`: Implemented by `SQLAlchemyTimetableAdapter` / `write_tools.py`.
   - `SolverEnginePort`: Implemented by `OrToolsCPSatAdapter` (with mock/stub adapters for rapid unit testing).
   - `NotificationGatewayPort`: Implemented by `TwilioWhatsAppAdapter` and `ConsoleNotificationAdapter`.
4. **Composition Root**: Centralized factory instantiation in service layers (`backend/app/services/`).

## Alternatives Considered

### Alternative 1: Traditional 3-Tier Layered Architecture (Controller -> Service -> DAO)
- **Pros**: Familiar to most web developers; minimal boilerplate.
- **Cons**: Services become tightly coupled to SQLAlchemy models; business logic leaks into ORM queries; mocking solver runs requires mocking the entire database session.
- **Why not**: Makes unit testing solver heuristics slow and fragile.

### Alternative 2: Microservices Architecture
- **Pros**: Independent scaling of solver worker vs API gateway.
- **Cons**: High network latency across microservice boundaries; distributed transactions and distributed locking complexity.
- **Why not**: Premature overhead for the current operational scale (~2,400 students). A modular monolith with hexagonal boundaries provides the same decoupling without distributed system failure modes.

## Consequences

### Positive
- Domain constraint validation runs in <5ms without requiring a live PostgreSQL instance.
- CP-SAT solver can be benchmarked against alternative solvers (e.g., Z3, HiGHS) by simply implementing a new adapter for `SolverEnginePort`.
- Emergency notification dispatches can be tested in CI using in-memory mock adapters.

### Negative
- Requires explicit DTO mapping between API payloads, domain entities, and persistence models.

### Risks & Mitigations
- **Risk**: Leaking database models into domain constraint evaluations.  
  **Mitigation**: Enforce boundary checks via automated linting and pre-commit type tests.
