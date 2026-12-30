# ADR-001: Local-Only Architecture-as-Code Toolchain

- **Status:** Accepted
- **Date:** 2026-12-26

## Context

The Smart Timetable Management SaaS repository has evolved significantly beyond legacy README diagrams (see `docs/architecture/model/architecture.json` for live extracted counts — Next.js `16.5.3` / React `19.3.1`, FastAPI `0.136.0`, and strict PostgreSQL RLS tenant isolation). We need reproducible, version-controlled, locally rendered architecture documentation integrated with AI coding agents without uploading private code to paid external APIs.

## Decision

Adopt an open-source, local-first architecture-as-code stack:

1. **Structurizr DSL (`structurizr/structurizr` & `structurizr/mcp` Docker images)** — Canonical C4 model in `docs/architecture/model/workspace.dsl`.
2. **Draw.io Desktop (`33.0.9`) + Official `@drawio/mcp` Server** — Editable professional architecture, security, and AI governance diagrams.
3. **Mermaid CLI (`12.2.0`)** — GitHub-native workflow and CI/CD diagrams.
4. **D2 (`0.12.0`)** — Declarative solver and pipeline architecture diagrams.
5. **PlantUML (`1.2026.10` + OpenJDK `25.0.5.1 LTS`)** — Sequence and lifecycle diagrams.
6. **Graphviz (`16.1.3`) + Isolated `architecture` Conda Env (`diagrams`, `eralchemy`, `pylint`/`pyreverse`, `pydeps`)** — Cloud/deployment diagrams and Python static dependency graphs without modifying the `heart` ML/runtime Conda environment.
7. **Kroki** — Deferred to keep disk usage lean (40.8 GB free on `C:`), as all required rendering engines run natively or via the already-pulled `structurizr/structurizr` image.

## Consequences

- Zero paid API calls and zero private code uploads.
- All diagrams have editable sources, automated extraction (`scripts/extract_architecture.py`), rendering (`scripts/generate_diagrams.py`), validation (`scripts/validate_diagrams.py`), and CI checks (`.github/workflows/architecture-docs.yml`).
- Protected runtime services `vfstr_laya_gpu` and `vfstr_laya_cpu` (switched to CPU default in commit `e103cc4d`) are never touched.
