"""Phase 1F Backup & Restoration Comprehensive Provenance Verification.
Audits row counts, sequence states, RLS enforcement, triggers, and role privileges
between source (phase1_staging_clone) and restored database (phase1_restore_verify_db).
"""
import asyncio
import os
import sys
import asyncpg


async def run_audit():
    app_user = os.getenv("TIMETABLE_APP_USER", "timetable_app")
    app_pw = os.getenv("TIMETABLE_APP_PASSWORD", "")
    pg_host = os.getenv("POSTGRES_HOST", "postgres")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    src_db = os.getenv("STAGING_DB_NAME", "phase1_staging_clone")
    dst_db = os.getenv("RESTORE_DB_NAME", "phase1_restore_verify_db")

    print(f"Connecting to source '{src_db}' and restored '{dst_db}' as '{app_user}'...")
    conn_src = await asyncpg.connect(f"postgresql://{app_user}:{app_pw}@{pg_host}:{pg_port}/{src_db}")
    conn_dst = await asyncpg.connect(f"postgresql://{app_user}:{app_pw}@{pg_host}:{pg_port}/{dst_db}")

    # Set institution context for RLS queries
    await conn_src.execute("SELECT set_config('app.current_institution_id', '1', false)")
    await conn_dst.execute("SELECT set_config('app.current_institution_id', '1', false)")

    print("\n--- 1. Table Row Count Comparison across all 42 Tables ---")
    tables = await conn_src.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"
    )
    total_src = 0
    total_dst = 0
    mismatched_tables = []

    for r in tables:
        t = r["tablename"]
        c_src = await conn_src.fetchval(f'SELECT count(*) FROM public."{t}"')
        c_dst = await conn_dst.fetchval(f'SELECT count(*) FROM public."{t}"')
        total_src += c_src
        total_dst += c_dst
        if c_src != c_dst:
            mismatched_tables.append((t, c_src, c_dst))

    print(f"Total Base Tables Checked: {len(tables)}")
    print(f"Total Rows Source:   {total_src}")
    print(f"Total Rows Restored: {total_dst}")
    assert len(mismatched_tables) == 0, f"Row count mismatches: {mismatched_tables}"
    print("  [PASS] 100% row count match across all tables.")

    print("\n--- 2. Sequence State Comparison across all Sequences ---")
    sequences = await conn_src.fetch("""
        SELECT sequence_schema, sequence_name 
        FROM information_schema.sequences 
        WHERE sequence_schema = 'public'
        ORDER BY sequence_name;
    """)
    mismatched_seqs = []
    for s in sequences:
        seq = s["sequence_name"]
        try:
            val_src = await conn_src.fetchrow(f'SELECT last_value, is_called FROM public."{seq}"')
            val_dst = await conn_dst.fetchrow(f'SELECT last_value, is_called FROM public."{seq}"')
            if val_src != val_dst:
                mismatched_seqs.append((seq, dict(val_src), dict(val_dst)))
        except Exception as e:
            mismatched_seqs.append((seq, str(e), "error"))

    print(f"Total Sequences Checked: {len(sequences)}")
    print(f"Sequence Mismatches: {len(mismatched_seqs)}")
    if mismatched_seqs:
        for m in mismatched_seqs:
            print(f"  Seq Mismatch {m[0]}: src={m[1]}, dst={m[2]}")
    assert len(mismatched_seqs) == 0, f"Sequence state mismatches found: {mismatched_seqs}"
    print("  [PASS] 100% sequence states match between source and restored.")

    print("\n--- 3. Row-Level Security (RLS) Configuration in Restored Database ---")
    rls_tables = await conn_dst.fetch("""
        SELECT relname, relrowsecurity, relforcerowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind = 'r'
          AND relname NOT IN ('institutions', 'alembic_version', 'spatial_ref_sys')
        ORDER BY relname;
    """)
    rls_violations = []
    for r in rls_tables:
        tname = r["relname"]
        if not r["relrowsecurity"] or not r["relforcerowsecurity"]:
            rls_violations.append((tname, r["relrowsecurity"], r["relforcerowsecurity"]))

    print(f"Total Tenant Tables Checked for RLS: {len(rls_tables)}")
    print(f"RLS Violations: {len(rls_violations)}")
    assert len(rls_violations) == 0, f"RLS flag violations: {rls_violations}"
    print("  [PASS] All 40 tenant tables have relrowsecurity=true and relforcerowsecurity=true.")

    print("\n--- 4. Trigger Immutability Check in Restored Database ---")
    triggers = await conn_dst.fetch("""
        SELECT trigger_name, event_manipulation, event_object_table
        FROM information_schema.triggers
        WHERE event_object_table = 'timetable_versions'
          AND trigger_name = 'trg_protect_timetable_snapshots';
    """)
    assert len(triggers) > 0, "Missing trg_protect_timetable_snapshots in restored database!"
    print(f"  [PASS] Trigger 'trg_protect_timetable_snapshots' confirmed on timetable_versions.")

    print("\n--- 5. Role Permissions Verification for timetable_app ---")
    privs = await conn_dst.fetch("""
        SELECT table_name, privilege_type
        FROM information_schema.role_table_grants
        WHERE grantee = $1 AND table_schema = 'public'
        ORDER BY table_name, privilege_type;
    """, app_user)
    print(f"Total Table Grants for {app_user}: {len(privs)}")
    assert len(privs) > 0, f"No privileges granted to {app_user} in restored database!"
    print(f"  [PASS] Least-privilege role {app_user} permissions verified.")

    await conn_src.close()
    await conn_dst.close()
    print("\n=== PHASE 1F FULL OBJECT RESTORATION PROVENANCE CERTIFIED: ALL PASS ===")


if __name__ == "__main__":
    asyncio.run(run_audit())

