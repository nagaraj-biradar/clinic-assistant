-- All active users with their insurance plan (admins have no plan).
SELECT u.full_name, u.email, u.role, ip.code AS insurance_code, ip.name AS insurance_plan
FROM users AS u
LEFT JOIN insurance_plans AS ip ON ip.id = u.insurance_plan_id AND ip.void_sw = false
WHERE u.void_sw = false
ORDER BY u.role, u.full_name;

-- All active doctors.
SELECT full_name, speciality_code, speciality
FROM doctors
WHERE void_sw = false
ORDER BY full_name;

-- Dr. Anita Rao's open slots in the current clinic-local week.
SELECT dc.starts_at AT TIME ZONE 'America/Los_Angeles' AS starts_at,
       dc.ends_at AT TIME ZONE 'America/Los_Angeles' AS ends_at
FROM doctor_calendar AS dc
JOIN doctors AS d ON d.id = dc.doctor_id
WHERE d.full_name = 'Dr. Anita Rao'
  AND d.void_sw = false AND dc.void_sw = false AND dc.status = 'open'
  AND (dc.starts_at AT TIME ZONE 'America/Los_Angeles')::date >=
      date_trunc('week', now() AT TIME ZONE 'America/Los_Angeles')::date
  AND (dc.starts_at AT TIME ZONE 'America/Los_Angeles')::date <
      (date_trunc('week', now() AT TIME ZONE 'America/Los_Angeles') + interval '1 week')::date
ORDER BY dc.starts_at;

-- Appointments with patient, doctor and clinic-local slot time.
SELECT ua.booking_code, u.full_name AS patient, d.full_name AS doctor,
       dc.starts_at AT TIME ZONE 'America/Los_Angeles' AS slot_starts_at,
       ua.reason, ua.status
FROM user_appointments AS ua
JOIN users AS u ON u.id = ua.user_id
JOIN doctor_calendar AS dc ON dc.id = ua.calendar_id
JOIN doctors AS d ON d.id = dc.doctor_id
WHERE ua.void_sw = false AND u.void_sw = false AND dc.void_sw = false AND d.void_sw = false
ORDER BY dc.starts_at;
