from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
EPOCH_POLICY_DATE = date(2000, 1, 1)


def _today_ist() -> date:
    return datetime.now(IST).date()

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ProblemError
from app.models.employee import Employee
from app.models.policy import (
    EmployeePolicyAssignment,
    PolicyMaster,
    PolicyScopeOverride,
    PolicyVersion,
)
from app.modules.policies.duplicates import RULE_FIELDS, duplicate_policy_groups, rule_signature
from app.modules.policies.schemas import PolicyDuplicateGroup
from app.modules.policies.repository import (
    count_employees_using_policy,
    count_overrides_using_policy,
    count_policy_assignment_history,
    delete_override as repo_delete_override,
    get_override as repo_get_override,
    get_override_by_scope as repo_get_override_by_scope,
    get_policy as repo_get_policy,
    get_policy_assignment_for_date,
    get_policy_by_code,
    get_policy_version_for_date,
    insert_override as repo_insert_override,
    insert_policy,
    list_overrides as repo_list_overrides,
    list_policies as repo_list_policies,
    list_policy_assignments,
    list_policy_versions,
)
from app.modules.policies.schemas import (
    EffectivePolicyConfig,
    PolicyCreate,
    PolicyOverrideCreate,
    PolicyOverrideUpdate,
    PolicyUpdate,
)


def _copy_rule_fields(source: object, target: object) -> None:
    for field_name in RULE_FIELDS:
        setattr(target, field_name, getattr(source, field_name))


def _rule_field_values(source: object) -> dict[str, object]:
    return {field_name: getattr(source, field_name) for field_name in RULE_FIELDS}


def _build_versioned_policy_snapshot(policy: PolicyMaster, version: PolicyVersion) -> SimpleNamespace:
    values: dict[str, object] = {
        "id": policy.id,
        "tenant_id": policy.tenant_id,
        "code": policy.code,
        "name": policy.name,
        "description": policy.description,
        "is_active": policy.is_active,
        "deleted_at": policy.deleted_at,
        "created_at": policy.created_at,
        "updated_at": policy.updated_at,
        "version_id": version.id,
        "version_number": version.version_number,
        "effective_from": version.effective_from,
        "effective_to": version.effective_to,
    }
    values.update(_rule_field_values(version))
    return SimpleNamespace(**values)


async def resolve_policy_snapshot_for_date(
    session: AsyncSession,
    tenant_id: UUID,
    policy: PolicyMaster,
    as_of_date: date,
) -> PolicyMaster | SimpleNamespace:
    version = await get_policy_version_for_date(session, tenant_id, policy.id, as_of_date)
    if version is None:
        return policy
    return _build_versioned_policy_snapshot(policy, version)


def _close_overlapping_ranges(
    existing_rows: list[object],
    new_effective_from: date,
) -> date | None:
    """Apply overlap enforcement in-place.

    Any existing row starting before ``new_effective_from`` that overlaps it is
    closed at ``new_effective_from - 1 day``. Returns ``new_effective_to``
    (``next_row.effective_from - 1 day`` if a later row exists, else ``None``).
    """
    next_start: date | None = None
    for row in existing_rows:
        row_from = row.effective_from  # type: ignore[attr-defined]
        row_to = row.effective_to  # type: ignore[attr-defined]
        if row_from < new_effective_from:
            if row_to is None or row_to >= new_effective_from:
                row.effective_to = new_effective_from - timedelta(days=1)  # type: ignore[attr-defined]
        elif row_from > new_effective_from:
            if next_start is None or row_from < next_start:
                next_start = row_from
    return (next_start - timedelta(days=1)) if next_start is not None else None


async def assign_policy_with_effective_date(
    session: AsyncSession,
    tenant_id: UUID,
    employee: Employee,
    policy_id: UUID,
    *,
    effective_from: date | None = None,
    reason: str | None = None,
    actor_user_id: UUID | None = None,
) -> EmployeePolicyAssignment:
    eff_from = effective_from or _today_ist()
    now = datetime.now(UTC)

    existing = await list_policy_assignments(session, tenant_id, employee.id, for_update=True)
    same_date = [row for row in existing if row.effective_from == eff_from]
    if same_date:
        # Same effective_from: latest wins
        target = same_date[-1]
        target.policy_id = policy_id
        target.reason = reason.strip() if reason else target.reason
        target.assigned_by_user_id = actor_user_id
        target.updated_at = now
        result = target
    else:
        new_effective_to = _close_overlapping_ranges(existing, eff_from)
        result = EmployeePolicyAssignment(
            id=uuid4(),
            tenant_id=tenant_id,
            employee_id=employee.id,
            policy_id=policy_id,
            effective_from=eff_from,
            effective_to=new_effective_to,
            assigned_by_user_id=actor_user_id,
            reason=reason.strip() if reason else None,
            created_at=now,
            updated_at=now,
        )
        session.add(result)

    await session.flush()

    # Keep employees.policy_id synced to the assignment active today (if any)
    today = _today_ist()
    if eff_from <= today and (result.effective_to is None or result.effective_to >= today):
        employee.policy_id = policy_id
        employee.updated_at = now
    await session.flush()
    return result


