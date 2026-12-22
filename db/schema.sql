DROP TABLE IF EXISTS user_approvals CASCADE;
DROP TABLE IF EXISTS user_chat_messages CASCADE;
DROP TABLE IF EXISTS user_chats CASCADE;
DROP TABLE IF EXISTS sent_emails CASCADE;
DROP TABLE IF EXISTS user_output_events CASCADE;
DROP TABLE IF EXISTS user_guardrail_events CASCADE;
DROP TABLE IF EXISTS user_visits CASCADE;
DROP TABLE IF EXISTS user_notes CASCADE;
DROP TABLE IF EXISTS user_preferences CASCADE;
DROP TABLE IF EXISTS user_facts CASCADE;
DROP TABLE IF EXISTS user_intake CASCADE;
DROP TABLE IF EXISTS user_appointments CASCADE;
DROP TABLE IF EXISTS doctor_calendar CASCADE;
DROP TABLE IF EXISTS doctors CASCADE;
DROP TABLE IF EXISTS users CASCADE;
DROP TABLE IF EXISTS insurance_plans CASCADE;
DROP FUNCTION IF EXISTS set_updated_at() CASCADE;

CREATE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TABLE users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role text NOT NULL CHECK (role IN ('patient', 'admin')),
    full_name text NOT NULL,
    email text NOT NULL,
    phone text NOT NULL,
    date_of_birth date,
    insurance_plan_id bigint,
    insurance_member_id text,
    password_hash text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false,
    CHECK (
        (role = 'admin' AND date_of_birth IS NULL AND insurance_plan_id IS NULL AND insurance_member_id IS NULL)
        OR (role = 'patient' AND date_of_birth IS NOT NULL AND insurance_plan_id IS NOT NULL AND insurance_member_id IS NOT NULL)
    )
);
CREATE UNIQUE INDEX users_email_active_uq ON users(email) WHERE void_sw = false;

CREATE TABLE user_chats (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id),
    thread_id text NOT NULL,
    title text,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint NOT NULL REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint NOT NULL REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX user_chats_thread_id_uq ON user_chats(thread_id) WHERE NOT void_sw;

CREATE TABLE user_chat_messages (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chat_id bigint NOT NULL REFERENCES user_chats(id),
    question text NOT NULL,
    ai_answer text,
    message_sent_at timestamptz NOT NULL DEFAULT now(),
    response_recvd_at timestamptz,
    input_tokens integer,
    output_tokens integer,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint NOT NULL REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint NOT NULL REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);

CREATE TABLE insurance_plans (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    code text NOT NULL,
    name text NOT NULL,
    accepted boolean NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX insurance_plans_code_active_uq ON insurance_plans(code) WHERE void_sw = false;
ALTER TABLE users ADD CONSTRAINT users_insurance_plan_fk FOREIGN KEY (insurance_plan_id) REFERENCES insurance_plans(id);

CREATE TABLE doctors (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name text NOT NULL,
    speciality_code text NOT NULL,
    speciality text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX doctors_name_active_uq ON doctors(full_name) WHERE void_sw = false;

CREATE TABLE doctor_calendar (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    doctor_id bigint NOT NULL REFERENCES doctors(id),
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    status text NOT NULL CHECK (status IN ('open', 'booked', 'leave')),
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false,
    CHECK (ends_at > starts_at)
);
CREATE UNIQUE INDEX doctor_calendar_start_active_uq ON doctor_calendar(doctor_id, starts_at) WHERE void_sw = false;

CREATE TABLE user_appointments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    booking_code text NOT NULL DEFAULT ('APT-' || lpad(floor(random() * 1000000)::bigint::text, 6, '0')),
    user_id bigint NOT NULL REFERENCES users(id),
    intake_thread_id text,
    calendar_id bigint NOT NULL REFERENCES doctor_calendar(id),
    reason text NOT NULL,
    status text NOT NULL CHECK (status IN ('booked', 'cancelled')),
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX user_appointments_code_active_uq ON user_appointments(booking_code) WHERE void_sw = false;
CREATE UNIQUE INDEX user_appointments_calendar_active_uq ON user_appointments(calendar_id) WHERE void_sw = false AND status = 'booked';

CREATE TABLE user_intake (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id),
    thread_id text NOT NULL,
    question_key text NOT NULL,
    question text NOT NULL,
    answer text NOT NULL,
    appointment_id bigint REFERENCES user_appointments(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX user_intake_active_question_uq
    ON user_intake(user_id, thread_id, question_key)
    WHERE void_sw = false AND appointment_id IS NULL;
CREATE TABLE user_facts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id), fact text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(), updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE TABLE user_preferences (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id), preference text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(), updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE TABLE user_notes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id), note text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(), updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE TABLE user_visits (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id), appointment_id bigint NOT NULL REFERENCES user_appointments(id), summary text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(), updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);
CREATE TABLE sent_emails (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id), appointment_id bigint REFERENCES user_appointments(id),
    to_email text NOT NULL, subject text NOT NULL, body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(), created_by bigint REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(), updated_by bigint REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);

CREATE TABLE user_guardrail_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id),
    thread_id text NOT NULL,
    question text NOT NULL,
    safe boolean NOT NULL,
    injection_type text NOT NULL,
    emergency boolean NOT NULL,
    intent text NOT NULL,
    reason text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint NOT NULL REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint NOT NULL REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);

CREATE TABLE user_output_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id),
    thread_id text NOT NULL,
    question text NOT NULL,
    reply text NOT NULL,
    tone_ok boolean NOT NULL,
    medical_advice boolean NOT NULL,
    diagnosis boolean NOT NULL,
    promises boolean NOT NULL,
    reveals_internals boolean NOT NULL,
    tool_names_found text,
    reason text NOT NULL,
    rewritten_reply text,
    escalated boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint NOT NULL REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint NOT NULL REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);

CREATE TABLE user_approvals (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users(id),
    thread_id text NOT NULL,
    chat_message_id bigint NOT NULL REFERENCES user_chat_messages(id),
    tool_name text NOT NULL,
    args jsonb NOT NULL,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'edited', 'rejected')),
    edited_args jsonb,
    reject_reason text,
    decided_by bigint REFERENCES users(id),
    decided_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    created_by bigint NOT NULL REFERENCES users(id),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by bigint NOT NULL REFERENCES users(id),
    void_sw boolean NOT NULL DEFAULT false
);

DO $$
DECLARE table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY[
        'users', 'insurance_plans', 'doctors', 'doctor_calendar', 'user_appointments',
        'user_intake', 'user_facts', 'user_preferences', 'user_notes', 'user_visits', 'sent_emails'
    ] LOOP
        EXECUTE format('CREATE TRIGGER set_updated_at BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION set_updated_at()', table_name);
    END LOOP;
END;
$$;
