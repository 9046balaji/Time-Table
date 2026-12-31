# Workflow reference

Generated from GitHub Actions. Check event filters and conditional steps in each linked file before treating a missing artifact as a failure. A job can block a merge only if repository rules require it.

## `Timetable Architecture Documentation Check`

[architecture-docs.yml](https://github.com/9046balaji/Time-Table/blob/main/.github/workflows/architecture-docs.yml) runs on `pull_request, workflow_dispatch`.

- `validate-architecture-docs` — `Checkout repository` → `Set up Python 3.12` → `Set up Node.js 22` → `Run documentation drift, validator & negative tests` → `Build Zensical documentation site (pinned lockfile)` → `Lint documentation, spelling & OpenAPI contract (pinned lockfile)` → `Validate & Inspect Structurizr DSL (Pinned Digest)`

## `Timetable CI`

[ci.yml](https://github.com/9046balaji/Time-Table/blob/main/.github/workflows/ci.yml) runs on `push, pull_request`.

- `lint-workflows-and-dockerfiles` — `Check out repository` → `Validate workflow syntax with actionlint` → `Audit workflow security with Zizmor` → `Lint backend and frontend Dockerfiles with Hadolint`

- `secret-scan-and-lockfile-audit` — `Check out repository` → `Scan backend and frontend source trees for secrets (Gitleaks, redacted)` → `Scan backend/uv.lock for known vulnerabilities (OSV-Scanner)` → `Upload redacted secret and lockfile scan reports`
  - Artifact `secret-and-lockfile-reports`

- `backend-code-quality` — `Check out repository` → `Set up Python 3.11` → `Restore Mypy and Ruff caches` → `Install Ruff, Mypy, Type Stubs & Bandit` → `Check backend code style and bugs (Ruff)` → `Check backend static types (Mypy)` → `Check backend security issues (Bandit medium/high)` → `Upload backend lint, type, and Bandit reports`
  - Artifact `backend-lint-and-type-reports`

- `multi-tenant-portability-check` — `Check out repository` → `Set up Python 3.11` → `Set up Node.js 24` → `Install frontend dependencies` → `Install hardcoding scanner dependencies` → `Enforce multi-tenant portability guards` → `Upload portability scan inventory`
  - Artifact `hardcoding-portability-inventory`

- `frontend-quality-and-tests` — `Check out repository` → `Set up Node.js 24` → `Install frontend dependencies` → `Audit production frontend dependencies (blocking)` → `Audit all frontend dependencies (advisory)` → `Check TypeScript types` → `Run ESLint` → `Run Oxlint` → `Check unused files and exports with Knip (advisory)` → `Run frontend unit tests` → `Upload frontend build output on failure`
  - Artifact `frontend-failure-artifacts`

- `backend-unit-tests` — `Check out repository` → `Set up Python 3.11` → `Verify documented environment variable contract` → `Restore Python virtual environment cache` → `Install backend and test dependencies` → `Activate Python virtual environment` → `Check Python dependency consistency (pip check)` → `Run sharded offline pytest suite with coverage` → `Upload pytest JUnit and coverage reports`
  - Artifact `pytest-shard-${{ matrix.shard }}-reports`

- `database-and-redis-integration-tests` — `Check out repository` → `Set up Python 3.11` → `Install backend and test dependencies` → `Verify single Alembic migration head` → `Run PostgreSQL & Redis isolation and recovery tests` → `Upload PostgreSQL & Redis test report`
  - Artifact `pytest-pg-redis-reports`

- `ci-summary` — `Download all pytest reports` → `Publish unified CI summary`

## `CodeQL Advanced`

[codeql.yml](https://github.com/9046balaji/Time-Table/blob/main/.github/workflows/codeql.yml) runs on `push, pull_request, schedule`.

- `analyze` — `Checkout repository` → `Initialize CodeQL` → `Run manual build steps` → `Perform CodeQL Analysis`

## `Timetable Docker`

[docker-build-and-publish.yml](https://github.com/9046balaji/Time-Table/blob/main/.github/workflows/docker-build-and-publish.yml) runs on `push, pull_request, workflow_dispatch`.

- `build-scan-and-publish` — `Check out repository` → `Set up QEMU for multi-architecture builds` → `Set up Docker Buildx` → `Generate container image tags and labels (${{ matrix.display_name }})` → `Build local candidate image (${{ matrix.display_name }})` → `Generate CycloneDX SBOM (${{ matrix.display_name }})` → `Upload CycloneDX SBOM artifact (${{ matrix.display_name }})` → `Scan candidate image for critical and high vulnerabilities (${{ matrix.display_name }})` → `Sign in to GitHub Container Registry` → `Sign in to Docker Hub (when configured)` → `Tag and publish scanned image (${{ matrix.display_name }})` → `Publish multi-arch image (${{ matrix.display_name }})` → `Attest build provenance for GHCR image (${{ matrix.display_name }})`
  - Artifact `sbom-${{ matrix.component }}`

## `Timetable GHCR Cleanup`

[ghcr-cleanup.yml](https://github.com/9046balaji/Time-Table/blob/main/.github/workflows/ghcr-cleanup.yml) runs on `schedule, workflow_dispatch`.

- `prune-old-ghcr-versions` — `Prune old untagged and SHA-only versions (${{ matrix.package }})`

## `Timetable Security`

[security-scan.yml](https://github.com/9046balaji/Time-Table/blob/main/.github/workflows/security-scan.yml) runs on `push, pull_request`.

- `security-and-dependency-audit` — `Check out repository` → `Set up Python 3.11` → `Install Bandit and pip-audit` → `Scan repository for verified secrets (TruffleHog)` → `Scan backend Python code for security issues (Bandit)` → `Audit backend Python dependencies (pip-audit)` → `Audit patched Laya CPU dependencies (pip-audit, blocking)` → `Scan Dockerfiles and Compose files for misconfigurations (Trivy)` → `Upload security scan reports`
  - Artifact `security-scan-reports`
