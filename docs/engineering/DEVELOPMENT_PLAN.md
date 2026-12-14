# Development roadmap

Planning only. Product truth stays in [`CONTEXT.md`](../../CONTEXT.md) (§1 goal, §11 release plan). This file sequences engineering work release by release. Do not start a later phase until the previous phase gate is green. Internal name remains **APMS**; external framing stays in [`PRODUCT.md`](../../PRODUCT.md).

**Goal (CONTEXT §1):** one workforce core — attendance, leave, payroll, later HRMS — that each tenant sees in its own industry's language, controlled from a platform admin console.

**Release order:** R1 Attendance Core → **R2 Platform Foundation (next)** → R3 Mobile App → R4 Payroll (CONFIRMED, `Q27`) → R5 Field tracking → R6 CCTV → R7 Industry depth → R8 HRMS (RECOMMENDED).

```mermaid
flowchart LR
  R1[R1_AttendanceCore] --> R2[R2_PlatformFoundation]
  R2 --> R3[R3_MobileApp]
  R3 --> R4[R4_Payroll]
  R4 -.-> R5[R5_FieldTracking]
  R5 -.-> R6[R6_CCTV]
  R6 -.-> R7[R7_IndustryDepth]
  R7 -.-> R8[R8_FullHRMS]
```

## Rules for every release

- RLS fail-closed between tenants; every route checks a permission key (`ADR-31`) **and**, from R2, its feature flag (`ADR-32`).
- Append-only punches; attendance math never lives in adapters or apps; payroll never mutates punches.
- No hardcoded industry words in UI from R2 on — use edition terminology (`ADR-33`).
- Update the docs in `CONTEXT.md` §13 in the same PR as the code they describe.

## R1 — Attendance Core (built, two items left)

