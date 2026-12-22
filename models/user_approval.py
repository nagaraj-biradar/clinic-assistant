from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class UserApproval:
    id: int
    user_id: int
    thread_id: str
    chat_message_id: int
    tool_name: str
    args: dict[str, Any]
    status: str
    edited_args: dict[str, Any] | None
    reject_reason: str | None
    decided_by: int | None
    decided_at: datetime | None
    created_at: datetime
    created_by: int
    updated_at: datetime
    updated_by: int
    void_sw: bool
