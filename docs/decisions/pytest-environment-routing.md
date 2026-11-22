# Automatic environment routing for pytest

Status: implemented at the user's request, 2026-11-16.

The backend unit runner previously skipped database, host-file and live-service checks whose prerequisites exist in different environments. A successful backend-only pytest exit therefore omitted required verification. The user requested one pytest command that runs those cases automatically in their required environments.

Use a local pytest startup plugin to collect selected test identities and fixture dependencies, then dispatch each selected case exactly once to backend, host, disposable clone, disposable master-database or connected-service subprocesses. The parent remains responsible for resource lifetime and report aggregation, so the existing child process exit workaround cannot bypass parent cleanup. Require a complete, duplicate-free execution identity set and reject unexpected skips. Record source hashes to detect concurrent edits. Current user constraint: preserve resources; after a routed run, stop only uniquely labelled disposable containers and retain their filesystems and artifacts.

Use only an explicit frozen staging clone as the read source. Restore it into a new labelled PostgreSQL server, with isolated Redis and restricted assertion roles. Migrations and master-data mutations use a separate disposable database. Preserve schema revision contracts instead of changing historical tests to accommodate arbitrary live targets. Application services and production data are not changed by provisioning.

The default host command is `pytest`. Native direct execution remains available as `--local-only`, including the existing offline CI job. Host launches require the running application fleet, representative frozen clone and configured live-provider credentials. Missing prerequisites fail visibly. Live Gemini checks can consume quota. Fixed, guarded disposable ports deliberately refuse conflicting concurrent jobs.

The implementation is test infrastructure. It does not approve academic policies, certify model quality or grant production publication rights. Existing scoped policy mocks and real rejection tests retain their respective purposes.
