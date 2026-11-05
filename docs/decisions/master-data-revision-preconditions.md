# Master record revision preconditions

Date: 2026-11-05. Status: implemented, verification in progress.

The administration UI sends the record's `updated_at` value as `expected_updated_at` on updates. The API locks and reads the current record before comparing UTC-normalized timestamps. A stale request receives HTTP 409 without changing the record or committing audit history. Existing `updated_at` columns provide the token, so no migration is required.

Legacy automation clients may omit the precondition to preserve existing contracts. Such requests remain last-writer-wins and are not concurrency protected. The UI must preserve its loaded revision until a successful save or explicit reload. This is an update precondition, not immutable master snapshot/versioning for published timetables.
