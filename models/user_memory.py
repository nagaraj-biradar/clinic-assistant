from dataclasses import dataclass
from datetime import datetime


@dataclass
class UserFact:
    id: int
    user_id: int
    fact: str
    created_at: datetime
    created_by: int | None
    updated_at: datetime
    updated_by: int | None
    void_sw: bool


@dataclass
class UserPreference:
    id: int
    user_id: int
    preference: str
    created_at: datetime
    created_by: int | None
    updated_at: datetime
    updated_by: int | None
    void_sw: bool


@dataclass
class UserNote:
    id: int
    user_id: int
    note: str
    created_at: datetime
    created_by: int | None
    updated_at: datetime
    updated_by: int | None
    void_sw: bool


@dataclass
class ClinicUser:
    profile: dict[str, object]
    notes: list[UserNote]
    preferences: list[UserPreference]
    facts: list[UserFact]

    @property
    def user(self) -> dict[str, object]:
        return self.profile
