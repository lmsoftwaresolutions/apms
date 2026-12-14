# APMS — Software Requirements Specification (SRS)

> **Normative.** Derived from discovery research, product planning checklist, vision, and market audit (Nov 2026).  
> **SSOT for product intent:** `CONTEXT.md`. **SSOT for formulas:** `BUSINESS_RULES.md`.  
> Keywords: **shall** = mandatory · **should** = recommended · **may** = optional.

---

## 1. Purpose & scope

### 1.1 Purpose
APMS shall provide a multi-tenant workforce platform — attendance, shift/roster management, leave accounting, India statutory payroll, analytics, and later full HRMS — with vendor-agnostic punch capture, presented to each tenant through an **industry edition** and controlled by a **platform admin console** (`CONTEXT.md` §1, `Q24`–`Q26`).

### 1.2 In scope for the current release
- Multi-tenant org, shifts/rosters, and an explainable paid day with muster export
- Device adapters: eSSL, ZKTeco, CSV, CCTV frames, an Android face-and-geo terminal, RFID, kiosk, and further brands on the same SPI
- Branch geofence on the mobile punch. Live GPS and field tracking are later releases
- Overnight, split-session, and hospital 24/36-hour duties
- Coaching timetables and student attendance
- Leave ledger, sandwich rule, and comp-off; weekly off and holiday as calendar flags
- Immutable punches and missed-punch correction with recalculation

### 1.2a Scope by release
Release order and status live in `CONTEXT.md` §11. Summary:

| Release | Requirement areas |
| :--- | :--- |
| R1 Attendance Core | §4.1 CAP-01–07 and CAP-11, including the Android face terminal and branch geofence, §4.2, §4.3, §4.4, §4.6 ANA-01, §4.7, §4.8 |
| R2 Platform Foundation | §4.9 PLT-08–14, §4.10 EDN-01–06, NFR-06 |
| R3 Payroll | §4.5 PAY-01–08 |
| R4 Mobile App | §4.11 MOB-01–07 |
| R5–R8 | CAP-08–10, M20 field tracking, M23 student attendance, H01–H10 HRMS (requirements written when the release is planned) |

### 1.3 Out of scope (all releases unless a later decision changes it)
- Industry ERP functions: hospital patient records, OPD, billing; school fees, exams, admissions (`Q24`)
- Non-India statutory engines (`Q20`, DEFERRED)
- Using Aadhaar or other national ID numbers as punch credentials

---

## 2. Stakeholders & personas

| Persona | Primary needs |
| :--- | :--- |
| Tenant Admin | Config, billing, security |
| HR / Payroll | Lock periods, explainable days, statutory files |
| Supervisor | Roster, swaps, OT approve, live headcount |
| Employee | Fair punch, leave, payslip, regularization |
| Device Admin | Adapter health, clock drift, mapping |
| Platform Admin | Create/suspend tenants, pick edition, assign plan, override feature flags, audited support access (R2) |
| Field / Sales Staff | Mobile selfie + geo punch, visit logs (R4), live tracking during duty only (R5) |
| Student / Guardian | Student attendance and guardian notifications — Education edition only (R7) |

---

## 3. System architecture requirements

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| ARCH-01 | System shall separate **Device Adapters**, **Attendance Processor**, **Payroll Processor**, and **Analytics Processor** | P0 |
| ARCH-02 | Adapters shall emit a canonical punch event; processors shall not embed vendor SDKs | P0 |
| ARCH-03 | Deployment shall support modular monolith with optional dedicated ingest/attendance/payroll/analytics workers | P0 |
| ARCH-04 | All tenant data access shall enforce PostgreSQL RLS on `tenant_id` | P0 |
| ARCH-05 | Raw biometric templates shall not be stored in cloud databases | P0 |
| ARCH-06 | System shall offer at least one **non-biometric** punch modality per site (card/PIN/manual+approval) | P0 |
| ARCH-07 | India data residency shall be default for primary storage and backups | P0 |

---

## 4. Functional requirements

### 4.1 Capture & adapters

| ID | Requirement | Priority | Pack |
| :--- | :--- | :--- | :--- |
| CAP-01 | Shall ingest ZKTeco ADMS and eTimeOffice/HTTP push | P0 | Capture |
| CAP-02 | Shall support Edge Sync Agent with ≥7-day local buffer | P0 | Capture |
| CAP-03 | Shall support CSV/XLSX bulk punch import | P0 | Capture |
| CAP-04 | Shall debounce duplicate punches (default 60s) | P0 | Capture |
| CAP-05 | Shall detect device clock drift > ±5 minutes | P0 | Capture |
| CAP-06 | Should support mobile geofenced punch + mock-location detection | P1 | Workforce |
| CAP-07 | Shall support an Android phone as an attendance terminal: on-device enrollment from a photo chosen on that phone or from a live capture on that phone, on-device recognition, and geo on the punch. A tenant can enable or disable this source. The cloud stores the punch and match outcome only | P0 | Capture |
| CAP-11 | Shall map every capture source through its own adapter into the canonical punch event before attendance runs. Sources include the Android face-and-geo terminal and vendor fingerprint, face, and geo devices. The attendance processor shall not read vendor payload shapes | P0 | Capture |
| CAP-08 | Should support RFID/card adapters | P1 | Workforce |
| CAP-09 | Shall provide CCTV adapter SPI: connect vendor/branch device → extract timed frames → emit punches | P2 | Command |
| CAP-10 | May support vein/iris terminals via generic biometrics adapter | P3 | Command |

