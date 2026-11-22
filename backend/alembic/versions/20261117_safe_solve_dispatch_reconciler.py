"""Add least-privilege, RLS-preserving solve dispatch claim/finalize routines.

Revision ID: 20261117_dispatch_reconciler
Revises: 20261116_solve_dispatch
"""
from alembic import op


revision = "20261117_dispatch_reconciler"
down_revision = "20261116_solve_dispatch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The scheduler role has no login and no table privileges. Deployment
    # provisions a dedicated login and grants membership in this role; the
    # application role is deliberately not made a member.
    op.execute("""
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='timetable_dispatch_owner') THEN
            CREATE ROLE timetable_dispatch_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
        END IF;
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='timetable_dispatcher') THEN
            CREATE ROLE timetable_dispatcher NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
        END IF;
    END $$;
    """)
    op.execute("ALTER ROLE timetable_dispatch_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT")
    op.execute("ALTER ROLE timetable_dispatcher NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT")
    op.execute("REVOKE ALL ON SCHEMA public FROM timetable_dispatch_owner, timetable_dispatcher")
    op.execute("GRANT USAGE ON SCHEMA public TO timetable_dispatch_owner, timetable_dispatcher")
    op.execute("REVOKE ALL ON public.solve_jobs, public.solve_job_events FROM timetable_dispatch_owner, timetable_dispatcher")
    op.execute("""GRANT SELECT (id, institution_id, status, dispatch_attempts, dispatch_next_at,
        dispatch_lease_expires_at, dispatch_sent_at, dispatch_error, celery_task_id,
        event_sequence, created_at, updated_at) ON public.solve_jobs TO timetable_dispatch_owner""")
    op.execute("""GRANT UPDATE (dispatch_attempts, dispatch_next_at, dispatch_lease_expires_at,
        dispatch_sent_at, dispatch_error, celery_task_id, event_sequence, updated_at)
        ON public.solve_jobs TO timetable_dispatch_owner""")
    op.execute("""GRANT INSERT (institution_id, job_id, sequence, event_type, status, payload, created_at)
        ON public.solve_job_events TO timetable_dispatch_owner""")
    op.execute("GRANT USAGE, SELECT ON SEQUENCE public.solve_job_events_id_seq TO timetable_dispatch_owner")
    op.execute("DROP POLICY IF EXISTS solve_jobs_dispatch_owner_select ON public.solve_jobs")
    op.execute("""
    CREATE POLICY solve_jobs_dispatch_owner_select ON public.solve_jobs
        FOR SELECT TO timetable_dispatch_owner
        USING (status IN ('queued','running','candidate','validating','draft','published','failed','cancelled'));
    """)
    op.execute("DROP POLICY IF EXISTS solve_jobs_dispatch_owner_update ON public.solve_jobs")
    op.execute("""
    CREATE POLICY solve_jobs_dispatch_owner_update ON public.solve_jobs
        FOR UPDATE TO timetable_dispatch_owner
        USING (status IN ('queued','running','candidate','validating','draft','published','failed','cancelled'))
        WITH CHECK (status IN ('queued','running','candidate','validating','draft','published','failed','cancelled'));
    """)
    op.execute("DROP POLICY IF EXISTS solve_job_events_dispatch_owner_insert ON public.solve_job_events")
    op.execute("""
    CREATE POLICY solve_job_events_dispatch_owner_insert ON public.solve_job_events
        FOR INSERT TO timetable_dispatch_owner
        WITH CHECK (
            event_type IN ('dispatch_started','dispatch_submitted','dispatch_retry_scheduled','dispatch_exhausted')
            AND status IN ('queued','running','candidate','validating','draft','published','failed','cancelled')
        );
    """)

    op.execute("""
    CREATE FUNCTION public.claim_due_solve_dispatches(p_limit integer, p_lease_seconds integer)
    RETURNS TABLE(institution_id integer, job_id varchar, dispatch_attempt integer)
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER
    SET search_path = pg_catalog, public
    AS $dispatch_claim$
    DECLARE
        v_now timestamptz := clock_timestamp();
        v_max_attempts constant integer := 5;
    BEGIN
        IF p_limit IS NULL OR p_limit < 1 OR p_limit > 100 THEN
            RAISE EXCEPTION 'p_limit must be between 1 and 100' USING ERRCODE = '22023';
        END IF;
        IF p_lease_seconds IS NULL OR p_lease_seconds < 5 OR p_lease_seconds > 300 THEN
            RAISE EXCEPTION 'p_lease_seconds must be between 5 and 300' USING ERRCODE = '22023';
        END IF;

        WITH exhausted AS (
            UPDATE public.solve_jobs AS j
               SET dispatch_error = 'DISPATCH_RETRIES_EXHAUSTED',
                   dispatch_next_at = NULL,
                   dispatch_lease_expires_at = NULL,
                   event_sequence = j.event_sequence + 1,
                   updated_at = v_now
             WHERE j.status = 'queued'
               AND j.dispatch_attempts >= v_max_attempts
               AND (j.dispatch_next_at IS NULL OR j.dispatch_next_at <= v_now)
               AND (j.dispatch_lease_expires_at IS NULL OR j.dispatch_lease_expires_at <= v_now)
            RETURNING j.institution_id, j.id, j.event_sequence
        )
        INSERT INTO public.solve_job_events
            (institution_id, job_id, sequence, event_type, status, payload, created_at)
        SELECT e.institution_id, e.id, e.event_sequence, 'dispatch_exhausted', 'queued',
               jsonb_build_object('attempt', v_max_attempts), v_now
          FROM exhausted AS e;

        RETURN QUERY
        WITH candidates AS MATERIALIZED (
            SELECT j.institution_id, j.id
              FROM public.solve_jobs AS j
             WHERE j.status = 'queued'
               AND j.dispatch_attempts < v_max_attempts
               AND (j.dispatch_next_at IS NULL OR j.dispatch_next_at <= v_now)
               AND (j.dispatch_lease_expires_at IS NULL OR j.dispatch_lease_expires_at <= v_now)
             ORDER BY j.dispatch_next_at NULLS FIRST, j.created_at, j.institution_id, j.id
             FOR UPDATE OF j SKIP LOCKED
             LIMIT p_limit
        ), claimed AS (
            UPDATE public.solve_jobs AS j
               SET dispatch_attempts = j.dispatch_attempts + 1,
                   dispatch_lease_expires_at = v_now + make_interval(secs => p_lease_seconds),
                   dispatch_sent_at = NULL,
                   dispatch_error = NULL,
                   event_sequence = j.event_sequence + 1,
                   updated_at = v_now
              FROM candidates AS c
             WHERE j.institution_id = c.institution_id AND j.id = c.id
            RETURNING j.institution_id, j.id, j.dispatch_attempts, j.event_sequence,
                      j.status, j.created_at
        ), logged AS (
            INSERT INTO public.solve_job_events
                (institution_id, job_id, sequence, event_type, status, payload, created_at)
            SELECT c.institution_id, c.id, c.event_sequence, 'dispatch_started', c.status,
                   jsonb_build_object('attempt', c.dispatch_attempts), v_now
              FROM claimed AS c
        )
        SELECT c.institution_id, c.id, c.dispatch_attempts
          FROM claimed AS c
         ORDER BY c.created_at, c.institution_id, c.id;
    END;
    $dispatch_claim$;

    """)
    op.execute("""
    CREATE FUNCTION public.finish_solve_dispatch(
        p_institution_id integer, p_job_id varchar, p_attempt integer, p_error_code varchar DEFAULT NULL
    ) RETURNS boolean
    LANGUAGE plpgsql VOLATILE SECURITY DEFINER
    SET search_path = pg_catalog, public
    AS $dispatch_finish$
    DECLARE
        v_now timestamptz := clock_timestamp();
        v_status varchar(20);
        v_attempt integer;
        v_sequence integer;
        v_event_type varchar(24);
        v_next_at timestamptz;
    BEGIN
        IF p_institution_id IS NULL OR p_institution_id < 1 OR p_job_id IS NULL
           OR p_attempt IS NULL OR p_attempt < 1 OR p_attempt > 5 THEN
            RAISE EXCEPTION 'Invalid dispatch identity or attempt fence' USING ERRCODE = '22023';
        END IF;
        IF p_error_code IS NOT NULL AND p_error_code <> 'BROKER_ERROR' THEN
            RAISE EXCEPTION 'Unsupported dispatch error code' USING ERRCODE = '22023';
        END IF;

        SELECT j.status, j.dispatch_attempts INTO v_status, v_attempt
          FROM public.solve_jobs AS j
         WHERE j.institution_id = p_institution_id AND j.id = p_job_id
         FOR UPDATE;
        IF NOT FOUND OR v_attempt <> p_attempt THEN
            RETURN false;
        END IF;

        IF v_status <> 'queued' THEN
            RETURN false;
        END IF;

        IF p_error_code IS NULL THEN
            v_next_at := v_now + interval '60 seconds';
            v_event_type := 'dispatch_submitted';
            UPDATE public.solve_jobs
               SET dispatch_lease_expires_at = NULL,
                   dispatch_sent_at = v_now,
                   dispatch_next_at = v_next_at,
                   dispatch_error = NULL,
                   celery_task_id = COALESCE(celery_task_id, id),
                   event_sequence = event_sequence + 1,
                   updated_at = v_now
             WHERE institution_id = p_institution_id AND id = p_job_id
            RETURNING status, event_sequence INTO v_status, v_sequence;
        ELSE
            IF p_attempt >= 5 THEN
                v_event_type := 'dispatch_exhausted';
                v_next_at := NULL;
            ELSE
                v_event_type := 'dispatch_retry_scheduled';
                v_next_at := v_now + make_interval(secs => LEAST(power(2, p_attempt - 1)::integer, 60));
            END IF;
            UPDATE public.solve_jobs
               SET dispatch_lease_expires_at = NULL,
                   dispatch_sent_at = NULL,
                   dispatch_next_at = v_next_at,
                   dispatch_error = CASE WHEN p_attempt >= 5 THEN 'DISPATCH_RETRIES_EXHAUSTED' ELSE p_error_code END,
                   event_sequence = event_sequence + 1,
                   updated_at = v_now
             WHERE institution_id = p_institution_id AND id = p_job_id
            RETURNING status, event_sequence INTO v_status, v_sequence;
        END IF;

        INSERT INTO public.solve_job_events
            (institution_id, job_id, sequence, event_type, status, payload, created_at)
        VALUES (
            p_institution_id, p_job_id, v_sequence, v_event_type, v_status,
            CASE WHEN p_error_code IS NULL
                 THEN jsonb_build_object('attempt', p_attempt)
                 ELSE jsonb_build_object('attempt', p_attempt, 'error_code', p_error_code,
                                         'retry_at', v_next_at)
            END,
            v_now
        );
        RETURN true;
    END;
    $dispatch_finish$;

    """)
    op.execute("ALTER FUNCTION public.claim_due_solve_dispatches(integer, integer) OWNER TO timetable_dispatch_owner")
    op.execute("ALTER FUNCTION public.finish_solve_dispatch(integer, varchar, integer, varchar) OWNER TO timetable_dispatch_owner")
    op.execute("REVOKE ALL ON FUNCTION public.claim_due_solve_dispatches(integer, integer) FROM PUBLIC")
    op.execute("REVOKE ALL ON FUNCTION public.finish_solve_dispatch(integer, varchar, integer, varchar) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION public.claim_due_solve_dispatches(integer, integer) TO timetable_dispatcher")
    op.execute("GRANT EXECUTE ON FUNCTION public.finish_solve_dispatch(integer, varchar, integer, varchar) TO timetable_dispatcher")


