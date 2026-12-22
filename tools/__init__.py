from tools.admin_tools import get_all_bookings
from tools.appointment_tools import (
    book_appointment,
    cancel_appointment,
    get_my_appointments,
)
from tools.doctor_tools import (
    get_doctors,
    get_insurance_details,
    get_open_slots_for_doctor,
)
from tools.intake_tools import (
    get_intake_answers,
    save_intake_answer,
    save_intake_description,
    save_intake_response,
)
from tools.memory_tools import (
    get_user_facts,
    get_user_notes,
    get_user_preferences,
    save_user_fact,
    save_user_note,
    save_user_preference,
)
from tools.notification_tools import send_email
from tools.utility_tools import get_current_datetime
from tools.visit_tools import get_past_visits, get_past_visits_by_id


clinic_tools = [
    get_all_bookings,
    get_current_datetime,
    get_past_visits,
    get_past_visits_by_id,
    save_intake_answer,
    save_intake_description,
    save_intake_response,
    get_intake_answers,
    get_insurance_details,
    get_doctors,
    get_open_slots_for_doctor,
    book_appointment,
    get_my_appointments,
    cancel_appointment,
    send_email,
    get_user_facts,
    save_user_fact,
    get_user_preferences,
    save_user_preference,
    get_user_notes,
    save_user_note,
]
