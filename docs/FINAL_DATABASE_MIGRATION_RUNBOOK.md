# Final Database Migration Runbook (`20261203_inst_provision_fn` -> `20261214_shift_profile_fk`)

**Status:** Rehearsed cleanly on an isolated PostgreSQL 16 restore of `timetable_db`; **NOT YET EXECUTED ON LIVE `timetable_db`** (requires explicit user authorization per `AGENTS.md` §5).

---

## 1. Current State & Rehearsal Evidence

- **Live `timetable_db` revision:** `20261203_inst_provision_fn`
- **Repository Alembic head:** `20261214_shift_profile_fk` (`backend/alembic/versions/20261214_canonical_shift_profile_fk.py`)
- **Isolated Rehearsal (`logs/quality_closeout_20261218T105316/migration_rehearsal.log`):**
  - `pg_dump` -> `createdb` -> `pg_restore --exit-on-error` -> `alembic upgrade head`: **exit 0 in 2.11s**
  - `alembic downgrade 20261203_inst_provision_fn`: **exit 0**
  - `alembic upgrade head`: **exit 0**
  - **Backfill counts on restored data:**
    - `section_profiles`: `19 / 19` (`100%`)
    - `institution_period_config`: `114 / 114` (`100%`)
    - `time_slots`: `54 / 108` (`54` year-scoped slots matched; `54` legacy/unscoped rows left `NULL` intentionally where `academic_year_id` does not uniquely match)
- **Important Role Requirement:** DDL (`ALTER TABLE calendar_shifts ADD CONSTRAINT ...`) requires the **table owner role (`vfstr`)**, not the restricted runtime app role (`vfstr_app`), which fails with `InsufficientPrivilegeError: must be owner of table calendar_shifts`.

---

## 2. Preflight Checks (Read-Only)

1. Confirm `vfstr_postgres` is healthy and check current revision:
   ```powershell
   docker exec vfstr_postgres psql -U vfstr -d timetable_db -c "SELECT version_num FROM alembic_version;"
   ```
2. Verify Alembic single head in `vfstr_backend`:
   ```powershell
   docker exec vfstr_backend alembic heads
   ```
3. Confirm no active long-running solve/write transactions on `timetable_db`.

---

## 3. Backup, External Storage & Checksum Validation (Mandatory Before Live Upgrade)

1. Take a custom-format backup inside `vfstr_postgres`, copy it off-container to external/host backup storage, and record its SHA-256 checksum:
   ```powershell
   docker exec vfstr_postgres pg_dump -U vfstr -F c -f /tmp/timetable_db_pre_20261214.dump timetable_db
   docker cp vfstr_postgres:/tmp/timetable_db_pre_20261214.dump .\backups\timetable_db_pre_20261214.dump
   Get-FileHash .\backups\timetable_db_pre_20261214.dump -Algorithm SHA256
   ```
2. Validate the dump into a temporary database before touching `timetable_db` (and verify `pg_restore --list` / row counts):
   ```powershell
   docker exec vfstr_postgres createdb -U vfstr timetable_db_verify_backup
   docker exec vfstr_postgres pg_restore -U vfstr -d timetable_db_verify_backup --no-owner --role=vfstr --exit-on-error /tmp/timetable_db_pre_20261214.dump
   docker exec vfstr_postgres dropdb -U vfstr timetable_db_verify_backup
   ```

---

## 4. Migration Execution, Lock/Timeout Strategy & Owner Separation (Requires Explicit Authorization)

- **Owner-Role Separation:** Execute DDL strictly with the **table owner role (`vfstr`)**, never the restricted runtime role (`vfstr_app` / `timetable_app`), and never grant DDL ownership to the runtime role.
- **Lock & Statement Timeouts:** Bound DDL lock acquisition (`lock_timeout = 5000ms`) and statement runtime (`statement_timeout = 120000ms`) during a low-traffic window so queued queries do not pile up behind `ACCESS EXCLUSIVE` locks.
- **Application Compatibility:** Deploy the `20261214`-compatible backend (`ON DELETE SET NULL (shift_profile_id)`) only after the schema upgrade completes, or keep `vfstr_backend` stopped/drained during the ~2–5s DDL window because the updated ORM selects `time_slots.shift_profile_id`.

