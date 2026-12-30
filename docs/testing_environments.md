# Automatic pytest environments

From the repository root or `backend/`, activate the project's host environment and run pytest:

```powershell
conda activate heart
pytest
```

Plain `pytest` now collects the selected backend tests, assigns every test to exactly one environment, runs them and produces combined JUnit XML and JSON totals. It does not require manually exporting clone URLs or provider opt-in flags for the routed cases. A targeted invocation provisions only the environments needed by its selected cases.

## Routing

| Environment | Cases | Runtime |
|---|---|---|
| Backend | Ordinary tests and dependency-free clone URL guards | Existing `vfstr_backend` Python/venv |
| Host | Repository file checks, root launcher logger, P00 evidence-register guards, P07 bootstrap target guard and router unit tests | Current host interpreter, normally Conda `heart` |
| Clone | Phase 1A/B/C/D/E/G database-fixture cases and faculty database cleanliness | New disposable PostgreSQL/Redis pair; restricted `timetable_app` connection |
| Master | PostgreSQL master-configuration migration/concurrency and P02 policy lifecycle cases | Separate `master_test` database in the disposable server; migration setup uses its guarded administrative identity and policy application assertions use restricted roles |
| Services | Actual Laya HTTP and live Gemini tests | Backend interpreter contacting the configured services |

Clone routing uses each collected test's fixture dependencies. The ordinary target-parser unit tests stay in the backend environment instead of needlessly requiring a database.

The P07 bootstrap target guard imports helpers from the checkout-root `scripts/` directory. Since initial suite collection happens in the backend container before per-test lane selection, this test defers those imports until execution and runs in the host lane. The router supplies `TIMETABLE_TEST_REPO_ROOT` for that execution; no extra backend mount or container recreation is required.

All child runs use strict skip handling. A selected missing prerequisite is an error/failure; it cannot silently become a skipped success. The merger checks every selected node ID against executed JUnit identities, rejecting duplicates, missing cases and unexpected cases. Source hashes are recorded before and after the run; changes during execution make the result fail verification. Existing completed lane results are retained if a later environment cannot start.

## Prerequisites

- Use the host checkout and Conda `heart`, with Docker CLI access. Running automatic provisioning from the backend-only image cannot access host Docker; use `--local-only` there for direct tests.
- The application fleet must already be running, including `vfstr_backend`, `vfstr_postgres`, `vfstr_redis` and the configured Laya service. This workflow does not restart or redeploy application services.
- `vfstr_postgres` must contain the frozen `phase1_staging_clone` fixture at revision `20261111_tenant_fk_integrity`, with the representative data required by the clone tests. These historical contracts are not automatically rewritten to match a newer schema.
- Loopback ports **15433** and **16379** must be free while database tests run by default. If another routed run occupies them, `TIMETABLE_TEST_POSTGRES_PORT=16433` and `TIMETABLE_TEST_REDIS_PORT=16380` select the designated alternate pair. Concurrent runs must use distinct pairs; a run never reuses another run's databases.
- Live Gemini requires the backend's configured provider credentials and available quota. A selected Gemini case makes a real provider request. Laya requires the backend's existing `LAYA_SERVICE_URL` and ready model service.

## Isolation and cleanup

`scripts/timetable_test_environments.py` copies the explicitly named source clone using read-only `pg_dump`. It restores into a newly created, uniquely labelled server. Role setup, clone-only password resets and migration/concurrency tests occur only there. Assertions run under the restricted role required by each test. Temporary credentials are passed through process environments; they are not stored in report configuration or printed as command arguments.

The master test uses a separate restored database and can migrate it to current head without altering the frozen clone lane. Redis is also disposable. By default, the staging dump directory is removed after restore. Pass `--preserve-temp-artifacts` to keep the generated dump at `logs/pytest-environments/<run-id>/timetable-test-clone-<uuid>/fixture.dump`; `fixture_dump_manifest.json` records its path, size and SHA-256 immediately after `pg_dump`, and `database_provenance.json` records the final path and preservation status. After a run, the router **stops** only containers whose unique ownership labels match the run and preserves their filesystems; it does not remove containers, volumes, networks, or artifacts. `cleanup.json` records created, stopped, and removed resources. A forced process kill or host crash can prevent the stop operation; the manifest and labels identify this run's resources.

