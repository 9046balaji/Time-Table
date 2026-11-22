"""Restore the least-privilege tenant login resolver contract.

Revision ID: 20261118_login_resolver_acl
Revises: 20261118_calendar_pk_indexes
"""
from alembic import op


revision = "20261118_login_resolver_acl"
down_revision = "20261118_calendar_pk_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # This repair is safe for both normal migration histories (where phase 1D
    # established these grants) and schema-only restores (which omit owners
    # and ACLs). Fail closed if the expected domain roles are absent.
    op.execute("""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='timetable_auth_lookup') THEN
                RAISE EXCEPTION 'Required NOLOGIN role timetable_auth_lookup is missing';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='timetable_app') THEN
                RAISE EXCEPTION 'Required runtime role timetable_app is missing';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_auth_members
                 WHERE member=(SELECT oid FROM pg_roles WHERE rolname='timetable_app')
            ) THEN
                RAISE EXCEPTION 'timetable_app must not inherit from other roles';
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_auth_members
                 WHERE roleid=(SELECT oid FROM pg_roles WHERE rolname='timetable_auth_lookup')
                    OR member=(SELECT oid FROM pg_roles WHERE rolname='timetable_auth_lookup')
            ) THEN
                RAISE EXCEPTION 'timetable_auth_lookup must not have role memberships';
            END IF;
        END
        $$;
    """)
    op.execute("""
        ALTER ROLE timetable_auth_lookup
            NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT
    """)
    op.execute("""
        ALTER ROLE timetable_app
            LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT
    """)

    # Reset only this definer role's access to the two lookup tables, then
    # restore the six user columns and two parent-status columns it needs.
    op.execute("REVOKE ALL PRIVILEGES ON TABLE public.users, public.institutions FROM timetable_auth_lookup")
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_auth_lookup")
    op.execute("""
        GRANT SELECT (id, institution_id, email, password_hash, role, is_active)
        ON TABLE public.users TO timetable_auth_lookup
    """)
    op.execute("""
        GRANT SELECT (id, is_active)
        ON TABLE public.institutions TO timetable_auth_lookup
    """)

    # The resolver reads a table with FORCE ROW LEVEL SECURITY. Its owner must
    # therefore be the dedicated role granted the user lookup policy, not the
    # schema/bootstrap owner used while loading a schema-only baseline.
    op.execute("ALTER FUNCTION public.resolve_login_user(text) SECURITY DEFINER")
    op.execute("ALTER FUNCTION public.resolve_login_user(text) SET search_path TO pg_catalog")
    op.execute("ALTER FUNCTION public.resolve_login_user(text) OWNER TO timetable_auth_lookup")
    op.execute("REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM PUBLIC")
    op.execute("REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM timetable_auth_lookup")
    op.execute("REVOKE ALL PRIVILEGES ON FUNCTION public.resolve_login_user(text) FROM timetable_app")
    # A schema-only restore may leave an explicit EXECUTE entry for the role
    # that created the function. Remove every other direct grantee so the
    # resulting ACL is independent of the prior object owner.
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
                   AND acl.grantee <> (SELECT oid FROM pg_roles WHERE rolname='timetable_app')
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


def downgrade() -> None:
    # Retain current ACLs on downgrade; prior ACLs vary by database history
    # and must not be guessed.
    pass