### 4.2 Attendance processor

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| ATT-01 | Shall persist immutable `raw_envelope` then `punch_event` | P0 |
| ATT-02 | Shall pair punches to dated shift sessions (not blind 24h first-in/second-out) | P0 |
| ATT-03 | Shall exclude multi-session mid-gaps from worked/OT (N65) | P0 |
| ATT-04 | Shall roll up via `DURATION_RATIO` with configurable bands (N66a) | P0 |
| ATT-05 | Shall enforce session min-presence caps (N66b) | P0 |
| ATT-06 | Shall support session-targeted half-day leave (N66c) | P0 |
| ATT-07 | Shall credit employer-cancelled sessions per N66d | P0 |
| ATT-08 | Shall flag lone punches `NEEDS_REVIEW` (Q4); never auto-grant OT from lone punch | P0 |
| ATT-09 | Shall store immutable explanation trace per daily record | P0 |
| ATT-10 | Shall reprocess deterministically on late/out-of-order punches | P0 |
| ATT-11 | Should support overnight and continuous multi-day duty attribution (Q5) | P1 |

### 4.3 Shifts & roster

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| SHF-01 | Shall support fixed, flexi, overnight, multi-session, continuous templates | P0 |
| SHF-02 | Shall materialize immutable dated shift instances | P0 |
| SHF-03 | Shall support N67 dual-path same-day changes | P0 |
| SHF-04 | Should support dynamic shift-pool matching | P1 |

### 4.4 Leave

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| LVE-01 | Shall use append-only leave transactions; no mutable scalar balance | P0 |
| LVE-02 | Shall support configurable sandwich rules | P0 |
| LVE-03 | Shall support branch holiday calendars | P0 |

### 4.5 Payroll processor

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| PAY-01 | Shall run guided 10-step wizard with pre-run reconciliation | P0 |
| PAY-02 | Shall compute EPF, ESI, PT, LWF, TDS from versioned statutory tables | P0 |
| PAY-03 | Shall match golden test vectors to ±₹0.00 | P0 |
| PAY-04 | Shall lock closed periods; post-lock fixes via arrears only | P0 |
| PAY-05 | Shall generate password-protected payslip PDFs and bank export files | P0 |
| PAY-06 | Should export Tally/Zoho journal artifacts | P1 |
| PAY-08 | Each employee shall have one payroll khata: an append-only record of advances given, loans given, and amounts settled against them. The outstanding balance is the sum of those entries in paisa. Attendance shall not write the khata. Interest, installment size, and automatic recovery in a pay run are not specified | P0 |

### 4.6 Analytics processor

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| ANA-01 | Shall produce muster roll (Form 25-compatible) | P0 |
| ANA-02 | Shall expose presenteeism / OT cost / exception queues by org unit | P1 |
| ANA-03 | Shall not recompute payroll; consume finalized ledgers only | P0 |

### 4.7 Compliance & security

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| SEC-01 | Shall capture biometric notice + consent ledger (purpose, retention, withdraw) and offer non-biometric alternate punch path | P0 |
| SEC-05 | Shall delete biometric templates from devices/edge on employee exit; retain punch events per labour retention (default 5 years) | P0 |
| PAY-07 | Should default overtime multiplier to 2.0× ordinary wage per OSH Code s.27, with versioned state caps | P0 |
| SEC-02 | Shall encrypt Aadhaar, PAN, bank, salary fields (AES-256 envelope) | P0 |
| SEC-03 | Shall audit PII unmask and admin impersonation | P0 |
| SEC-04 | Should support TOTP MFA for admin/payroll roles | P1 |

### 4.8 Identity, Access Management & Dynamic Roles (M03)

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| IAM-01 | System shall allow Tenant Admins to dynamically create, name, configure permission bundles for, and delete custom roles scoped to their tenant | P0 |
| IAM-02 | System shall maintain a platform permission vocabulary structured as `{module}.{resource}.{action}` with actions strictly `create`, `read`, `update`, `delete` | P0 |
| IAM-03 | System shall allow assigning multiple roles to a user; effective permissions shall evaluate as the union of all granted keys | P0 |
| IAM-04 | Default system roles (`TENANT_ADMIN`, `SUPERVISOR`, `EMPLOYEE`) shall be protected against deletion; custom roles can be deleted only when unassigned | P0 |

