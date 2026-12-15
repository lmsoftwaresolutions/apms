"""Plan bundles and the tenant's effective feature set (PLT-11).

An edition is stored on the tenant and does not change this set. Enforcement
on each router is a later phase.
"""

from datetime import datetime

EDITIONS = ("FACTORY", "HOSPITAL", "EDUCATION", "OFFICE")
STATUSES = ("TRIAL", "ACTIVE", "SUSPENDED", "CLOSED")
OPEN_STATUSES = frozenset({"TRIAL", "ACTIVE"})
DEFAULT_EDITION = "FACTORY"
DEFAULT_PLAN = "WORKFORCE"

CAPTURE = frozenset({"org", "employee", "shift", "roster", "capture", "attendance", "muster"})
WORKFORCE = CAPTURE | frozenset({"leave", "overtime", "work_mode", "policy", "ess"})
COMMAND = WORKFORCE | frozenset({"field", "cctv"})
EDUCATION_PLAN = WORKFORCE | frozenset({"student"})

PLAN_NAMES = {
    "CAPTURE": "Capture",
    "WORKFORCE": "Workforce",
    "COMMAND": "Command",
    "EDUCATION": "Education",
}
PLAN_FEATURES = {
    "CAPTURE": CAPTURE,
    "WORKFORCE": WORKFORCE,
    "COMMAND": COMMAND,
    "EDUCATION": EDUCATION_PLAN,
}


def sign_in_allowed(status: str) -> bool:
    """Suspended and closed workspaces cannot sign in. Punches stay accepted."""
    return status in OPEN_STATUSES


def effective_features(
    plan_keys: set[str],
    overrides: list[tuple[str, bool, datetime | None]],
    now: datetime,
) -> set[str]:
    """Plan keys, plus overrides that enable a key and minus overrides that disable one.

    An override whose expiry is at or before ``now`` does not apply.
    """
    enabled = set(plan_keys)
    for feature_key, enabled_flag, expires_at in overrides:
        if expires_at is not None and expires_at <= now:
            continue
        if enabled_flag:
            enabled.add(feature_key)
        else:
            enabled.discard(feature_key)
    return enabled
