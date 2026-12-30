# Deployment Guide

**Verified Revision:** `c0a63915` (`main`), `2026-12-30`
**Evidence:** `repo://docker-compose.yml`, `repo://backend/main.py#L83-L140`, `repo://RELEASE_CHECKLIST.md`
**Scope:** Static deployment configuration guide. Production cutover requires separate explicit authorization and clean release-gate evidence.

## Container Topology (`docker-compose.yml`)

Twelve service definitions exist in `docker-compose.yml` (**10** named containers plus **2** profile-gated utility entries: `migration` and `dispatch-reconciler`):

| Container / Profile | Role | Notes |
| --- | --- | --- |
| `vfstr_postgres` | PostgreSQL 16 primary database | Authoritative persisted state with forced RLS |
| `vfstr_pgbouncer` | Connection pooler | Session/transaction pooling for DB connections |
| `vfstr_redis` | Redis 7 broker, cache, and revocation store | Stores `auth:session-revocation:v1:*` keys |
| `vfstr_laya_cpu` | Laya CPU inference service (`profiles: ["laya"]`) | Protected service (CPU default from commit `e103cc4d`) |
| `vfstr_backend` | FastAPI ASGI backend | Checks schema parity at startup |
| `vfstr_celery_worker` | Celery worker pool | Async scheduling/repair/export jobs |
| `vfstr_celery_beat` | Celery beat scheduler | Periodic background schedules |
| `vfstr_frontend` | Next.js `16.5.3` UI server | Evaluates `ARG BACKEND_INTERNAL_URL` at build time |
| `vfstr_nginx` | Reverse proxy & edge gateway | Routes traffic and WebSocket upgrades |
| `vfstr_whatsapp_gateway` | WAHA WhatsApp gateway (`profiles: ["whatsapp"]`) | Substitute notification/webhook integration |
| `profiles: ["migration"]` | One-shot migration task | Explicitly invoked schema migration job |
| `profiles: ["dispatch-reconciler"]` | Dispatch reconciliation worker | Profile-gated background reconciler |

## Safe Targeted Rebuild Rule

Never run broad stack restarts, `docker compose down -v`, or touch protected Laya services (`vfstr_laya_gpu` / `vfstr_laya_cpu`) without explicit authorization:

```powershell
# Verify protected service ID and state before & after
docker ps -a --filter name=vfstr_laya --format "{{.ID}} {{.Names}} {{.Status}}"

# Rebuild only an affected non-protected service
docker compose build <service> && docker compose up -d --no-deps <service>
```

## Environment Configuration Contract

Do not commit or copy `.env` values. At revision `c0a63915`:

- `.env.example` defines **108** keys; local `.env` defines **44** keys (`73` example keys absent from `.env`; `9` `.env` keys absent from `.env.example`).
- Validate contract parity via `python scripts/check_environment_contract.py` before release.
- Production Compose (`docker-compose.prod.yml`) must supply explicit secrets (never rely on fallback defaults).

## Pre-Release Checklist Reference

See repository root `RELEASE_CHECKLIST.md` for pre-freeze static gates, immutable image SBOM/Trivy scans, isolated clone migration checks, and authorization-gated sign-offs.

Back to [Overview](index.md).
