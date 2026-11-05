# Cross-table ordering for master mutations

Date: 2026-11-05. Status: implemented; PostgreSQL runtime gate pending.

Renaming a section or venue can update combined cohorts and anchor aliases in the same transaction. Locking a parent record and then its dependents is not a globally consistent order across those different operations. Canonical row ID ordering alone cannot prevent a section → cohort versus cohort → section cycle.

All mutation requests entering the configuration API therefore acquire one PostgreSQL transaction advisory lock before acquiring any entity row locks. This serializes the low-volume administration write path across API workers. Queries and solver execution are not serialized by this guard. Batch row IDs still lock in ascending order, and revision checks still reject stale editors after acquiring the guard. The lock is released by commit/rollback, not by process memory.

SQLite test databases use their normal transaction behavior. Direct database scripts and other services that bypass the configuration API are not covered by this protocol; they must use the same guard if they mutate master records concurrently. Live PostgreSQL verification is required before claiming full cross-process concurrency coverage.
