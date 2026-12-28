from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, IdempotencyDep, SessionDep, require_permission
from app.modules.policies.schemas import (
    EffectivePolicyConfig,
    PolicyCreate,
    PolicyDuplicateGroup,
    PolicyOut,
    PolicyOverrideCreate,
    PolicyOverrideOut,
    PolicyOverrideUpdate,
    PolicyUpdate,
    PolicyVersionOut,
)
from app.modules.policies.service import (
    create_override,
    create_policy,
    delete_override,
    delete_policy,
    get_effective_config,
    get_override,
    get_policy,
    list_overrides,
    list_policies,
    list_policy_duplicate_groups,
    list_versions,
    update_override,
    update_policy,
)

router = APIRouter(prefix="/policies", tags=["policies"])


@router.get("", response_model=list[PolicyOut])
async def list_policies_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy.master.read"))],
    is_active: Annotated[bool | None, Query()] = None,
) -> list[PolicyOut]:
    from app.modules.policies.repository import list_policy_ids_with_history

    rows = await list_policies(session, current.tenant_id, is_active=is_active)
    used_ids = await list_policy_ids_with_history(session, current.tenant_id)
    outs: list[PolicyOut] = []
    for row in rows:
        out = PolicyOut.model_validate(row)
        out.has_assignment_history = row.id in used_ids
        outs.append(out)
    return outs


@router.post("", response_model=PolicyOut, status_code=status.HTTP_201_CREATED)
async def create_policy_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy.master.create"))],
    data: PolicyCreate,
    idempotency_key: IdempotencyDep = None,
) -> PolicyOut:
    return PolicyOut.model_validate(
        await create_policy(session, current.tenant_id, data, actor_user_id=current.user.id)
    )


@router.post("/overrides", response_model=PolicyOverrideOut, status_code=status.HTTP_201_CREATED)
async def create_override_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy_override:create", "policy.override.create", "policy.master.create"))],
    data: PolicyOverrideCreate,
) -> PolicyOverrideOut:
    return PolicyOverrideOut.model_validate(await create_override(session, current.tenant_id, data))


@router.get("/overrides", response_model=list[PolicyOverrideOut])
async def list_overrides_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy_override:read", "policy.override.read", "policy.master.read"))],
    scope_type: Annotated[str | None, Query()] = None,
    scope_id: Annotated[UUID | None, Query()] = None,
) -> list[PolicyOverrideOut]:
    rows = await list_overrides(session, current.tenant_id, scope_type=scope_type, scope_id=scope_id)
    return [PolicyOverrideOut.model_validate(row) for row in rows]


@router.get("/duplicates", response_model=list[PolicyDuplicateGroup])
async def list_policy_duplicates_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy.master.read"))],
) -> list[PolicyDuplicateGroup]:
    rows = await list_policies(session, current.tenant_id, is_active=True)
    active_rows = [row for row in rows if row.deleted_at is None]
    return list_policy_duplicate_groups(active_rows)


@router.get("/effective-config", response_model=EffectivePolicyConfig)
async def preview_effective_config_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy_override:read", "policy.override.read", "policy.master.read"))],
    employee_id: Annotated[UUID, Query()],
    as_of_date: Annotated[date | None, Query()] = None,
) -> EffectivePolicyConfig:
    return await get_effective_config(session, current.tenant_id, employee_id, as_of_date=as_of_date)


@router.get("/overrides/{override_id}", response_model=PolicyOverrideOut)
async def get_override_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy_override:read", "policy.override.read", "policy.master.read"))],
    override_id: UUID,
) -> PolicyOverrideOut:
    return PolicyOverrideOut.model_validate(await get_override(session, current.tenant_id, override_id))


@router.put("/overrides/{override_id}", response_model=PolicyOverrideOut)
async def update_override_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy_override:update", "policy.override.update", "policy.master.update"))],
    override_id: UUID,
    data: PolicyOverrideUpdate,
) -> PolicyOverrideOut:
    return PolicyOverrideOut.model_validate(
        await update_override(session, current.tenant_id, override_id, data)
    )


@router.delete("/overrides/{override_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_override_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy_override:delete", "policy.override.delete", "policy.master.delete"))],
    override_id: UUID,
) -> None:
    await delete_override(session, current.tenant_id, override_id)


@router.get("/{policy_id}/versions", response_model=list[PolicyVersionOut])
async def list_policy_versions_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy.master.read"))],
    policy_id: UUID,
) -> list[PolicyVersionOut]:
    rows = await list_versions(session, current.tenant_id, policy_id)
    return [PolicyVersionOut.model_validate(row) for row in rows]


@router.get("/{policy_id}", response_model=PolicyOut)
async def get_policy_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy.master.read"))],
    policy_id: UUID,
) -> PolicyOut:
    return PolicyOut.model_validate(await get_policy(session, current.tenant_id, policy_id))


@router.put("/{policy_id}", response_model=PolicyOut)
async def update_policy_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy.master.update"))],
    policy_id: UUID,
    data: PolicyUpdate,
) -> PolicyOut:
    return PolicyOut.model_validate(
        await update_policy(session, current.tenant_id, policy_id, data, actor_user_id=current.user.id)
    )


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_policy_endpoint(
    session: SessionDep,
    current: Annotated[CurrentUser, Depends(require_permission("policy.master.delete"))],
    policy_id: UUID,
) -> None:
    await delete_policy(session, current.tenant_id, policy_id)