### 4.9 Platform administration (M01, M02 — Release 2, `Q26`)

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| PLT-08 | System shall provide a platform admin console (web) with its own sign-in, separate from tenant users; platform staff shall never hold tenant roles | P0 |
| PLT-09 | Platform admin shall create a tenant with name, subdomain, edition, plan, and first tenant admin user in one flow | P0 |
| PLT-10 | System shall track tenant lifecycle `TRIAL → ACTIVE → SUSPENDED → CLOSED`; a suspended tenant's users cannot sign in; its punches are still accepted and stored, and recalculation resumes on reactivation (`Q32`) | P0 |
| PLT-11 | System shall define plans (packs, `CONTEXT.md` §6.3) as bundles of module/feature keys; a tenant's enabled features = plan features ± per-tenant overrides | P0 |
| PLT-12 | Every API route of a flag-controlled module shall refuse calls when the feature is disabled for the tenant; UI hiding alone is not enforcement | P0 |
| PLT-13 | System shall expose the tenant's effective configuration (edition, enabled features, terminology, branding) to web and mobile clients at sign-in | P0 |
| PLT-14 | Platform staff access to tenant data (support / impersonation) shall require a stated reason, be time-limited, and be written to an immutable audit log visible to the tenant admin (`SEC-03`) | P0 |

### 4.10 Industry editions (M22 — Release 2, `Q24`)

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| EDN-01 | Each tenant shall have exactly one edition: `FACTORY`, `HOSPITAL`, `EDUCATION`, `OFFICE` proposed for launch (final set `Q30`); more editions shall be addable without code changes to the engines | P0 |
| EDN-02 | Each edition shall supply a terminology dictionary (e.g. Employee → Staff / Teacher; Branch → Plant / Ward / Campus; Shift → Duty); web and mobile shall render user-facing labels from it, not hardcoded words | P0 |
| EDN-03 | Each edition shall define default navigation, home dashboard widgets, and default enabled modules | P0 |
| EDN-04 | Each edition should supply default policy and shift templates applied at tenant creation (e.g. hospital 24/36-hour duty, factory overnight + OT) | P1 |
| EDN-05 | Editions shall not change attendance, leave, or payroll engine behaviour; any rule difference shall come from policies (M06) | P0 |
| EDN-06 | Changing a live tenant's edition shall be a platform-admin action, audited, and shall not alter historical attendance, leave, or payroll records | P0 |

### 4.11 Mobile app (M19 — Release 3, `Q29`)

| ID | Requirement | Priority |
| :--- | :--- | :--- |
| MOB-01 | System shall provide a React Native app for Android and iOS using the same API and tenant configuration (PLT-13) as the web app | P0 |
| MOB-02 | App shall provide ESS: today, attendance calendar with explanation, leave apply/balance, regularization, approvals for managers | P0 |
| MOB-03 | App shall match on the device and submit one punch with geo and the match outcome. The punch shall not carry the face image or the template (`Q28`, `BR-BIO-02`) | P0 |
| MOB-04 | App shall enforce branch geofences for mobile punches and flag mock-location / rooted-device signals (`CAP-06`) | P0 |
| MOB-05 | App shall queue punches offline with the device timestamp and upload them idempotently when online | P0 |
| MOB-06 | System shall send push notifications for approvals, missed punches, and roster changes | P1 |
| MOB-07 | Mobile punches shall enter through `adapter.mobile_geo` like any other source; the app shall contain no attendance math | P0 |

---

## 5. Non-functional requirements

| ID | Requirement |
| :--- | :--- |
| NFR-01 | Ingest path should sustain ≥10k punches/min with p95 <200ms accept latency (enqueue) |
| NFR-02 | Recalculation of one employee-day should be idempotent |
| NFR-03 | Zero cross-tenant leakage in automated RLS tests |
| NFR-04 | Infrastructure cost target ≤ ₹80 / active employee / month |
| NFR-05 | Edge Agent shall survive network outages without punch loss (buffer + retry) |
| NFR-06 | Punch ingest shall accept and store the punch, then recalculate attendance in a background job, so ingest latency does not depend on attendance recalculation (`ADR-11`, Release 2) |

---

## 6. Acceptance criteria (Release 1 core; payroll item applies from Release 4)

1. Two tenants cannot read each other’s punches under RLS fail-closed tests.  
2. Identical punch sets + policies → identical attendance & payroll outputs.  
3. Every finalized attendance day has a persisted explanation trace.  
4. Statutory fixtures pass exact-paisa assertions.  
5. Adapter SPI allows adding a mock vendor without changing attendance processor code.

---

## 7. Traceability

| Area | Detail location |
| :--- | :--- |
| Product strategy & pricing | `CONTEXT.md` §§1,5,9 |
| Business math | `docs/requirements/BUSINESS_RULES.md` |
| Decision status | `docs/requirements/OPEN_QUESTIONS.md` |
| ADRs | `docs/decisions/DECISION_REGISTER.md` |
