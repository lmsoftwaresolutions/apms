from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.modules.policies.schemas import PolicyUpdate
from app.modules.policies.service import (
    _close_overlapping_ranges,
    assign_policy_with_effective_date,
    resolve_policy_snapshot_for_date,
    update_policy,
)


def _policy_obj(**overrides: object) -> SimpleNamespace:
    values = {
        "id": uuid4(),
        "tenant_id": uuid4(),
        "code": "GEN",
        "name": "General",
        "description": None,
        "is_active": True,
        "deleted_at": None,
        "created_at": datetime.now(UTC),
        "updated_at": datetime.now(UTC),
        "late_arrival_allow_minutes": 10,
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


def test_close_overlapping_ranges_sets_old_effective_to_minus_one_day() -> None:
    v1 = SimpleNamespace(effective_from=date(2026, 1, 1), effective_to=None)
    new_to = _close_overlapping_ranges([v1], date(2026, 6, 1))
    assert v1.effective_to == date(2026, 5, 31)
    assert new_to is None


def test_close_overlapping_ranges_clamps_middle_insertion() -> None:
    v1 = SimpleNamespace(effective_from=date(2026, 1, 1), effective_to=date(2026, 12, 31))
    v3 = SimpleNamespace(effective_from=date(2027, 1, 1), effective_to=None)
    new_to = _close_overlapping_ranges([v1, v3], date(2026, 6, 15))
    assert v1.effective_to == date(2026, 6, 14)
    assert new_to == date(2026, 12, 31)


@pytest.mark.asyncio
async def test_assign_policy_future_date_keeps_current_policy_id() -> None:
    tenant_id = uuid4()
    old_policy_id = uuid4()
    new_policy_id = uuid4()
    employee = SimpleNamespace(id=uuid4(), policy_id=old_policy_id, updated_at=datetime.now(UTC))
    old_row = SimpleNamespace(
        id=uuid4(),
        policy_id=old_policy_id,
        effective_from=date(2026, 1, 1),
        effective_to=None,
        reason=None,
        assigned_by_user_id=None,
        updated_at=datetime.now(UTC),
    )
    future_date = date(2099, 1, 10)
    session = MagicMock()
    session.flush = AsyncMock()
    session.add = MagicMock()

    with patch(
        "app.modules.policies.service.list_policy_assignments",
        new=AsyncMock(return_value=[old_row]),
    ):
        created = await assign_policy_with_effective_date(
            session, tenant_id, employee, new_policy_id, effective_from=future_date
        )

    assert old_row.effective_to == date(2099, 1, 9)
    assert created.effective_from == future_date
    assert created.effective_to is None
    assert employee.policy_id == old_policy_id


@pytest.mark.asyncio
async def test_assign_policy_same_effective_from_replaces_existing() -> None:
    tenant_id = uuid4()
    old_policy_id = uuid4()
    new_policy_id = uuid4()
    today = date.today()
    employee = SimpleNamespace(id=uuid4(), policy_id=old_policy_id, updated_at=datetime.now(UTC))
    existing = SimpleNamespace(
        id=uuid4(),
        policy_id=old_policy_id,
        effective_from=today,
        effective_to=None,
        reason="first",
        assigned_by_user_id=None,
        updated_at=datetime.now(UTC),
    )
    session = MagicMock()
    session.flush = AsyncMock()
    session.add = MagicMock()

    with patch(
        "app.modules.policies.service.list_policy_assignments",
        new=AsyncMock(return_value=[existing]),
    ):
        result = await assign_policy_with_effective_date(
            session, tenant_id, employee, new_policy_id, effective_from=today, reason="updated"
        )

    session.add.assert_not_called()
    assert result is existing
    assert existing.policy_id == new_policy_id
    assert existing.reason == "updated"
    assert employee.policy_id == new_policy_id


@pytest.mark.asyncio
async def test_resolve_policy_snapshot_uses_version_rules() -> None:
    policy = _policy_obj(ot_minimum_minutes=60)
    v1 = _policy_obj(
        id=uuid4(),
        policy_id=policy.id,
        version_number=1,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 12, 31),
        ot_minimum_minutes=30,
    )
    with patch(
        "app.modules.policies.service.get_policy_version_for_date",
        new=AsyncMock(return_value=v1),
    ):
        snap = await resolve_policy_snapshot_for_date(
            object(), policy.tenant_id, policy, date(2026, 5, 1)
        )
    assert snap.ot_minimum_minutes == 30
    assert snap.version_number == 1
    assert snap.code == policy.code


