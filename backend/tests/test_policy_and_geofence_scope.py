from types import SimpleNamespace
from uuid import uuid4

from app.modules.branches.geofence import geofence_applies
from app.modules.policies.duplicates import duplicate_policy_groups, rule_signature


def _policy(**overrides: object) -> SimpleNamespace:
    values = {
        "id": uuid4(),
        "code": "A",
        "name": "Alpha",
        "is_active": True,
        "late_arrival_allow_minutes": 0,
        "early_departure_allow_minutes": 0,
        "early_arrival_ignore_minutes": 0,
        "late_departure_ignore_minutes": 0,
        "half_day_late_cutoff_minutes": None,
        "absent_late_cutoff_minutes": None,
        "ot_minimum_minutes": 30,
        "ot_multiplier": None,
        "extra_hours_amount": None,
        "extra_hours_amount_unit": None,
        "max_ot_minutes_per_day": None,
        "in_out_rule": "FIRST_IN_LAST_OUT",
        "allow_wfh": False,
        "wfh_auto_approval_enabled": False,
        "wfh_weekly_auto_quota": None,
        "wfh_monthly_auto_quota": None,
        "wfh_week_start_day": "MONDAY",
        "wfh_require_location": False,
        "allow_overtime": True,
        "overtime_auto_approval_enabled": False,
        "allow_wfh_overtime": False,
        "wfh_ot_requires_approval": True,
        "ot_approval_mode": "ALWAYS_REQUIRE_APPROVAL",
        "ot_auto_approve_threshold_minutes": None,
        "quarterly_ot_cap_minutes": None,
        "comp_off_minutes_per_day": None,
        "max_free_lates_per_month": 3,
        "late_penalty_action": "WARNING",
        "late_penalty_leave_type_id": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_same_rules_are_one_duplicate_group() -> None:
    first = _policy(code="GEN", name="General")
    second = _policy(code="GEN2", name="General copy")
    different = _policy(code="SHORT", late_arrival_allow_minutes=15)
    other_ot = _policy(code="LONG", ot_minimum_minutes=60)
    assert rule_signature(first) == rule_signature(second)
    assert rule_signature(first) != rule_signature(other_ot)
    groups = duplicate_policy_groups([first, second, different, other_ot])
    assert len(groups) == 1
    assert {row.code for row in groups[0]} == {"GEN", "GEN2"}


def test_geofence_without_a_selection_applies_to_the_branch() -> None:
    branch = SimpleNamespace(geofence_department_ids=None, geofence_employee_ids=None)
    employee = SimpleNamespace(id=uuid4(), department_id=uuid4())
    assert geofence_applies(branch, employee) is True


def test_geofence_selection_limits_who_must_be_inside() -> None:
    department_id = uuid4()
    chosen = SimpleNamespace(id=uuid4(), department_id=None)
    in_department = SimpleNamespace(id=uuid4(), department_id=department_id)
    outsider = SimpleNamespace(id=uuid4(), department_id=uuid4())
    branch = SimpleNamespace(
        geofence_department_ids=[str(department_id)],
        geofence_employee_ids=[str(chosen.id)],
    )
    assert geofence_applies(branch, chosen) is True
    assert geofence_applies(branch, in_department) is True
    assert geofence_applies(branch, outsider) is False
