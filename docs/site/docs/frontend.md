# Frontend Architecture

**Evidence:** `repo://frontend/package.json#L1-L49`, `frontend/src/app/**/page.tsx`
**Scope:** Static source inspection (no browser run executed in this pass).

## Pinned Dependencies

From `frontend/package.json`:

- Framework: `next` `16.5.3`, `react` `19.3.1`, `react-dom` `19.3.1`
- State & data: `zustand` `^4.5.5`, `axios` `^1.23.0`
- UI & charts: `lucide-react` `^0.446.0`, `recharts` `^2.12.7`, `motion` `^14.14.0`, `tailwindcss` `^3.4.13`
- Language & tooling: `typescript` `^5.6.2`, `eslint` `9.39.5`, `eslint-config-next` `16.5.3`, `oxlint` `^1.99.0`, `knip` `^6.58.0`
- Testing: `vitest` `4.1.12`, `@testing-library/react` `^16.3.2`, `@playwright/test` `^1.61.1`, `jsdom` `^31.3.0`

## Verified App Router Pages (17)

1. `/` — Dashboard
2. `/academic-policies` — Academic policy approvals
3. `/agent` — Autonomous agent console
4. `/ai-scheduler` — Guided AI scheduler wizard
5. `/analytics` — Visual analytics
6. `/analytics/reports` — Scheduled analytics reports
7. `/analytics/scenarios` — What-if scenario sandbox
8. `/configure` — Master data configuration
9. `/constraints` — Rules and constraints
10. `/export` — Multi-format export hub
11. `/import` — Workbook import
12. `/onboarding` — Institution onboarding
13. `/schedule` — Timetable workspace grid
14. `/self-service` — Self-service submissions
15. `/settings` — System settings
16. `/substitute` — Substitute management
17. `/telemetry` — Telemetry hub

> **Drift note:** `README.md` documents only 8 pages and claims Next.js `14.2`. `PRODUCT.md` also claims Next.js `14`. `docs/architecture/README.md` (2026-12-26) listed 15 pages before `/academic-policies` or recent routes pushed the count to 17.

## Core Library Graph (Refreshed 2026-12-30)

Refreshed via `scripts/extract_frontend_deps.py` (`docs/architecture/evidence/frontend_lib_dependencies.json`): `frontend/src/lib/` contains **29** TypeScript modules, **20** internal edges, and **0 circular dependencies**.

Back to [Overview](index.md).
