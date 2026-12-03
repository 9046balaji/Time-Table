"""Remove standalone calendar ID indexes duplicated by primary-key indexes.

Revision ID: 20261202_calendar_pk_dedup
Revises: 20261202_timeslot_shift_uq
"""
from typing import Sequence, Union

from alembic import op


revision: str = "20261202_calendar_pk_dedup"
down_revision: Union[str, Sequence[str], None] = "20261202_timeslot_shift_uq"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_INDEXES = (
    ("calendar_publication_approvals", "ix_calendar_publication_approvals_id"),
    ("calendar_event_series", "ix_calendar_event_series_id"),
    ("calendar_occurrence_mutations", "ix_calendar_occurrence_mutations_id"),
    ("calendar_exception_outbox", "ix_calendar_exception_outbox_id"),
)


def upgrade() -> None:
    # Drop only the known standalone index when PostgreSQL confirms it is an
    # unfiltered, non-unique single-key index identical to that table's PK.
    # Missing indexes are harmless; a differently shaped index fails closed
    # for manual catalog review rather than being removed speculatively.
    op.execute("""
        DO $$
        DECLARE
            item record;
            table_oid oid;
            index_name_count integer;
            expected_name_count integer;
            named_index record;
            primary_key_index record;
        BEGIN
            FOR item IN
                SELECT * FROM (VALUES
                    ('calendar_publication_approvals', 'ix_calendar_publication_approvals_id'),
                    ('calendar_event_series', 'ix_calendar_event_series_id'),
                    ('calendar_occurrence_mutations', 'ix_calendar_occurrence_mutations_id'),
                    ('calendar_exception_outbox', 'ix_calendar_exception_outbox_id')
                ) AS expected(table_name, index_name)
            LOOP
                SELECT tbl.oid INTO table_oid
                FROM pg_catalog.pg_class tbl
                JOIN pg_catalog.pg_namespace ns ON ns.oid = tbl.relnamespace
                WHERE ns.nspname = 'public' AND tbl.relname = item.table_name;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Refusing calendar index cleanup: expected table public.% is missing',
                        item.table_name;
                END IF;

                SELECT count(*)::integer,
                       count(*) FILTER (WHERE ns.nspname = 'public'
                           AND rel.relkind = 'i' AND idx.indrelid = table_oid)::integer
                INTO index_name_count, expected_name_count
                FROM pg_catalog.pg_class rel
                JOIN pg_catalog.pg_namespace ns ON ns.oid = rel.relnamespace
                LEFT JOIN pg_catalog.pg_index idx ON idx.indexrelid = rel.oid
                WHERE rel.relname = item.index_name;
                IF index_name_count > 0 AND (index_name_count <> 1 OR expected_name_count <> 1) THEN
                    RAISE EXCEPTION 'Refusing calendar index cleanup: relation name % exists outside expected public.%.%',
                        item.index_name, item.table_name, item.index_name;
                END IF;
                IF index_name_count = 0 THEN
                    CONTINUE;
                END IF;

                SELECT idx.indexrelid, idx.indisprimary AS is_primary,
                       idx.indisunique AS is_unique, idx.indnatts AS attribute_count,
                       idx.indnkeyatts AS key_count,
                       idx.indpred IS NULL AS is_unfiltered,
                       idx.indexprs IS NULL AS has_no_expressions,
                       idx.indisvalid AS is_valid, idx.indisready AS is_ready,
                       idx.indkey::text AS key_vector,
                       idx.indclass::text AS opclass_vector,
                       idx.indcollation::text AS collation_vector,
                       idx.indoption::text AS option_vector,
                       am.amname AS access_method,
                       (SELECT att.attname
                        FROM unnest(idx.indkey) WITH ORDINALITY AS idx_attr(attnum, position)
                        JOIN pg_catalog.pg_attribute att
                          ON att.attrelid = idx.indrelid AND att.attnum = idx_attr.attnum
                        WHERE idx_attr.position = 1) AS first_key_name
                INTO named_index
                FROM pg_catalog.pg_index idx
                JOIN pg_catalog.pg_class ix ON ix.oid = idx.indexrelid
                JOIN pg_catalog.pg_am am ON am.oid = ix.relam
                WHERE idx.indrelid = table_oid
                  AND ix.relname = item.index_name;

                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Refusing calendar index cleanup: expected public.%.% is missing from pg_index',
                        item.table_name, item.index_name;
                END IF;

                SELECT idx.indnkeyatts AS key_count, idx.indkey::text AS key_vector,
                       idx.indclass::text AS opclass_vector,
                       idx.indcollation::text AS collation_vector,
                       idx.indoption::text AS option_vector,
                       am.amname AS access_method,
                       idx.indisvalid AS is_valid, idx.indisready AS is_ready,
                       (SELECT att.attname
                        FROM unnest(idx.indkey) WITH ORDINALITY AS idx_attr(attnum, position)
                        JOIN pg_catalog.pg_attribute att
                          ON att.attrelid = idx.indrelid AND att.attnum = idx_attr.attnum
                        WHERE idx_attr.position = 1) AS first_key_name
                INTO primary_key_index
                FROM pg_catalog.pg_index idx
                JOIN pg_catalog.pg_class ix ON ix.oid = idx.indexrelid
                JOIN pg_catalog.pg_am am ON am.oid = ix.relam
                WHERE idx.indrelid = table_oid
                  AND idx.indisprimary;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Refusing to drop %.%: table primary key was not found',
                        item.table_name, item.index_name;
                END IF;

                IF primary_key_index.key_count <> 1
                   OR named_index.is_primary
                   OR named_index.is_unique
                   OR named_index.attribute_count <> 1
                   OR named_index.key_count <> 1
                   OR named_index.first_key_name <> 'id'
                   OR NOT named_index.is_unfiltered
                   OR NOT named_index.has_no_expressions
                   OR NOT named_index.is_valid OR NOT named_index.is_ready
                   OR named_index.access_method <> 'btree'
                   OR named_index.key_vector <> primary_key_index.key_vector
                   OR named_index.opclass_vector <> primary_key_index.opclass_vector
                   OR named_index.collation_vector <> primary_key_index.collation_vector
                   OR named_index.option_vector <> primary_key_index.option_vector
                   OR named_index.first_key_name <> primary_key_index.first_key_name
                   OR primary_key_index.first_key_name <> 'id'
                   OR NOT primary_key_index.is_valid OR NOT primary_key_index.is_ready
                   OR primary_key_index.access_method <> 'btree' THEN
                    RAISE EXCEPTION 'Refusing to drop %.%: catalog definition is not a duplicate of its single-column primary key',
                        item.table_name, item.index_name;
                END IF;

                EXECUTE format('DROP INDEX public.%I', item.index_name);
            END LOOP;
        END $$
    """)


