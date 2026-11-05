# Database uniqueness for institutional configuration

Date: 2026-11-05. Status: migration prepared.

Application checks cannot prevent concurrent duplicate academic periods or multiple current academic periods. Add unique indexes for `(year, semester)`, a partial singleton index for `is_current = true`, and a case-insensitive unique branch code index matching the existing API contract. Change the model default for a new academic period to non-current. Switching current period explicitly flushes the previous current flag before setting the replacement flag.

The repository did not contain an Alembic migration directory although Alembic is a declared dependency. Introduce an additive first revision targeting the existing schema. It does not delete or repair duplicate records. Index creation must fail and roll back if existing data violates an invariant, so an administrator can review those records. Fresh databases created from current metadata already have the indexes; `IF NOT EXISTS` makes this revision safe for both setup paths.

Apply with `heart` Python: `python -m alembic -c backend/alembic.ini upgrade head`. Review generated SQL first using `upgrade head --sql`. Production migration application and PostgreSQL concurrency verification remain separate gates from SQLite integration tests.
