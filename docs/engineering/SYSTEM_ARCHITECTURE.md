# System architecture

Engineering view of the system today and the target for Releases 2–3. Product boundaries stay in [`CONTEXT.md`](../../CONTEXT.md) §2 and §3; release plan in §11. Stack: Python 3.12 FastAPI, PostgreSQL 16 RLS, Redis + Celery or ARQ (R2), React 19 TypeScript Vite (web), React Native / Expo (mobile, R3), S3-compatible object storage (R2), Edge agent, Docker Compose locally.

## System context

```mermaid
flowchart TB
  platformAdmin[PlatformAdmin]
  supervisor[ShiftSupervisor]
  owner[Owner]
  employee[EmployeeMobile_R3]
  devices[DevicesAndFiles]
  apms[APMS_WebAndAPI]
  workers[AttendanceWorkers]
  db[(Postgres_RLS)]
  edge[EdgeAgent]
  platformAdmin --> apms
  supervisor --> apms
  owner --> apms
  employee --> apms
  devices --> edge
  edge --> apms
  devices --> apms
  apms --> db
  apms --> workers
  workers --> db
```

Platform admins use the platform console (R2). Supervisors and owners use the tenant web app; employees will also use the mobile app (R3). Devices and files enter through adapters. The edge agent buffers site devices. Workers compute attendance (today inline in the ingest request; moved to the job queue in R2). Payroll workers arrive in R4.

## Containers

```mermaid
flowchart LR
  web[ReactTenantApp]
  console[PlatformConsole_R2]
  mobile[ReactNativeApp_R3]
  api[FastAPI]
  redis[(Redis_R2)]
  worker[CeleryOrARQ_R2]
  pg[(PostgreSQL16)]
  store[(ObjectStorage_R2)]
  web --> api
  console --> api
  mobile --> api
  api --> pg
  api --> redis
  api --> store
  worker --> redis
  worker --> pg
```

Tenant routes (`/api/v1`) and platform routes (`/api/platform/v1`, R2) use separate JWT audiences (`ADR-32`). The API sets `app.current_tenant_id` from the tenant JWT on every tenant session and connects as `apms_app` (`NOBYPASSRLS`). Migrations and seed use a superuser or `BYPASSRLS` role.

## Processors

```mermaid
flowchart LR
  capture[CaptureAdapters]
  calculate[AttendanceCalculate]
  explain[ExplanationTrace]
  act[SupervisorAct]
  payroll[Payroll_R4]
  capture --> calculate --> explain --> act
  explain -.-> payroll
```

Adapters emit canonical punches. Attendance calculates and writes an immutable trace. Supervisors act on exceptions. Payroll reads finalized attendance later and never updates punches (`ADR-07`).

## Request path

```mermaid
sequenceDiagram
  participant Browser
  participant API
  participant DB
  Browser->>API: Bearer JWT
  API->>API: require_permission
  API->>DB: set_config app.current_tenant_id
  DB->>DB: RLS policy
  DB-->>API: tenant rows only
  API-->>Browser: data or 403
```

Login uses `iam_lookup_user` (security definer) so the lookup is not blocked by RLS before the tenant is known. After that, tenant tables are visible only for the JWT tenant.

## What is in the repo today

| Piece | State |
| :--- | :--- |
| IAM, roles, permissions, branches, departments, designations | Implemented |
| Employees + PII vault, shifts, roster, punch ingest (ZKTeco, eTimeOffice, CSV), attendance engine, employee-linked policy hours, regularization, leave, OT hours, muster, ESS web | Implemented (#87) |
| Edge agent | Optional site program (`python -m edge_agent`). Reads a TCP 4370 terminal that cannot reach APMS, through the current buffer command, queues punches, and uploads them when that computer has a link. Not part of the cloud stack. A real-terminal trial, the ingest test, and an installer are still open. Device heartbeat is still R2 phase 2.6 |
| Job queue (Redis + worker) | Cutoff beat only (Celery, every 15 minutes). Ingest and `recalculate-range` still run in the request. Moving them is R2 phase 2.1 (`ADR-11`) |
| Platform console, plans, flags, editions | Not built — R2 (`ADR-32`, `ADR-33`) |
| Object storage | Not built — R2 (`ADR-35`) |
| Mobile app | Not built — R3 (`ADR-34`) |
| Payroll | R4 |
