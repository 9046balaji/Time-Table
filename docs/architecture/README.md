# Smart Timetable Management SaaS — Architecture-as-Code Documentation

All diagrams in this directory are derived from actual repository source files (`docker-compose.yml`, `docker/nginx/nginx.conf`, `backend/main.py`, `backend/app/api/v1/router.py`, `backend/app/models/`, `backend/solver/`, `backend/tasks/`, `frontend/src/app/`, and `.github/workflows/`). No fabricated components are included.

## Repository Snapshot (Extracted via `scripts/extract_architecture.py`)

| Component | Verified Count | Source Location |
|---|---:|---|
| Docker Compose services | 12 (10 core + 2 profile-gated) | `docker-compose.yml` |
| Frontend App Router pages | 17 | `frontend/src/app/` |
| Backend API v1 router modules (excl. `__init__.py` & `router.py`) | 29 | `backend/app/api/v1/` |
| Core modules | 24 | `backend/app/core/` |
| SQLAlchemy model modules | 44 | `backend/app/models/` |
| Database tables (`Base.metadata`) | 78 (77 tenant-scoped, 342 FKs) | `evidence/db_schema_summary.json` |
| Alembic migrations | 66 (head: `20261229_solver_execution`) | `backend/alembic/versions/` |
| Service modules | 124 | `backend/app/services/` |
| Solver modules | 51 | `backend/solver/` |
| Celery / task modules | 8 | `backend/tasks/` |
| Parser / exporter modules | 6 | `backend/parser/` |
| GitHub Actions workflows | 5 | `.github/workflows/` |
| Local AI model directories | 1 (`laya-typed-decisions`) | `models/` |

## Directory Structure

- `model/workspace.dsl` — Canonical Structurizr C4 DSL model (System Context, Containers, Backend Components, Deployment).
- `model/architecture.json` — Machine-readable inventory extracted directly from source code.
- `evidence/traceability.json` — Component-to-file evidence mapping with status (`implemented`, `profile-gated`, `optional`, `unverified`).
- `source/` — Editable diagram source files (`.drawio`, `.mmd`, `.d2`, `.puml`, `.py`).
- `source/structurizr_exports/` — Structurizr-exported C4 PlantUML sources (4 views).
- `generated/svg/`, `generated/png/`, `generated/pdf/` — Rendered artifacts.
- `decisions/` — Architecture Decision Records (ADRs).

## Diagram Index

| Diagram | Tool | Source | Rendered PNG |
|---|---|---|---|
| Overall SaaS Architecture | Draw.io | [system_architecture.drawio](source/system_architecture.drawio) | [system_architecture.png](generated/png/system_architecture.png) |
| Multi-Tenant Isolation, Security & RLS | Draw.io | [security_trust_boundaries.drawio](source/security_trust_boundaries.drawio) | [security_trust_boundaries.png](generated/png/security_trust_boundaries.png) |
| 3-Tier AI / ML & Multi-Agent Governance | Draw.io | [ai_ml_integration.drawio](source/ai_ml_integration.drawio) | [ai_ml_integration.png](generated/png/ai_ml_integration.png) |
| CP-SAT / LNS Solver & Validation Architecture | D2 | [solver_architecture.d2](source/solver_architecture.d2) | [solver_architecture.png](generated/png/solver_architecture.png) |
| Celery & Redis Task Queues | Mermaid | [celery_redis_tasks.mmd](source/celery_redis_tasks.mmd) | [celery_redis_tasks.png](generated/png/celery_redis_tasks.png) |
| CI/CD & Release Verification Pipeline | Mermaid | [cicd_pipeline.mmd](source/cicd_pipeline.mmd) | [cicd_pipeline.png](generated/png/cicd_pipeline.png) |
| Auth, Revocation Boundary, RBAC & Tenant RLS | PlantUML | [auth_rbac_sequence.puml](source/auth_rbac_sequence.puml) | [auth_rbac_sequence.png](generated/png/auth_rbac_sequence.png) |
| API Request & Durable Solve Job Lifecycle | PlantUML | [api_request_lifecycle.puml](source/api_request_lifecycle.puml) | [api_request_lifecycle.png](generated/png/api_request_lifecycle.png) |
| Docker Compose Deployment Architecture | Python Diagrams | [deployment_architecture.py](source/deployment_architecture.py) | [deployment_architecture.png](generated/png/deployment_architecture.png) |
| Core Multi-Tenant Database ERD (21 core / 78 total, 79 FK relations) | Mermaid (extracted) | [database_erd_core.mmd](source/database_erd_core.mmd) | [database_erd_core.png](generated/png/database_erd_core.png) |
| Excel Import & OOXML Security Pipeline | Mermaid | [excel_import_pipeline.mmd](source/excel_import_pipeline.mmd) | [excel_import_pipeline.png](generated/png/excel_import_pipeline.png) |
| Frontend Core Module Dependencies (29 files, 20 edges, 0 cycles) | Graphviz (extracted) | [frontend_lib_dependencies.dot](source/frontend_lib_dependencies.dot) | [frontend_lib_dependencies.png](generated/png/frontend_lib_dependencies.png) |
| Backend Solver Classes & Packages | Pyreverse | `backend/solver/` | [classes_backend_solver.svg](generated/svg/classes_backend_solver.svg) |
| C4 Views (Context, Container, Component, Deployment) | Structurizr | [workspace.dsl](model/workspace.dsl) | [structurizr_exports/](source/structurizr_exports/) |

## Visual Preview

### System Architecture
![System Architecture](generated/png/system_architecture.png)

### Security, Trust Boundaries & RLS
![Security and Trust Boundaries](generated/png/security_trust_boundaries.png)

### Deployment Architecture
![Deployment Architecture](generated/png/deployment_architecture.png)

## Reproduction Commands

```bash
# Activate your isolated architecture Python environment (diagrams, graphviz, pylint/pyreverse)
# 1. Extract live repository inventory & evidence traceability
python scripts/extract_architecture.py

# 2. Render all diagrams (Draw.io, Mermaid, D2, PlantUML, Python Diagrams, Structurizr)
python scripts/generate_diagrams.py

# 3. Validate model, evidence paths, XML syntax, and artifact completeness
python scripts/validate_diagrams.py
```

See [ADR-001](decisions/0001-architecture-as-code.md) for tool selection and [AUDIT_REPORT.md](AUDIT_REPORT.md) for the independent architecture audit.