async def list_versions(
    session: AsyncSession,
    tenant_id: UUID,
    policy_id: UUID,
) -> list[PolicyVersion]:
    await get_policy(session, tenant_id, policy_id)
    return await list_policy_versions(session, tenant_id, policy_id)


async def create_policy(
    session: AsyncSession,
    tenant_id: UUID,
    data: PolicyCreate,
    *,
    actor_user_id: UUID | None = None,
) -> PolicyMaster:
    existing = await get_policy_by_code(session, tenant_id, data.code)
    if existing is not None:
        raise ProblemError(409, "Policy code already exists", f"Policy with code '{data.code}' already exists.")
    await _reject_duplicate_rules(session, tenant_id, data)

    now = datetime.now(UTC)
    policy = PolicyMaster(
        id=uuid4(),
        tenant_id=tenant_id,
        code=data.code,
        name=data.name,
        description=data.description,
        is_active=data.is_active,
        late_arrival_allow_minutes=data.late_arrival_allow_minutes,
        early_departure_allow_minutes=data.early_departure_allow_minutes,
        early_arrival_ignore_minutes=data.early_arrival_ignore_minutes,
        late_departure_ignore_minutes=data.late_departure_ignore_minutes,
        half_day_late_cutoff_minutes=data.half_day_late_cutoff_minutes,
        absent_late_cutoff_minutes=data.absent_late_cutoff_minutes,
        ot_minimum_minutes=data.ot_minimum_minutes,
        ot_multiplier=data.ot_multiplier,
        extra_hours_amount=data.extra_hours_amount,
        extra_hours_amount_unit=data.extra_hours_amount_unit,
        max_ot_minutes_per_day=data.max_ot_minutes_per_day,
        in_out_rule=data.in_out_rule,
        allow_wfh=data.allow_wfh,
        wfh_auto_approval_enabled=data.wfh_auto_approval_enabled,
        wfh_weekly_auto_quota=data.wfh_weekly_auto_quota,
        wfh_monthly_auto_quota=data.wfh_monthly_auto_quota,
        wfh_week_start_day=data.wfh_week_start_day,
        wfh_require_location=data.wfh_require_location,
        allow_overtime=data.allow_overtime,
        overtime_auto_approval_enabled=data.overtime_auto_approval_enabled,
        allow_wfh_overtime=data.allow_wfh_overtime,
        wfh_ot_requires_approval=data.wfh_ot_requires_approval,
        ot_approval_mode=data.ot_approval_mode,
        ot_auto_approve_threshold_minutes=data.ot_auto_approve_threshold_minutes,
        quarterly_ot_cap_minutes=data.quarterly_ot_cap_minutes,
        comp_off_minutes_per_day=data.comp_off_minutes_per_day,
        max_free_lates_per_month=data.max_free_lates_per_month,
        late_penalty_action=data.late_penalty_action,
        late_penalty_leave_type_id=data.late_penalty_leave_type_id,
        created_at=now,
        updated_at=now,
    )
    saved = await insert_policy(session, policy)
    version = PolicyVersion(
        id=uuid4(),
        tenant_id=tenant_id,
        policy_id=saved.id,
        version_number=1,
        effective_from=EPOCH_POLICY_DATE,
        effective_to=None,
        change_reason="Initial version",
        created_by_user_id=actor_user_id,
        created_at=now,
        **_rule_field_values(saved),
    )
    session.add(version)
    await session.flush()
    return saved


async def _reject_duplicate_rules(
    session: AsyncSession,
    tenant_id: UUID,
    candidate: object,
    ignore_id: UUID | None = None,
) -> None:
    if not getattr(candidate, "is_active", True) or getattr(candidate, "deleted_at", None) is not None:
        return
    rows = await repo_list_policies(session, tenant_id, is_active=True)
    signature = rule_signature(candidate)
    matches = [
        row
        for row in rows
        if row.id != ignore_id and row.is_active and row.deleted_at is None and rule_signature(row) == signature
    ]
    if not matches:
        return
    codes = ", ".join(row.code for row in matches)
    raise ProblemError(
        409,
        "Duplicate policy",
        f"These rules already exist on {codes}. Use that policy instead of saving a second copy.",
    )


