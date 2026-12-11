from datetime import date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def ist_today() -> date:
    """Return the current calendar date in IST regardless of host OS timezone."""
    return datetime.now(IST).date()

