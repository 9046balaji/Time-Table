"""Restore restricted runtime table access omitted by schema-only restores.

Revision ID: 20261118_runtime_app_acl
Revises: 20261118_login_resolver_acl
"""
from alembic import op


revision = "20261118_runtime_app_acl"
down_revision = "20261118_login_resolver_acl"
branch_labels = None
depends_on = None


_PROTECTED_TABLE_REVOKES = (
    "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.institutions FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.solve_jobs FROM timetable_app",
    "REVOKE UPDATE, DELETE, TRUNCATE ON public.solve_job_events FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.agent_workflow_checkpoints FROM timetable_app",
    "REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_candidate_snapshots FROM timetable_app",
    "REVOKE UPDATE, DELETE, TRUNCATE ON public.agent_workflow_events FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.academic_policy_versions FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.academic_policy_events FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.substitute_offers FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.substitute_offer_outbox FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.calendar_publication_approvals FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.calendar_event_series FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.calendar_occurrence_mutations FROM timetable_app",
    "REVOKE DELETE, TRUNCATE ON public.calendar_exception_outbox FROM timetable_app",
)


def upgrade() -> None:
    # The frozen schema dump intentionally excludes ACLs. Re-establish the
    # documented Phase 1D/P10 runtime baseline before restoring table-specific
    # append-only and catalogue protections below.
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO timetable_app"
    )
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO timetable_app")

    # P10's production/bootstrap owner is codex. A retained schema-only restore
    # can instead have p08_retained_owner as the baseline owner and p08_bootstrap
    # as the Alembic executor. Include codex when present, the executing role,
    # and every owner of existing public relations so future objects receive
    # the same runtime baseline regardless of which supported path created them.
    op.execute("""
        DO $$
        DECLARE owner_name name;
        BEGIN
            FOR owner_name IN
                SELECT role_name FROM (
                    SELECT 'codex'::name AS role_name
                     WHERE EXISTS (SELECT 1 FROM pg_roles WHERE rolname='codex')
                    UNION
                    SELECT current_user::name
                    UNION
                    SELECT DISTINCT pg_get_userbyid(c.relowner)::name
                      FROM pg_class c
                      JOIN pg_namespace n ON n.oid=c.relnamespace
                     WHERE n.nspname='public'
                       AND c.relkind IN ('r','p','v','m','S','f')
                ) owners
                ORDER BY role_name
            LOOP
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                    'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO timetable_app',
                    owner_name
                );
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public '
                    'GRANT USAGE, SELECT ON SEQUENCES TO timetable_app',
                    owner_name
                );
            END LOOP;
        END
        $$;
    """)

    for statement in _PROTECTED_TABLE_REVOKES:
        op.execute(statement)

    op.execute("REVOKE CREATE ON SCHEMA public FROM timetable_app")

    # Preserve the resolver-only EXECUTE contract even if an imported schema
    # or previous owner left additional explicit function grantees behind.
    op.execute("REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM PUBLIC")
    op.execute(
        "REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM timetable_auth_lookup"
    )
    op.execute(
        "REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM timetable_app"
    )
    op.execute("""
        DO $$
        DECLARE grant_row record;
        BEGIN
            FOR grant_row IN
                SELECT DISTINCT acl.grantee, grantee_role.rolname
                  FROM pg_proc p
                  CROSS JOIN LATERAL aclexplode(p.proacl) acl
                  LEFT JOIN pg_roles grantee_role ON grantee_role.oid=acl.grantee
                 WHERE p.oid='public.resolve_login_user(text)'::regprocedure
                   AND acl.privilege_type='EXECUTE'
                   AND acl.grantee <> p.proowner
            LOOP
                IF grant_row.grantee=0 THEN
                    EXECUTE 'REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM PUBLIC';
                ELSE
                    EXECUTE format(
                        'REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM %I',
                        grant_row.rolname
                    );
                END IF;
            END LOOP;
        END
        $$;
    """)
    op.execute("GRANT EXECUTE ON FUNCTION public.resolve_login_user(text) TO timetable_app")

    # Treat the migration as an ACL repair contract, not a best-effort GRANT:
    # stop the upgrade if the runtime/definer identities or resolver ACL drift.
    op.execute("""
        DO $$
        DECLARE
            app_oid oid;
            lookup_oid oid;
        BEGIN
            SELECT oid INTO app_oid FROM pg_roles WHERE rolname='timetable_app';
            SELECT oid INTO lookup_oid FROM pg_roles WHERE rolname='timetable_auth_lookup';
            IF app_oid IS NULL OR lookup_oid IS NULL THEN
                RAISE EXCEPTION 'Required timetable runtime/auth lookup role is missing';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_roles WHERE oid=app_oid AND rolcanlogin
                  AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
                  AND NOT rolbypassrls AND NOT rolinherit
            ) THEN
                RAISE EXCEPTION 'timetable_app must remain a restricted LOGIN role';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_roles WHERE oid=lookup_oid AND NOT rolcanlogin
                  AND NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole
                  AND NOT rolbypassrls AND NOT rolinherit
            ) THEN
                RAISE EXCEPTION 'timetable_auth_lookup must remain a restricted NOLOGIN role';
            END IF;
            IF EXISTS (SELECT 1 FROM pg_auth_members WHERE member=app_oid)
               OR EXISTS (SELECT 1 FROM pg_auth_members WHERE roleid=lookup_oid OR member=lookup_oid) THEN
                RAISE EXCEPTION 'Runtime/auth lookup roles have an unexpected membership';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_proc p
                 WHERE p.oid='public.resolve_login_user(text)'::regprocedure
                   AND p.proowner=lookup_oid AND p.prosecdef
                   AND 'search_path=pg_catalog'=ANY(COALESCE(p.proconfig, ARRAY[]::text[]))
            ) THEN
                RAISE EXCEPTION 'resolve_login_user must remain SECURITY DEFINER owned by timetable_auth_lookup with pinned search_path';
            END IF;
            IF NOT has_function_privilege('timetable_app', 'public.resolve_login_user(text)', 'EXECUTE')
               OR EXISTS (
                    SELECT 1 FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) acl
                     WHERE p.oid='public.resolve_login_user(text)'::regprocedure
                       AND acl.privilege_type='EXECUTE'
                       AND acl.grantee NOT IN (p.proowner, app_oid)
               )
               OR EXISTS (
                    SELECT 1 FROM pg_proc p CROSS JOIN LATERAL aclexplode(p.proacl) acl
                     WHERE p.oid='public.resolve_login_user(text)'::regprocedure
                       AND acl.grantee=app_oid AND acl.privilege_type='EXECUTE' AND acl.is_grantable
               ) THEN
                RAISE EXCEPTION 'resolve_login_user EXECUTE must be granted only to timetable_app (plus owner) without grant option';
            END IF;
        END
        $$;
    """)


def downgrade() -> None:
    """Runtime ACL restoration is forward-only; prior ACLs vary by database history and must not be guessed."""
    pass
