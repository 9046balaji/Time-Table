"""Add an audited proposal and approval workflow for one occurrence.

Revision ID: 20261118_calendar_mutation_approval
Revises: 20261117_calendar_exception
"""
from alembic import op
import sqlalchemy as sa


revision = "20261118_cal_mut_approval"
down_revision = "20261117_calendar_exception"
branch_labels = None
depends_on = None


def upgrade():
    # The preceding P14 migration was never deployed with authoritative rows.
    # Existing rows lack proposal/actor/duration evidence and cannot be safely
    # upgraded by guessing those values.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM public.calendar_event_series LIMIT 1)
               OR EXISTS (SELECT 1 FROM public.calendar_occurrence_mutations LIMIT 1)
               OR EXISTS (SELECT 1 FROM public.calendar_publication_approvals LIMIT 1)
               OR EXISTS (SELECT 1 FROM public.calendar_exception_outbox LIMIT 1) THEN
                RAISE EXCEPTION 'Calendar occurrence history exists without approval/duration evidence; reconcile it before this migration'
                    USING ERRCODE = '55000';
            END IF;
        END; $$
    """)

    op.add_column("calendar_event_series", sa.Column("local_end_time", sa.String(8), nullable=False))

    op.add_column("calendar_occurrence_mutations", sa.Column("proposed_by", sa.Integer(), nullable=False))
    op.add_column("calendar_occurrence_mutations", sa.Column("proposal_reason", sa.Text(), nullable=False))
    op.add_column("calendar_occurrence_mutations", sa.Column("proposal_sha256", sa.String(64), nullable=False))
    op.add_column("calendar_occurrence_mutations", sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("calendar_occurrence_mutations", sa.Column("decision_by", sa.Integer(), nullable=True))
    op.add_column("calendar_occurrence_mutations", sa.Column("decision_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("calendar_occurrence_mutations", sa.Column("decision_ref", sa.String(128), nullable=True))
    op.add_column("calendar_occurrence_mutations", sa.Column("decision_provenance", sa.Text(), nullable=True))
    op.add_column("calendar_occurrence_mutations", sa.Column("decision_idempotency_key", sa.String(128), nullable=True))
    op.add_column("calendar_occurrence_mutations", sa.Column("decision_sha256", sa.String(64), nullable=True))
    op.drop_constraint("ck_calendar_mutation_status", "calendar_occurrence_mutations", type_="check")
    op.create_check_constraint(
        "ck_calendar_mutation_status", "calendar_occurrence_mutations",
        "status IN ('PENDING','APPROVED','REJECTED')",
    )
    op.create_check_constraint(
        "ck_calendar_mutation_revision", "calendar_occurrence_mutations", "revision > 0",
    )
    op.create_check_constraint(
        "ck_calendar_mutation_proposal_digest", "calendar_occurrence_mutations",
        "length(proposal_sha256) = 64",
    )
    op.create_check_constraint(
        "ck_calendar_mutation_decision_digest", "calendar_occurrence_mutations",
        "decision_sha256 IS NULL OR length(decision_sha256) = 64",
    )
    op.create_check_constraint(
        "ck_calendar_mutation_decision_evidence", "calendar_occurrence_mutations",
        "(status = 'PENDING' AND decision_by IS NULL AND decision_at IS NULL AND decision_ref IS NULL "
        "AND decision_provenance IS NULL AND decision_idempotency_key IS NULL AND decision_sha256 IS NULL "
        "AND approval_ref IS NULL AND approved_by IS NULL AND approved_at IS NULL) OR "
        "(status = 'APPROVED' AND decision_by IS NOT NULL AND decision_at IS NOT NULL AND decision_ref IS NOT NULL "
        "AND decision_provenance IS NOT NULL AND decision_idempotency_key IS NOT NULL AND decision_sha256 IS NOT NULL "
        "AND approval_ref = decision_ref AND approved_by = decision_by AND approved_at = decision_at) OR "
        "(status = 'REJECTED' AND decision_by IS NOT NULL AND decision_at IS NOT NULL AND decision_ref IS NOT NULL "
        "AND decision_provenance IS NOT NULL AND decision_idempotency_key IS NOT NULL AND decision_sha256 IS NOT NULL "
        "AND approval_ref IS NULL AND approved_by IS NULL AND approved_at IS NULL)",
    )
    op.create_unique_constraint(
        "uq_calendar_mutation_decision_idempotency", "calendar_occurrence_mutations",
        ["institution_id", "decision_idempotency_key"],
    )

    for table in (
        "calendar_publication_approvals", "calendar_event_series",
        "calendar_occurrence_mutations", "calendar_exception_outbox",
    ):
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
        op.execute(f"""CREATE POLICY {table}_tenant ON public.{table}
            USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)""")
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON public.{table} TO timetable_app")
        op.execute(f"REVOKE DELETE, TRUNCATE ON public.{table} FROM timetable_app")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE public.{table}_id_seq TO timetable_app")

    op.execute("""CREATE FUNCTION public.reject_calendar_approval_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'Calendar publication approval is immutable' USING ERRCODE = '55000'; END; $$""")
    op.execute("""CREATE TRIGGER calendar_publication_approvals_immutable
        BEFORE UPDATE OR DELETE ON public.calendar_publication_approvals
        FOR EACH ROW EXECUTE FUNCTION public.reject_calendar_approval_mutation()""")
    op.execute("""CREATE TRIGGER calendar_publication_approvals_no_truncate
        BEFORE TRUNCATE ON public.calendar_publication_approvals
        FOR EACH STATEMENT EXECUTE FUNCTION public.reject_calendar_approval_mutation()""")

    op.execute("""CREATE FUNCTION public.guard_calendar_occurrence_decision() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Calendar occurrence proposals and decisions are retained' USING ERRCODE = '55000';
            END IF;
            IF OLD.status <> 'PENDING' OR NEW.status NOT IN ('APPROVED','REJECTED') THEN
                RAISE EXCEPTION 'Only a pending calendar occurrence can receive one final decision' USING ERRCODE = '55000';
            END IF;
            IF ROW(NEW.institution_id, NEW.series_id, NEW.occurrence_start, NEW.replacement_start,
                   NEW.replacement_end, NEW.summary, NEW.room, NEW.faculty, NEW.proposed_by,
                   NEW.proposal_reason, NEW.proposal_sha256, NEW.idempotency_key)
               IS DISTINCT FROM
               ROW(OLD.institution_id, OLD.series_id, OLD.occurrence_start, OLD.replacement_start,
                   OLD.replacement_end, OLD.summary, OLD.room, OLD.faculty, OLD.proposed_by,
                   OLD.proposal_reason, OLD.proposal_sha256, OLD.idempotency_key) THEN
                RAISE EXCEPTION 'Calendar occurrence proposal fields are immutable' USING ERRCODE = '55000';
            END IF;
            IF NEW.revision <> OLD.revision + 1 OR NEW.decision_by IS NULL OR NEW.decision_at IS NULL
               OR NEW.decision_ref IS NULL OR NEW.decision_provenance IS NULL
               OR NEW.decision_idempotency_key IS NULL OR NEW.decision_sha256 IS NULL THEN
                RAISE EXCEPTION 'Calendar occurrence decision requires actor, evidence and next revision' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END; $$""")
    op.execute("""CREATE TRIGGER calendar_occurrence_decision_guard
        BEFORE UPDATE OR DELETE ON public.calendar_occurrence_mutations
        FOR EACH ROW EXECUTE FUNCTION public.guard_calendar_occurrence_decision()""")
    op.execute("""CREATE FUNCTION public.reject_calendar_truncate() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'Calendar approval history cannot be truncated' USING ERRCODE = '55000'; END; $$""")
    op.execute("""CREATE TRIGGER calendar_occurrence_mutations_no_truncate
        BEFORE TRUNCATE ON public.calendar_occurrence_mutations
        FOR EACH STATEMENT EXECUTE FUNCTION public.reject_calendar_truncate()""")
    op.execute("""CREATE FUNCTION public.reject_calendar_outbox_payload_mutation() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Calendar outbox identity and payload are immutable' USING ERRCODE = '55000';
            ELSIF ROW(NEW.institution_id, NEW.mutation_id, NEW.sequence, NEW.idempotency_key,
                      NEW.ical_payload, NEW.payload_digest, NEW.created_at)
                  IS DISTINCT FROM
                  ROW(OLD.institution_id, OLD.mutation_id, OLD.sequence, OLD.idempotency_key,
                      OLD.ical_payload, OLD.payload_digest, OLD.created_at) THEN
                RAISE EXCEPTION 'Calendar outbox identity and payload are immutable' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END; $$""")
    op.execute("""CREATE TRIGGER calendar_exception_outbox_payload_immutable
        BEFORE UPDATE OR DELETE ON public.calendar_exception_outbox
        FOR EACH ROW EXECUTE FUNCTION public.reject_calendar_outbox_payload_mutation()""")
    op.execute("""CREATE TRIGGER calendar_exception_outbox_no_truncate
        BEFORE TRUNCATE ON public.calendar_exception_outbox
        FOR EACH STATEMENT EXECUTE FUNCTION public.reject_calendar_truncate()""")


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM public.calendar_event_series LIMIT 1)
           OR EXISTS (SELECT 1 FROM public.calendar_occurrence_mutations LIMIT 1)
           OR EXISTS (SELECT 1 FROM public.calendar_exception_outbox LIMIT 1)
           OR EXISTS (SELECT 1 FROM public.calendar_publication_approvals LIMIT 1) THEN
            RAISE EXCEPTION 'Refusing to drop calendar approval history or outbox rows' USING ERRCODE = '55000';
        END IF;
    END; $$""")
    op.execute("DROP TRIGGER calendar_exception_outbox_no_truncate ON public.calendar_exception_outbox")
    op.execute("DROP TRIGGER calendar_exception_outbox_payload_immutable ON public.calendar_exception_outbox")
    op.execute("DROP FUNCTION public.reject_calendar_outbox_payload_mutation()")
    op.execute("DROP TRIGGER calendar_occurrence_decision_guard ON public.calendar_occurrence_mutations")
    op.execute("DROP TRIGGER calendar_occurrence_mutations_no_truncate ON public.calendar_occurrence_mutations")
    op.execute("DROP FUNCTION public.reject_calendar_truncate()")
    op.execute("DROP FUNCTION public.guard_calendar_occurrence_decision()")
    op.execute("DROP TRIGGER calendar_publication_approvals_no_truncate ON public.calendar_publication_approvals")
    op.execute("DROP TRIGGER calendar_publication_approvals_immutable ON public.calendar_publication_approvals")
    op.execute("DROP FUNCTION public.reject_calendar_approval_mutation()")
    for table in (
        "calendar_publication_approvals", "calendar_event_series",
        "calendar_occurrence_mutations", "calendar_exception_outbox",
    ):
        op.execute(f"DROP POLICY {table}_tenant ON public.{table}")
        op.execute(f"ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL PRIVILEGES ON public.{table} FROM timetable_app")
        op.execute(f"REVOKE ALL PRIVILEGES ON SEQUENCE public.{table}_id_seq FROM timetable_app")

    op.drop_constraint("uq_calendar_mutation_decision_idempotency", "calendar_occurrence_mutations", type_="unique")
    op.drop_constraint("ck_calendar_mutation_decision_evidence", "calendar_occurrence_mutations", type_="check")
    op.drop_constraint("ck_calendar_mutation_decision_digest", "calendar_occurrence_mutations", type_="check")
    op.drop_constraint("ck_calendar_mutation_proposal_digest", "calendar_occurrence_mutations", type_="check")
    op.drop_constraint("ck_calendar_mutation_revision", "calendar_occurrence_mutations", type_="check")
    op.drop_constraint("ck_calendar_mutation_status", "calendar_occurrence_mutations", type_="check")
    op.create_check_constraint("ck_calendar_mutation_status", "calendar_occurrence_mutations",
                               "status IN ('PENDING','APPROVED','REJECTED','CANCELLED')")
    for column in (
        "decision_sha256", "decision_idempotency_key", "decision_provenance", "decision_ref",
        "decision_at", "decision_by", "revision", "proposal_sha256", "proposal_reason", "proposed_by",
    ):
        op.drop_column("calendar_occurrence_mutations", column)
    op.drop_column("calendar_event_series", "local_end_time")