## Commands and reports

```powershell
# Full environment routing (the default)
pytest

# Routed suite while preserving generated database dumps and excluding the
# live Laya/Gemini service lane. The result is marked as an incomplete full
# suite, with exact excluded node IDs in excluded_services.json.
pytest --preserve-temp-artifacts --exclude-live-service-tests

# If another routed test run owns the default ports, use the reserved pair
$env:TIMETABLE_TEST_POSTGRES_PORT = "16433"
$env:TIMETABLE_TEST_REDIS_PORT = "16380"
pytest --preserve-temp-artifacts --exclude-live-service-tests

# Selected tests; only required environments start
pytest backend/tests/test_master_configuration_postgres.py
pytest backend/tests/test_laya_service_live.py
pytest -k "tenant_isolation"

# One merged JUnit file at a chosen host path
pytest --junitxml=logs/all-tests.xml

# Choose a report directory inside the logs mount
pytest --environments-report=logs/my-test-run

# Direct native pytest, without automatic provisioning
pytest --local-only backend/tests/test_wizard_policy_boundary.py
```

The default report directory is `logs/pytest-environments/<timestamp>-<unique-id>/`. An explicitly reused nonempty report directory gets a fresh child directory so stale XML cannot be mistaken for a new execution. It must be within `logs/`, which is already mounted read/write into the backend container.

Artifacts include `plan.json`, per-environment selections/logs/XML, `combined.xml`, `summary.json`, `source_provenance.json`, and, when databases are required, `database_provenance.json` and `cleanup.json`. The terminal prints combined passed/failed/error/skipped totals. The parent returns a nonzero exit code for test failures, unexpected skips, incomplete coverage, changed source or setup failures. An empty selection retains pytest's exit code 5. `summary.json` records preservation, the applied `-k` filter, exact excluded service test IDs, selected-plan coverage, and whether full-suite coverage is complete. `--exclude-live-service-tests` marks `full_suite_complete` false even if every selected test passes; it excludes the entire services lane and does not contact Laya or Gemini.

Automatic routing supports explicit backend test targets/node IDs, `-k`, `-m`, `-n` for the backend lane, per-environment `--maxfail` and merged `--junitxml`. An aborted lane also fails complete-coverage reconciliation; use `--local-only` for native global fail-fast/debugging behavior. Help, markers, fixtures and collect-only commands retain native pytest behavior without provisioning. Cache-based reruns, interactive debugging and custom ignore/deselect modes require `--local-only`; unsupported modes are rejected explicitly instead of being ignored.

`--local-only` retains the existing opt-in boundaries and may therefore skip external checks. The existing GitHub Actions unit job uses this explicit offline mode because it does not provision this machine's application fleet, frozen clone or live credentials. Automatic full-environment execution is verified on the host deployment; it does not claim a new fully provisioned CI integration job.

## Implementation references

- `conftest.py` and `backend/conftest.py`: startup registration from either working directory.
- `backend/tests/pytest_environment_router.py`: pytest hook, collection plan, selection and test identities.
- `scripts/timetable_pytest_runner.py`: subprocess orchestration, exact execution coverage and combined reports.
- `scripts/timetable_test_environments.py`: guarded disposable database resources.
- `backend/tests/test_pytest_environment_router.py`: negative routing/report/cleanup unit coverage.

The integration uses pytest's documented startup plugin discovery and command-line hooks: [pytest plugin discovery](https://docs.pytest.org/en/stable/how-to/writing_plugins.html#plugin-discovery-order-at-tool-startup) and [hook reference](https://docs.pytest.org/en/stable/reference/reference.html#pytest.hookspec.pytest_cmdline_main).
