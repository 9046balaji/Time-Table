# DevSecOps, CI/CD & Container Topology

**Evidence:** `repo://.github/workflows/ci.yml#L1-L80`, `repo://.github/workflows/security-scan.yml#L1-L80`, `repo://config/quality/.gitleaks.toml#L1-L50`, `repo://docker-compose.yml`
**Scope:** Static workflow and Compose inspection (no CI run or container mutation executed).

## GitHub Actions Workflows (8)

All inspected actions (`actions/checkout`, `actions/setup-python`, `actionlint`, `zizmor`, `hadolint`, `trufflehog`, `structurizr/structurizr`) are pinned by immutable **SHA-256 digest** or commit SHA:

1. `ci.yml` — Workflow lint (`actionlint`), workflow security (`zizmor --offline`), Dockerfile lint (`hadolint`), secret scan (`gitleaks`), lockfile audit, tests.
2. `security-scan.yml` — `trufflehog:3.99.8` verified secret scan, `bandit==1.9.4` SAST, `pip-audit==2.10.1` (blocking on `backend/requirements.txt` with documented `CVE-2026-137940` exception and on `docker/laya/requirements-laya-patched.txt`).
3. `codeql.yml` — `CodeQL Advanced` (`actions`, `javascript-typescript`, `python`) with SHA-pinned actions and least-privilege permissions.
4. `architecture-docs.yml` — Runs `extract_architecture.py`, `validate_diagrams.py`, and pinned Structurizr `validate`/`inspect`.
5. `advanced-quality.yml`, `docker-build-and-publish.yml`, `ghcr-cleanup.yml`, `nightly-security.yml`, `release-verify.yml`.

## Secret Allowlist Governance

`config/quality/.gitleaks.toml` extends default rules and narrowly scopes allowlists to caches/logs, two non-secret code constants (`GENERATION_PROVENANCE_KEY`, `leadership_faculty_period_1_2_ban`), and synthetic test fixtures.

## Docker Compose Container Names (10)

From `docker-compose.yml`:

- `vfstr_postgres`, `vfstr_redis`, `vfstr_pgbouncer`
- `vfstr_laya_cpu` (switched from `vfstr_laya_gpu` in commit `e103cc4d`)
- `vfstr_backend`, `vfstr_celery_worker`, `vfstr_celery_beat`
- `vfstr_frontend`, `vfstr_nginx`, `vfstr_whatsapp_gateway`

## Environment Manifest Reconciliation (Key Names Only — Zero Values)

- `.env.example`: **108** keys (`106` matched in Python/TS/Compose; remaining `2` are `DISABLE_STANDALONE` and `NODE_ENV`)
- `.env` (local, gitignored): **44** keys (`73` example keys absent locally; `9` legacy keys absent from `.env.example`: `COMPOSE_PROFILES`, `DEMO_LOGIN_PASSWORD_HASH`, `DEMO_LOGIN_USERNAME`, `NEXT_PUBLIC_DEMO_PASSWORD`, `NEXT_PUBLIC_DEMO_USERNAME`, `SOLVER_DEFAULT_TIMEOUT`, `SOLVER_MAX_WORKERS`, `VON_DEVICE`, `VON_MODEL_DIR`)

## Tracked Tooling Configs & Lockfiles (`config/docs/`)

- `config/docs/requirements-docs.lock.txt` — pinned Python docs env (`zensical==0.1.8`, `pdoc==16.0.0`, `griffe==2.5.0`)
- `config/docs/package.json` & `package-lock.json` — pinned Node docs env (`0 high`, `0 moderate`, `0 critical`, `4 low` transitive `katex`)
- `config/docs/cspell.json`, `.markdownlint-cli2.jsonc`, `.vale.ini`, `spectral.yaml`
- `docs/zensical.toml` & `docs/site/docs/*.md` — tracked authoritative site sources (build output goes to gitignored `.doc-tools/site/`)

Back to [Overview](index.md).