```powershell
# Inside vfstr_backend with DATABASE_URL pointing to the owner role (vfstr):
$env:PGOPTIONS = "-c lock_timeout=5000 -c statement_timeout=120000"
alembic upgrade head
```

**Expected Schema Changes:**
- Adds unique constraint `uq_calendar_shifts_inst_id` on `calendar_shifts (institution_id, id)`.
- Adds nullable integer column `shift_profile_id`, index `ix_<table>_shift_profile_id`, and **column-scoped** composite FK `FOREIGN KEY (institution_id, shift_profile_id) REFERENCES calendar_shifts (institution_id, id) ON DELETE SET NULL (shift_profile_id)` on:
  - `section_profiles` (`fk_section_profiles_shift_composite`)
  - `institution_period_config` (`fk_period_config_shift_composite`)
  - `time_slots` (`fk_time_slots_shift_composite`)
  *(Verified on isolated PostgreSQL 16 via `verify_fixed_fk.py` that deleting a parent `calendar_shifts` row sets `shift_profile_id = NULL` while preserving `institution_id`.)*
- Best-effort backfills `shift_profile_id` where a unique tenant/year-scoped `calendar_shifts` row matches, leaving ambiguous (`COUNT(*) > 1`) or legacy unscoped (`54/108` `time_slots`) rows `NULL`.

---

## 5. Post-Migration Checks & Rollback Limitations

1. Verify `alembic_version` == `20261214_shift_profile_fk` and verify `pg_get_constraintdef` shows `ON DELETE SET NULL (shift_profile_id)` for all three FKs.
2. Inspect any un-backfilled (`shift_profile_id IS NULL`) rows in `section_profiles`, `institution_period_config`, and `time_slots`.
3. Re-run `test_p18_genuine_backup_restore.py` (`host` lane) to confirm restored ORM readback succeeds.
4. **Rollback & Post-Traffic Limitations:**
   - **Pre-traffic rollback:** Run `alembic downgrade 20261203_inst_provision_fn` (verified `exit 0` on restored DB) **and** roll back the backend image to the pre-`20261214` ORM if needed.
   - **Post-traffic limitation:** Once live traffic writes rows relying on `shift_profile_id`, running `alembic downgrade` drops the `shift_profile_id` columns and composite FKs permanently; any shift-profile associations created without legacy `shift_code` synchronization would be lost unless restored from the verified pre-migration dump (`.\backups\timetable_db_pre_20261214.dump`).

---

## 6. Host-Lane Test Triage Summary (`test_p18` & `test_p19`)

| Test | Observed Failure | Root Cause | Disposition |
|---|---|---|---|
| `test_p18_genuine_backup_restore` | `column time_slots.shift_profile_id does not exist` | Live `timetable_db` is at `20261203_inst_provision_fn`; `vfstr_backend` ORM expects `20261214_shift_profile_fk` | Resolves upon authorized live migration |
| `test_p19_live_canonical_demand_1622_periods` | `1618 != 1622` | Live `timetable_db` `section_subjects` currently sums to `1618` periods (`401` rows) | Historical snapshot drift (`1622` -> `1618`) |
| `test_p19_live_v89_is_current_with_5_sections` | `ValueError` (empty result) | No `timetable_versions` row has `is_current = true` (`V89`/id `260` absent) | Historical live-DB state assumption |
| `test_p19_live_latest_class_coverage_component_demand_parity` | `2` mismatches on V297 | `section_subjects` IDs `455` (`I BS(DS) 22LB001`) and `456` (`I MSC(DS) 22LB001`) now have `0` lecture slots vs `2` each when V297 was generated (`1622` vs `1618`) | Historical data drift after V297 generation |
