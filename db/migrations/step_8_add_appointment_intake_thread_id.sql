BEGIN;

ALTER TABLE user_appointments
    ADD COLUMN IF NOT EXISTS intake_thread_id text;

WITH appointment_threads AS (
    SELECT
        appointment_id,
        min(thread_id) AS thread_id
    FROM user_intake
    WHERE appointment_id IS NOT NULL
    GROUP BY appointment_id
    HAVING count(DISTINCT thread_id) = 1
)
UPDATE user_appointments AS appointment
SET intake_thread_id = appointment_threads.thread_id
FROM appointment_threads
WHERE appointment.id = appointment_threads.appointment_id
  AND appointment.intake_thread_id IS NULL;

COMMIT;
