# Architecture Diagrams & Tool Roles

**Verified Revision:** `c0a63915` (`main`), `2026-12-30`
**Evidence:** `repo://docs/architecture/README.md`, `repo://scripts/generate_diagrams.py`, `repo://scripts/validate_diagrams.py`

Each installed diagram tool owns one distinct responsibility — zero duplicate diagrams across tools.

## Distinct Tool Assignment Matrix

| Tool | Verified Version / Path | Distinct Purpose | Canonical Assets in `docs/architecture/` |
| --- | --- | --- | --- |
| **Structurizr** | `structurizr/structurizr@sha256:8aebde64...` (Docker, pinned) | C4 System Context, Container, Component, and Deployment model + `validate` / `inspect` | `model/workspace.dsl`, `source/structurizr_exports/` |
| **Draw.io Desktop** | `33.0.9` (`%LOCALAPPDATA%\Programs\draw.io\draw.io.exe`) | Editable high-level architecture, security/RLS trust boundaries, AI governance | `source/system_architecture.drawio`, `source/security_trust_boundaries.drawio`, `source/ai_ml_integration.drawio` |
| **Mermaid CLI (`mmdc`)** | `12.2.0` (`-p .doc-tools/puppeteer-edge.json`) | GitHub-native workflows, CI/CD, OOXML import pipeline, core DB ERD | `source/celery_redis_tasks.mmd`, `source/cicd_pipeline.mmd`, `source/excel_import_pipeline.mmd`, `source/database_erd_core.mmd` |
| **D2** | `v0.12.0` (`d2` on `PATH`) | Declarative solver and pipeline layout | `source/solver_architecture.d2` |
| **PlantUML** | `1.2026.10` (`plantuml.jar` + OpenJDK `25.0.5.1 LTS`) | Sequence and request lifecycle diagrams | `source/auth_rbac_sequence.puml`, `source/api_request_lifecycle.puml` |
| **Graphviz (`dot`) + `diagrams`** | `16.1.3` (`dot` binary) + Conda `architecture` | Generated deployment diagram and static dependency graphs (`src/lib` DOT, `pyreverse`) | `source/deployment_architecture.py`, `source/frontend_lib_dependencies.dot` |

## Verification Status (2026-12-30)

- `structurizr validate` → **exit 0**
- `structurizr inspect` → **exit 0**
- `mmdc` with system Edge config (`-p .doc-tools/puppeteer-edge.json`) → **PASS** (197 KB SVG)
- `d2` → **PASS** (32ms SVG)
- `plantuml` + OpenJDK `25.0.5.1` → **installed and version-verified**
- `draw.io.exe` → **installed (`33.0.9`)**
- `dot` (`16.1.3`) → **installed and version-verified** (explicit path added in `scripts/generate_diagrams.py`)
- `scripts/validate_diagrams.py` → **PASS**

## Visual Architecture Gallery (Rendered from Verified Sources)

### System Architecture (Draw.io `33.0.9`)

![System Architecture](assets/system_architecture.png)

### Security, Trust Boundaries & Tenant RLS (Draw.io `33.0.9`)

![Security and Trust Boundaries](assets/security_trust_boundaries.png)

### Auth & Redis 7 Session Revocation Sequence (PlantUML `1.2026.10`)

![Auth and RBAC Sequence](assets/auth_rbac_sequence.png)

### Core Multi-Tenant Database ERD — 21 Core / 78 Total Tables (Mermaid `12.2.0`)

![Core Database ERD](assets/database_erd_core.png)

### CP-SAT / LNS Solver Architecture (D2 `v0.12.0`)

![Solver Architecture](assets/solver_architecture.png)

### 3-Tier AI / ML & Multi-Agent Governance (Draw.io `33.0.9`)

![AI/ML Integration](assets/ai_ml_integration.png)

### Docker Compose Deployment Architecture (Python `diagrams` + Graphviz `16.1.3`)

![Deployment Architecture](assets/deployment_architecture.png)

## Mermaid Workaround

`mmdc 12.2.0` looks for `chrome-headless-shell 158.0.8127.88` in Puppeteer's cache. `scripts/generate_diagrams.py` now automatically passes `-p .doc-tools/puppeteer-edge.json` when present, reusing system Microsoft Edge with zero extra Chromium download.

Back to [Overview](index.md).
