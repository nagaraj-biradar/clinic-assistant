BEGIN;

ALTER TABLE user_intake
    ADD COLUMN IF NOT EXISTS thread_id text;

UPDATE user_intake
SET thread_id = 'legacy-' || id::text
WHERE thread_id IS NULL;

ALTER TABLE user_intake
    ALTER COLUMN thread_id SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS user_intake_active_thread_uq
    ON user_intake(user_id, thread_id)
    WHERE void_sw = false AND appointment_id IS NULL;

COMMIT;
