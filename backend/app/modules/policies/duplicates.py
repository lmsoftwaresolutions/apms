"""Detect attendance policies that carry the same rules under different names."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Protocol
from uuid import UUID


class PolicyIdentity(Protocol):
    id: UUID
    code: str
    name: str

RULE_FIELDS = (
    "late_arrival_allow_minutes",
    "early_departure_allow_minutes",
    "early_arrival_ignore_minutes",
    "late_departure_ignore_minutes",
    "half_day_late_cutoff_minutes",
    "absent_late_cutoff_minutes",
    "ot_minimum_minutes",
    "ot_multiplier",
    "extra_hours_amount",
    "extra_hours_amount_unit",
    "max_ot_minutes_per_day",
    "in_out_rule",
    "allow_wfh",
    "wfh_auto_approval_enabled",
    "wfh_weekly_auto_quota",
    "wfh_monthly_auto_quota",
    "wfh_week_start_day",
    "wfh_require_location",
    "allow_overtime",
    "overtime_auto_approval_enabled",
    "allow_wfh_overtime",
    "wfh_ot_requires_approval",
    "ot_approval_mode",
    "ot_auto_approve_threshold_minutes",
    "quarterly_ot_cap_minutes",
    "comp_off_minutes_per_day",
    "max_free_lates_per_month",
    "late_penalty_action",
    "late_penalty_leave_type_id",
)


def rule_signature(source: object) -> tuple[object, ...]:
    values: list[object] = []
    for name in RULE_FIELDS:
        value = getattr(source, name)
        if isinstance(value, Decimal):
            value = format(value.normalize(), "f")
        elif isinstance(value, UUID):
            value = str(value)
        values.append(value)
    return tuple(values)


def duplicate_policy_groups(policies: Sequence[PolicyIdentity]) -> list[list[PolicyIdentity]]:
    buckets: dict[tuple[object, ...], list[PolicyIdentity]] = {}
    for policy in policies:
        buckets.setdefault(rule_signature(policy), []).append(policy)
    return [group for group in buckets.values() if len(group) > 1]
