from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Doctor:
    id: int
    full_name: str
    speciality_code: str
    speciality: str


@dataclass(frozen=True)
class InsurancePlan:
    id: int
    name: str
    accepted: bool


@dataclass(frozen=True)
class OpenSlot:
    id: int
    doctor_id: int
    doctor_name: str
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class AppointmentDetails:
    id: int
    booking_code: str
    calendar_id: int
    doctor_id: int
    doctor_name: str
    starts_at: datetime
    ends_at: datetime
    reason: str
    status: str


@dataclass(frozen=True)
class PastVisit:
    id: int
    appointment_id: int
    summary: str
    updated_at: datetime
    booking_code: str
    reason: str
    doctor_name: str
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class IntakeAnswer:
    question_key: str
    question: str
    answer: str
