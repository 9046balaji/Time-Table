# Transactional history for master configuration

Status: implemented, pending full runtime review. Date: 2026-11-05.

Use the existing `audit_logs` table rather than introducing a second history schema. Configuration service dependencies mark their SQLAlchemy session with the authenticated actor context. Session flush listeners capture changes to the eleven master tables only for marked sessions. Audit rows are written in the same transaction as the mutation, including CSV batches and dependent cohort updates.

`before_flush` captures attribute histories and deletions. `after_flush_postexec` records generated IDs and final default/timestamp values; SQLAlchemy commit performs the additional flush within the transaction. Rollback therefore discards both master mutations and audit rows. Solver/timetable persistence is outside this scope. No schema migration is required.

The actor follows the existing authentication policy, which supplies a development coordinator identity when no bearer token is present. That development fallback is not proof of production identity. Production authentication policy must be reviewed separately.

Reference: SQLAlchemy persistence event documentation, https://docs.sqlalchemy.org/en/20/orm/session_events.html#after-flush-postexec.
