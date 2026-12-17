BEGIN;

ALTER TABLE user_intake
    ADD COLUMN IF NOT EXISTS question_key text,
    ADD COLUMN IF NOT EXISTS question text,
    ADD COLUMN IF NOT EXISTS answer text;

DROP INDEX IF EXISTS user_intake_active_thread_uq;

CREATE TEMP TABLE user_intake_answer_backfill ON COMMIT DROP AS
SELECT
    intake.id,
    intake.user_id,
    intake.thread_id,
    intake.appointment_id,
    intake.created_at,
    intake.created_by,
    intake.updated_at,
    intake.updated_by,
    intake.void_sw,
    answer_item.question_key,
    answer_item.answer_text,
    CASE answer_item.question_key
        WHEN 'chief_complaint' THEN 'What is the main reason for your visit?'
        WHEN 'symptom_onset' THEN 'When did the symptoms start?'
        WHEN 'severity' THEN 'How severe are the symptoms?'
        WHEN 'medications' THEN 'Are you taking any medications?'
        WHEN 'allergies' THEN 'Do you have any allergies?'
        WHEN 'past_surgeries_procedures' THEN 'Have you had any past surgeries or procedures?'
        WHEN 'emergency_contact_name' THEN 'What is your emergency contact''s name?'
        WHEN 'emergency_contact_phone' THEN 'What is your emergency contact''s phone number?'
        WHEN 'appointment_preference' THEN 'Do you have a preferred appointment time?'
        WHEN 'selected_doctor_name' THEN 'Which doctor would you like to see?'
        WHEN 'selected_doctor_id' THEN 'What is the selected doctor''s ID?'
        WHEN 'other_notes' THEN 'Is there anything else the doctor should know?'
        ELSE 'Additional intake information: ' || answer_item.question_key
    END AS question,
    row_number() OVER (
        PARTITION BY intake.id
        ORDER BY answer_item.question_key
    ) AS answer_number
FROM user_intake AS intake
CROSS JOIN LATERAL jsonb_each_text(intake.answers)
    AS answer_item(question_key, answer_text)
WHERE intake.answers <> '{}'::jsonb
  AND intake.question_key IS NULL;

UPDATE user_intake AS intake
SET question_key = backfill.question_key,
    question = backfill.question,
    answer = backfill.answer_text
FROM user_intake_answer_backfill AS backfill
WHERE backfill.id = intake.id
  AND backfill.answer_number = 1;

INSERT INTO user_intake (
    user_id,
    thread_id,
    question_key,
    question,
    answer,
    appointment_id,
    created_at,
    created_by,
    updated_at,
    updated_by,
    void_sw
)
SELECT
    user_id,
    thread_id,
    question_key,
    question,
    answer_text,
    appointment_id,
    created_at,
    created_by,
    updated_at,
    updated_by,
    void_sw
FROM user_intake_answer_backfill
WHERE answer_number > 1;

UPDATE user_intake
SET question_key = 'legacy_empty',
    question = 'Legacy intake record with no answers',
    answer = '',
    void_sw = true
WHERE question_key IS NULL
  AND question IS NULL
  AND answer IS NULL;

ALTER TABLE user_intake
    ALTER COLUMN question_key SET NOT NULL,
    ALTER COLUMN question SET NOT NULL,
    ALTER COLUMN answer SET NOT NULL,
    DROP COLUMN answers;

CREATE UNIQUE INDEX user_intake_active_question_uq
    ON user_intake(user_id, thread_id, question_key)
    WHERE void_sw = false AND appointment_id IS NULL;

COMMIT;