def list_policy_duplicate_groups(policies: list[PolicyMaster]) -> list[PolicyDuplicateGroup]:
    groups: list[PolicyDuplicateGroup] = []
    for group in duplicate_policy_groups(policies):
        groups.append(
            PolicyDuplicateGroup(
                policy_ids=[row.id for row in group],
                codes=[row.code for row in group],
                names=[row.name for row in group],
            )
        )
    return groups


async def list_policies(
    session: AsyncSession,
    tenant_id: UUID,
    is_active: bool | None = None,
) -> list[PolicyMaster]:
    return await repo_list_policies(session, tenant_id, is_active=is_active)


async def get_policy(session: AsyncSession, tenant_id: UUID, policy_id: UUID) -> PolicyMaster:
    policy = await repo_get_policy(session, tenant_id, policy_id)
    if policy is None:
        raise ProblemError(404, "Policy not found", f"Policy with ID '{policy_id}' does not exist.")
    return policy


async def update_policy(
    session: AsyncSession,
    tenant_id: UUID,
    policy_id: UUID,
    data: PolicyUpdate,
    *,
    actor_user_id: UUID | None = None,
) -> PolicyMaster:
    policy = await get_policy(session, tenant_id, policy_id)

    updates = data.model_dump(exclude_unset=True)
    effective_from = updates.pop("effective_from", None)
    change_reason = updates.pop("change_reason", None)
    if not updates:
        return policy

    # Threshold cross-validation with existing or updated values
    half_cutoff = updates.get("half_day_late_cutoff_minutes", policy.half_day_late_cutoff_minutes)
    absent_cutoff = updates.get("absent_late_cutoff_minutes", policy.absent_late_cutoff_minutes)
    if half_cutoff is not None and absent_cutoff is not None and half_cutoff >= absent_cutoff:
        raise ProblemError(
            422,
            "Invalid cutoffs",
            "half_day_late_cutoff_minutes must be strictly less than absent_late_cutoff_minutes.",
        )

    amount = updates.get("extra_hours_amount", policy.extra_hours_amount)
    unit = updates.get("extra_hours_amount_unit", policy.extra_hours_amount_unit)
    if amount is None or amount == 0:
        unit = None
        updates["extra_hours_amount_unit"] = None
    elif unit is None:
        raise ProblemError(
            422,
            "Extra-hours unit required",
            "Set the extra-hours unit (minute, hour, or day) when an amount is entered.",
        )

    if updates.get("is_active") is False and policy.is_active:
        assigned_count = await count_employees_using_policy(session, tenant_id, policy.id)
        if assigned_count > 0:
            raise ProblemError(
                409,
                "Policy is in use",
                f"Cannot deactivate '{policy.name}' while {assigned_count} employee(s) are assigned to it. Reassign them first.",
            )

    rule_changed = any(
        field in RULE_FIELDS and updates[field] != getattr(policy, field)
        for field in updates
    )
    now = datetime.now(UTC)
    today = _today_ist()
    eff_from = effective_from or today

    # Apply metadata and status changes directly to policy_master
    for field, val in updates.items():
        if field not in RULE_FIELDS:
            setattr(policy, field, val)
    if updates.get("is_active") is True:
        policy.deleted_at = None

    # Build candidate rule values (merge updates onto current policy)
    candidate_rules = SimpleNamespace(**_rule_field_values(policy))
    for field, val in updates.items():
        if field in RULE_FIELDS:
            setattr(candidate_rules, field, val)
    candidate_rules.is_active = policy.is_active
    candidate_rules.deleted_at = policy.deleted_at

    await _reject_duplicate_rules(session, tenant_id, candidate_rules, ignore_id=policy.id)

    if rule_changed:
        versions = await list_policy_versions(session, tenant_id, policy.id, for_update=True)
        assigned_count = await count_employees_using_policy(session, tenant_id, policy.id)
        same_date_versions = [v for v in versions if v.effective_from == eff_from]

        if len(versions) == 1 and assigned_count == 0 and effective_from is None:
            # Unassigned single-version draft policy: update v1 in place
            _copy_rule_fields(candidate_rules, versions[0])
            if change_reason is not None:
                versions[0].change_reason = change_reason.strip() or None
            _copy_rule_fields(candidate_rules, policy)
        elif same_date_versions:
            # Same effective_from: latest wins
            target_v = same_date_versions[-1]
            _copy_rule_fields(candidate_rules, target_v)
            if change_reason is not None:
                target_v.change_reason = change_reason.strip() or None
            target_v.created_by_user_id = actor_user_id
            if eff_from <= today and (target_v.effective_to is None or target_v.effective_to >= today):
                _copy_rule_fields(candidate_rules, policy)
        else:
            new_effective_to = _close_overlapping_ranges(versions, eff_from)
            next_number = max((v.version_number for v in versions), default=0) + 1
            new_version = PolicyVersion(
                id=uuid4(),
                tenant_id=tenant_id,
                policy_id=policy.id,
                version_number=next_number,
                effective_from=eff_from,
                effective_to=new_effective_to,
                change_reason=change_reason.strip() if change_reason else None,
                created_by_user_id=actor_user_id,
                created_at=now,
                **_rule_field_values(candidate_rules),
            )
            session.add(new_version)
            if eff_from <= today and (new_effective_to is None or new_effective_to >= today):
                _copy_rule_fields(candidate_rules, policy)
    elif updates.keys() & set(RULE_FIELDS):
        # No actual value diff, but ensure sync stays intact
        pass

    policy.updated_at = now
    await session.flush()
    return policy


