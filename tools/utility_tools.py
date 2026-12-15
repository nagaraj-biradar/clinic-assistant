from datetime import datetime
from zoneinfo import ZoneInfo

from langchain.tools import tool


CLINIC_TZ = ZoneInfo("America/Los_Angeles")


@tool
def get_current_datetime() -> str:
    """Get the current date and time in the clinic's Pacific time zone.

    Example: Call this to interpret a request such as "book something next week".
    """
    current_time = datetime.now(CLINIC_TZ)
    return current_time.strftime("%A, %B %d, %Y at %I:%M %p %Z")