| Phase | Outcome | State |
| :--- | :--- | :--- |
| P0 Verify | Compose, Postgres, RLS, IAM matrix | Done |
| P1 Org and employee | Departments, designations, employees, PII vault, tenant name + logo | Done |
| P2 Shifts and roster | Dated instances, N67, continuous duties | Done |
| P3 Capture | Adapter SPI, append-only envelopes, CSV + ZKTeco + eTimeOffice | Done. Optional site program for a TCP 4370 terminal with no internet path (`backend/edge_agent`). Device heartbeat remains open |
| P4 Attendance | Pairing, N65/N66, traces, single-punch review, cutoff, employee-linked policy hours (#87) | Done |
| P5 Leave and muster | Ledger, sandwich, comp-off, OT approval, muster export | Done |
| P6 Live shift UI | Supervisor board: in, late, missing | **Open — moved into R2 phase 2.6** |

R1 DoD: RLS, no punch drops, deterministic recalc, trace per day, alternate punch path, consent/notice logged.

### Optional edge upload — completed and still open

For a TCP 4370 terminal that cannot reach APMS. Not used by terminals that already push. Not started with the cloud stack.

| | Item |
| :--- | :--- |
| Done | Local queue. Uploaded copies are kept 7 days. Unsent punches stay until the cloud accepts them. |
| Done | Current terminals: prepare a buffer and read it in chunks. A terminal that only answers the older attendance command is still read. |
| Done | Upload when this computer can reach APMS. The wait doubles after a failed upload, up to 5 minutes. |
| Done | Templates are not read. The terminal log is not cleared. A repeated line is not queued again. |
| Done | Tests against a simulated terminal. |
| Open | A trial on a real eSSL or ZKTeco terminal. |
| Left out for now | Upload test through the APMS ingest API. An installer or always-on site service. |
| Not this feature | Device heartbeat. That stays in phase 2.6. |

Shipped in #87 and still inside R1: the employee keeps `policy_id`; an active linked policy’s half-day and full-day minutes decide the day; a day with no active policy is present at 100% of scheduled minutes and half day at 50%; grace does not lower that bar; a deleted policy stays in the database, on the employee, and in the attendance audit, and does not decide new days until it is activated again. `POST /api/v1/attendance/recalculate-range` exists and still runs inside the HTTP request. Moving that work, and ingest recalculation, onto the queue is phase 2.1.

## R2 — Platform Foundation (next)

Outcome: a platform admin onboards a hospital, school, factory, or office tenant from the console; each tenant sees its own words, menus, and enabled modules; punch ingest no longer recalculates inside the request.

| Phase | Build | Gate | Refs |
| :--- | :--- | :--- | :--- |
| 2.1 Job queue | **Next.** Redis + worker (Celery is already the cutoff broker; confirm or switch in the PR); move ingest recalculation, `recalculate-range`, and exports to jobs. Cutoff beat stays | Ingest and range recalculation return before the day is recomputed; replaying a job is a no-op | `ADR-11`, `NFR-06` |
| 2.2 Tenant model | `edition`, `plan_code`, `status`, plans, plan features, tenant overrides; migration + seed | RLS tests still green; existing tenants default to `FACTORY` + current plan | `ADR-32`, `PLT-10`, `PLT-11` |
| 2.3 Feature enforcement | `require_feature` on every flag-controlled router; `GET /api/v1/tenant/config` | Disabled module → refused on every route (parametrised test) | `PLT-12`, `PLT-13` |
| 2.4 Platform console | Platform users (MFA), platform JWT, tenant create / suspend / change plan / override flags, audited support session | Tenant JWT cannot reach platform routes and vice versa; every support read audited | `PLT-08`, `PLT-09`, `PLT-14` |
| 2.5 Editions | Edition definitions for the launch set (PO decides, `Q30`; proposed Factory, Hospital, Education, Office); terminology helper in web; per-edition navigation + dashboard; default templates at tenant creation | No hardcoded industry words in `frontend/src`; same punches → same results under every edition | `ADR-33`, `EDN-01`–`EDN-06` |
| 2.6 R1 leftovers | Supervisor live board (in / late / missing); device heartbeat | Supervisor task under a minute on seeded data | `P6`, `DEV-02` |
| 2.7 Mobile groundwork | Object storage interface (MinIO locally); generated TypeScript API client package shared by web | Web builds against the generated client | `ADR-35`, `ADR-34` |

## R3 — Mobile App

Outcome: employees self-serve from the React Native app. A matched face submits one punch with geo and the match outcome, and no face image. Branch geofence and the Android face terminal are already in the current release. Scope `MOB-01`–`MOB-07`. Phases to be detailed when R2 phase 2.5 is green: app shell + sign-in + tenant config → ESS screens → on-device match into the existing punch adapter → offline queue → push → store release.

## R4 — Payroll

Outcome: exact-paisa India payroll. This is the payroll scope that older notes call MVP 2 / V2. Scope M12–M14, `PAY-01`–`PAY-08`; payslips on web and mobile. Detailed plan written before R4 starts; golden statutory vectors first.

| Item | Requirement |
| :--- | :--- |
| Employee khata | One khata per employee. It records advances given, loans given, and amounts settled against them. Outstanding balance is the sum of those entries in paisa. Attendance does not write it. Interest, installment size, and automatic recovery in a pay run are not specified (`PAY-08`) |

## R5–R8 (RECOMMENDED order)

| Release | Scope | Open questions to close first |
| :--- | :--- | :--- |
| R5 Field & live tracking | M20, live map, PostGIS | `Q35` |
| R6 CCTV attendance | Edge CCTV service → `adapter.cctv_frame` | Camera hardware pilot site |
| R7 Industry depth | M23 student attendance, hospital duty packs, retail/security editions, RFID, kiosk, more OEMs | `Q34` |
| R8 Full HRMS | H01–H10, M18, M21 | Which HRMS modules customers pay for first |

## Risks

| Risk | Mitigation |
| :--- | :--- |
| Feature checks forgotten on a new router | Parametrised test over all routers; review checklist item |
| Edition logic leaking into engines | `EDN-05`; the "same results under every edition" test |
| Platform console is a high-value target | Separate realm, MFA, audit (`ADR-32`) |
| Mobile before payroll delays revenue from payroll-led buyers | PO accepted (`Q27`); keep payroll golden vectors design-ready during R3 |
| Scope creep into industry ERP | `Q24`: no patients, fees, exams |

## Open (do not mark CONFIRMED here)

- MFA timing for tenant admins (`SEC-04` is Should); platform console MFA is required by `ADR-32`.
- Legal product name versus APMS.
- Celery vs ARQ (decide in R2 phase 2.1 PR).

## Links

- Remaining MVP 1 work: [`MVP1_COMPLETION_PLAN.md`](MVP1_COMPLETION_PLAN.md)
- Issue sequence: [`ATTENDANCE_MVP_IMPLEMENTATION_PLAN.md`](ATTENDANCE_MVP_IMPLEMENTATION_PLAN.md)
- Architecture: [`SYSTEM_ARCHITECTURE.md`](SYSTEM_ARCHITECTURE.md)
- Access control: [`IAM_RBAC.md`](IAM_RBAC.md)
- Module order: [`MODULE_BUILD_ORDER.md`](MODULE_BUILD_ORDER.md)
- Decisions: [`ADR-31`](../decisions/adr/ADR-31-permission-keyed-rbac.md) · [`ADR-32`](../decisions/adr/ADR-32-platform-admin-console-and-feature-flags.md) · [`ADR-33`](../decisions/adr/ADR-33-industry-editions-as-configuration.md) · [`ADR-34`](../decisions/adr/ADR-34-react-native-expo-mobile-app.md) · [`ADR-35`](../decisions/adr/ADR-35-object-storage.md)
