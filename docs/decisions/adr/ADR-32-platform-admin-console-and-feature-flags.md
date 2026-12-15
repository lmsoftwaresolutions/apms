# ADR-32: Platform Admin Console, Plans & Feature Flags

## Status
PROPOSED

## Context & Problem Statement
The Product Owner confirmed (`Q26`) that APMS gets a platform admin console to manage tenants, editions, plans, and feature flags. Today tenants are created only by `python -m app.seed`; the `tenants` table has no edition, plan, lifecycle state, or flags; `IAM_RBAC.md` keeps platform administration "out-of-band".

Requirements: `PLT-08`–`PLT-14`, `EDN-01`, `SEC-03`. Modules: M01, M02.

## Decision Drivers
- Tenant isolation must not weaken: platform staff work across tenants, tenant users never may.
- A disabled feature must be truly off (API), not merely hidden.
- Sales needs packs (`CONTEXT.md` §6.3) plus per-tenant exceptions (trials, early access).
- Small team: avoid a second backend or a third-party flag service.

## Considered Options
1. **Platform realm inside the same FastAPI app**: separate `platform_users` table, separate JWT audience/scope, `/api/platform/v1/*` routes, console as a separate route tree or small React app.
2. Reuse tenant RBAC with a `SUPER_ADMIN` role inside a special tenant.
3. Third-party flag service (LaunchDarkly/Unleash) + manual tenant SQL.

## Decision Outcome
Chosen option: **Option 1**, because it keeps one deployable (`ADR-01`) while giving platform staff a separate identity that can never be confused with a tenant role (option 2 mixes the two and risks RLS bypass paths), and flags must be tenant-aware data owned by APMS (option 3 adds cost and a second source of truth).

Shape:
- `platform_users` (no `tenant_id`) and a platform JWT that tenant routes reject, and vice versa. MFA is not required to sign in (PO, 2026-12-14).
- `tenants` gains `edition`, `plan_code`, `status` (`TRIAL | ACTIVE | SUSPENDED | CLOSED`), `trial_ends_at`.
- `plans(code, name)` + `plan_features(plan_code, feature_key)`; `tenant_feature_overrides(tenant_id, feature_key, enabled, reason, expires_at)`.
- Effective features = plan features ± overrides, cached per tenant (Redis once `ADR-11` lands).
- `require_feature("leave")` dependency on every flag-controlled router, next to `require_permission` (`ADR-31`).
- `GET /api/v1/tenant/config` returns edition, effective features, terminology, branding (`PLT-13`).
- Platform reads of tenant data go through an audited support session with reason and expiry (`PLT-14`); the app role still never bypasses RLS — support sessions set `app.current_tenant_id` to the target tenant.

### Positive Consequences
- One codebase, one deploy; flags are testable in pytest.
- Feature keys can mirror permission modules (`leave`, `muster`, `payroll`…), so the vocabulary stays small.

### Negative Consequences / Trade-offs
- Platform routes are a new high-value attack surface → separate JWT, audit log, optional IP allow-list. MFA is not mandatory.
- Feature checks add a lookup per request → cache with short TTL; invalidate on change.

## Validation & Verification Plan
- Tests: tenant JWT rejected on platform routes; platform JWT rejected on tenant routes.
- Tests: disabled feature → 403/404 on every route of that module (parametrised over the router list).
- RLS: support session sees only the target tenant; audit row written for every support read.

## References
- Requirement IDs: `PLT-08`–`PLT-14`, `SEC-03`
- Related ADRs: `ADR-01`, `ADR-02`, `ADR-31`, `ADR-33`
- Decisions: `Q26`, `Q32`
