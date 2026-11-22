--
-- PostgreSQL database dump
--

\restrict Xx35UmqgZa2n1Mhq720rk8T7eaecoajgEw2EjVdnnIEaMdBaCaJiolQRb7JDx51

-- Dumped from database version 16.14
-- Dumped by pg_dump version 16.14

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: pg_stat_statements; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pg_stat_statements WITH SCHEMA public;


--
-- Name: notificationchannel; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.notificationchannel AS ENUM (
    'WHATSAPP',
    'SMS',
    'EMAIL',
    'WEBSOCKET',
    'PUSH'
);


--
-- Name: notificationstatus; Type: TYPE; Schema: public; Owner: -
--

CREATE TYPE public.notificationstatus AS ENUM (
    'PENDING',
    'DELIVERED',
    'FAILED',
    'ACKNOWLEDGED'
);


--
-- Name: protect_published_timetable_snapshots(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.protect_published_timetable_snapshots() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            IF (OLD.is_current = true OR (OLD.period_config_snapshot IS NOT NULL AND OLD.constraint_config_snapshot IS NOT NULL)) THEN
                IF (NEW.period_config_snapshot IS DISTINCT FROM OLD.period_config_snapshot) OR
                   (NEW.constraint_config_snapshot IS DISTINCT FROM OLD.constraint_config_snapshot) THEN
                    RAISE EXCEPTION 'CANNOT_MODIFY_IMMUTABLE_SNAPSHOT: Published timetable version configuration snapshots are immutable and tamper-evident.';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;


--
-- Name: resolve_login_user(text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.resolve_login_user(p_email text) RETURNS TABLE(id integer, institution_id integer, email character varying, password_hash character varying, role character varying, is_active boolean)
    LANGUAGE sql SECURITY DEFINER
    SET search_path TO 'pg_catalog'
    AS $$
            SELECT u.id, u.institution_id, u.email, u.password_hash, u.role, u.is_active
            FROM public.users AS u
            WHERE pg_catalog.lower(u.email) = pg_catalog.lower(p_email)
              AND u.is_active IS TRUE
            ORDER BY u.institution_id, u.id
            LIMIT 2
        $$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: academic_years; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.academic_years (
    year integer NOT NULL,
    semester integer NOT NULL,
    label character varying(30),
    is_current boolean NOT NULL,
    start_date date,
    end_date date,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.academic_years FORCE ROW LEVEL SECURITY;


--
-- Name: academic_years_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.academic_years_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: academic_years_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.academic_years_id_seq OWNED BY public.academic_years.id;


--
-- Name: agent_actions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_actions (
    session_id integer NOT NULL,
    tool_name character varying(100) NOT NULL,
    arguments json,
    result json,
    status character varying(30) NOT NULL,
    execution_time_ms integer NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.agent_actions FORCE ROW LEVEL SECURITY;


--
-- Name: agent_actions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_actions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_actions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_actions_id_seq OWNED BY public.agent_actions.id;


--
-- Name: agent_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_decisions (
    session_id integer NOT NULL,
    decision_type character varying(50) NOT NULL,
    reason_code character varying(50) NOT NULL,
    selected_option character varying(100) NOT NULL,
    risk_level character varying(20) NOT NULL,
    rationale text,
    payload json,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.agent_decisions FORCE ROW LEVEL SECURITY;


--
-- Name: agent_decisions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_decisions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_decisions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_decisions_id_seq OWNED BY public.agent_decisions.id;


--
-- Name: agent_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_events (
    session_id integer NOT NULL,
    sequence_number integer NOT NULL,
    event_type character varying(50) NOT NULL,
    source character varying(30) NOT NULL,
    severity character varying(20) NOT NULL,
    room_code character varying(50),
    affected_sections jsonb NOT NULL,
    summary text,
    payload json,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.agent_events FORCE ROW LEVEL SECURITY;


--
-- Name: agent_events_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_events_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_events_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_events_id_seq OWNED BY public.agent_events.id;


--
-- Name: agent_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_runs (
    session_id integer NOT NULL,
    iteration integer NOT NULL,
    objective_score integer NOT NULL,
    hard_violations_count integer NOT NULL,
    soft_penalty_total integer NOT NULL,
    status character varying(30) NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.agent_runs FORCE ROW LEVEL SECURITY;


--
-- Name: agent_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_runs_id_seq OWNED BY public.agent_runs.id;


--
-- Name: agent_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.agent_sessions (
    goal character varying(200) NOT NULL,
    status character varying(30) NOT NULL,
    current_step character varying(50) NOT NULL,
    priority json NOT NULL,
    summary text,
    context json,
    iteration integer NOT NULL,
    total_iterations integer NOT NULL,
    approval_required boolean NOT NULL,
    approval_status character varying(30) NOT NULL,
    completed_actions json NOT NULL,
    failed_actions json NOT NULL,
    session_timeout_at timestamp without time zone,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.agent_sessions FORCE ROW LEVEL SECURITY;


--
-- Name: agent_sessions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.agent_sessions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: agent_sessions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.agent_sessions_id_seq OWNED BY public.agent_sessions.id;


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: approval_requests; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.approval_requests (
    session_id integer NOT NULL,
    risk_level character varying(20) NOT NULL,
    status character varying(30) NOT NULL,
    candidate_snapshot_id integer,
    rationale text,
    payload json,
    responded_at timestamp without time zone,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.approval_requests FORCE ROW LEVEL SECURITY;


--
-- Name: approval_requests_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.approval_requests_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: approval_requests_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.approval_requests_id_seq OWNED BY public.approval_requests.id;


--
-- Name: audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_logs (
    user_id character varying(50),
    action character varying(50) NOT NULL,
    entity_type character varying(50) NOT NULL,
    entity_id character varying(50),
    old_values json,
    new_values json,
    "timestamp" timestamp with time zone DEFAULT now() NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.audit_logs FORCE ROW LEVEL SECURITY;


--
-- Name: audit_logs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_logs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_logs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_logs_id_seq OWNED BY public.audit_logs.id;


--
-- Name: block_transit_costs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.block_transit_costs (
    from_block character varying(30) NOT NULL,
    to_block character varying(30) NOT NULL,
    penalty_cost integer NOT NULL,
    walking_minutes integer NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.block_transit_costs FORCE ROW LEVEL SECURITY;


--
-- Name: block_transit_costs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.block_transit_costs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: block_transit_costs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.block_transit_costs_id_seq OWNED BY public.block_transit_costs.id;


--
-- Name: branches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.branches (
    dept_id integer NOT NULL,
    code character varying(20) NOT NULL,
    name text NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.branches FORCE ROW LEVEL SECURITY;


--
-- Name: branches_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.branches_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: branches_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.branches_id_seq OWNED BY public.branches.id;


--
-- Name: clash_reports; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.clash_reports (
    timetable_version_id integer NOT NULL,
    clash_type character varying(50) NOT NULL,
    day character varying(10) NOT NULL,
    period_id integer NOT NULL,
    room_id integer,
    section_a_id integer,
    section_b_id integer,
    severity character varying(20) NOT NULL,
    details json,
    message text NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.clash_reports FORCE ROW LEVEL SECURITY;


--
-- Name: clash_reports_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.clash_reports_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: clash_reports_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.clash_reports_id_seq OWNED BY public.clash_reports.id;


--
-- Name: combined_cohorts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.combined_cohorts (
    code character varying(50) NOT NULL,
    primary_section_id integer,
    primary_section_name character varying(50) NOT NULL,
    secondary_section_names json NOT NULL,
    subject_code character varying(30) NOT NULL,
    subject_name character varying(100),
    designated_room_id integer,
    designated_room_code character varying(20),
    room_capacity_needed integer NOT NULL,
    is_active boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.combined_cohorts FORCE ROW LEVEL SECURITY;


--
-- Name: combined_cohorts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.combined_cohorts_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: combined_cohorts_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.combined_cohorts_id_seq OWNED BY public.combined_cohorts.id;


--
-- Name: constraint_definitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.constraint_definitions (
    code character varying(20) NOT NULL,
    name character varying(100) NOT NULL,
    type character varying(10) NOT NULL,
    default_weight integer NOT NULL,
    is_active boolean NOT NULL,
    description text,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    category character varying(50) DEFAULT 'GENERAL'::character varying NOT NULL,
    weight integer DEFAULT 1000 NOT NULL,
    is_locked boolean DEFAULT true NOT NULL,
    is_custom boolean DEFAULT false NOT NULL,
    parameters text,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.constraint_definitions FORCE ROW LEVEL SECURITY;


--
-- Name: constraint_definitions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.constraint_definitions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: constraint_definitions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.constraint_definitions_id_seq OWNED BY public.constraint_definitions.id;


--
-- Name: departments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.departments (
    code character varying(20) NOT NULL,
    name text NOT NULL,
    head_faculty_id integer,
    program_type character varying(50),
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.departments FORCE ROW LEVEL SECURITY;


--
-- Name: departments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.departments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: departments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.departments_id_seq OWNED BY public.departments.id;


--
-- Name: elective_basket_subjects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.elective_basket_subjects (
    institution_id integer NOT NULL,
    basket_id integer NOT NULL,
    subject_id integer NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY public.elective_basket_subjects FORCE ROW LEVEL SECURITY;


--
-- Name: elective_basket_subjects_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.elective_basket_subjects_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: elective_basket_subjects_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.elective_basket_subjects_id_seq OWNED BY public.elective_basket_subjects.id;


--
-- Name: elective_baskets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.elective_baskets (
    institution_id integer NOT NULL,
    academic_year_id integer NOT NULL,
    code character varying(30) NOT NULL,
    name character varying(100) NOT NULL,
    year_level integer NOT NULL,
    slots_per_week integer NOT NULL,
    is_active boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY public.elective_baskets FORCE ROW LEVEL SECURITY;


--
-- Name: elective_baskets_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.elective_baskets_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: elective_baskets_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.elective_baskets_id_seq OWNED BY public.elective_baskets.id;


--
-- Name: faculty; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.faculty (
    dept_id integer,
    employee_id character varying(30),
    name text NOT NULL,
    designation character varying(50) NOT NULL,
    max_hours_per_week integer NOT NULL,
    is_external boolean NOT NULL,
    availability json,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    cadre character varying(60),
    admin_role character varying(60),
    relief_hours integer DEFAULT 0 NOT NULL,
    aliases jsonb DEFAULT '[]'::jsonb,
    phone character varying(30) DEFAULT 'N/A'::character varying,
    email character varying(100),
    max_daily_classes integer DEFAULT 5 NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.faculty FORCE ROW LEVEL SECURITY;


--
-- Name: faculty_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.faculty_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: faculty_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.faculty_id_seq OWNED BY public.faculty.id;


--
-- Name: institution_constraint_config; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.institution_constraint_config (
    institution_id integer NOT NULL,
    constraint_code character varying(50) NOT NULL,
    is_active boolean NOT NULL,
    weight integer,
    parameters jsonb,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY public.institution_constraint_config FORCE ROW LEVEL SECURITY;


--
-- Name: institution_constraint_config_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.institution_constraint_config_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: institution_constraint_config_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.institution_constraint_config_id_seq OWNED BY public.institution_constraint_config.id;


--
-- Name: institution_period_config; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.institution_period_config (
    institution_id integer NOT NULL,
    shift_id character varying(20) NOT NULL,
    day character varying(3) NOT NULL,
    period integer NOT NULL,
    slot_label character varying(20),
    start_time time without time zone NOT NULL,
    end_time time without time zone NOT NULL,
    duration_minutes integer NOT NULL,
    is_blocked boolean NOT NULL,
    block_reason character varying(50),
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY public.institution_period_config FORCE ROW LEVEL SECURITY;


--
-- Name: institution_period_config_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.institution_period_config_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: institution_period_config_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.institution_period_config_id_seq OWNED BY public.institution_period_config.id;


--
-- Name: institutional_mandatory_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.institutional_mandatory_sessions (
    institution_id integer NOT NULL,
    name character varying(100) NOT NULL,
    session_type character varying(30) NOT NULL,
    scope_type character varying(20) NOT NULL,
    scope_value character varying(50),
    lock_days jsonb NOT NULL,
    lock_periods jsonb NOT NULL,
    applies_to_subjects jsonb,
    is_active boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY public.institutional_mandatory_sessions FORCE ROW LEVEL SECURITY;


--
-- Name: institutional_mandatory_sessions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.institutional_mandatory_sessions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: institutional_mandatory_sessions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.institutional_mandatory_sessions_id_seq OWNED BY public.institutional_mandatory_sessions.id;


--
-- Name: institutional_slot_locks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.institutional_slot_locks (
    lock_type character varying(50) NOT NULL,
    day character varying(10) NOT NULL,
    period integer NOT NULL,
    target_year_level integer,
    description character varying(200),
    is_active boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.institutional_slot_locks FORCE ROW LEVEL SECURITY;


--
-- Name: institutional_slot_locks_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.institutional_slot_locks_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: institutional_slot_locks_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.institutional_slot_locks_id_seq OWNED BY public.institutional_slot_locks.id;


--
-- Name: institutions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.institutions (
    name character varying(200) NOT NULL,
    short_name character varying(50) NOT NULL,
    domain character varying(100),
    country character varying(60),
    timezone character varying(50),
    academic_year_start_month integer,
    working_days jsonb NOT NULL,
    daily_periods integer NOT NULL,
    period_duration_minutes integer NOT NULL,
    morning_start time without time zone NOT NULL,
    lunch_start time without time zone,
    lunch_end time without time zone,
    is_active boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);


--
-- Name: institutions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.institutions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: institutions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.institutions_id_seq OWNED BY public.institutions.id;


--
-- Name: multi_faculty_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.multi_faculty_assignments (
    section_subject_id integer NOT NULL,
    primary_faculty_id integer NOT NULL,
    co_faculty_ids json,
    role character varying(50) NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.multi_faculty_assignments FORCE ROW LEVEL SECURITY;


--
-- Name: multi_faculty_assignments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.multi_faculty_assignments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: multi_faculty_assignments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.multi_faculty_assignments_id_seq OWNED BY public.multi_faculty_assignments.id;


--
-- Name: rooms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rooms (
    dept_id integer,
    code character varying(20) NOT NULL,
    room_type character varying(30) NOT NULL,
    capacity integer NOT NULL,
    floor character varying(10),
    block character varying(30) NOT NULL,
    gpu_capable boolean NOT NULL,
    is_available boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    aliases json,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.rooms FORCE ROW LEVEL SECURITY;


--
-- Name: sections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sections (
    branch_id integer NOT NULL,
    year_level integer NOT NULL,
    label character varying(50) NOT NULL,
    name character varying(50) NOT NULL,
    strength integer NOT NULL,
    academic_year_id integer NOT NULL,
    is_active boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    anchor_room_id integer,
    anchor_room_code character varying(20),
    whatsapp_chat_id character varying(64),
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.sections FORCE ROW LEVEL SECURITY;


--
-- Name: subjects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.subjects (
    dept_id integer,
    code character varying(30) NOT NULL,
    full_name text NOT NULL,
    lecture_hours integer NOT NULL,
    tutorial_hours integer NOT NULL,
    lab_hours integer NOT NULL,
    is_lab boolean NOT NULL,
    gpu_required boolean NOT NULL,
    slot_type character varying(20) NOT NULL,
    requires_consecutive integer,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    title_aliases json,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.subjects FORCE ROW LEVEL SECURITY;


--
-- Name: time_slots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.time_slots (
    day character varying(3) NOT NULL,
    period integer,
    slot_label character varying(20),
    start_time time without time zone NOT NULL,
    end_time time without time zone NOT NULL,
    is_blocked boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.time_slots FORCE ROW LEVEL SECURITY;


--
-- Name: timetable_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.timetable_entries (
    timetable_version_id integer NOT NULL,
    section_id integer NOT NULL,
    subject_id integer,
    room_id integer,
    time_slot_id integer NOT NULL,
    faculty_ids jsonb,
    entry_type character varying(20) NOT NULL,
    is_global_sync boolean NOT NULL,
    span_periods integer NOT NULL,
    raw_subject_text character varying(100),
    raw_room_text character varying(50),
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    version_token integer DEFAULT 1 NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.timetable_entries FORCE ROW LEVEL SECURITY;


--
-- Name: timetable_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.timetable_versions (
    academic_year_id integer NOT NULL,
    version_label character varying(20) NOT NULL,
    valid_from date,
    is_current boolean NOT NULL,
    solver_run_id integer,
    source character varying(20) NOT NULL,
    notes text,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL,
    period_config_snapshot jsonb,
    constraint_config_snapshot jsonb
);

ALTER TABLE ONLY public.timetable_versions FORCE ROW LEVEL SECURITY;


--
-- Name: mv_current_timetable_grid; Type: MATERIALIZED VIEW; Schema: public; Owner: -
--

CREATE MATERIALIZED VIEW public.mv_current_timetable_grid AS
 SELECT te.timetable_version_id,
    s.id AS section_id,
    s.name AS section_name,
    s.academic_year_id,
    ts.id AS time_slot_id,
    ts.day,
    ts.period,
    sub.code AS subject_code,
    sub.full_name AS subject_name,
    r.code AS room_code,
    te.entry_type,
    te.span_periods,
    te.is_global_sync
   FROM (((((public.timetable_entries te
     JOIN public.sections s ON ((s.id = te.section_id)))
     JOIN public.subjects sub ON ((sub.id = te.subject_id)))
     LEFT JOIN public.rooms r ON ((r.id = te.room_id)))
     JOIN public.time_slots ts ON ((ts.id = te.time_slot_id)))
     JOIN public.timetable_versions tv ON ((tv.id = te.timetable_version_id)))
  WHERE (tv.is_current = true)
  WITH NO DATA;


--
-- Name: notification_dispatches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notification_dispatches (
    id integer NOT NULL,
    version_id integer NOT NULL,
    trigger_source character varying(64) NOT NULL,
    change_summary text,
    diff_json json,
    affected_sections_json json,
    total_recipients integer,
    delivered_count integer,
    failed_count integer,
    dispatch_started_at timestamp with time zone DEFAULT now(),
    dispatch_completed_at timestamp with time zone,
    metadata_json json,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.notification_dispatches FORCE ROW LEVEL SECURITY;


--
-- Name: notification_dispatches_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.notification_dispatches_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: notification_dispatches_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.notification_dispatches_id_seq OWNED BY public.notification_dispatches.id;


--
-- Name: notification_recipients; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.notification_recipients (
    id integer NOT NULL,
    dispatch_id integer NOT NULL,
    stakeholder_type character varying(32) NOT NULL,
    stakeholder_id character varying(128) NOT NULL,
    stakeholder_name character varying(255),
    channel public.notificationchannel NOT NULL,
    status public.notificationstatus NOT NULL,
    message_body text,
    delivery_proof json,
    error_detail text,
    sent_at timestamp with time zone,
    acknowledged_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now(),
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.notification_recipients FORCE ROW LEVEL SECURITY;


--
-- Name: notification_recipients_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.notification_recipients_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: notification_recipients_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.notification_recipients_id_seq OWNED BY public.notification_recipients.id;


--
-- Name: rooms_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.rooms_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: rooms_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.rooms_id_seq OWNED BY public.rooms.id;


--
-- Name: section_batches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.section_batches (
    institution_id integer NOT NULL,
    section_id integer NOT NULL,
    batch_name character varying(20) NOT NULL,
    student_count integer NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY public.section_batches FORCE ROW LEVEL SECURITY;


--
-- Name: section_batches_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.section_batches_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: section_batches_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.section_batches_id_seq OWNED BY public.section_batches.id;


--
-- Name: section_subjects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.section_subjects (
    section_id integer NOT NULL,
    subject_id integer NOT NULL,
    lecture_slots_needed integer NOT NULL,
    tutorial_slots_needed integer NOT NULL,
    lab_slots_needed integer NOT NULL,
    lecture_faculty_id integer,
    tutorial_faculty_id integer,
    lab_lead_faculty_id integer,
    lab_co_faculty_ids json,
    lab_consecutive_override integer,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.section_subjects FORCE ROW LEVEL SECURITY;


--
-- Name: section_subjects_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.section_subjects_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: section_subjects_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.section_subjects_id_seq OWNED BY public.section_subjects.id;


--
-- Name: sections_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.sections_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: sections_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.sections_id_seq OWNED BY public.sections.id;


--
-- Name: solver_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.solver_runs (
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    algorithm character varying(50) NOT NULL,
    status character varying(20) NOT NULL,
    hard_violations integer NOT NULL,
    soft_violations integer NOT NULL,
    fitness_score double precision NOT NULL,
    generation_count integer NOT NULL,
    runtime_seconds double precision NOT NULL,
    scope_json json,
    config json,
    error_message text,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    celery_job_id character varying(36),
    result_json json,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.solver_runs FORCE ROW LEVEL SECURITY;


--
-- Name: solver_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.solver_runs_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: solver_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.solver_runs_id_seq OWNED BY public.solver_runs.id;


--
-- Name: subjects_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.subjects_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: subjects_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.subjects_id_seq OWNED BY public.subjects.id;


--
-- Name: system_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.system_settings (
    key character varying(50) NOT NULL,
    value json NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.system_settings FORCE ROW LEVEL SECURITY;


--
-- Name: system_settings_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.system_settings_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: system_settings_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.system_settings_id_seq OWNED BY public.system_settings.id;


--
-- Name: time_slots_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.time_slots_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: time_slots_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.time_slots_id_seq OWNED BY public.time_slots.id;


--
-- Name: timetable_change_sets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.timetable_change_sets (
    id integer NOT NULL,
    version_id integer NOT NULL,
    trigger_source character varying(64) DEFAULT 'manual_slot_update'::character varying NOT NULL,
    before_entries json NOT NULL,
    after_entries json NOT NULL,
    status character varying(24) DEFAULT 'PENDING'::character varying NOT NULL,
    dispatch_id integer,
    error_detail text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.timetable_change_sets FORCE ROW LEVEL SECURITY;


--
-- Name: timetable_change_sets_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.timetable_change_sets_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: timetable_change_sets_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.timetable_change_sets_id_seq OWNED BY public.timetable_change_sets.id;


--
-- Name: timetable_entries_backup; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.timetable_entries_backup (
    id integer NOT NULL,
    backup_version_id integer NOT NULL,
    original_entry_id integer,
    section_id integer NOT NULL,
    subject_id integer,
    room_id integer,
    time_slot_id integer NOT NULL,
    faculty_ids jsonb,
    entry_type character varying(20) DEFAULT 'L'::character varying NOT NULL,
    is_global_sync boolean DEFAULT false NOT NULL,
    span_periods integer DEFAULT 1 NOT NULL,
    raw_subject_text character varying(100),
    raw_room_text character varying(50),
    faculty_mappings jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.timetable_entries_backup FORCE ROW LEVEL SECURITY;


--
-- Name: timetable_entries_backup_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.timetable_entries_backup_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: timetable_entries_backup_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.timetable_entries_backup_id_seq OWNED BY public.timetable_entries_backup.id;


--
-- Name: timetable_entries_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.timetable_entries_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: timetable_entries_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.timetable_entries_id_seq OWNED BY public.timetable_entries.id;


--
-- Name: timetable_entry_faculty; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.timetable_entry_faculty (
    timetable_entry_id integer NOT NULL,
    faculty_id integer NOT NULL,
    role_type character varying(20) NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.timetable_entry_faculty FORCE ROW LEVEL SECURITY;


--
-- Name: timetable_entry_faculty_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.timetable_entry_faculty_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: timetable_entry_faculty_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.timetable_entry_faculty_id_seq OWNED BY public.timetable_entry_faculty.id;


--
-- Name: timetable_versions_backup; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.timetable_versions_backup (
    id integer NOT NULL,
    original_version_id integer NOT NULL,
    version_label character varying(50) NOT NULL,
    academic_year_id integer NOT NULL,
    valid_from date,
    source character varying(50) DEFAULT 'MANUAL'::character varying NOT NULL,
    notes text,
    slots_count integer DEFAULT 0 NOT NULL,
    deleted_at timestamp with time zone DEFAULT now() NOT NULL,
    deleted_by character varying(100) DEFAULT 'Coordinator'::character varying NOT NULL,
    snapshot_data jsonb,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.timetable_versions_backup FORCE ROW LEVEL SECURITY;


--
-- Name: timetable_versions_backup_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.timetable_versions_backup_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: timetable_versions_backup_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.timetable_versions_backup_id_seq OWNED BY public.timetable_versions_backup.id;


--
-- Name: timetable_versions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.timetable_versions_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: timetable_versions_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.timetable_versions_id_seq OWNED BY public.timetable_versions.id;


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    institution_id integer NOT NULL,
    email character varying(150) NOT NULL,
    password_hash character varying(255) NOT NULL,
    role character varying(30) NOT NULL,
    is_active boolean NOT NULL,
    id integer NOT NULL,
    created_at timestamp with time zone NOT NULL,
    updated_at timestamp with time zone NOT NULL
);

ALTER TABLE ONLY public.users FORCE ROW LEVEL SECURITY;


--
-- Name: users_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.users_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: users_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.users_id_seq OWNED BY public.users.id;


--
-- Name: venue_staff_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.venue_staff_assignments (
    id integer NOT NULL,
    room_code character varying(32) NOT NULL,
    staff_name character varying(255) NOT NULL,
    role character varying(64) NOT NULL,
    contact_phone character varying(20),
    contact_email character varying(255),
    whatsapp_number character varying(20),
    is_active integer,
    created_at timestamp with time zone DEFAULT now(),
    updated_at timestamp with time zone,
    institution_id integer NOT NULL
);

ALTER TABLE ONLY public.venue_staff_assignments FORCE ROW LEVEL SECURITY;


--
-- Name: venue_staff_assignments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.venue_staff_assignments_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: venue_staff_assignments_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.venue_staff_assignments_id_seq OWNED BY public.venue_staff_assignments.id;


--
-- Name: academic_years id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.academic_years ALTER COLUMN id SET DEFAULT nextval('public.academic_years_id_seq'::regclass);


--
-- Name: agent_actions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_actions ALTER COLUMN id SET DEFAULT nextval('public.agent_actions_id_seq'::regclass);


--
-- Name: agent_decisions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_decisions ALTER COLUMN id SET DEFAULT nextval('public.agent_decisions_id_seq'::regclass);


--
-- Name: agent_events id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_events ALTER COLUMN id SET DEFAULT nextval('public.agent_events_id_seq'::regclass);


--
-- Name: agent_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs ALTER COLUMN id SET DEFAULT nextval('public.agent_runs_id_seq'::regclass);


--
-- Name: agent_sessions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_sessions ALTER COLUMN id SET DEFAULT nextval('public.agent_sessions_id_seq'::regclass);


--
-- Name: approval_requests id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_requests ALTER COLUMN id SET DEFAULT nextval('public.approval_requests_id_seq'::regclass);


--
-- Name: audit_logs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs ALTER COLUMN id SET DEFAULT nextval('public.audit_logs_id_seq'::regclass);


--
-- Name: block_transit_costs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.block_transit_costs ALTER COLUMN id SET DEFAULT nextval('public.block_transit_costs_id_seq'::regclass);


--
-- Name: branches id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.branches ALTER COLUMN id SET DEFAULT nextval('public.branches_id_seq'::regclass);


--
-- Name: clash_reports id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clash_reports ALTER COLUMN id SET DEFAULT nextval('public.clash_reports_id_seq'::regclass);


--
-- Name: combined_cohorts id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.combined_cohorts ALTER COLUMN id SET DEFAULT nextval('public.combined_cohorts_id_seq'::regclass);


--
-- Name: constraint_definitions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.constraint_definitions ALTER COLUMN id SET DEFAULT nextval('public.constraint_definitions_id_seq'::regclass);


--
-- Name: departments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.departments ALTER COLUMN id SET DEFAULT nextval('public.departments_id_seq'::regclass);


--
-- Name: elective_basket_subjects id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects ALTER COLUMN id SET DEFAULT nextval('public.elective_basket_subjects_id_seq'::regclass);


--
-- Name: elective_baskets id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_baskets ALTER COLUMN id SET DEFAULT nextval('public.elective_baskets_id_seq'::regclass);


--
-- Name: faculty id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.faculty ALTER COLUMN id SET DEFAULT nextval('public.faculty_id_seq'::regclass);


--
-- Name: institution_constraint_config id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_constraint_config ALTER COLUMN id SET DEFAULT nextval('public.institution_constraint_config_id_seq'::regclass);


--
-- Name: institution_period_config id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_period_config ALTER COLUMN id SET DEFAULT nextval('public.institution_period_config_id_seq'::regclass);


--
-- Name: institutional_mandatory_sessions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutional_mandatory_sessions ALTER COLUMN id SET DEFAULT nextval('public.institutional_mandatory_sessions_id_seq'::regclass);


--
-- Name: institutional_slot_locks id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutional_slot_locks ALTER COLUMN id SET DEFAULT nextval('public.institutional_slot_locks_id_seq'::regclass);


--
-- Name: institutions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutions ALTER COLUMN id SET DEFAULT nextval('public.institutions_id_seq'::regclass);


--
-- Name: multi_faculty_assignments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.multi_faculty_assignments ALTER COLUMN id SET DEFAULT nextval('public.multi_faculty_assignments_id_seq'::regclass);


--
-- Name: notification_dispatches id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_dispatches ALTER COLUMN id SET DEFAULT nextval('public.notification_dispatches_id_seq'::regclass);


--
-- Name: notification_recipients id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients ALTER COLUMN id SET DEFAULT nextval('public.notification_recipients_id_seq'::regclass);


--
-- Name: rooms id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms ALTER COLUMN id SET DEFAULT nextval('public.rooms_id_seq'::regclass);


--
-- Name: section_batches id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_batches ALTER COLUMN id SET DEFAULT nextval('public.section_batches_id_seq'::regclass);


--
-- Name: section_subjects id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects ALTER COLUMN id SET DEFAULT nextval('public.section_subjects_id_seq'::regclass);


--
-- Name: sections id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections ALTER COLUMN id SET DEFAULT nextval('public.sections_id_seq'::regclass);


--
-- Name: solver_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solver_runs ALTER COLUMN id SET DEFAULT nextval('public.solver_runs_id_seq'::regclass);


--
-- Name: subjects id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subjects ALTER COLUMN id SET DEFAULT nextval('public.subjects_id_seq'::regclass);


--
-- Name: system_settings id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.system_settings ALTER COLUMN id SET DEFAULT nextval('public.system_settings_id_seq'::regclass);


--
-- Name: time_slots id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.time_slots ALTER COLUMN id SET DEFAULT nextval('public.time_slots_id_seq'::regclass);


--
-- Name: timetable_change_sets id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_change_sets ALTER COLUMN id SET DEFAULT nextval('public.timetable_change_sets_id_seq'::regclass);


--
-- Name: timetable_entries id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries ALTER COLUMN id SET DEFAULT nextval('public.timetable_entries_id_seq'::regclass);


--
-- Name: timetable_entries_backup id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup ALTER COLUMN id SET DEFAULT nextval('public.timetable_entries_backup_id_seq'::regclass);


--
-- Name: timetable_entry_faculty id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty ALTER COLUMN id SET DEFAULT nextval('public.timetable_entry_faculty_id_seq'::regclass);


--
-- Name: timetable_versions id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions ALTER COLUMN id SET DEFAULT nextval('public.timetable_versions_id_seq'::regclass);


--
-- Name: timetable_versions_backup id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions_backup ALTER COLUMN id SET DEFAULT nextval('public.timetable_versions_backup_id_seq'::regclass);


--
-- Name: users id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users ALTER COLUMN id SET DEFAULT nextval('public.users_id_seq'::regclass);


--
-- Name: venue_staff_assignments id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.venue_staff_assignments ALTER COLUMN id SET DEFAULT nextval('public.venue_staff_assignments_id_seq'::regclass);


--
-- Name: academic_years academic_years_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.academic_years
    ADD CONSTRAINT academic_years_pkey PRIMARY KEY (id);


--
-- Name: agent_actions agent_actions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_actions
    ADD CONSTRAINT agent_actions_pkey PRIMARY KEY (id);


--
-- Name: agent_decisions agent_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_decisions
    ADD CONSTRAINT agent_decisions_pkey PRIMARY KEY (id);


--
-- Name: agent_events agent_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_events
    ADD CONSTRAINT agent_events_pkey PRIMARY KEY (id);


--
-- Name: agent_runs agent_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs
    ADD CONSTRAINT agent_runs_pkey PRIMARY KEY (id);


--
-- Name: agent_sessions agent_sessions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_sessions
    ADD CONSTRAINT agent_sessions_pkey PRIMARY KEY (id);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: approval_requests approval_requests_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_requests
    ADD CONSTRAINT approval_requests_pkey PRIMARY KEY (id);


--
-- Name: audit_logs audit_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (id);


--
-- Name: block_transit_costs block_transit_costs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.block_transit_costs
    ADD CONSTRAINT block_transit_costs_pkey PRIMARY KEY (id);


--
-- Name: branches branches_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.branches
    ADD CONSTRAINT branches_pkey PRIMARY KEY (id);


--
-- Name: clash_reports clash_reports_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clash_reports
    ADD CONSTRAINT clash_reports_pkey PRIMARY KEY (id);


--
-- Name: combined_cohorts combined_cohorts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.combined_cohorts
    ADD CONSTRAINT combined_cohorts_pkey PRIMARY KEY (id);


--
-- Name: constraint_definitions constraint_definitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.constraint_definitions
    ADD CONSTRAINT constraint_definitions_pkey PRIMARY KEY (id);


--
-- Name: departments departments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.departments
    ADD CONSTRAINT departments_pkey PRIMARY KEY (id);


--
-- Name: elective_basket_subjects elective_basket_subjects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects
    ADD CONSTRAINT elective_basket_subjects_pkey PRIMARY KEY (id);


--
-- Name: elective_baskets elective_baskets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_baskets
    ADD CONSTRAINT elective_baskets_pkey PRIMARY KEY (id);


--
-- Name: faculty faculty_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.faculty
    ADD CONSTRAINT faculty_pkey PRIMARY KEY (id);


--
-- Name: institution_constraint_config institution_constraint_config_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_constraint_config
    ADD CONSTRAINT institution_constraint_config_pkey PRIMARY KEY (id);


--
-- Name: institution_period_config institution_period_config_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_period_config
    ADD CONSTRAINT institution_period_config_pkey PRIMARY KEY (id);


--
-- Name: institutional_mandatory_sessions institutional_mandatory_sessions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutional_mandatory_sessions
    ADD CONSTRAINT institutional_mandatory_sessions_pkey PRIMARY KEY (id);


--
-- Name: institutional_slot_locks institutional_slot_locks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutional_slot_locks
    ADD CONSTRAINT institutional_slot_locks_pkey PRIMARY KEY (id);


--
-- Name: institutions institutions_domain_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutions
    ADD CONSTRAINT institutions_domain_key UNIQUE (domain);


--
-- Name: institutions institutions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutions
    ADD CONSTRAINT institutions_pkey PRIMARY KEY (id);


--
-- Name: institutions institutions_short_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutions
    ADD CONSTRAINT institutions_short_name_key UNIQUE (short_name);


--
-- Name: multi_faculty_assignments multi_faculty_assignments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.multi_faculty_assignments
    ADD CONSTRAINT multi_faculty_assignments_pkey PRIMARY KEY (id);


--
-- Name: notification_dispatches notification_dispatches_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_dispatches
    ADD CONSTRAINT notification_dispatches_pkey PRIMARY KEY (id);


--
-- Name: notification_recipients notification_recipients_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients
    ADD CONSTRAINT notification_recipients_pkey PRIMARY KEY (id);


--
-- Name: rooms rooms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT rooms_pkey PRIMARY KEY (id);


--
-- Name: section_batches section_batches_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_batches
    ADD CONSTRAINT section_batches_pkey PRIMARY KEY (id);


--
-- Name: section_subjects section_subjects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT section_subjects_pkey PRIMARY KEY (id);


--
-- Name: sections sections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT sections_pkey PRIMARY KEY (id);


--
-- Name: solver_runs solver_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solver_runs
    ADD CONSTRAINT solver_runs_pkey PRIMARY KEY (id);


--
-- Name: subjects subjects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subjects
    ADD CONSTRAINT subjects_pkey PRIMARY KEY (id);


--
-- Name: system_settings system_settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.system_settings
    ADD CONSTRAINT system_settings_pkey PRIMARY KEY (id);


--
-- Name: time_slots time_slots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.time_slots
    ADD CONSTRAINT time_slots_pkey PRIMARY KEY (id);


--
-- Name: timetable_change_sets timetable_change_sets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_change_sets
    ADD CONSTRAINT timetable_change_sets_pkey PRIMARY KEY (id);


--
-- Name: timetable_entries_backup timetable_entries_backup_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT timetable_entries_backup_pkey PRIMARY KEY (id);


--
-- Name: timetable_entries timetable_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT timetable_entries_pkey PRIMARY KEY (id);


--
-- Name: timetable_entry_faculty timetable_entry_faculty_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty
    ADD CONSTRAINT timetable_entry_faculty_pkey PRIMARY KEY (id);


--
-- Name: timetable_versions_backup timetable_versions_backup_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions_backup
    ADD CONSTRAINT timetable_versions_backup_pkey PRIMARY KEY (id);


--
-- Name: timetable_versions timetable_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions
    ADD CONSTRAINT timetable_versions_pkey PRIMARY KEY (id);


--
-- Name: academic_years uq_academic_years_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.academic_years
    ADD CONSTRAINT uq_academic_years_inst_id UNIQUE (institution_id, id);


--
-- Name: agent_sessions uq_agent_sessions_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_sessions
    ADD CONSTRAINT uq_agent_sessions_inst_id UNIQUE (institution_id, id);


--
-- Name: elective_basket_subjects uq_basket_subject; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects
    ADD CONSTRAINT uq_basket_subject UNIQUE (institution_id, basket_id, subject_id);


--
-- Name: branches uq_branches_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.branches
    ADD CONSTRAINT uq_branches_inst_id UNIQUE (institution_id, id);


--
-- Name: departments uq_departments_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.departments
    ADD CONSTRAINT uq_departments_inst_id UNIQUE (institution_id, id);


--
-- Name: elective_baskets uq_elective_basket; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_baskets
    ADD CONSTRAINT uq_elective_basket UNIQUE (institution_id, academic_year_id, code);


--
-- Name: elective_baskets uq_elective_baskets_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_baskets
    ADD CONSTRAINT uq_elective_baskets_inst_id UNIQUE (institution_id, id);


--
-- Name: timetable_entry_faculty uq_entry_faculty; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty
    ADD CONSTRAINT uq_entry_faculty UNIQUE (institution_id, timetable_entry_id, faculty_id);


--
-- Name: timetable_entries uq_entry_section_slot; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT uq_entry_section_slot UNIQUE (institution_id, timetable_version_id, section_id, time_slot_id);


--
-- Name: faculty uq_faculty_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.faculty
    ADD CONSTRAINT uq_faculty_inst_id UNIQUE (institution_id, id);


--
-- Name: institution_constraint_config uq_institution_constraint; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_constraint_config
    ADD CONSTRAINT uq_institution_constraint UNIQUE (institution_id, constraint_code);


--
-- Name: institution_period_config uq_period_config; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_period_config
    ADD CONSTRAINT uq_period_config UNIQUE (institution_id, shift_id, day, period);


--
-- Name: rooms uq_rooms_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT uq_rooms_inst_id UNIQUE (institution_id, id);


--
-- Name: section_batches uq_section_batch; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_batches
    ADD CONSTRAINT uq_section_batch UNIQUE (institution_id, section_id, batch_name);


--
-- Name: section_subjects uq_section_subject; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT uq_section_subject UNIQUE (institution_id, section_id, subject_id);


--
-- Name: sections uq_sections_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT uq_sections_inst_id UNIQUE (institution_id, id);


--
-- Name: solver_runs uq_solver_runs_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solver_runs
    ADD CONSTRAINT uq_solver_runs_inst_id UNIQUE (institution_id, id);


--
-- Name: subjects uq_subjects_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subjects
    ADD CONSTRAINT uq_subjects_inst_id UNIQUE (institution_id, id);


--
-- Name: time_slots uq_time_slots_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.time_slots
    ADD CONSTRAINT uq_time_slots_inst_id UNIQUE (institution_id, id);


--
-- Name: timetable_entries uq_timetable_entries_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT uq_timetable_entries_inst_id UNIQUE (institution_id, id);


--
-- Name: timetable_versions uq_timetable_versions_inst_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions
    ADD CONSTRAINT uq_timetable_versions_inst_id UNIQUE (institution_id, id);


--
-- Name: users uq_users_institution_email; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT uq_users_institution_email UNIQUE (institution_id, email);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: venue_staff_assignments venue_staff_assignments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.venue_staff_assignments
    ADD CONSTRAINT venue_staff_assignments_pkey PRIMARY KEY (id);


--
-- Name: idx_academic_years_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_academic_years_institution_id ON public.academic_years USING btree (institution_id);


--
-- Name: idx_agent_actions_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_agent_actions_institution_id ON public.agent_actions USING btree (institution_id);


--
-- Name: idx_agent_decisions_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_agent_decisions_institution_id ON public.agent_decisions USING btree (institution_id);


--
-- Name: idx_agent_events_affected_sections_gin; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_agent_events_affected_sections_gin ON public.agent_events USING gin (affected_sections jsonb_path_ops);


--
-- Name: idx_agent_events_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_agent_events_institution_id ON public.agent_events USING btree (institution_id);


--
-- Name: idx_agent_runs_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_agent_runs_institution_id ON public.agent_runs USING btree (institution_id);


--
-- Name: idx_agent_sessions_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_agent_sessions_institution_id ON public.agent_sessions USING btree (institution_id);


--
-- Name: idx_approval_requests_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_approval_requests_institution_id ON public.approval_requests USING btree (institution_id);


--
-- Name: idx_audit_logs_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_audit_logs_institution_id ON public.audit_logs USING btree (institution_id);


--
-- Name: idx_block_transit_costs_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_block_transit_costs_institution_id ON public.block_transit_costs USING btree (institution_id);


--
-- Name: idx_branches_dept_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_branches_dept_id ON public.branches USING btree (dept_id);


--
-- Name: idx_branches_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_branches_institution_id ON public.branches USING btree (institution_id);


--
-- Name: idx_clash_reports_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_clash_reports_institution_id ON public.clash_reports USING btree (institution_id);


--
-- Name: idx_clash_reports_room_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_clash_reports_room_id ON public.clash_reports USING btree (room_id);


--
-- Name: idx_clash_reports_sec_a; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_clash_reports_sec_a ON public.clash_reports USING btree (section_a_id);


--
-- Name: idx_clash_reports_sec_b; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_clash_reports_sec_b ON public.clash_reports USING btree (section_b_id);


--
-- Name: idx_clash_reports_version; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_clash_reports_version ON public.clash_reports USING btree (timetable_version_id);


--
-- Name: idx_clash_reports_version_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_clash_reports_version_type ON public.clash_reports USING btree (timetable_version_id, clash_type);


--
-- Name: idx_combined_cohorts_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_combined_cohorts_institution_id ON public.combined_cohorts USING btree (institution_id);


--
-- Name: idx_combined_cohorts_primary_sec; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_combined_cohorts_primary_sec ON public.combined_cohorts USING btree (primary_section_id);


--
-- Name: idx_combined_cohorts_room; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_combined_cohorts_room ON public.combined_cohorts USING btree (designated_room_id);


--
-- Name: idx_constraint_definitions_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_constraint_definitions_institution_id ON public.constraint_definitions USING btree (institution_id);


--
-- Name: idx_departments_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_departments_institution_id ON public.departments USING btree (institution_id);


--
-- Name: idx_elective_basket_subjects_inst_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_elective_basket_subjects_inst_id ON public.elective_basket_subjects USING btree (institution_id);


--
-- Name: idx_elective_baskets_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_elective_baskets_institution_id ON public.elective_baskets USING btree (institution_id);


--
-- Name: idx_faculty_dept_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_faculty_dept_id ON public.faculty USING btree (dept_id);


--
-- Name: idx_faculty_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_faculty_institution_id ON public.faculty USING btree (institution_id);


--
-- Name: idx_inst_constraint_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_inst_constraint_institution_id ON public.institution_constraint_config USING btree (institution_id);


--
-- Name: idx_inst_mandatory_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_inst_mandatory_institution_id ON public.institutional_mandatory_sessions USING btree (institution_id);


--
-- Name: idx_institutional_slot_locks_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_institutional_slot_locks_institution_id ON public.institutional_slot_locks USING btree (institution_id);


--
-- Name: idx_multi_faculty_assignments_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_multi_faculty_assignments_institution_id ON public.multi_faculty_assignments USING btree (institution_id);


--
-- Name: idx_notification_dispatches_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_notification_dispatches_institution_id ON public.notification_dispatches USING btree (institution_id);


--
-- Name: idx_notification_recipients_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_notification_recipients_institution_id ON public.notification_recipients USING btree (institution_id);


--
-- Name: idx_period_config_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_period_config_institution_id ON public.institution_period_config USING btree (institution_id);


--
-- Name: idx_rooms_dept_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_rooms_dept_id ON public.rooms USING btree (dept_id);


--
-- Name: idx_rooms_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_rooms_institution_id ON public.rooms USING btree (institution_id);


--
-- Name: idx_section_batches_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_section_batches_institution_id ON public.section_batches USING btree (institution_id);


--
-- Name: idx_section_subjects_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_section_subjects_institution_id ON public.section_subjects USING btree (institution_id);


--
-- Name: idx_section_subjects_lab_fac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_section_subjects_lab_fac ON public.section_subjects USING btree (lab_lead_faculty_id);


--
-- Name: idx_section_subjects_lec_fac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_section_subjects_lec_fac ON public.section_subjects USING btree (lecture_faculty_id);


--
-- Name: idx_section_subjects_section_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_section_subjects_section_id ON public.section_subjects USING btree (section_id);


--
-- Name: idx_section_subjects_subject_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_section_subjects_subject_id ON public.section_subjects USING btree (subject_id);


--
-- Name: idx_section_subjects_tut_fac; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_section_subjects_tut_fac ON public.section_subjects USING btree (tutorial_faculty_id);


--
-- Name: idx_sections_academic_year; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sections_academic_year ON public.sections USING btree (academic_year_id);


--
-- Name: idx_sections_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sections_institution_id ON public.sections USING btree (institution_id);


--
-- Name: idx_solver_runs_celery_job_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX idx_solver_runs_celery_job_id ON public.solver_runs USING btree (institution_id, celery_job_id);


--
-- Name: idx_solver_runs_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_solver_runs_institution_id ON public.solver_runs USING btree (institution_id);


--
-- Name: idx_solver_runs_status_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_solver_runs_status_id ON public.solver_runs USING btree (status, id DESC);


--
-- Name: idx_subjects_dept_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_subjects_dept_id ON public.subjects USING btree (dept_id);


--
-- Name: idx_subjects_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_subjects_institution_id ON public.subjects USING btree (institution_id);


--
-- Name: idx_system_settings_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_system_settings_institution_id ON public.system_settings USING btree (institution_id);


--
-- Name: idx_time_slots_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_time_slots_institution_id ON public.time_slots USING btree (institution_id);


--
-- Name: idx_timetable_change_sets_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_timetable_change_sets_institution_id ON public.timetable_change_sets USING btree (institution_id);


--
-- Name: idx_timetable_entries_backup_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_timetable_entries_backup_institution_id ON public.timetable_entries_backup USING btree (institution_id);


--
-- Name: idx_timetable_entries_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_timetable_entries_institution_id ON public.timetable_entries USING btree (institution_id);


--
-- Name: idx_timetable_entry_faculty_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_timetable_entry_faculty_institution_id ON public.timetable_entry_faculty USING btree (institution_id);


--
-- Name: idx_timetable_versions_backup_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_timetable_versions_backup_institution_id ON public.timetable_versions_backup USING btree (institution_id);


--
-- Name: idx_timetable_versions_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_timetable_versions_institution_id ON public.timetable_versions USING btree (institution_id);


--
-- Name: idx_tt_entries_backup_version; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_backup_version ON public.timetable_entries_backup USING btree (backup_version_id);


--
-- Name: idx_tt_entries_covering; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_covering ON public.timetable_entries USING btree (timetable_version_id, section_id, time_slot_id);


--
-- Name: idx_tt_entries_faculty_ids_gin; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_faculty_ids_gin ON public.timetable_entries USING gin (faculty_ids jsonb_path_ops);


--
-- Name: idx_tt_entries_room_slot; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_room_slot ON public.timetable_entries USING btree (timetable_version_id, room_id, time_slot_id);


--
-- Name: idx_tt_entries_room_version; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_room_version ON public.timetable_entries USING btree (room_id, timetable_version_id, time_slot_id);


--
-- Name: idx_tt_entries_section_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_section_id ON public.timetable_entries USING btree (section_id);


--
-- Name: idx_tt_entries_subject; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_subject ON public.timetable_entries USING btree (subject_id);


--
-- Name: idx_tt_entries_time_slot; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_time_slot ON public.timetable_entries USING btree (time_slot_id);


--
-- Name: idx_tt_entries_version; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_version ON public.timetable_entries USING btree (timetable_version_id);


--
-- Name: idx_tt_entries_version_section; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_entries_version_section ON public.timetable_entries USING btree (timetable_version_id, section_id);


--
-- Name: idx_tt_versions_academic_year; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_versions_academic_year ON public.timetable_versions USING btree (academic_year_id);


--
-- Name: idx_tt_versions_active; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_versions_active ON public.timetable_versions USING btree (is_current, id DESC);


--
-- Name: idx_tt_versions_backup_orig_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_versions_backup_orig_id ON public.timetable_versions_backup USING btree (original_version_id);


--
-- Name: idx_tt_versions_solver_run; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_tt_versions_solver_run ON public.timetable_versions USING btree (solver_run_id);


--
-- Name: idx_users_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_users_institution_id ON public.users USING btree (institution_id);


--
-- Name: idx_venue_staff_assignments_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_venue_staff_assignments_institution_id ON public.venue_staff_assignments USING btree (institution_id);


--
-- Name: ix_academic_years_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_academic_years_id ON public.academic_years USING btree (id);


--
-- Name: ix_agent_actions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_actions_id ON public.agent_actions USING btree (id);


--
-- Name: ix_agent_actions_session_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_actions_session_id ON public.agent_actions USING btree (session_id);


--
-- Name: ix_agent_decisions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_decisions_id ON public.agent_decisions USING btree (id);


--
-- Name: ix_agent_decisions_session_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_decisions_session_id ON public.agent_decisions USING btree (session_id);


--
-- Name: ix_agent_events_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_events_id ON public.agent_events USING btree (id);


--
-- Name: ix_agent_events_session_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_events_session_id ON public.agent_events USING btree (session_id);


--
-- Name: ix_agent_runs_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_runs_id ON public.agent_runs USING btree (id);


--
-- Name: ix_agent_runs_session_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_runs_session_id ON public.agent_runs USING btree (session_id);


--
-- Name: ix_agent_sessions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_agent_sessions_id ON public.agent_sessions USING btree (id);


--
-- Name: ix_approval_requests_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_approval_requests_id ON public.approval_requests USING btree (id);


--
-- Name: ix_approval_requests_session_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_approval_requests_session_id ON public.approval_requests USING btree (session_id);


--
-- Name: ix_audit_logs_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_id ON public.audit_logs USING btree (id);


--
-- Name: ix_block_transit_costs_from_block; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_block_transit_costs_from_block ON public.block_transit_costs USING btree (from_block);


--
-- Name: ix_block_transit_costs_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_block_transit_costs_id ON public.block_transit_costs USING btree (id);


--
-- Name: ix_block_transit_costs_to_block; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_block_transit_costs_to_block ON public.block_transit_costs USING btree (to_block);


--
-- Name: ix_branches_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_branches_code ON public.branches USING btree (code);


--
-- Name: ix_branches_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_branches_id ON public.branches USING btree (id);


--
-- Name: ix_clash_reports_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_clash_reports_id ON public.clash_reports USING btree (id);


--
-- Name: ix_combined_cohorts_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_combined_cohorts_id ON public.combined_cohorts USING btree (id);


--
-- Name: ix_constraint_definitions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_constraint_definitions_id ON public.constraint_definitions USING btree (id);


--
-- Name: ix_departments_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_departments_id ON public.departments USING btree (id);


--
-- Name: ix_elective_basket_subjects_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_elective_basket_subjects_id ON public.elective_basket_subjects USING btree (id);


--
-- Name: ix_elective_basket_subjects_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_elective_basket_subjects_institution_id ON public.elective_basket_subjects USING btree (institution_id);


--
-- Name: ix_elective_baskets_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_elective_baskets_id ON public.elective_baskets USING btree (id);


--
-- Name: ix_elective_baskets_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_elective_baskets_institution_id ON public.elective_baskets USING btree (institution_id);


--
-- Name: ix_faculty_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_faculty_id ON public.faculty USING btree (id);


--
-- Name: ix_faculty_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_faculty_name ON public.faculty USING btree (name);


--
-- Name: ix_institution_constraint_config_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institution_constraint_config_id ON public.institution_constraint_config USING btree (id);


--
-- Name: ix_institution_constraint_config_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institution_constraint_config_institution_id ON public.institution_constraint_config USING btree (institution_id);


--
-- Name: ix_institution_period_config_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institution_period_config_id ON public.institution_period_config USING btree (id);


--
-- Name: ix_institution_period_config_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institution_period_config_institution_id ON public.institution_period_config USING btree (institution_id);


--
-- Name: ix_institutional_mandatory_sessions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institutional_mandatory_sessions_id ON public.institutional_mandatory_sessions USING btree (id);


--
-- Name: ix_institutional_mandatory_sessions_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institutional_mandatory_sessions_institution_id ON public.institutional_mandatory_sessions USING btree (institution_id);


--
-- Name: ix_institutional_slot_locks_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institutional_slot_locks_id ON public.institutional_slot_locks USING btree (id);


--
-- Name: ix_institutional_slot_locks_lock_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institutional_slot_locks_lock_type ON public.institutional_slot_locks USING btree (lock_type);


--
-- Name: ix_institutions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_institutions_id ON public.institutions USING btree (id);


--
-- Name: ix_multi_faculty_assignments_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_multi_faculty_assignments_id ON public.multi_faculty_assignments USING btree (id);


--
-- Name: ix_notification_dispatches_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notification_dispatches_id ON public.notification_dispatches USING btree (id);


--
-- Name: ix_notification_dispatches_version_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notification_dispatches_version_id ON public.notification_dispatches USING btree (version_id);


--
-- Name: ix_notification_recipients_dispatch_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notification_recipients_dispatch_id ON public.notification_recipients USING btree (dispatch_id);


--
-- Name: ix_notification_recipients_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_notification_recipients_id ON public.notification_recipients USING btree (id);


--
-- Name: ix_rooms_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_rooms_id ON public.rooms USING btree (id);


--
-- Name: ix_section_batches_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_section_batches_id ON public.section_batches USING btree (id);


--
-- Name: ix_section_batches_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_section_batches_institution_id ON public.section_batches USING btree (institution_id);


--
-- Name: ix_section_subjects_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_section_subjects_id ON public.section_subjects USING btree (id);


--
-- Name: ix_sections_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sections_id ON public.sections USING btree (id);


--
-- Name: ix_sections_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_sections_name ON public.sections USING btree (name);


--
-- Name: ix_solver_runs_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_solver_runs_id ON public.solver_runs USING btree (id);


--
-- Name: ix_subjects_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_subjects_id ON public.subjects USING btree (id);


--
-- Name: ix_system_settings_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_system_settings_id ON public.system_settings USING btree (id);


--
-- Name: ix_time_slots_day; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_time_slots_day ON public.time_slots USING btree (day);


--
-- Name: ix_time_slots_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_time_slots_id ON public.time_slots USING btree (id);


--
-- Name: ix_timetable_change_sets_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_change_sets_id ON public.timetable_change_sets USING btree (id);


--
-- Name: ix_timetable_change_sets_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_change_sets_status ON public.timetable_change_sets USING btree (status);


--
-- Name: ix_timetable_change_sets_version_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_change_sets_version_id ON public.timetable_change_sets USING btree (version_id);


--
-- Name: ix_timetable_entries_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_entries_id ON public.timetable_entries USING btree (id);


--
-- Name: ix_timetable_entry_faculty_faculty_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_entry_faculty_faculty_id ON public.timetable_entry_faculty USING btree (faculty_id);


--
-- Name: ix_timetable_entry_faculty_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_entry_faculty_id ON public.timetable_entry_faculty USING btree (id);


--
-- Name: ix_timetable_entry_faculty_timetable_entry_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_entry_faculty_timetable_entry_id ON public.timetable_entry_faculty USING btree (timetable_entry_id);


--
-- Name: ix_timetable_versions_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_versions_id ON public.timetable_versions USING btree (id);


--
-- Name: ix_timetable_versions_version_label; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_timetable_versions_version_label ON public.timetable_versions USING btree (version_label);


--
-- Name: ix_users_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_users_id ON public.users USING btree (id);


--
-- Name: ix_users_institution_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_users_institution_id ON public.users USING btree (institution_id);


--
-- Name: ix_venue_staff_assignments_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_venue_staff_assignments_id ON public.venue_staff_assignments USING btree (id);


--
-- Name: ix_venue_staff_assignments_room_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_venue_staff_assignments_room_code ON public.venue_staff_assignments USING btree (room_code);


--
-- Name: uq_academic_years_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_academic_years_tenant_scope ON public.academic_years USING btree (institution_id, year, semester);


--
-- Name: uq_active_version_per_institution_year; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_active_version_per_institution_year ON public.timetable_versions USING btree (institution_id, academic_year_id) WHERE (is_current = true);


--
-- Name: uq_branches_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_branches_tenant_scope ON public.branches USING btree (institution_id, upper((code)::text));


--
-- Name: uq_combined_cohorts_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_combined_cohorts_tenant_scope ON public.combined_cohorts USING btree (institution_id, code);


--
-- Name: uq_constraint_definitions_tenant_code; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_constraint_definitions_tenant_code ON public.constraint_definitions USING btree (institution_id, code);


--
-- Name: uq_current_academic_period_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_current_academic_period_tenant_scope ON public.academic_years USING btree (institution_id) WHERE (is_current IS TRUE);


--
-- Name: uq_departments_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_departments_tenant_scope ON public.departments USING btree (institution_id, upper((code)::text));


--
-- Name: uq_faculty_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_faculty_tenant_scope ON public.faculty USING btree (institution_id, employee_id);


--
-- Name: uq_multi_faculty_assignments_inst_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_multi_faculty_assignments_inst_id ON public.multi_faculty_assignments USING btree (institution_id, id);


--
-- Name: uq_mv_sec_slot; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_mv_sec_slot ON public.mv_current_timetable_grid USING btree (section_id, time_slot_id);


--
-- Name: uq_notification_dispatches_inst_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_notification_dispatches_inst_id ON public.notification_dispatches USING btree (institution_id, id);


--
-- Name: uq_physical_room_slot_per_version; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_physical_room_slot_per_version ON public.timetable_entries USING btree (institution_id, timetable_version_id, room_id, time_slot_id) WHERE ((room_id IS NOT NULL) AND (room_id <> 477) AND (is_global_sync = false) AND (timetable_version_id >= 255));


--
-- Name: uq_rooms_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_rooms_tenant_scope ON public.rooms USING btree (institution_id, upper((code)::text));


--
-- Name: uq_section_subjects_inst_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_section_subjects_inst_id ON public.section_subjects USING btree (institution_id, id);


--
-- Name: uq_sections_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_sections_tenant_scope ON public.sections USING btree (institution_id, branch_id, year_level, label, academic_year_id);


--
-- Name: uq_subjects_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_subjects_tenant_scope ON public.subjects USING btree (institution_id, code);


--
-- Name: uq_system_settings_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_system_settings_tenant_scope ON public.system_settings USING btree (institution_id, key);


--
-- Name: uq_time_slots_tenant_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_time_slots_tenant_scope ON public.time_slots USING btree (institution_id, day, period);


--
-- Name: uq_timetable_change_sets_inst_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_timetable_change_sets_inst_id ON public.timetable_change_sets USING btree (institution_id, id);


--
-- Name: uq_timetable_entries_backup_inst_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_timetable_entries_backup_inst_id ON public.timetable_entries_backup USING btree (institution_id, id);


--
-- Name: uq_timetable_versions_backup_inst_id; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_timetable_versions_backup_inst_id ON public.timetable_versions_backup USING btree (institution_id, id);


--
-- Name: timetable_versions trg_protect_timetable_snapshots; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_protect_timetable_snapshots BEFORE UPDATE ON public.timetable_versions FOR EACH ROW EXECUTE FUNCTION public.protect_published_timetable_snapshots();


--
-- Name: academic_years academic_years_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.academic_years
    ADD CONSTRAINT academic_years_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: agent_actions agent_actions_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_actions
    ADD CONSTRAINT agent_actions_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: agent_actions agent_actions_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_actions
    ADD CONSTRAINT agent_actions_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.agent_sessions(id) ON DELETE CASCADE;


--
-- Name: agent_decisions agent_decisions_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_decisions
    ADD CONSTRAINT agent_decisions_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: agent_decisions agent_decisions_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_decisions
    ADD CONSTRAINT agent_decisions_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.agent_sessions(id) ON DELETE CASCADE;


--
-- Name: agent_events agent_events_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_events
    ADD CONSTRAINT agent_events_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: agent_events agent_events_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_events
    ADD CONSTRAINT agent_events_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.agent_sessions(id) ON DELETE CASCADE;


--
-- Name: agent_runs agent_runs_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs
    ADD CONSTRAINT agent_runs_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: agent_runs agent_runs_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs
    ADD CONSTRAINT agent_runs_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.agent_sessions(id) ON DELETE CASCADE;


--
-- Name: agent_sessions agent_sessions_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_sessions
    ADD CONSTRAINT agent_sessions_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: approval_requests approval_requests_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_requests
    ADD CONSTRAINT approval_requests_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: approval_requests approval_requests_session_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_requests
    ADD CONSTRAINT approval_requests_session_id_fkey FOREIGN KEY (session_id) REFERENCES public.agent_sessions(id) ON DELETE CASCADE;


--
-- Name: audit_logs audit_logs_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: block_transit_costs block_transit_costs_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.block_transit_costs
    ADD CONSTRAINT block_transit_costs_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: branches branches_dept_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.branches
    ADD CONSTRAINT branches_dept_id_fkey FOREIGN KEY (dept_id) REFERENCES public.departments(id);


--
-- Name: branches branches_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.branches
    ADD CONSTRAINT branches_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: clash_reports clash_reports_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clash_reports
    ADD CONSTRAINT clash_reports_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: combined_cohorts combined_cohorts_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.combined_cohorts
    ADD CONSTRAINT combined_cohorts_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: departments departments_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.departments
    ADD CONSTRAINT departments_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: elective_basket_subjects elective_basket_subjects_basket_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects
    ADD CONSTRAINT elective_basket_subjects_basket_id_fkey FOREIGN KEY (basket_id) REFERENCES public.elective_baskets(id) ON DELETE CASCADE;


--
-- Name: elective_basket_subjects elective_basket_subjects_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects
    ADD CONSTRAINT elective_basket_subjects_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE CASCADE;


--
-- Name: elective_basket_subjects elective_basket_subjects_subject_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects
    ADD CONSTRAINT elective_basket_subjects_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES public.subjects(id) ON DELETE CASCADE;


--
-- Name: elective_baskets elective_baskets_academic_year_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_baskets
    ADD CONSTRAINT elective_baskets_academic_year_id_fkey FOREIGN KEY (academic_year_id) REFERENCES public.academic_years(id) ON DELETE CASCADE;


--
-- Name: elective_baskets elective_baskets_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_baskets
    ADD CONSTRAINT elective_baskets_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE CASCADE;


--
-- Name: faculty faculty_dept_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.faculty
    ADD CONSTRAINT faculty_dept_id_fkey FOREIGN KEY (dept_id) REFERENCES public.departments(id);


--
-- Name: faculty faculty_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.faculty
    ADD CONSTRAINT faculty_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: agent_actions fk_agent_actions_session_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_actions
    ADD CONSTRAINT fk_agent_actions_session_composite FOREIGN KEY (institution_id, session_id) REFERENCES public.agent_sessions(institution_id, id) ON DELETE CASCADE;


--
-- Name: agent_decisions fk_agent_decisions_session_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_decisions
    ADD CONSTRAINT fk_agent_decisions_session_composite FOREIGN KEY (institution_id, session_id) REFERENCES public.agent_sessions(institution_id, id) ON DELETE CASCADE;


--
-- Name: agent_events fk_agent_events_session_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_events
    ADD CONSTRAINT fk_agent_events_session_composite FOREIGN KEY (institution_id, session_id) REFERENCES public.agent_sessions(institution_id, id) ON DELETE CASCADE;


--
-- Name: agent_runs fk_agent_runs_session_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.agent_runs
    ADD CONSTRAINT fk_agent_runs_session_composite FOREIGN KEY (institution_id, session_id) REFERENCES public.agent_sessions(institution_id, id) ON DELETE CASCADE;


--
-- Name: approval_requests fk_approval_requests_session_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_requests
    ADD CONSTRAINT fk_approval_requests_session_composite FOREIGN KEY (institution_id, session_id) REFERENCES public.agent_sessions(institution_id, id) ON DELETE CASCADE;


--
-- Name: branches fk_branches_dept_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.branches
    ADD CONSTRAINT fk_branches_dept_composite FOREIGN KEY (institution_id, dept_id) REFERENCES public.departments(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_change_sets fk_change_sets_dispatch_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_change_sets
    ADD CONSTRAINT fk_change_sets_dispatch_tenant FOREIGN KEY (institution_id, dispatch_id) REFERENCES public.notification_dispatches(institution_id, id) ON DELETE SET NULL (dispatch_id);


--
-- Name: timetable_change_sets fk_change_sets_version_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_change_sets
    ADD CONSTRAINT fk_change_sets_version_tenant FOREIGN KEY (institution_id, version_id) REFERENCES public.timetable_versions(institution_id, id) ON DELETE RESTRICT;


--
-- Name: clash_reports fk_clash_room_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clash_reports
    ADD CONSTRAINT fk_clash_room_composite FOREIGN KEY (institution_id, room_id) REFERENCES public.rooms(institution_id, id);


--
-- Name: clash_reports fk_clash_section_a_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clash_reports
    ADD CONSTRAINT fk_clash_section_a_composite FOREIGN KEY (institution_id, section_a_id) REFERENCES public.sections(institution_id, id);


--
-- Name: clash_reports fk_clash_section_b_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clash_reports
    ADD CONSTRAINT fk_clash_section_b_composite FOREIGN KEY (institution_id, section_b_id) REFERENCES public.sections(institution_id, id);


--
-- Name: clash_reports fk_clash_version_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.clash_reports
    ADD CONSTRAINT fk_clash_version_composite FOREIGN KEY (institution_id, timetable_version_id) REFERENCES public.timetable_versions(institution_id, id) ON DELETE CASCADE;


--
-- Name: combined_cohorts fk_combined_cohorts_designated_room_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.combined_cohorts
    ADD CONSTRAINT fk_combined_cohorts_designated_room_tenant FOREIGN KEY (institution_id, designated_room_id) REFERENCES public.rooms(institution_id, id);


--
-- Name: combined_cohorts fk_combined_cohorts_primary_section_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.combined_cohorts
    ADD CONSTRAINT fk_combined_cohorts_primary_section_tenant FOREIGN KEY (institution_id, primary_section_id) REFERENCES public.sections(institution_id, id);


--
-- Name: constraint_definitions fk_constraint_definitions_institution; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.constraint_definitions
    ADD CONSTRAINT fk_constraint_definitions_institution FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: departments fk_department_head_faculty_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.departments
    ADD CONSTRAINT fk_department_head_faculty_composite FOREIGN KEY (institution_id, head_faculty_id) REFERENCES public.faculty(institution_id, id);


--
-- Name: elective_basket_subjects fk_ebs_basket_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects
    ADD CONSTRAINT fk_ebs_basket_composite FOREIGN KEY (institution_id, basket_id) REFERENCES public.elective_baskets(institution_id, id) ON DELETE CASCADE;


--
-- Name: elective_basket_subjects fk_ebs_subject_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_basket_subjects
    ADD CONSTRAINT fk_ebs_subject_composite FOREIGN KEY (institution_id, subject_id) REFERENCES public.subjects(institution_id, id) ON DELETE CASCADE;


--
-- Name: elective_baskets fk_elec_baskets_ay_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.elective_baskets
    ADD CONSTRAINT fk_elec_baskets_ay_composite FOREIGN KEY (institution_id, academic_year_id) REFERENCES public.academic_years(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_entries_backup fk_entries_backup_room_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT fk_entries_backup_room_tenant FOREIGN KEY (institution_id, room_id) REFERENCES public.rooms(institution_id, id) ON DELETE SET NULL (room_id);


--
-- Name: timetable_entries_backup fk_entries_backup_section_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT fk_entries_backup_section_tenant FOREIGN KEY (institution_id, section_id) REFERENCES public.sections(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_entries_backup fk_entries_backup_slot_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT fk_entries_backup_slot_tenant FOREIGN KEY (institution_id, time_slot_id) REFERENCES public.time_slots(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_entries_backup fk_entries_backup_subject_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT fk_entries_backup_subject_tenant FOREIGN KEY (institution_id, subject_id) REFERENCES public.subjects(institution_id, id) ON DELETE SET NULL (subject_id);


--
-- Name: timetable_entries_backup fk_entries_backup_version_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT fk_entries_backup_version_tenant FOREIGN KEY (institution_id, backup_version_id) REFERENCES public.timetable_versions_backup(institution_id, id) ON DELETE CASCADE;


--
-- Name: timetable_entries fk_entries_room_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT fk_entries_room_composite FOREIGN KEY (institution_id, room_id) REFERENCES public.rooms(institution_id, id) ON DELETE SET NULL (room_id);


--
-- Name: timetable_entries fk_entries_section_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT fk_entries_section_composite FOREIGN KEY (institution_id, section_id) REFERENCES public.sections(institution_id, id) ON DELETE CASCADE;


--
-- Name: timetable_entries fk_entries_subject_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT fk_entries_subject_composite FOREIGN KEY (institution_id, subject_id) REFERENCES public.subjects(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_entries fk_entries_time_slot_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT fk_entries_time_slot_composite FOREIGN KEY (institution_id, time_slot_id) REFERENCES public.time_slots(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_entries fk_entries_version_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT fk_entries_version_composite FOREIGN KEY (institution_id, timetable_version_id) REFERENCES public.timetable_versions(institution_id, id) ON DELETE CASCADE;


--
-- Name: timetable_entry_faculty fk_entry_fac_entry_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty
    ADD CONSTRAINT fk_entry_fac_entry_composite FOREIGN KEY (institution_id, timetable_entry_id) REFERENCES public.timetable_entries(institution_id, id) ON DELETE CASCADE;


--
-- Name: timetable_entry_faculty fk_entry_fac_faculty_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty
    ADD CONSTRAINT fk_entry_fac_faculty_composite FOREIGN KEY (institution_id, faculty_id) REFERENCES public.faculty(institution_id, id) ON DELETE CASCADE;


--
-- Name: faculty fk_faculty_dept_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.faculty
    ADD CONSTRAINT fk_faculty_dept_composite FOREIGN KEY (institution_id, dept_id) REFERENCES public.departments(institution_id, id) ON DELETE RESTRICT;


--
-- Name: institution_constraint_config fk_institution_constraint_config_tenant_code; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_constraint_config
    ADD CONSTRAINT fk_institution_constraint_config_tenant_code FOREIGN KEY (institution_id, constraint_code) REFERENCES public.constraint_definitions(institution_id, code) ON DELETE CASCADE;


--
-- Name: multi_faculty_assignments fk_multi_faculty_assignments_institution; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.multi_faculty_assignments
    ADD CONSTRAINT fk_multi_faculty_assignments_institution FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: multi_faculty_assignments fk_multi_faculty_primary_faculty_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.multi_faculty_assignments
    ADD CONSTRAINT fk_multi_faculty_primary_faculty_tenant FOREIGN KEY (institution_id, primary_faculty_id) REFERENCES public.faculty(institution_id, id) ON DELETE RESTRICT;


--
-- Name: multi_faculty_assignments fk_multi_faculty_section_subject_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.multi_faculty_assignments
    ADD CONSTRAINT fk_multi_faculty_section_subject_tenant FOREIGN KEY (institution_id, section_subject_id) REFERENCES public.section_subjects(institution_id, id) ON DELETE CASCADE;


--
-- Name: notification_recipients fk_notification_recipients_dispatch_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients
    ADD CONSTRAINT fk_notification_recipients_dispatch_tenant FOREIGN KEY (institution_id, dispatch_id) REFERENCES public.notification_dispatches(institution_id, id) ON DELETE CASCADE;


--
-- Name: rooms fk_rooms_dept_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT fk_rooms_dept_composite FOREIGN KEY (institution_id, dept_id) REFERENCES public.departments(institution_id, id) ON DELETE RESTRICT;


--
-- Name: section_batches fk_sec_batches_section_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_batches
    ADD CONSTRAINT fk_sec_batches_section_composite FOREIGN KEY (institution_id, section_id) REFERENCES public.sections(institution_id, id) ON DELETE CASCADE;


--
-- Name: section_subjects fk_sec_sub_labfac_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT fk_sec_sub_labfac_composite FOREIGN KEY (institution_id, lab_lead_faculty_id) REFERENCES public.faculty(institution_id, id) ON DELETE SET NULL (lab_lead_faculty_id);


--
-- Name: section_subjects fk_sec_sub_lecfac_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT fk_sec_sub_lecfac_composite FOREIGN KEY (institution_id, lecture_faculty_id) REFERENCES public.faculty(institution_id, id) ON DELETE SET NULL (lecture_faculty_id);


--
-- Name: section_subjects fk_sec_sub_section_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT fk_sec_sub_section_composite FOREIGN KEY (institution_id, section_id) REFERENCES public.sections(institution_id, id) ON DELETE CASCADE;


--
-- Name: section_subjects fk_sec_sub_subject_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT fk_sec_sub_subject_composite FOREIGN KEY (institution_id, subject_id) REFERENCES public.subjects(institution_id, id) ON DELETE CASCADE;


--
-- Name: section_subjects fk_sec_sub_tutfac_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT fk_sec_sub_tutfac_composite FOREIGN KEY (institution_id, tutorial_faculty_id) REFERENCES public.faculty(institution_id, id) ON DELETE SET NULL (tutorial_faculty_id);


--
-- Name: sections fk_sections_academic_year_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT fk_sections_academic_year_composite FOREIGN KEY (institution_id, academic_year_id) REFERENCES public.academic_years(institution_id, id) ON DELETE RESTRICT;


--
-- Name: sections fk_sections_branch_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT fk_sections_branch_composite FOREIGN KEY (institution_id, branch_id) REFERENCES public.branches(institution_id, id) ON DELETE RESTRICT;


--
-- Name: subjects fk_subjects_dept_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subjects
    ADD CONSTRAINT fk_subjects_dept_composite FOREIGN KEY (institution_id, dept_id) REFERENCES public.departments(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_change_sets fk_timetable_change_sets_institution; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_change_sets
    ADD CONSTRAINT fk_timetable_change_sets_institution FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: timetable_entries_backup fk_timetable_entries_backup_institution; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT fk_timetable_entries_backup_institution FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: timetable_versions_backup fk_timetable_versions_backup_institution; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions_backup
    ADD CONSTRAINT fk_timetable_versions_backup_institution FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: timetable_versions fk_timetable_versions_solver_run_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions
    ADD CONSTRAINT fk_timetable_versions_solver_run_tenant FOREIGN KEY (institution_id, solver_run_id) REFERENCES public.solver_runs(institution_id, id);


--
-- Name: timetable_versions fk_versions_academic_year_composite; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions
    ADD CONSTRAINT fk_versions_academic_year_composite FOREIGN KEY (institution_id, academic_year_id) REFERENCES public.academic_years(institution_id, id) ON DELETE RESTRICT;


--
-- Name: timetable_versions_backup fk_versions_backup_academic_year_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions_backup
    ADD CONSTRAINT fk_versions_backup_academic_year_tenant FOREIGN KEY (institution_id, academic_year_id) REFERENCES public.academic_years(institution_id, id) ON DELETE RESTRICT;


--
-- Name: institution_constraint_config institution_constraint_config_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_constraint_config
    ADD CONSTRAINT institution_constraint_config_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE CASCADE;


--
-- Name: institution_period_config institution_period_config_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institution_period_config
    ADD CONSTRAINT institution_period_config_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE CASCADE;


--
-- Name: institutional_mandatory_sessions institutional_mandatory_sessions_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutional_mandatory_sessions
    ADD CONSTRAINT institutional_mandatory_sessions_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE CASCADE;


--
-- Name: institutional_slot_locks institutional_slot_locks_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.institutional_slot_locks
    ADD CONSTRAINT institutional_slot_locks_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: multi_faculty_assignments multi_faculty_assignments_primary_faculty_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.multi_faculty_assignments
    ADD CONSTRAINT multi_faculty_assignments_primary_faculty_id_fkey FOREIGN KEY (primary_faculty_id) REFERENCES public.faculty(id);


--
-- Name: multi_faculty_assignments multi_faculty_assignments_section_subject_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.multi_faculty_assignments
    ADD CONSTRAINT multi_faculty_assignments_section_subject_id_fkey FOREIGN KEY (section_subject_id) REFERENCES public.section_subjects(id);


--
-- Name: notification_dispatches notification_dispatches_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_dispatches
    ADD CONSTRAINT notification_dispatches_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: notification_recipients notification_recipients_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.notification_recipients
    ADD CONSTRAINT notification_recipients_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: rooms rooms_dept_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT rooms_dept_id_fkey FOREIGN KEY (dept_id) REFERENCES public.departments(id);


--
-- Name: rooms rooms_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rooms
    ADD CONSTRAINT rooms_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: section_batches section_batches_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_batches
    ADD CONSTRAINT section_batches_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE CASCADE;


--
-- Name: section_batches section_batches_section_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_batches
    ADD CONSTRAINT section_batches_section_id_fkey FOREIGN KEY (section_id) REFERENCES public.sections(id) ON DELETE CASCADE;


--
-- Name: section_subjects section_subjects_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT section_subjects_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: section_subjects section_subjects_lab_lead_faculty_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT section_subjects_lab_lead_faculty_id_fkey FOREIGN KEY (lab_lead_faculty_id) REFERENCES public.faculty(id);


--
-- Name: section_subjects section_subjects_lecture_faculty_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT section_subjects_lecture_faculty_id_fkey FOREIGN KEY (lecture_faculty_id) REFERENCES public.faculty(id);


--
-- Name: section_subjects section_subjects_section_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT section_subjects_section_id_fkey FOREIGN KEY (section_id) REFERENCES public.sections(id) ON DELETE CASCADE;


--
-- Name: section_subjects section_subjects_subject_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT section_subjects_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES public.subjects(id);


--
-- Name: section_subjects section_subjects_tutorial_faculty_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.section_subjects
    ADD CONSTRAINT section_subjects_tutorial_faculty_id_fkey FOREIGN KEY (tutorial_faculty_id) REFERENCES public.faculty(id);


--
-- Name: sections sections_academic_year_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT sections_academic_year_id_fkey FOREIGN KEY (academic_year_id) REFERENCES public.academic_years(id);


--
-- Name: sections sections_branch_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT sections_branch_id_fkey FOREIGN KEY (branch_id) REFERENCES public.branches(id);


--
-- Name: sections sections_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sections
    ADD CONSTRAINT sections_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: solver_runs solver_runs_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.solver_runs
    ADD CONSTRAINT solver_runs_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: subjects subjects_dept_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subjects
    ADD CONSTRAINT subjects_dept_id_fkey FOREIGN KEY (dept_id) REFERENCES public.departments(id);


--
-- Name: subjects subjects_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.subjects
    ADD CONSTRAINT subjects_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: system_settings system_settings_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.system_settings
    ADD CONSTRAINT system_settings_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: time_slots time_slots_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.time_slots
    ADD CONSTRAINT time_slots_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: timetable_change_sets timetable_change_sets_dispatch_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_change_sets
    ADD CONSTRAINT timetable_change_sets_dispatch_id_fkey FOREIGN KEY (dispatch_id) REFERENCES public.notification_dispatches(id) ON DELETE SET NULL;


--
-- Name: timetable_entries_backup timetable_entries_backup_backup_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries_backup
    ADD CONSTRAINT timetable_entries_backup_backup_version_id_fkey FOREIGN KEY (backup_version_id) REFERENCES public.timetable_versions_backup(id) ON DELETE CASCADE;


--
-- Name: timetable_entries timetable_entries_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT timetable_entries_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: timetable_entries timetable_entries_room_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT timetable_entries_room_id_fkey FOREIGN KEY (room_id) REFERENCES public.rooms(id) ON DELETE SET NULL;


--
-- Name: timetable_entries timetable_entries_section_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT timetable_entries_section_id_fkey FOREIGN KEY (section_id) REFERENCES public.sections(id) ON DELETE CASCADE;


--
-- Name: timetable_entries timetable_entries_subject_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT timetable_entries_subject_id_fkey FOREIGN KEY (subject_id) REFERENCES public.subjects(id) ON DELETE CASCADE;


--
-- Name: timetable_entries timetable_entries_time_slot_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT timetable_entries_time_slot_id_fkey FOREIGN KEY (time_slot_id) REFERENCES public.time_slots(id);


--
-- Name: timetable_entries timetable_entries_timetable_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entries
    ADD CONSTRAINT timetable_entries_timetable_version_id_fkey FOREIGN KEY (timetable_version_id) REFERENCES public.timetable_versions(id) ON DELETE CASCADE;


--
-- Name: timetable_entry_faculty timetable_entry_faculty_faculty_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty
    ADD CONSTRAINT timetable_entry_faculty_faculty_id_fkey FOREIGN KEY (faculty_id) REFERENCES public.faculty(id) ON DELETE CASCADE;


--
-- Name: timetable_entry_faculty timetable_entry_faculty_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty
    ADD CONSTRAINT timetable_entry_faculty_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: timetable_entry_faculty timetable_entry_faculty_timetable_entry_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_entry_faculty
    ADD CONSTRAINT timetable_entry_faculty_timetable_entry_id_fkey FOREIGN KEY (timetable_entry_id) REFERENCES public.timetable_entries(id) ON DELETE CASCADE;


--
-- Name: timetable_versions timetable_versions_academic_year_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions
    ADD CONSTRAINT timetable_versions_academic_year_id_fkey FOREIGN KEY (academic_year_id) REFERENCES public.academic_years(id);


--
-- Name: timetable_versions timetable_versions_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.timetable_versions
    ADD CONSTRAINT timetable_versions_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: users users_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE CASCADE;


--
-- Name: venue_staff_assignments venue_staff_assignments_institution_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.venue_staff_assignments
    ADD CONSTRAINT venue_staff_assignments_institution_id_fkey FOREIGN KEY (institution_id) REFERENCES public.institutions(id) ON DELETE RESTRICT;


--
-- Name: academic_years; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.academic_years ENABLE ROW LEVEL SECURITY;

--
-- Name: agent_actions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.agent_actions ENABLE ROW LEVEL SECURITY;

--
-- Name: agent_decisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.agent_decisions ENABLE ROW LEVEL SECURITY;

--
-- Name: agent_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.agent_events ENABLE ROW LEVEL SECURITY;

--
-- Name: agent_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.agent_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: agent_sessions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.agent_sessions ENABLE ROW LEVEL SECURITY;

--
-- Name: approval_requests; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.approval_requests ENABLE ROW LEVEL SECURITY;

--
-- Name: audit_logs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

--
-- Name: block_transit_costs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.block_transit_costs ENABLE ROW LEVEL SECURITY;

--
-- Name: branches; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.branches ENABLE ROW LEVEL SECURITY;

--
-- Name: clash_reports; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.clash_reports ENABLE ROW LEVEL SECURITY;

--
-- Name: combined_cohorts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.combined_cohorts ENABLE ROW LEVEL SECURITY;

--
-- Name: constraint_definitions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.constraint_definitions ENABLE ROW LEVEL SECURITY;

--
-- Name: departments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.departments ENABLE ROW LEVEL SECURITY;

--
-- Name: elective_basket_subjects; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.elective_basket_subjects ENABLE ROW LEVEL SECURITY;

--
-- Name: elective_baskets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.elective_baskets ENABLE ROW LEVEL SECURITY;

--
-- Name: faculty; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.faculty ENABLE ROW LEVEL SECURITY;

--
-- Name: institution_constraint_config; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.institution_constraint_config ENABLE ROW LEVEL SECURITY;

--
-- Name: institution_period_config; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.institution_period_config ENABLE ROW LEVEL SECURITY;

--
-- Name: institutional_mandatory_sessions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.institutional_mandatory_sessions ENABLE ROW LEVEL SECURITY;

--
-- Name: institutional_slot_locks; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.institutional_slot_locks ENABLE ROW LEVEL SECURITY;

--
-- Name: multi_faculty_assignments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.multi_faculty_assignments ENABLE ROW LEVEL SECURITY;

--
-- Name: notification_dispatches; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.notification_dispatches ENABLE ROW LEVEL SECURITY;

--
-- Name: notification_recipients; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.notification_recipients ENABLE ROW LEVEL SECURITY;

--
-- Name: rooms; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.rooms ENABLE ROW LEVEL SECURITY;

--
-- Name: section_batches; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.section_batches ENABLE ROW LEVEL SECURITY;

--
-- Name: section_subjects; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.section_subjects ENABLE ROW LEVEL SECURITY;

--
-- Name: sections; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.sections ENABLE ROW LEVEL SECURITY;

--
-- Name: solver_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.solver_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: subjects; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.subjects ENABLE ROW LEVEL SECURITY;

--
-- Name: system_settings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.system_settings ENABLE ROW LEVEL SECURITY;

--
-- Name: academic_years tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.academic_years USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: agent_actions tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.agent_actions USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: agent_decisions tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.agent_decisions USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: agent_events tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.agent_events USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: agent_runs tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.agent_runs USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: agent_sessions tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.agent_sessions USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: approval_requests tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.approval_requests USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: audit_logs tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.audit_logs USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: block_transit_costs tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.block_transit_costs USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: branches tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.branches USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: clash_reports tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.clash_reports USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: combined_cohorts tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.combined_cohorts USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: constraint_definitions tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.constraint_definitions USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: departments tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.departments USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: elective_basket_subjects tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.elective_basket_subjects USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: elective_baskets tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.elective_baskets USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: faculty tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.faculty USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: institution_constraint_config tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.institution_constraint_config USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: institution_period_config tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.institution_period_config USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: institutional_mandatory_sessions tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.institutional_mandatory_sessions USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: institutional_slot_locks tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.institutional_slot_locks USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: multi_faculty_assignments tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.multi_faculty_assignments USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: notification_dispatches tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.notification_dispatches USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: notification_recipients tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.notification_recipients USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: rooms tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.rooms USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: section_batches tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.section_batches USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: section_subjects tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.section_subjects USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: sections tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.sections USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: solver_runs tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.solver_runs USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: subjects tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.subjects USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: system_settings tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.system_settings USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: time_slots tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.time_slots USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: timetable_change_sets tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.timetable_change_sets USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: timetable_entries tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.timetable_entries USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: timetable_entries_backup tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.timetable_entries_backup USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: timetable_entry_faculty tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.timetable_entry_faculty USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: timetable_versions tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.timetable_versions USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: timetable_versions_backup tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.timetable_versions_backup USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: users tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.users USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: venue_staff_assignments tenant_isolation_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_policy ON public.venue_staff_assignments USING ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer)) WITH CHECK ((institution_id = (NULLIF(current_setting('app.current_institution_id'::text, true), ''::text))::integer));


--
-- Name: time_slots; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.time_slots ENABLE ROW LEVEL SECURITY;

--
-- Name: timetable_change_sets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.timetable_change_sets ENABLE ROW LEVEL SECURITY;

--
-- Name: timetable_entries; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.timetable_entries ENABLE ROW LEVEL SECURITY;

--
-- Name: timetable_entries_backup; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.timetable_entries_backup ENABLE ROW LEVEL SECURITY;

--
-- Name: timetable_entry_faculty; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.timetable_entry_faculty ENABLE ROW LEVEL SECURITY;

--
-- Name: timetable_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.timetable_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: timetable_versions_backup; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.timetable_versions_backup ENABLE ROW LEVEL SECURITY;

--
-- Name: users user_auth_lookup_policy; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY user_auth_lookup_policy ON public.users FOR SELECT TO timetable_auth_lookup USING ((is_active IS TRUE));


--
-- Name: users; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;

--
-- Name: venue_staff_assignments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.venue_staff_assignments ENABLE ROW LEVEL SECURITY;

--
-- PostgreSQL database dump complete
--

\unrestrict Xx35UmqgZa2n1Mhq720rk8T7eaecoajgEw2EjVdnnIEaMdBaCaJiolQRb7JDx51
