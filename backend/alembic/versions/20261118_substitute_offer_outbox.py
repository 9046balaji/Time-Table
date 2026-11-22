"""Create durable tenant-scoped substitute offer and send-outbox tables.

Revision ID: 20261118_substitute_offer_outbox
Revises: 20261118_cal_mut_approval
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "20261118_substitute_offer_outbox"
down_revision = "20261118_cal_mut_approval"
branch_labels = None
depends_on = None


def _json_type():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def _enable_tenant_table(table: str) -> None:
    op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE public.{table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""CREATE POLICY {table}_tenant ON public.{table}
        USING (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)
        WITH CHECK (institution_id = NULLIF(current_setting('app.current_institution_id', true), '')::integer)""")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON public.{table} TO timetable_app")
    op.execute(f"REVOKE DELETE, TRUNCATE ON public.{table} FROM timetable_app")
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE public.{table}_id_seq TO timetable_app")


def upgrade():
    op.create_table(
        "substitute_offers",
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("version_id", sa.Integer(), nullable=False),
        sa.Column("timetable_entry_id", sa.Integer(), sa.ForeignKey("timetable_entries.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("session_id", sa.Integer(), nullable=False),
        sa.Column("original_faculty_id", sa.Integer(), nullable=True),
        sa.Column("candidate_faculty_id", sa.Integer(), nullable=False),
        sa.Column("recipient_phone", sa.String(length=32), nullable=False),
        sa.Column("original_faculty_name", sa.String(length=255), nullable=True),
        sa.Column("candidate_name", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("slot_snapshot", _json_type(), nullable=False),
        sa.Column("candidate_queue", _json_type(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("parent_offer_id", sa.Integer(), nullable=True),
        sa.Column("source_version_token", sa.Integer(), nullable=False),
        sa.Column("source_snapshot_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="PENDING_SEND"),
        sa.Column("token_key_id", sa.String(length=32), nullable=False),
        sa.Column("token_nonce", sa.String(length=64), nullable=False),
        sa.Column("token_digest", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("response_action", sa.String(length=8), nullable=True),
        sa.Column("response_sender", sa.String(length=32), nullable=True),
        sa.Column("response_digest", sa.String(length=64), nullable=True),
        sa.Column("response_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("response_result", _json_type(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("institution_id", "id", name="uq_substitute_offers_inst_id"),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_substitute_offers_idempotency"),
        sa.UniqueConstraint("institution_id", "token_digest", name="uq_substitute_offers_token_digest"),
        sa.ForeignKeyConstraint(["institution_id", "version_id"], ["timetable_versions.institution_id", "timetable_versions.id"], name="fk_substitute_offers_version_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "session_id"], ["agent_sessions.institution_id", "agent_sessions.id"], name="fk_substitute_offers_session_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "candidate_faculty_id"], ["faculty.institution_id", "faculty.id"], name="fk_substitute_offers_candidate_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "parent_offer_id"], ["substitute_offers.institution_id", "substitute_offers.id"], name="fk_substitute_offers_parent_tenant", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["institution_id", "original_faculty_id"], ["faculty.institution_id", "faculty.id"], name="fk_substitute_offers_original_tenant", ondelete="RESTRICT"),
        sa.CheckConstraint("source_version_token > 0", name="ck_substitute_offer_source_token"),
        sa.CheckConstraint("length(source_snapshot_sha256) = 64", name="ck_substitute_offer_source_digest"),
        sa.CheckConstraint("length(token_digest) = 64", name="ck_substitute_offer_token_digest"),
        sa.CheckConstraint("status IN ('PENDING_SEND','PENDING','RESPONSE_QUEUED','PROCESSING','ACCEPTED','REJECTED','CASCADED','EXPIRED','CANCELLED','SEND_AMBIGUOUS','RESPONSE_FAILED')", name="ck_substitute_offer_status"),
        sa.CheckConstraint("response_action IS NULL OR response_action IN ('ACCEPT','REJECT')", name="ck_substitute_offer_response_action"),
        sa.CheckConstraint("(response_action IS NULL AND response_sender IS NULL AND response_digest IS NULL AND response_received_at IS NULL) OR (response_action IS NOT NULL AND response_sender IS NOT NULL AND response_digest IS NOT NULL AND response_received_at IS NOT NULL)", name="ck_substitute_offer_response_evidence"),
    )
    op.create_index("ix_substitute_offers_institution_id", "substitute_offers", ["institution_id"])
    op.create_index("ix_substitute_offers_id", "substitute_offers", ["id"])
    op.create_index("ix_substitute_offers_ready", "substitute_offers", ["institution_id", "status", "expires_at"])
    op.create_index("ix_substitute_offers_entry", "substitute_offers", ["institution_id", "timetable_entry_id", "status"])
    op.create_index("ix_substitute_offers_parent", "substitute_offers", ["institution_id", "parent_offer_id"])

    op.create_table(
        "substitute_offer_outbox",
        sa.Column("institution_id", sa.Integer(), sa.ForeignKey("institutions.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("offer_id", sa.Integer(), nullable=False),
        sa.Column("message_kind", sa.String(length=24), nullable=False, server_default="OFFER"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_token", sa.String(length=64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_message_id", sa.String(length=255), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("institution_id", "id", name="uq_substitute_offer_outbox_inst_id"),
        sa.UniqueConstraint("institution_id", "idempotency_key", name="uq_substitute_offer_outbox_idempotency"),
        sa.ForeignKeyConstraint(["institution_id", "offer_id"], ["substitute_offers.institution_id", "substitute_offers.id"], name="fk_substitute_offer_outbox_offer_tenant", ondelete="RESTRICT"),
        sa.CheckConstraint("message_kind IN ('OFFER','CONFIRMATION','REJECTION')", name="ck_substitute_offer_outbox_kind"),
        sa.CheckConstraint("status IN ('PENDING','CLAIMED','SENDING','RETRY','COMPLETED','AMBIGUOUS','DEAD')", name="ck_substitute_offer_outbox_status"),
        sa.CheckConstraint("attempts >= 0", name="ck_substitute_offer_outbox_attempts"),
    )
    op.create_index("ix_substitute_offer_outbox_institution_id", "substitute_offer_outbox", ["institution_id"])
    op.create_index("ix_substitute_offer_outbox_id", "substitute_offer_outbox", ["id"])
    op.create_index("ix_substitute_offer_outbox_ready", "substitute_offer_outbox", ["status", "next_attempt_at"])

    _enable_tenant_table("substitute_offers")
    _enable_tenant_table("substitute_offer_outbox")

    op.execute("""CREATE FUNCTION public.guard_substitute_offer_history() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'Substitute offer history is retained' USING ERRCODE = '55000';
            END IF;
            IF ROW(NEW.institution_id, NEW.version_id, NEW.timetable_entry_id, NEW.session_id,
                   NEW.original_faculty_id, NEW.candidate_faculty_id, NEW.recipient_phone,
                   NEW.original_faculty_name, NEW.candidate_name, NEW.reason, NEW.slot_snapshot,
                   NEW.candidate_queue, NEW.source_version_token, NEW.source_snapshot_sha256,
                   NEW.parent_offer_id,
                   NEW.token_key_id, NEW.token_nonce, NEW.idempotency_key,
                   NEW.expires_at, NEW.created_at)
               IS DISTINCT FROM
               ROW(OLD.institution_id, OLD.version_id, OLD.timetable_entry_id, OLD.session_id,
                   OLD.original_faculty_id, OLD.candidate_faculty_id, OLD.recipient_phone,
                   OLD.original_faculty_name, OLD.candidate_name, OLD.reason, OLD.slot_snapshot,
                   OLD.candidate_queue, OLD.source_version_token, OLD.source_snapshot_sha256,
                   OLD.parent_offer_id,
                   OLD.token_key_id, OLD.token_nonce, OLD.idempotency_key,
                   OLD.expires_at, OLD.created_at) THEN
                RAISE EXCEPTION 'Substitute offer identity and source snapshot are immutable' USING ERRCODE = '55000';
            END IF;
            IF NEW.token_digest IS DISTINCT FROM OLD.token_digest
               AND NOT (OLD.token_digest = repeat('0', 64)
                        AND NEW.token_digest <> repeat('0', 64)) THEN
                RAISE EXCEPTION 'Substitute offer token digest is immutable after issuance' USING ERRCODE = '55000';
            END IF;
            IF OLD.response_action IS NOT NULL AND ROW(NEW.response_action, NEW.response_sender,
                NEW.response_digest, NEW.response_received_at) IS DISTINCT FROM ROW(OLD.response_action,
                OLD.response_sender, OLD.response_digest, OLD.response_received_at) THEN
                RAISE EXCEPTION 'Substitute response evidence is immutable' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END; $$""")
    op.execute("""CREATE TRIGGER substitute_offer_history_guard
        BEFORE UPDATE OR DELETE ON public.substitute_offers
        FOR EACH ROW EXECUTE FUNCTION public.guard_substitute_offer_history()""")
    op.execute("""CREATE FUNCTION public.reject_substitute_offer_truncate() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN RAISE EXCEPTION 'Substitute offer history cannot be truncated' USING ERRCODE = '55000'; END; $$""")
    op.execute("""CREATE TRIGGER substitute_offers_no_truncate
        BEFORE TRUNCATE ON public.substitute_offers FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_substitute_offer_truncate()""")
    op.execute("""CREATE TRIGGER substitute_offer_outbox_no_truncate
        BEFORE TRUNCATE ON public.substitute_offer_outbox FOR EACH STATEMENT
        EXECUTE FUNCTION public.reject_substitute_offer_truncate()""")


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT 1 FROM public.substitute_offers LIMIT 1)
           OR EXISTS (SELECT 1 FROM public.substitute_offer_outbox LIMIT 1) THEN
            RAISE EXCEPTION 'Refusing to drop substitute offer history or delivery intent' USING ERRCODE = '55000';
        END IF;
    END; $$""")
    op.execute("DROP TRIGGER substitute_offer_outbox_no_truncate ON public.substitute_offer_outbox")
    op.execute("DROP TRIGGER substitute_offers_no_truncate ON public.substitute_offers")
    op.execute("DROP TRIGGER substitute_offer_history_guard ON public.substitute_offers")
    op.execute("DROP FUNCTION public.reject_substitute_offer_truncate()")
    op.execute("DROP FUNCTION public.guard_substitute_offer_history()")
    for table in ("substitute_offer_outbox", "substitute_offers"):
        op.execute(f"DROP POLICY {table}_tenant ON public.{table}")
        op.execute(f"ALTER TABLE public.{table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL PRIVILEGES ON public.{table} FROM timetable_app")
        op.execute(f"REVOKE ALL PRIVILEGES ON SEQUENCE public.{table}_id_seq FROM timetable_app")
    op.drop_table("substitute_offer_outbox")
    op.drop_table("substitute_offers")