@pytest.mark.asyncio
async def test_update_policy_creates_new_version_and_closes_previous() -> None:
    policy = _policy_obj(ot_minimum_minutes=30)
    v1 = _policy_obj(
        id=uuid4(),
        policy_id=policy.id,
        version_number=1,
        effective_from=date(2026, 1, 1),
        effective_to=None,
        ot_minimum_minutes=30,
    )
    session = MagicMock()
    session.flush = AsyncMock()
    added: list[object] = []
    session.add = MagicMock(side_effect=lambda obj: added.append(obj))

    with (
        patch("app.modules.policies.service.get_policy", new=AsyncMock(return_value=policy)),
        patch("app.modules.policies.service._reject_duplicate_rules", new=AsyncMock()),
        patch("app.modules.policies.service.list_policy_versions", new=AsyncMock(return_value=[v1])),
        patch("app.modules.policies.service.count_employees_using_policy", new=AsyncMock(return_value=5)),
    ):
        await update_policy(
            session,
            policy.tenant_id,
            policy.id,
            PolicyUpdate(
                ot_minimum_minutes=60,
                effective_from=date(2026, 6, 1),
                change_reason="Raise OT minimum",
            ),
        )

    assert v1.effective_to == date(2026, 5, 31)
    assert len(added) == 1
    assert added[0].version_number == 2
    assert added[0].effective_from == date(2026, 6, 1)
    assert added[0].ot_minimum_minutes == 60
    assert added[0].change_reason == "Raise OT minimum"


@pytest.mark.asyncio
async def test_cannot_deactivate_policy_with_assigned_employees() -> None:
    from app.core.errors import ProblemError

    policy = _policy_obj(is_active=True)
    session = MagicMock()
    session.flush = AsyncMock()

    with (
        patch("app.modules.policies.service.get_policy", new=AsyncMock(return_value=policy)),
        patch("app.modules.policies.service.count_employees_using_policy", new=AsyncMock(return_value=3)),
    ):
        with pytest.raises(ProblemError) as exc_info:
            await update_policy(session, policy.tenant_id, policy.id, PolicyUpdate(is_active=False))
    assert exc_info.value.status == 409
    assert "3 employee" in exc_info.value.detail

    # Allowed when zero employees are assigned
    with (
        patch("app.modules.policies.service.get_policy", new=AsyncMock(return_value=policy)),
        patch("app.modules.policies.service.count_employees_using_policy", new=AsyncMock(return_value=0)),
        patch("app.modules.policies.service._reject_duplicate_rules", new=AsyncMock()),
    ):
        await update_policy(session, policy.tenant_id, policy.id, PolicyUpdate(is_active=False))
    assert policy.is_active is False


@pytest.mark.asyncio
async def test_cannot_delete_policy_with_assignment_history() -> None:
    from app.core.errors import ProblemError
    from app.modules.policies.service import delete_policy

    policy = _policy_obj(is_active=True, deleted_at=None)
    session = MagicMock()
    session.flush = AsyncMock()
    session.delete = AsyncMock()

    # Even with 0 current employees, past assignment history blocks delete
    with (
        patch("app.modules.policies.service.get_policy", new=AsyncMock(return_value=policy)),
        patch("app.modules.policies.service.count_employees_using_policy", new=AsyncMock(return_value=0)),
        patch("app.modules.policies.service.count_policy_assignment_history", new=AsyncMock(return_value=1)),
    ):
        with pytest.raises(ProblemError) as exc_info:
            await delete_policy(session, policy.tenant_id, policy.id)
    assert exc_info.value.status == 409

    # Linked scoped overrides also block hard delete
    with (
        patch("app.modules.policies.service.get_policy", new=AsyncMock(return_value=policy)),
        patch("app.modules.policies.service.count_employees_using_policy", new=AsyncMock(return_value=0)),
        patch("app.modules.policies.service.count_policy_assignment_history", new=AsyncMock(return_value=0)),
        patch("app.modules.policies.service.count_overrides_using_policy", new=AsyncMock(return_value=2)),
    ):
        with pytest.raises(ProblemError) as exc_info:
            await delete_policy(session, policy.tenant_id, policy.id)
    assert exc_info.value.status == 409
    assert "override" in exc_info.value.detail

    # Never assigned and no overrides -> hard deleted
    with (
        patch("app.modules.policies.service.get_policy", new=AsyncMock(return_value=policy)),
        patch("app.modules.policies.service.count_employees_using_policy", new=AsyncMock(return_value=0)),
        patch("app.modules.policies.service.count_policy_assignment_history", new=AsyncMock(return_value=0)),
        patch("app.modules.policies.service.count_overrides_using_policy", new=AsyncMock(return_value=0)),
    ):
        await delete_policy(session, policy.tenant_id, policy.id)
    session.delete.assert_awaited_once_with(policy)

