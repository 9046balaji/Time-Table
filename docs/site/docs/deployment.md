# Install and monitor an isolated deployment

These instructions describe an operator rehearsal. Use a dedicated Docker host with private networking, persistent PostgreSQL storage, separate backups and no conflicting container names. Obtain approval for the target environment.

## Prepare the target

1. Review `docker-compose.yml` and the intended overlay. Verify ports, DNS, TLS termination and the build-time frontend backend URL. Keep database and broker endpoints private.
2. Supply secrets through controlled storage. Separate application, authentication lookup and migration access. Review [configuration keys](configuration.md) and `docs/PRODUCTION_CONFIGURATION_CONTRACT.md`.
3. Run `docker compose config --services` and check container names and volume ownership. Stop on a collision. Record protected container identity and state before and after adjacent work with `docker ps -a --filter name=vfstr_laya`.

Never create, rebuild, restart or replace `laya_cpu`, `vfstr_laya_cpu`, `laya_gpu` or `vfstr_laya_gpu`. Leave optional inference and messaging profiles disabled. Avoid stack-wide startup or teardown.

## Bootstrap from a clean checkout

The tracked `scripts/p07_postgres_bootstrap.py` is the canonical guarded bootstrap helper for a clean checkout. Use a separate PostgreSQL 16 instance on loopback port 15433. Have the database owner create an empty database named `p07_fresh_` followed by twelve lowercase hexadecimal characters. Set `P07_BOOTSTRAP_DATABASE_URL` privately with the `postgresql+asyncpg` driver and the designated test administrator. Supply `TIMETABLE_APP_PASSWORD` as at least 32 random ASCII alphanumeric characters.

Run `python scripts/p07_postgres_bootstrap.py --bootstrap`. It verifies the SHA-256-pinned frozen baseline (`backend/alembic/bootstrap/phase1_clone_20261111_schema.sql`), creates `timetable_app` with `TIMETABLE_APP_PASSWORD` on fresh initialization only (never rotating an existing role's password), checks existing role attributes and memberships, stamps `20261111_tenant_fk_integrity`, runs `alembic upgrade head` (verified to `20261229_solver_execution` in `6.27s`), and verifies a separate `timetable_app` login (`app_role_login_verified: true`). It refuses populated databases (`exit 2`).

**Note:** `scripts/p07_postgres_bootstrap.py` is explicitly guarded for disposable loopback/P10 test databases (`p07_fresh_<12 hex>`). Production provisioning requires a separately approved database-owner runbook and credential store.

The local script `scripts/bootstrap_fresh_db.py` is gitignored, absent from clean checkouts, skips existing role-attribute validation, and lacks target-database guards. Do not rely on it or track it without resolving those gaps.

## Initialize an empty test database

Use a database administrator on an empty PostgreSQL 16 target. Confirm the host and database independently.

1. Run `docker compose up -d --no-deps postgres redis`. Wait for both services to accept connections.
2. Run the tracked bootstrap procedure above (or, for an already-bootstrapped database, run `docker compose --profile migration run --rm --no-deps migrator`).
3. Have the platform owner load an approved synthetic institution fixture. The account CLI requires an active record. Confirm its short name and supply the initial password through the named environment variable. In isolated PG16 rehearsal, this CLI succeeded directly under `timetable_app`.

```powershell
python backend/scripts/provision_accounts.py super-admin --institution-short-name $env:TEST_INSTITUTION --email $env:TEST_ADMIN_EMAIL --password-env INITIAL_SUPER_ADMIN_PW
```

Remove temporary secret material. If the institution cannot be resolved, verify its status before retrying.

## Operational acceptance and open decisions

| Capability | Status (2026-12-31) | Notes |
| --- | --- | --- |
| Clean bootstrap (`p07_postgres_bootstrap.py`) | Rehearsed (isolated PG16.14) | Single head `20261229_solver_execution`; `TIMETABLE_APP_PASSWORD` assigned on fresh role creation only and login verified (`app_role_login_verified: true`); populated-DB refusal passed (`exit 2`). |
| Super-admin provisioning CLI | Rehearsed (isolated PG16.14) | `provision_accounts.py super-admin` succeeded under `timetable_app` against an active institution record. |
| Backup and restore (`pg_dump`/`pg_restore`) | Rehearsed (isolated PG16.14) | `80/80` table row-count parity (`0` mismatches across 10 populated tables) and post-restore RLS CRUD checks passed; see [recovery](recovery.md). |
| Redis failure & Celery worker restart | Rehearsed (isolated) | Redis stop returned `503` on `/api/v1/auth/me` and recovered to `200`; Celery worker kill/restart preserved Redis `PONG` and recovered `inspect ping` → `pong`. Mid-solve interrupted-job replay remains open. |
| Production SLOs, RPO/RTO targets, on-call | Undefined (operator decision) | Do not fabricate targets; formalize with the service owner before production certification. |

## Start and observe

Use reviewed images and application credentials. Start each tier only after its dependencies are healthy.

```powershell
docker compose up -d --no-deps pgbouncer
docker compose up -d --no-deps backend celery_worker
docker compose up -d --no-deps frontend nginx
docker compose ps
Invoke-RestMethod "$env:API_ORIGIN/health"
Invoke-RestMethod "$env:API_ORIGIN/ready"
Invoke-RestMethod "$env:API_ORIGIN/ready/jobs"
```

Use an origin that routes these probes to FastAPI. Verify status and body. A responding process can still have unavailable dependencies or workers. Check [sign-in](apis.md), a scoped read, rejection of a foreign record and completion of a synthetic job.

Monitor error rates, latency, pool waits, oldest queued work, job completion time, unmet demand and backup age. Compare against the environment's service objectives. For regressions, stop promotion and use the [incident index](runbooks.md).

## Upgrade a component

Record the prior digest and schema revision. Rehearse migrations and [restore](recovery.md) on a clone. With maintenance approval and a verified administrator URL, run `docker compose --profile migration run --rm --no-deps migrator`. Check the resulting Alembic revision before starting consumers.

For a frontend-only build run `docker compose build frontend` and then `docker compose up -d --no-deps frontend`. Repeat sign-in and a scoped read. If checks fail, follow the [rollback procedure](recovery.md#roll-back-a-release).