def downgrade() -> None:
    # Stop the dedicated scheduler and revoke its external login membership
    # before downgrade. These NOLOGIN roles are otherwise inert after the
    # functions and policies are removed.
    op.execute("REVOKE EXECUTE ON FUNCTION public.claim_due_solve_dispatches(integer, integer) FROM PUBLIC, timetable_dispatcher")
    op.execute("REVOKE EXECUTE ON FUNCTION public.finish_solve_dispatch(integer, varchar, integer, varchar) FROM PUBLIC, timetable_dispatcher")
    op.execute("DROP FUNCTION public.finish_solve_dispatch(integer, varchar, integer, varchar)")
    op.execute("DROP FUNCTION public.claim_due_solve_dispatches(integer, integer)")
    op.execute("DROP POLICY IF EXISTS solve_job_events_dispatch_owner_insert ON public.solve_job_events")
    op.execute("DROP POLICY IF EXISTS solve_jobs_dispatch_owner_update ON public.solve_jobs")
    op.execute("DROP POLICY IF EXISTS solve_jobs_dispatch_owner_select ON public.solve_jobs")
    op.execute("REVOKE ALL ON public.solve_jobs, public.solve_job_events FROM timetable_dispatch_owner, timetable_dispatcher")
    op.execute("REVOKE ALL ON SEQUENCE public.solve_job_events_id_seq FROM timetable_dispatch_owner")
    op.execute("REVOKE ALL ON SCHEMA public FROM timetable_dispatch_owner, timetable_dispatcher")
    op.execute("DROP ROLE IF EXISTS timetable_dispatch_owner")
    # timetable_dispatcher is retained because an external deployment login
    # may still be a member. It has no privileges after function revocation.
