"""Append-only leave math. Balances are sums. They are never stored."""

from datetime import date
from decimal import Decimal

CREDIT_TYPES = frozenset({"ACCRUAL", "CREDIT"})
DEBIT_TYPES = frozenset({"DEBIT", "LAPSE"})
HALF_PORTIONS = frozenset({"FIRST_HALF", "SECOND_HALF"})


def signed_days(entry_type: str, days: Decimal) -> Decimal:
    if days <= 0:
        raise ValueError("Leave days must be positive.")
    if entry_type in CREDIT_TYPES:
        return days
    if entry_type in DEBIT_TYPES:
        return -days
    if entry_type in {"LOP", "LOP_REVERSAL"}:
        return Decimal("0")
    raise ValueError(f"Unknown leave entry type {entry_type}.")


def balance(entries: list[tuple[str, Decimal]]) -> Decimal:
    total = Decimal("0")
    for entry_type, days in entries:
        total += signed_days(entry_type, days)
    return total


def split_shortfall(current: Decimal, requested: Decimal, allow_negative: bool) -> tuple[Decimal, Decimal]:
    """Return paid debit days and the loss-of-pay remainder."""
    if requested <= 0:
        raise ValueError("Requested days must be positive.")
    if allow_negative or current >= requested:
        return requested, Decimal("0")
    debit = current if current > 0 else Decimal("0")
    return debit, requested - debit


def sandwich_outstanding(entries: list[tuple[str, Decimal]]) -> tuple[Decimal, Decimal]:
    """Return the sandwich debit and loss-of-pay days that have not been reversed.

    A CREDIT cancels a DEBIT or LAPSE. A LOP_REVERSAL cancels a LOP. Neither
    loss-of-pay line changes the leave balance. The result is never negative:
    extra reversing lines do not create a new charge.
    """
    debit = Decimal("0")
    lop = Decimal("0")
    for entry_type, days in entries:
        amount = Decimal(days)
        if entry_type in DEBIT_TYPES:
            debit += amount
        elif entry_type in CREDIT_TYPES:
            debit -= amount
        elif entry_type == "LOP":
            lop += amount
        elif entry_type == "LOP_REVERSAL":
            lop -= amount
        else:
            raise ValueError(f"Unknown leave entry type {entry_type}.")
    if debit < 0:
        debit = Decimal("0")
    if lop < 0:
        lop = Decimal("0")
    return debit, lop


def choose_sandwich_leave_type(options: list[tuple[str, Decimal, bool]]) -> str | None:
    """Choose which sandwich-enabled type pays for a gap day.

    Each option is (leave type id, balance, allow negative). A type that can
    cover one day wins over a type that cannot. Among those, the larger balance
    wins. If none can cover a day, a type that allows a negative balance wins.
    Otherwise the larger balance is used and the shortfall becomes loss of pay.
    """
    if not options:
        return None
    covering = [item for item in options if item[1] >= Decimal("1")]
    allowed = [item for item in options if item[2]]
    pool = covering or allowed or options
    pool.sort(key=lambda item: item[1], reverse=True)
    return pool[0][0]


def leave_session_target(portion: str | None, existing: str | None) -> str | None:
    """Map an approved leave onto the session waiver. An existing waiver wins."""
    if existing in {"FIRST_HALF", "SECOND_HALF", "BOTH"}:
        return existing
    if portion == "FULL":
        return "BOTH"
    if portion in HALF_PORTIONS:
        return portion
    return existing


def request_span(start: date, end: date, portion: str) -> Decimal:
    if portion in HALF_PORTIONS:
        if start != end:
            raise ValueError("A half-day leave covers one date.")
        return Decimal("0.5")
    if portion != "FULL":
        raise ValueError("Leave portion must be FULL, FIRST_HALF, or SECOND_HALF.")
    if end < start:
        raise ValueError("Leave end is before the start.")
    return Decimal((end - start).days + 1)


def sandwiched_dates(days: list[tuple[date, str, str]]) -> list[date]:
    """Return weekly offs and holidays flanked by absent workdays.

    Each item is (calendar_date, kind, status). kind is WORK, WEEKLY_OFF, or HOLIDAY.
    Status matters only on WORK days. ABSENT on both sides converts the gap.
    """
    ordered = sorted(days, key=lambda item: item[0])
    found: list[date] = []
    index = 0
    count = len(ordered)
    while index < count:
        if ordered[index][1] == "WORK":
            index += 1
            continue
        start = index
        while index < count and ordered[index][1] != "WORK":
            index += 1
        if start == 0 or index >= count:
            continue
        before = ordered[start - 1]
        after = ordered[index]
        if before[2] == "ABSENT" and after[2] == "ABSENT":
            found.extend(ordered[cursor][0] for cursor in range(start, index))
    return found
