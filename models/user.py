from dataclasses import dataclass
from datetime import date, datetime


@dataclass
class User:
    id: int
    role: str
    full_name: str
    email: str
    phone: str
    date_of_birth: date | None
    insurance_plan_id: int | None
    insurance_member_id: str | None
    insurance_plan_name: str | None
    insurance_plan_accepted: bool | None
    password_hash: str
    created_at: datetime
    created_by: int | None
    updated_at: datetime
    updated_by: int | None
    void_sw: bool

    def profile_without_password(self) -> dict[str, object]:
        return {
            "id": self.id,
            "role": self.role,
            "full_name": self.full_name,
            "email": self.email,
            "phone": self.phone,
            "date_of_birth": self.date_of_birth,
            "insurance_plan_id": self.insurance_plan_id,
            "insurance_member_id": self.insurance_member_id,
            "insurance_plan_name": self.insurance_plan_name,
            "insurance_plan_accepted": self.insurance_plan_accepted,
            "created_at": self.created_at,
            "created_by": self.created_by,
            "updated_at": self.updated_at,
            "updated_by": self.updated_by,
            "void_sw": self.void_sw,
        }