async def delete_policy(session: AsyncSession, tenant_id: UUID, policy_id: UUID) -> None:
    """Permanently delete a policy only if it has never been assigned or linked to overrides."""
    policy = await get_policy(session, tenant_id, policy_id)
    assigned_count = await count_employees_using_policy(session, tenant_id, policy.id)
    history_count = await count_policy_assignment_history(session, tenant_id, policy.id)
    if assigned_count > 0 or history_count > 0:
        raise ProblemError(
            409,
            "Policy has assignment history",
            f"Cannot delete '{policy.name}' because employees have been assigned to it. Deactivate it after reassigning instead.",
        )
    override_count = await count_overrides_using_policy(session, tenant_id, policy.id)
    if override_count > 0:
        raise ProblemError(
            409,
            "Policy is linked to overrides",
            f"Cannot delete '{policy.name}' while {override_count} scoped override(s) reference it. Remove those overrides first.",
        )
    await session.delete(policy)
    await session.flush()


async def _validate_override_targets(
    session: AsyncSession,
    tenant_id: UUID,
    policy_id: UUID | None,
    scope_type: str,
    scope_id: UUID,
) -> None:
    if policy_id is not None:
        pol = await repo_get_policy(session, tenant_id, policy_id)
        if pol is None:
            raise ProblemError(404, "Policy not found", f"Policy with ID '{policy_id}' does not exist.")
        if not pol.is_active:
            raise ProblemError(400, "Inactive policy", "Cannot link a policy override to a deactivated policy.")

    if scope_type == "EMPLOYEE":
        from app.modules.employees.repository import get_employee_by_id

        emp = await get_employee_by_id(session, tenant_id, scope_id)
        if emp is None:
            raise ProblemError(404, "Employee not found", f"Employee with ID '{scope_id}' does not exist.")
        if not emp.is_active:
            raise ProblemError(400, "Inactive employee", "Cannot create a policy override for a deactivated employee.")
    elif scope_type == "DEPARTMENT":
        from app.modules.departments.repository import get_department_by_id

        dept = await get_department_by_id(session, tenant_id, scope_id)
        if dept is None:
            raise ProblemError(404, "Department not found", f"Department with ID '{scope_id}' does not exist.")
        if not dept.is_active:
            raise ProblemError(400, "Inactive department", "Cannot create a policy override for a deactivated department.")
    elif scope_type == "DESIGNATION":
        from app.modules.designations.repository import get_designation_by_id

        desig = await get_designation_by_id(session, tenant_id, scope_id)
        if desig is None:
            raise ProblemError(404, "Designation not found", f"Designation with ID '{scope_id}' does not exist.")
        if not desig.is_active:
            raise ProblemError(400, "Inactive designation", "Cannot create a policy override for a deactivated designation.")


