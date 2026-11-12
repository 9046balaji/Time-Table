"""Phase 1A: Multi-Tenant Core Infrastructure Tables.

Revision ID: 20261106_phase1a_core
Revises: 20261106_change_notifications
Create Date: 2026-11-06
"""
from alembic import op

revision = "20261106_phase1a_core"
down_revision = "20261106_change_notifications"
branch_labels = None
depends_on = None


def upgrade():
    # 1. Institutions catalog root
    op.execute("""
        CREATE TABLE IF NOT EXISTS institutions (
            id                        SERIAL PRIMARY KEY,
            name                      VARCHAR(200) NOT NULL,
            short_name                VARCHAR(50)  NOT NULL UNIQUE,
            domain                    VARCHAR(100) UNIQUE,
            country                   VARCHAR(60)  DEFAULT 'India',
            timezone                  VARCHAR(50)  DEFAULT 'Asia/Kolkata',
            academic_year_start_month INTEGER      DEFAULT 7,
            working_days              JSONB        NOT NULL DEFAULT '["MON","TUE","WED","THU","FRI","SAT"]'::jsonb,
            daily_periods             INTEGER      NOT NULL DEFAULT 8,
            period_duration_minutes   INTEGER      NOT NULL DEFAULT 50,
            morning_start             TIME         NOT NULL DEFAULT '08:15',
            lunch_start               TIME,
            lunch_end                 TIME,
            is_active                 BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at                TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at                TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
    """)

    # 2. Seed VFSTR as Tenant 1
    op.execute("""
        INSERT INTO institutions (
            id, name, short_name, domain, working_days, daily_periods,
            period_duration_minutes, morning_start, lunch_start, lunch_end, is_active,
            created_at, updated_at
        )
        VALUES (1, 'Vignan''s Foundation for Science, Technology & Research', 'VFSTR', 'vfstr.ac.in',
                '["MON","TUE","WED","THU","FRI","SAT"]'::jsonb, 8, 50,
                '08:15', '12:40', '13:40', TRUE, NOW(), NOW())
        ON CONFLICT (id) DO NOTHING
    """)
    op.execute("SELECT setval('institutions_id_seq', (SELECT GREATEST(MAX(id), 1) FROM institutions))")

    # 3. Users table (tenant-scoped)
    op.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id             SERIAL PRIMARY KEY,
            institution_id INTEGER NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            email          VARCHAR(150) NOT NULL,
            password_hash  VARCHAR(255) NOT NULL,
            role           VARCHAR(30)  NOT NULL DEFAULT 'DEPT_COORDINATOR',
            is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at     TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_users_institution_email UNIQUE (institution_id, email)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_users_institution_id ON users (institution_id)")

    # 4. Institution Period Configuration
    op.execute("""
        CREATE TABLE IF NOT EXISTS institution_period_config (
            id               SERIAL PRIMARY KEY,
            institution_id   INTEGER     NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            shift_id         VARCHAR(20) NOT NULL DEFAULT 'REGULAR',
            day              VARCHAR(3)  NOT NULL,
            period           INTEGER     NOT NULL,
            slot_label       VARCHAR(20),
            start_time       TIME        NOT NULL,
            end_time         TIME        NOT NULL,
            duration_minutes INTEGER     NOT NULL,
            is_blocked       BOOLEAN     NOT NULL DEFAULT FALSE,
            block_reason     VARCHAR(50),
            created_at       TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_period_config UNIQUE (institution_id, shift_id, day, period)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_period_config_institution_id ON institution_period_config (institution_id)")

    # 5. Institution Constraint Configuration
    op.execute("""
        CREATE TABLE IF NOT EXISTS institution_constraint_config (
            id              SERIAL PRIMARY KEY,
            institution_id  INTEGER     NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            constraint_code VARCHAR(50) NOT NULL REFERENCES constraint_definitions(code) ON DELETE CASCADE,
            is_active       BOOLEAN     NOT NULL DEFAULT TRUE,
            weight          INTEGER,
            parameters      JSONB,
            updated_at      TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW(),
            CONSTRAINT uq_institution_constraint UNIQUE (institution_id, constraint_code)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_inst_constraint_institution_id ON institution_constraint_config (institution_id)")

    # 6. Institutional Mandatory Sessions
    op.execute("""
        CREATE TABLE IF NOT EXISTS institutional_mandatory_sessions (
            id                  SERIAL PRIMARY KEY,
            institution_id      INTEGER      NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            name                VARCHAR(100) NOT NULL,
            session_type        VARCHAR(30)  NOT NULL,
            scope_type          VARCHAR(20)  NOT NULL DEFAULT 'GLOBAL',
            scope_value         VARCHAR(50),
            lock_days           JSONB        NOT NULL,
            lock_periods        JSONB        NOT NULL,
            applies_to_subjects JSONB,
            is_active           BOOLEAN      NOT NULL DEFAULT TRUE,
            created_at          TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT NOW()
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_inst_mandatory_institution_id ON institutional_mandatory_sessions (institution_id)")

    # 7. Elective Baskets & Elective Basket Subjects (CBCS)
    op.execute("""
        CREATE TABLE IF NOT EXISTS elective_baskets (
            id               SERIAL PRIMARY KEY,
            institution_id   INTEGER      NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            academic_year_id INTEGER      NOT NULL REFERENCES academic_years(id) ON DELETE CASCADE,
            code             VARCHAR(30)  NOT NULL,
            name             VARCHAR(100) NOT NULL,
            year_level       INTEGER      NOT NULL,
            slots_per_week   INTEGER      NOT NULL DEFAULT 3,
            is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
            CONSTRAINT uq_elective_basket UNIQUE (institution_id, academic_year_id, code)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_elective_baskets_institution_id ON elective_baskets (institution_id)")

    op.execute("""
        CREATE TABLE IF NOT EXISTS elective_basket_subjects (
            id               SERIAL PRIMARY KEY,
            institution_id   INTEGER NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            basket_id        INTEGER NOT NULL REFERENCES elective_baskets(id) ON DELETE CASCADE,
            subject_id       INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
            CONSTRAINT uq_basket_subject UNIQUE (basket_id, subject_id)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_elective_basket_subjects_inst_id ON elective_basket_subjects (institution_id)")

    # 8. Section Batches
    op.execute("""
        CREATE TABLE IF NOT EXISTS section_batches (
            id             SERIAL PRIMARY KEY,
            institution_id INTEGER     NOT NULL REFERENCES institutions(id) ON DELETE CASCADE,
            section_id     INTEGER     NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
            batch_name     VARCHAR(20) NOT NULL,
            student_count  INTEGER     NOT NULL,
            CONSTRAINT uq_section_batch UNIQUE (section_id, batch_name)
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS idx_section_batches_institution_id ON section_batches (institution_id)")


def downgrade():
    op.execute("DROP TABLE IF EXISTS section_batches CASCADE")
    op.execute("DROP TABLE IF EXISTS elective_basket_subjects CASCADE")
    op.execute("DROP TABLE IF EXISTS elective_baskets CASCADE")
    op.execute("DROP TABLE IF EXISTS institutional_mandatory_sessions CASCADE")
    op.execute("DROP TABLE IF EXISTS institution_constraint_config CASCADE")
    op.execute("DROP TABLE IF EXISTS institution_period_config CASCADE")
    op.execute("DROP TABLE IF EXISTS users CASCADE")
    op.execute("DROP TABLE IF EXISTS institutions CASCADE")
