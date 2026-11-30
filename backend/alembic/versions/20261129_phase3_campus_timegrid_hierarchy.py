"""Phase 3: Multi-campus hierarchy, shifts, and entity capability profiles with Forced RLS.

Revision ID: 20261129_campus_timegrid
Revises: 20261126_solver_hot_path_indexes
Create Date: 2026-11-29 20:40:00.000000
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261129_campus_timegrid"
down_revision: Union[str, Sequence[str], None] = "20261126_solver_hot_path_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PHASE3_TABLES = (
    "campuses",
    "buildings",
    "programs",
    "academic_regulations",
    "calendar_shifts",
    "room_profiles",
    "section_profiles",
    "subject_profiles",
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS campuses (
            id             SERIAL PRIMARY KEY,
            institution_id INTEGER      NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            code           VARCHAR(30)  NOT NULL,
            name           VARCHAR(150) NOT NULL,
            timezone       VARCHAR(50),
            address        VARCHAR(255),
            is_default     BOOLEAN      NOT NULL DEFAULT FALSE,
            is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_campuses_tenant_code UNIQUE (institution_id, code),
            CONSTRAINT uq_campuses_inst_id UNIQUE (institution_id, id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_campuses_institution_id ON campuses (institution_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS buildings (
            id             SERIAL PRIMARY KEY,
            institution_id INTEGER      NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            campus_id      INTEGER      NOT NULL,
            code           VARCHAR(30)  NOT NULL,
            name           VARCHAR(150) NOT NULL,
            floors_count   INTEGER      NOT NULL DEFAULT 1,
            is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_buildings_tenant_code UNIQUE (institution_id, code),
            CONSTRAINT uq_buildings_inst_id UNIQUE (institution_id, id),
            CONSTRAINT fk_buildings_campus_composite
                FOREIGN KEY (institution_id, campus_id)
                REFERENCES campuses(institution_id, id) ON DELETE CASCADE
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_buildings_institution_id ON buildings (institution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_buildings_campus_id ON buildings (campus_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS programs (
            id             SERIAL PRIMARY KEY,
            institution_id INTEGER      NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            dept_id        INTEGER      REFERENCES departments(id) ON DELETE SET NULL,
            code           VARCHAR(30)  NOT NULL,
            name           VARCHAR(150) NOT NULL,
            degree_level   VARCHAR(30)  NOT NULL DEFAULT 'UG',
            duration_years INTEGER      NOT NULL DEFAULT 4,
            is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_programs_tenant_code UNIQUE (institution_id, code),
            CONSTRAINT uq_programs_inst_id UNIQUE (institution_id, id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_programs_institution_id ON programs (institution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_programs_dept_id ON programs (dept_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS academic_regulations (
            id                     SERIAL PRIMARY KEY,
            institution_id         INTEGER      NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            program_id             INTEGER,
            code                   VARCHAR(30)  NOT NULL,
            name                   VARCHAR(150) NOT NULL,
            min_weekly_periods     INTEGER      NOT NULL DEFAULT 20,
            max_weekly_periods     INTEGER      NOT NULL DEFAULT 48,
            default_lab_block_size INTEGER      NOT NULL DEFAULT 2,
            is_active              BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at             TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at             TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_academic_regulations_tenant_code UNIQUE (institution_id, code),
            CONSTRAINT uq_academic_regulations_inst_id UNIQUE (institution_id, id),
            CONSTRAINT fk_regulations_program_composite
                FOREIGN KEY (institution_id, program_id)
                REFERENCES programs(institution_id, id) ON DELETE SET NULL (program_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_academic_regulations_institution_id ON academic_regulations (institution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_academic_regulations_program_id ON academic_regulations (program_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS calendar_shifts (
            id             SERIAL PRIMARY KEY,
            institution_id INTEGER      NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            code           VARCHAR(20)  NOT NULL,
            name           VARCHAR(100) NOT NULL,
            start_time     TIME         NOT NULL DEFAULT '08:15',
            end_time       TIME         NOT NULL DEFAULT '16:00',
            is_default     BOOLEAN      NOT NULL DEFAULT FALSE,
            is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_calendar_shifts_tenant_code UNIQUE (institution_id, code)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_calendar_shifts_institution_id ON calendar_shifts (institution_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS room_profiles (
            id                  SERIAL PRIMARY KEY,
            institution_id      INTEGER NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            room_id             INTEGER NOT NULL,
            campus_id           INTEGER,
            building_id         INTEGER,
            equipment_tags      JSONB   NOT NULL DEFAULT '[]'::jsonb,
            is_ada_accessible   BOOLEAN NOT NULL DEFAULT TRUE,
            allowed_shift_codes JSONB,
            created_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at          TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_room_profiles_inst_room UNIQUE (institution_id, room_id),
            CONSTRAINT fk_room_profiles_room_composite
                FOREIGN KEY (institution_id, room_id)
                REFERENCES rooms(institution_id, id) ON DELETE CASCADE,
            CONSTRAINT fk_room_profiles_campus_composite
                FOREIGN KEY (institution_id, campus_id)
                REFERENCES campuses(institution_id, id) ON DELETE SET NULL (campus_id),
            CONSTRAINT fk_room_profiles_building_composite
                FOREIGN KEY (institution_id, building_id)
                REFERENCES buildings(institution_id, id) ON DELETE SET NULL (building_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_room_profiles_institution_id ON room_profiles (institution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_room_profiles_room_id ON room_profiles (room_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_room_profiles_campus_id ON room_profiles (campus_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_room_profiles_building_id ON room_profiles (building_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS section_profiles (
            id             SERIAL PRIMARY KEY,
            institution_id INTEGER     NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            section_id     INTEGER     NOT NULL,
            campus_id      INTEGER,
            program_id     INTEGER,
            regulation_id  INTEGER,
            shift_code     VARCHAR(20) NOT NULL DEFAULT 'REGULAR',
            created_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_section_profiles_inst_section UNIQUE (institution_id, section_id),
            CONSTRAINT fk_section_profiles_section_composite
                FOREIGN KEY (institution_id, section_id)
                REFERENCES sections(institution_id, id) ON DELETE CASCADE,
            CONSTRAINT fk_section_profiles_campus_composite
                FOREIGN KEY (institution_id, campus_id)
                REFERENCES campuses(institution_id, id) ON DELETE SET NULL (campus_id),
            CONSTRAINT fk_section_profiles_program_composite
                FOREIGN KEY (institution_id, program_id)
                REFERENCES programs(institution_id, id) ON DELETE SET NULL (program_id),
            CONSTRAINT fk_section_profiles_regulation_composite
                FOREIGN KEY (institution_id, regulation_id)
                REFERENCES academic_regulations(institution_id, id) ON DELETE SET NULL (regulation_id)
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_section_profiles_institution_id ON section_profiles (institution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_section_profiles_section_id ON section_profiles (section_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_section_profiles_campus_id ON section_profiles (campus_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_section_profiles_program_id ON section_profiles (program_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_section_profiles_regulation_id ON section_profiles (regulation_id)")

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS subject_profiles (
            id                      SERIAL PRIMARY KEY,
            institution_id          INTEGER     NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            subject_id              INTEGER     NOT NULL,
            delivery_modality       VARCHAR(30) NOT NULL DEFAULT 'THEORY',
            required_equipment_tags JSONB       NOT NULL DEFAULT '[]'::jsonb,
            lab_batch_required      BOOLEAN     NOT NULL DEFAULT FALSE,
            created_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at              TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_subject_profiles_inst_subject UNIQUE (institution_id, subject_id),
            CONSTRAINT fk_subject_profiles_subject_composite
                FOREIGN KEY (institution_id, subject_id)
                REFERENCES subjects(institution_id, id) ON DELETE CASCADE
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_subject_profiles_institution_id ON subject_profiles (institution_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_subject_profiles_subject_id ON subject_profiles (subject_id)")

    for tbl in _PHASE3_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_policy ON {tbl}
            USING (institution_id = nullif(current_setting('app.current_institution_id', true), '')::integer)
            WITH CHECK (institution_id = nullif(current_setting('app.current_institution_id', true), '')::integer);
            """
        )

    op.execute(
        """
        DO $$
        DECLARE table_name TEXT;
        DECLARE sequence_name TEXT;
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'timetable_app') THEN
                FOREACH table_name IN ARRAY ARRAY[
                    'campuses',
                    'buildings',
                    'programs',
                    'academic_regulations',
                    'calendar_shifts',
                    'room_profiles',
                    'section_profiles',
                    'subject_profiles'
                ] LOOP
                    EXECUTE format(
                        'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.%I TO timetable_app',
                        table_name
                    );
                    sequence_name := pg_get_serial_sequence(
                        format('public.%I', table_name),
                        'id'
                    );
                    IF sequence_name IS NOT NULL THEN
                        EXECUTE format(
                            'GRANT USAGE, SELECT ON SEQUENCE %s TO timetable_app',
                            sequence_name
                        );
                    END IF;
                END LOOP;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for tbl in reversed(_PHASE3_TABLES):
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_policy ON {tbl};")
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")