async def create_override(
    session: AsyncSession, tenant_id: UUID, data: PolicyOverrideCreate
) -> PolicyScopeOverride:
    await _validate_override_targets(session, tenant_id, data.policy_id, data.scope_type, data.scope_id)

    existing = await repo_get_override_by_scope(session, tenant_id, data.scope_type, data.scope_id)
    if existing is not None:
        raise ProblemError(
            409,
            "Override already exists",
            f"An override for {data.scope_type} with ID '{data.scope_id}' already exists.",
        )

    now = datetime.now(UTC)
    override = PolicyScopeOverride(
        id=uuid4(),
        tenant_id=tenant_id,
        policy_id=data.policy_id,
        scope_type=data.scope_type,
        scope_id=data.scope_id,
        allow_wfh=data.allow_wfh,
        wfh_auto_approval_enabled=data.wfh_auto_approval_enabled,
        wfh_weekly_quota=data.wfh_weekly_quota,
        wfh_weekly_quota_mode=data.wfh_weekly_quota_mode,
        wfh_monthly_quota=data.wfh_monthly_quota,
        wfh_quota_mode=data.wfh_quota_mode,
        wfh_require_location=data.wfh_require_location,
        allow_overtime=data.allow_overtime,
        ot_approval_mode=data.ot_approval_mode,
        allow_wfh_overtime=data.allow_wfh_overtime,
        wfh_ot_requires_approval=data.wfh_ot_requires_approval,
        is_active=data.is_active,
        created_at=now,
        updated_at=now,
    )
    return await repo_insert_override(session, override)


async def list_overrides(
    session: AsyncSession,
    tenant_id: UUID,
    scope_type: str | None = None,
    scope_id: UUID | None = None,
) -> list[PolicyScopeOverride]:
    return await repo_list_overrides(session, tenant_id, scope_type=scope_type, scope_id=scope_id)


async def get_override(
    session: AsyncSession, tenant_id: UUID, override_id: UUID
) -> PolicyScopeOverride:
    ov = await repo_get_override(session, tenant_id, override_id)
    if ov is None:
        raise ProblemError(404, "Override not found", f"Policy override with ID '{override_id}' does not exist.")
    return ov


async def update_override(
    session: AsyncSession,
    tenant_id: UUID,
    override_id: UUID,
    data: PolicyOverrideUpdate,
) -> PolicyScopeOverride:
    ov = await get_override(session, tenant_id, override_id)
    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return ov

    target_policy_id = updates.get("policy_id", ov.policy_id)
    reactivating = updates.get("is_active") is True and not ov.is_active
    policy_changed = "policy_id" in updates and updates["policy_id"] != ov.policy_id

    if policy_changed and target_policy_id is not None:
        pol = await repo_get_policy(session, tenant_id, target_policy_id)
        if pol is None:
            raise ProblemError(404, "Policy not found", f"Policy with ID '{target_policy_id}' does not exist.")
        if not pol.is_active:
            raise ProblemError(400, "Inactive policy", "Cannot link a policy override to a deactivated policy.")
    if reactivating:
        await _validate_override_targets(session, tenant_id, target_policy_id, ov.scope_type, ov.scope_id)

    for field_name, value in updates.items():
        setattr(ov, field_name, value)
    ov.updated_at = datetime.now(UTC)
    await session.flush()
    return ov


async def delete_override(session: AsyncSession, tenant_id: UUID, override_id: UUID) -> None:
    ov = await get_override(session, tenant_id, override_id)
    await repo_delete_override(session, ov)


async def get_effective_config(
    session: AsyncSession,
    tenant_id: UUID,
    employee_id: UUID,
    as_of_date: date | None = None,
) -> EffectivePolicyConfig:
    from app.modules.policies.resolver import resolve_effective_policy
    from app.modules.work_modes.service import resolve_employee_policy

    target_date = as_of_date or _today_ist()
    base_policy = await resolve_employee_policy(session, tenant_id, employee_id, target_date)
    effective = await resolve_effective_policy(
        session, tenant_id, employee_id, base_policy=base_policy
    )
    return EffectivePolicyConfig(
        employee_id=employee_id,
        effective_allow_wfh=effective.allow_wfh,
        effective_wfh_auto_approval_enabled=effective.wfh_auto_approval_enabled,
        effective_wfh_weekly_quota=effective.wfh_weekly_auto_quota,
        effective_wfh_quota=effective.wfh_monthly_auto_quota,
        effective_wfh_week_start_day=effective.wfh_week_start_day,
        effective_wfh_require_location=effective.wfh_require_location,
        effective_allow_overtime=effective.allow_overtime,
        effective_overtime_auto_approval_enabled=effective.overtime_auto_approval_enabled,
        effective_ot_approval_mode=effective.ot_approval_mode,
        effective_allow_wfh_overtime=effective.allow_wfh_overtime,
        effective_wfh_ot_requires_approval=effective.wfh_ot_requires_approval,
        policy_version_number=getattr(base_policy, "version_number", None),
        policy_effective_from=getattr(base_policy, "effective_from", None),
        sources=effective.sources,
    )