def downgrade() -> None:
    # Restore the prior ORM-generated standalone indexes. Repeated downgrades
    # tolerate an already-present exact equivalent; a name/definition conflict
    # fails closed instead of accepting or replacing a different index.
    op.execute("""
        DO $$
        DECLARE
            item record;
            table_oid oid;
            index_name_count integer;
            expected_name_count integer;
            named_index record;
            primary_key_index record;
        BEGIN
            FOR item IN
                SELECT * FROM (VALUES
                    ('calendar_publication_approvals', 'ix_calendar_publication_approvals_id'),
                    ('calendar_event_series', 'ix_calendar_event_series_id'),
                    ('calendar_occurrence_mutations', 'ix_calendar_occurrence_mutations_id'),
                    ('calendar_exception_outbox', 'ix_calendar_exception_outbox_id')
                ) AS expected(table_name, index_name)
            LOOP
                SELECT tbl.oid INTO table_oid
                FROM pg_catalog.pg_class tbl
                JOIN pg_catalog.pg_namespace ns ON ns.oid = tbl.relnamespace
                WHERE ns.nspname = 'public' AND tbl.relname = item.table_name;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'Refusing calendar index restore: expected table public.% is missing',
                        item.table_name;
                END IF;

                SELECT count(*)::integer,
                       count(*) FILTER (WHERE ns.nspname = 'public'
                           AND rel.relkind = 'i' AND idx.indrelid = table_oid)::integer
                INTO index_name_count, expected_name_count
                FROM pg_catalog.pg_class rel
                JOIN pg_catalog.pg_namespace ns ON ns.oid = rel.relnamespace
                LEFT JOIN pg_catalog.pg_index idx ON idx.indexrelid = rel.oid
                WHERE rel.relname = item.index_name;
                IF index_name_count > 0 AND (index_name_count <> 1 OR expected_name_count <> 1) THEN
                    RAISE EXCEPTION 'Refusing calendar index restore: relation name % exists outside expected public.%.%',
                        item.index_name, item.table_name, item.index_name;
                END IF;

                IF index_name_count = 1 THEN
                    SELECT idx.indisprimary AS is_primary,
                           idx.indisunique AS is_unique, idx.indnatts AS attribute_count,
                           idx.indnkeyatts AS key_count,
                           idx.indpred IS NULL AS is_unfiltered,
                           idx.indexprs IS NULL AS has_no_expressions,
                           idx.indisvalid AS is_valid, idx.indisready AS is_ready,
                           idx.indkey::text AS key_vector,
                           idx.indclass::text AS opclass_vector,
                           idx.indcollation::text AS collation_vector,
                           idx.indoption::text AS option_vector,
                           am.amname AS access_method,
                           (SELECT att.attname
                            FROM unnest(idx.indkey) WITH ORDINALITY AS idx_attr(attnum, position)
                            JOIN pg_catalog.pg_attribute att
                              ON att.attrelid = idx.indrelid AND att.attnum = idx_attr.attnum
                            WHERE idx_attr.position = 1) AS first_key_name
                    INTO named_index
                    FROM pg_catalog.pg_index idx
                    JOIN pg_catalog.pg_class ix ON ix.oid = idx.indexrelid
                    JOIN pg_catalog.pg_am am ON am.oid = ix.relam
                    WHERE idx.indrelid = table_oid AND ix.relname = item.index_name;
                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Refusing calendar index restore: catalog relation public.% was not found on public.%',
                            item.index_name, item.table_name;
                    END IF;

                    SELECT idx.indnkeyatts AS key_count, idx.indkey::text AS key_vector,
                           idx.indclass::text AS opclass_vector,
                           idx.indcollation::text AS collation_vector,
                           idx.indoption::text AS option_vector,
                           am.amname AS access_method,
                           idx.indisvalid AS is_valid, idx.indisready AS is_ready,
                           (SELECT att.attname
                            FROM unnest(idx.indkey) WITH ORDINALITY AS idx_attr(attnum, position)
                            JOIN pg_catalog.pg_attribute att
                              ON att.attrelid = idx.indrelid AND att.attnum = idx_attr.attnum
                            WHERE idx_attr.position = 1) AS first_key_name
                    INTO primary_key_index
                    FROM pg_catalog.pg_index idx
                    JOIN pg_catalog.pg_class ix ON ix.oid = idx.indexrelid
                    JOIN pg_catalog.pg_am am ON am.oid = ix.relam
                    WHERE idx.indrelid = table_oid AND idx.indisprimary;

                    IF NOT FOUND THEN
                        RAISE EXCEPTION 'Refusing calendar index restore: primary key missing on public.%',
                            item.table_name;
                    END IF;

                    IF named_index.is_primary OR named_index.is_unique
                       OR named_index.attribute_count <> 1 OR named_index.key_count <> 1
                       OR named_index.first_key_name <> 'id'
                       OR NOT named_index.is_unfiltered OR NOT named_index.has_no_expressions
                       OR NOT named_index.is_valid OR NOT named_index.is_ready
                       OR named_index.access_method <> 'btree'
                       OR named_index.key_vector <> primary_key_index.key_vector
                       OR named_index.opclass_vector <> primary_key_index.opclass_vector
                       OR named_index.collation_vector <> primary_key_index.collation_vector
                       OR named_index.option_vector <> primary_key_index.option_vector
                       OR named_index.first_key_name <> primary_key_index.first_key_name
                       OR primary_key_index.key_count <> 1
                       OR primary_key_index.first_key_name <> 'id'
                       OR NOT primary_key_index.is_valid OR NOT primary_key_index.is_ready
                       OR primary_key_index.access_method <> 'btree' THEN
                        RAISE EXCEPTION 'Refusing calendar index restore: public.%.% has a conflicting definition',
                            item.table_name, item.index_name;
                    END IF;
                    CONTINUE;
                END IF;

                EXECUTE format('CREATE INDEX %I ON public.%I USING btree (id)',
                    item.index_name, item.table_name);
            END LOOP;
        END $$
    """)
