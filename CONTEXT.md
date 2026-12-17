# APMS — Master Context (Single Source of Truth)

> **Status:** Authoritative | **Phase:** Release 1 (Attendance Core) largely built → Release 2 phase 2.1 (job queue) in progress | **Market:** India-first  
> **Last direction review:** 2026-11-29 (PO decisions `Q24`–`Q27` and `Q29`; `Q28` is the Android face terminal)  
> **Precedence:** `CONTEXT.md` > `docs/product/SRS.md` > `docs/requirements/BUSINESS_RULES.md` > `docs/GLOSSARY.md` > other docs  
> **Glossary:** [`docs/GLOSSARY.md`](docs/GLOSSARY.md) — Master domain & codebase terminology index  
> **Market evidence:** `docs/market/MARKET_RESEARCH.md` (secondary web research, 2026-11-18)  
> **Rule:** Do not duplicate truths elsewhere. Link here. Mark OPEN / RECOMMENDED / CONFIRMED.

---

## 1. Product definition

**APMS** (Automated Payroll & Attendance Management System) is an India-first, multi-tenant B2B SaaS **workforce platform**:

- **One core** — people, attendance, leave, payroll, and later full HRMS (`Q25`).
- **Seen in each customer's own industry language** — a hospital sees wards, duties, doctors and nurses; a school sees teachers, classes and student attendance; a factory sees plants, lines, contract labour and OT (`Q24`).
- **Every capture method feeds one explainable attendance engine** — biometric devices, mobile selfie, GPS, CCTV, files.
- **A platform admin console** decides each tenant's industry edition, plan, and features (`Q26`).

**Not** an industry ERP: no patient records, OPD or billing for hospitals; no fees, exams or admissions for schools (`Q24`). **Not** a white-collar-only HRMS clone — shift, field and blue-collar workforces come first. **Not** a desktop utility tied to one biometric brand.

### Core value

| Pillar | Promise |
| :--- | :--- |
| Capture | Phone (selfie/face/fingerprint + geo), biometric terminal (face/finger/RFID), kiosk, CCTV walk-through, file import — via **adapters**, not hardcoded SDKs in the attendance engine |
| Compute | Deterministic attendance with immutable explanation traces |
| Pay | Separate payroll processor; India EPF/ESI/PT/TDS; exact-paisa accuracy |
| Fit | **Industry editions** — each tenant sees its industry's terms, menus, dashboards, and default policies on the same core |
| Control | **Platform admin console** — tenants, plans, feature flags, editions, lifecycle, audited support access |
| Trust | RLS multi-tenancy, DPDP notice/consent ledger, on-device templates, **mandatory** non-biometric alternate path |

### Industry editions (`Q24`, CONFIRMED)

An **edition** changes words, menus, home dashboard, default policies, and which modules are switched on. It never forks the attendance, leave, or payroll engines. The **launch set for R2 is OPEN (`Q30`, PO to decide)**; the four below are the proposal. Edition changes after go-live are platform-admin only, audited, and never alter history (`Q31`, CONFIRMED).

| Edition | Priority | What the tenant sees | Status |
| :--- | :--- | :--- | :--- |
| **Factory** (manufacturing / plants) | P0 | Plants, lines, contract labour, overnight shifts, OT, muster | Release 1 default; edition config in Release 2 |
| **Hospital** (healthcare) | P0 | Wards/units, duty rosters, 24/36-hour duties, doctors/nurses/staff | Release 2 (terms + menus); duty depth already in engine (`Q5`) |
| **Education** (school / coaching) | P1 | Teachers, classes, timetable; **student attendance** as a separate module (students are not employees; guardian consent `PRV-03`) | Release 2 (terms + menus); student module Release 7 (RECOMMENDED) |
| **Office** (IT / corporate / hybrid) | P1 | Teams, WFH quota, flexi hours, field sales staff | Release 2 |
| Retail / hospitality | P2 | Stores, split shifts, multi-branch | Later edition (RECOMMENDED) |
| Security / facility | P2 | Sites, guards, open shifts | Later edition (RECOMMENDED) |

---

## 2. Processor architecture (non-negotiable separation)

Processors are **independently deployable workers** sharing contracts/events. Adapters never contain attendance math; processors never speak device SDKs.

```text
[Devices / Mobile / CCTV / Files]
        │
        ▼
┌───────────────────┐
│  DEVICE ADAPTERS  │  SPI: normalize → CanonicalPunchEvent
│  (per vendor/mode)│  ZKTeco ADMS | eSSL | eTimeOffice | Mobile Geo |
│                   │  RFID | Kiosk | CCTV Frame | CSV/XLSX
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  RAW INGESTION    │  append-only raw_envelope → punch_event
└─────────┬─────────┘
          ▼
┌───────────────────┐
│  ATTENDANCE PROC  │  pairing, N65 gaps, rollup, anomalies, traces
└─────────┬─────────┘
          ├──────────────────────┐
          ▼                      ▼
┌───────────────────┐   ┌───────────────────┐
│  PAYROLL PROC     │   │  ANALYTICS PROC   │
│  10-step wizard   │   │  muster, OT cost, │
│  statutory, PDF   │   │  presenteeism,    │
└───────────────────┘   │  compliance KPIs  │
                        └───────────────────┘
```

### CCTV module (separate)

| Stage | Responsibility |
| :--- | :--- |
| Connector | Branch/vendor camera stream or NVR (ONVIF/RTSP/vendor SDK) — **adapter only** |
| Frame extract | Detect person passage; extract single frames + timestamps |
| Match | Edge/local face match → employee_id (templates stay on edge; cloud gets event only) |
| Emit | Canonical punch (`source=CCTV`, `in|out|passage`) into raw ingestion |

**CONFIRMED invariant (BR-BIO-01):** Raw biometric templates never stored in cloud. Cloud stores punch events + consent/notice metadata only.

### Platform layer (M01, M02, M22 — `Q26`, CONFIRMED)

```text
Platform Admin Console (platform staff only, separate sign-in)
   │  create / suspend tenants · pick edition · assign plan · override flags · audited support access
   ▼
Tenant configuration = Edition + Plan + Feature-flag overrides
   │  served to web and mobile at sign-in
   ▼
Tenant app shows only enabled modules, with the edition's words, menus and dashboard
```

| Dial | Answers | Set by |
| :--- | :--- | :--- |
| **Edition** | How does the app look and which defaults apply? | Platform admin (at onboarding; change is audited) |
| **Plan** (pack) | Which module bundle has the tenant paid for? (§6.3) | Platform admin |
| **Feature flag** | Per-tenant override on top of the plan (trial, early access, kill switch) | Platform admin |

Rules: the **backend enforces** flags (a disabled module's API refuses the call); the UI only hides. Platform staff are not tenant users and never hold tenant roles. Every cross-tenant action by platform staff is audited (`SEC-03`).

---

## 3. Architectural invariants (CONFIRMED)

1. PostgreSQL **RLS** on every tenant table; `app.current_tenant_id` always set.  
2. **Immutable** `raw_envelope` / `punch_event` (append-only).  
3. **Attendance ≠ Payroll** — payroll consumes finalized attendance; never mutates punches.  
4. **Explanation traces** — immutable JSON for every daily attendance & pay run.  
5. **Double-entry leave** — balances derived from `leave_transactions`.  
6. **N65** — mid-session gaps excluded from worked hours & OT.  
7. **Statutory params** — EPF/ESI/PT ceilings + OT rates in versioned DB tables, never hardcoded.  
8. **Idempotent jobs** — idempotency keys + safe retries.  
9. **Dated shift instances** — roster expands to immutable daily instances; ad-hoc = N67.  
10. **Infra cost ceiling** — hosting ≤ **₹80 / active employee / month**.

Stack (CONFIRMED): Python 3.12+ FastAPI · PostgreSQL 16+ · Redis · Celery/ARQ · React TS Vite web (React 19 as built) · **React Native mobile (`Q29`)** · Edge Agent (Python/Rust) · Docker Compose → K8s.

Stack additions (RECOMMENDED, ADRs PROPOSED): Expo for the React Native app (`ADR-34`) · S3-compatible object storage for documents and CCTV evidence (`ADR-35`) · PostGIS when live tracking arrives (Release 5). Branch geofence is already in the current release.

As built today: FastAPI, PostgreSQL RLS, React web, Edge buffer, and Celery on Redis. The shift-cutoff beat runs every 15 minutes. Punch ingest stores the punch, then a worker evaluates the day. `POST /api/v1/attendance/recalculate-range` returns before that work runs. Exports are still computed in the request (`ADR-11`, remainder of Release 2 phase 2.1).

Style: **Modular monolith** (ADR-01); scale by splitting workers (ingest / attendance / payroll / analytics), not premature microservices.

---

## 4. Module catalog (canonical IDs M01–M23)

> **Canonical numbering = M01–M23** (M22–M23 added 2026-11-29; existing IDs never renumbered). Older M1–M9 labels in archived drafts are obsolete.  
> Tier labels (P0–P3) group modules by importance. **Build order is the release plan in §11.**

### Control layers (always)

| Layer | Module | Answers |
| :--- | :--- | :--- |
| Edition | M22 | What does this tenant's app look like, in which industry's words? |
| Flags | M02 | Is capability enabled for tenant (plan + overrides)? |
| Policies | M06 | How does it behave? Org→Branch→Dept→Employee |
| Permissions | M03 | Who may act? |

### P0 — Foundation & engines

| ID | Module | Must ship |
| :--- | :--- | :--- |
| M01 | Platform Admin Console & Tenants | Platform console UI (separate sign-in), provision, lifecycle (trial → active → suspended → closed), MAU billing, audited support access, India residency |
| M02 | Plans & Feature Flags | Plan → module bundle; per-tenant overrides; trial / canary / kill switch; enforced in API |
| M22 | Industry Editions | Edition per tenant (Factory, Hospital, Education, Office; more later); terminology dictionary, navigation, home dashboard, default policy templates |
| M03 | RBAC / IAM | Dynamic tenant-defined roles & permissions vocabulary, multi-role union, MFA, JWT; SSO deferred Phase 4+ |
| M04 | Employee Master | PII envelope encryption, docs vault |
| M05 | Organization | Legal entity→branch→dept; geofence registry; FY |
| M06 | Policy Engine | Effective-dated rules + audit |
| M07 | Shifts | Fixed, flexi, overnight, multi-session, continuous duty, shift pools |
| M08 | Roster | Patterns → dated instances; N67 overrides; N66d cancel |
| M09 | Raw Punch / Adapters | Multi-source ingest, debounce, clock-drift, OOO reprocess |
| M10 | Attendance Engine | Pairing, rollup N66a–d, Q4 lone punch, traces |

### P1 — Business ops

| ID | Module | Must ship |
| :--- | :--- | :--- |
| M11 | Leave & Holidays | Double-entry, sandwich, session half-day |
| M12 | OT & Comp-Off | N20 approval-gated OT; **default 2.0× under OSH Code**; state caps versioned |
| M13 | Allowances | Config ≠ calc; night/on-call/session pay |
| M14 | Payroll | 10-step wizard; EPF/ESI/PT/LWF/TDS; bank/Tally; lock+arrears; employee khata for advances, loans, and settled amounts (`PAY-08`) |
| M15 | ESS | Calendar, regularization, leave, payslips |
| M16 | Device Telemetry | Adapter health, Edge Agent, kiosk |
| M17 | Analytics | Muster / OT registers (5-year retain), dashboards |
| M18 | Workflows | Multi-tier approve, SLA escalate, WhatsApp/SMS/email |

### P2 — Field & mobile

| ID | Module | Notes |
| :--- | :--- | :--- |
| M19 | Mobile App & Selfie Punch | React Native app (`Q29`): ESS, selfie punch with liveness, geofence, mock-GPS detect, offline queue, push notifications |
| M20 | Field Tracking | L1 punch GPS → L4 duty-hours live track (flagged, consented); live map for sales/field teams |
| M21 | Lifecycle Automation | Probation→confirm; contract renewals |
| M23 | Student Attendance (Education edition) | Students, classes, timetable sessions, guardian notifications; students are **not** employees (no leave ledger, no payroll); minor/guardian consent `PRV-03` |

### P3 — Full HRMS (Release 8, after payroll — `Q25`)

H01–H10 (ATS, PMS, LMS, Expense, Assets, Engagement, POSH, Visitor, Alumni, Psychometrics). Part of the long-term goal; built after payroll ships, and never at the cost of attendance or payroll correctness.

---

## 5. Competitor matrices (research-backed)

Detail + sources: `docs/market/MARKET_RESEARCH.md`.

### 5.1 India software matrix (must-beat / must-integrate)

| Competitor | Strength | Weakness vs APMS | Price signal |
| :--- | :--- | :--- | :--- |
| greytHR | Brand + payroll depth | Attendance gated to Growth; GPS live upsold | ₹2.5k–4.5k/50 |
| HROne | Att+pay in Basic; WhatsApp | Less industrial overnight depth | ₹4.95k/50 |
| Keka | Mid-market UX | 100-seat floors; overnight gaps admitted historically | Quote / 100-slab |
| factoHR | Free≤20; AI face | Geo gated Premium | ₹5k/50 Core |
| Ankastra / VelHR / OTOMATE / Navlakha | Cheap att→pay; multi-OEM | Thin explainability / enterprise RLS story | **₹15–45 PEPM** floor |
| pagar karo / ZFour / Timelabs | Transparent PEPM; field | Less multi-session math branding | ₹31–90 PEPM |
| Truein / Jibble | Face kiosk / global att | No full India statutory | Att-only |
| Darwinbox / Workday+local pay | Enterprise | Overkill + dual vendor for India pay | Quote |

**APMS wedge:** Multi-OEM adapters + N65/N66 explainable attendance + India payroll **in Workforce** (not upsold away) + Edge offline + RLS tenancy.

### 5.2 Global software matrix (learn / later localize)

| Region | Exemplars | Modalities to copy | Price band |
| :--- | :--- | :--- | :--- |
| Japan | KING OF TIME, Jobcan, Touch On Time, oziTime, Xronos | IC + finger-vein + iPad face + liveness + GPS | ¥200–300/user |
| Korea | Suprema stack + AC suites | Face/fingerprint + mobile; on-device; AI VMS | Hardware+SaaS |
| China | DingTalk, Feishu, Hikvision T&A | Face/GPS/Wi-Fi; FR Measures compliance | Suite-bundled |
| SG/MY | StaffAny, Swingvy, brioHR, QuickHR | Face/QR/Wi-Fi/geo + roster | RM3–10+ / S$5+ |
| GCC | Bayzat | Face+liveness + WPS payroll | Quote |
| US/EU | UKG, ADP, Paycom, BambooHR, Factorial, Personio | Clocks + geo + kiosk; quote-heavy | $8–25+ PEPM / quote |

### 5.3 Hardware OEM matrix (adapter priority)

| Priority | OEM | Protocol | India street ₹ (ex-GST) | Adapter |
| :--- | :--- | :--- | :--- | :--- |
| P0 | eSSL | ADMS / eTime / SDK | ~8–21k | `edge_poll` / push |
| P0 | ZKTeco | ADMS / TCP / ZKBio | ~7.5–28k | `zkteco_adms` |
| P0 | File/CSV | Any OEM export | — | `file_bulk` |
| P1 | Matrix COSEC | HTTP push / CENTRA | ~18–70k | `matrix_cosec` |
| P1 | Hikvision MinMoe | ISAPI | ~10–16k | `hikvision_isapi` |
| P1 | Realtime / BioMax | Push / export | ~4–21k | `edge_poll` / file |
| P2 | Suprema | BioStar 2 REST | ~30–80k | `suprema_biostar` |
| P2 | CCTV overlay | RTSP/ONVIF edge | Cameras already owned | `cctv_frame` |
| P3 | Vein/iris (Hitachi/NEC class) | Vendor SDK | Premium | `generic_biometrics` |

**Hardware policy (CONFIRMED):** Software-agnostic; never lock to one OEM; partner AMC optional; tablet kiosk is first-class.

---

## 6. India vertical WTP & pricing strategy

### 6.1 Observed market floors (2026)

| Band | PEPM / base | Who lives here |
| :--- | :--- | :--- |
| Ultra-low att+pay | ₹15–45 PEPM | OTOMATE, Navlakha, pagar Attendance/Payroll |
| SMB suite base | ₹2.5k–6k / 50 seats | greytHR, VelHR, Ankastra, factoHR |
| Mid HCM | ₹5k–10k / 50 + ₹85–130 extra | HROne, Pocket Pro, Timelabs |
| Field / Pro | ₹79–150 PEPM | pagar Pro, AttendancePay Pro, suite add-ons |

**No primary WTP survey exists** (OPEN). Vertical WTP below is **inferred** from vendors that win that segment + feature density.

### 6.2 Vertical willingness-to-pay (RECOMMENDED planning bands)

| Vertical | Priority | Inferred WTP | Buy trigger | APMS pack |
| :--- | :--- | :--- | :--- | :--- |
| Manufacturing MSME | P0 | **₹35–70 PEPM** | Night/OT/contract muster without Excel | Workforce (discount to ₹59 if ≤100 MAU Y1) |
| Multi-plant factory | P0 | **₹70–110 PEPM** | Multi-OEM + Edge offline + arrears | Workforce → Command |
| Healthcare | P0 | **₹60–100 PEPM** | Duty attribution + hygiene face | Workforce + duty engine |
| Retail / hospitality | P1 | **₹40–75 PEPM** | Split shifts + multi-branch geo | Capture → Workforce |
| Security / FM | P1 | **₹70–120 PEPM** | Multi-site open shifts + L2/L3 field | Command |
| Education | P2 | **₹25–50 student; ₹50–80 staff** | Session faculty + guardian | Education discount |
| IT / hybrid | P2 | **₹40–70 PEPM** | WFH quota + payroll | Capture + payroll add-on |

### 6.3 APMS packs (RECOMMENDED — revise after interviews)

| Pack | Guide price (ex-GST) | Position vs market | Includes |
| :--- | :--- | :--- | :--- |
| **Capture** | **₹39 PEPM** · min 25 · or ₹1,799/mo ≤40 | Above OTOMATE floor; below greytHR Growth | M01–M11 basic, M15–M18 L1, 2 OEM adapters, muster |
| **Workforce** | **₹69 PEPM** · min 50 · or ₹3,499/mo ≤50 | In MSME WTP; undercuts HROne Basic PEPM math for complex shifts | Capture + full leave/OT/allowance + **India payroll** + advanced roster + mobile L1–L2 |
| **Command** | **₹109 PEPM** · min 100 | Field/security Pro band | Workforce + L3/L4 + CCTV adapter pack + SSO + dedicated cell option |
| **Education** | Workforce − ₹20 student MAU | Volume play | Student/guardian roles |

Packs are the **plans** a platform admin assigns per tenant (M02); editions (§1) are independent of packs — a hospital can be on Capture or Workforce.

**Upsells:** Extra adapter ₹399/mo · WhatsApp ₹12 PEPM · GPS L3 ₹20 PEPM · CCTV per camera/site.  
**Infra ceiling remains ₹80 / active employee / month** — Command margin must absorb dedicated cells carefully.

**CONFIRMED commercial rules:** Honest Capture (no fake free payroll); Workforce includes complex attendance+statutory pay; hardware optional.

---

## 7. Punch sources & adapter roadmap

| Source | Adapter | Priority | Pack |
| :--- | :--- | :--- | :--- |
| ZKTeco ADMS push | `adapter.zkteco_adms` | P0 | Capture |
| eTimeOffice / HTTP push | `adapter.etimeoffice` | P0 | Capture |
| eSSL / generic via Edge | `adapter.edge_poll` | P0 | Capture |
| CSV/XLSX import | `adapter.file_bulk` | P0 | Capture |
| Matrix COSEC | `adapter.matrix_cosec` | P1 | Workforce |
| Hikvision ISAPI | `adapter.hikvision_isapi` | P1 | Workforce |
| Android face terminal + geo | `adapter.android_face_geo` | P0 | Capture |
| Mobile geo self-punch | `adapter.mobile_geo` | P1 | Workforce |
| Shared tablet kiosk | `adapter.kiosk` | P1 | Workforce |
| RFID / card | `adapter.rfid` | P1 | Workforce |
| Suprema BioStar 2 | `adapter.suprema_biostar` | P2 | Command |
| CCTV frame extract | `adapter.cctv_frame` | P2 | Command |
| Vein / iris | `adapter.generic_biometrics` | P3 | Command+ |

**Canonical punch event (minimum):**  
`tenant_id, employee_ref, event_at_utc, direction?, source, device_id, site_id, geo?, evidence_ref?, adapter_id, payload_hash`

---

## 8. Legal & biometric compliance (product rules)

> **Counsel required** before locking privacy copy. Status tags below are product engineering defaults.

### 8.1 India — data protection

| Topic | Research reading | APMS rule | Status |
| :--- | :--- | :--- | :--- |
| DPDP Act 2023 | Biometrics = personal data; **no SPDI-style sensitive tier** in DPDP; employment may rely on s.7(i); notice + security still mandatory | Issue clear notice (purpose, retention, rights); purpose-limit to attendance/access | RECOMMENDED |
| SPDI Rules 2011 (until DPDP commencement ~May 2027) | Written consent for biometrics still referenced by advisors | Maintain **explicit biometric consent ledger** + easy withdraw | CONFIRMED (transition) |
| Proportionality / alternate path | Best practice; China/Korea require non-bio alternative | **Mandatory** RFID/PIN/card/app path per site; no sole-biometric coercion | CONFIRMED |
| Template storage | Stronger “reasonable security” expected for biometrics | On-device / edge templates only; encrypt; delete on exit; never Aadhaar as punch key | CONFIRMED |
| CCTV attendance | Footage + face match = personal data; retention limits | Edge match; cloud gets events; short evidence retention; policy flag before payroll-authoritative CCTV | CONFIRMED |
| India residency | Market expectation / procurement | Default India primary + backups | CONFIRMED |

### 8.2 India — labour / payroll compliance

| Topic | Research reading | APMS rule | Status |
| :--- | :--- | :--- | :--- |
| OSH Code 2020 | In force **21 Nov 2025**; OT wages ≥ **twice** ordinary (s.27); worker consent for OT | Default OT multiplier **2.0×**; N20 approval = consent evidence; versioned state caps | RECOMMENDED |
| Registers | Electronic muster / wage / OT registers; labour handbook cites **5 years**; catalog `NFR-02` cites **8 fiscal years** for attendance/payroll ledgers | Retain ledgers **8 fiscal years** (longer of the two); biometric templates deleted on exit | RECOMMENDED |
| EPF/ESI/PT/TDS | Unchanged need for challan/ECR artifacts | Parameterized statutory tables; exact-paisa tests | CONFIRMED |
| Old Factories Act OT lore | Do not hardcode pre-Code quarterly caps blindly | State rule packs; OPEN until counsel | OPEN |

### 8.3 Global biometric patterns → design defaults

| Region | Practice | APMS implication |
| :--- | :--- | :--- |
| **Japan** | Vein/IC/face; APPI identifier codes; objective time records | Events-only cloud; IC alternate; vein adapter P3 |
| **China** | Face common; 2025 FR Measures: consent + non-face alternative | Same SPI; no sole-face |
| **Korea** | PIPA sensitive biometric; separate consent; on-device | Consent ledger + edge |
| **Singapore** | PDPC; employment exception possible; consent recommended | Consent UX + retention |
| **India** | DPDP notice + transition consent; OSH OT 2× | §§8.1–8.2 |

**Futuristic defaults:** multimodal (face **or** finger **or** card **or** geo+selfie); mobile liveness; CCTV as soft attendance unless tenant policy marks authoritative.

---

## 9. Confirmed domain decisions (index)

| ID | Decision | Status |
| :--- | :--- | :--- |
| Q1 | Shared DB + RLS | CONFIRMED |
| Q2 | Append-only raw envelope | CONFIRMED |
| Q3 | 4-tier policy hierarchy | CONFIRMED |
| Q4 | Lone punch → `NEEDS_REVIEW` | CONFIRMED |
| Q5 | Continuous multi-day duty attribution | RECOMMENDED |
| Q6 | WFH auto-approve within quota | CONFIRMED |
| Q7 | 10-step pay wizard | CONFIRMED |
| Q8 | Native protocols: ADMS, eTimeOffice, Edge, file (+ Matrix/Hik P1) | CONFIRMED |
| Q28 | Android face terminal and source adapters are in MVP 1 | CONFIRMED |
| Q9 | Double-entry leave | CONFIRMED |
| N65 / N66a–d / N67 / N20 | Gap, rollup, leave map, cancel-paid, dual-path, OT gate | CONFIRMED |
| N18 | Pay cut-off vs calendar | RECOMMENDED |
| Q24 | Industry editions = workforce product in the industry's language; no industry ERP (patients, fees, exams) | CONFIRMED |
| Q25 | Identity: workforce platform first → full HRMS after payroll | CONFIRMED |
| Q26 | Platform admin console with UI manages tenants, editions, plans, feature flags | CONFIRMED |
| Q27 | Release order: R2 Platform Foundation → R3 Payroll → R4 Mobile App (R5+ order RECOMMENDED). PO revised 2026-12-14: finish payroll before the React Native app. Platform console MFA is not required | CONFIRMED |
| Q29 | Mobile app built in React Native | CONFIRMED |
| Q30 | Launch editions for R2 (proposed Factory, Hospital, Education, Office) | OPEN — PO to decide |
| Q31 | Edition change after go-live: platform admin only, audited, history untouched | CONFIRMED |
| Q32 | Suspended tenant: keep accepting punches, block sign-in, recalc on reactivation | CONFIRMED |
| Q33 | Face match stays on the phone. The punch carries geo and the match outcome, not the face image or template | RECOMMENDED — on-device SDK still open |
| Q34 | Student (minor) data consent and retention | OPEN — counsel |
| Q35 | Live tracking only during duty hours, with consent and visible indicator | CONFIRMED |

Formulas: `docs/requirements/BUSINESS_RULES.md`. ADR index: `docs/decisions/DECISION_REGISTER.md`.

**OPEN (PO / legal / interviews):** Primary vertical WTP survey; DPDP s.7(i) counsel memo; state OT caps under Codes; private-hospital duty lengths; negative leave balance; holiday pay for per-session workers.

---

## 10. Release 1 scope — Attendance Core (factory-first muster)

**Promise:** the paid day, with the reason, from whatever capture method the site already uses.

### In the current release
- eSSL, ZKTeco, and CSV, **plus** CCTV frame punches, face-on-phone, RFID, kiosk, and other device brands through the adapter SPI
- An Android phone used as a face attendance terminal, with geo on the punch. The tenant can turn this source on or off. Enrollment is a photo chosen on that phone or a live capture on that phone. Recognition runs on that phone. The cloud receives the punch, not the face image or template
- One ingest adapter per source. An Android face-and-geo punch and a vendor fingerprint, face, or geo terminal both become the same canonical punch before attendance runs
- Branch geofence on the mobile punch. Live GPS and field tracking come later
- Dated shifts: fixed, overnight, split session (unpaid gap), and hospital 24/36-hour duties
- Coaching timetables and student attendance
- Paid-day result with a stored explanation; single punch stays in review
- Missed-punch correction that recalculates the day and keeps the raw punch
- Leave ledger, sandwich rule, and comp-off bank; weekly off and holiday are calendar flags on the day
- Site muster export (status, hours, overtime hours, reason). No salary math

### In Release 1
| Item | State (2026-11-29) |
| :--- | :--- |
| Tenant IAM, permission-keyed roles (`ADR-31`), branches, departments, designations | Built |
| Employee master with encrypted PII vault, probation lifecycle | Built |
| Dated shifts: fixed, overnight, split session (unpaid gap), continuous 24/36-hour duties (`Q5` start-date credit) | Built |
| Roster patterns, dated instances, N67 same-day changes. A new or edited row stays a draft until publish; only a published row is visible in ESS and used by attendance | Built |
| Capture: ZKTeco ADMS, eTimeOffice, CSV through the adapter SPI | Built |
| Optional site program for a TCP 4370 terminal that cannot reach the internet: local queue, upload when the link returns (`Q19`, `CAP-02`) | Built, including a systemd unit that reads the token from an env file. A trial on a physical terminal is still open |
| Paid-day result with stored explanation; single punch stays in review; cutoff rollup | Built |
| Missed-punch correction / regularization that recalculates the day and keeps the raw punch | Built |
| Leave ledger, sandwich rule, comp-off bank; weekly off and holiday as calendar flags | Built |
| Overtime hours approval (N20), work modes, pending actions | Built |
| Employee-linked policy: the shift sets half-day and present; grace lowers the present bar only for lateness or an early exit it actually covered; a deleted policy stays stored and audited and does not decide the day | Built (#87, revised 2026-12-17) |
| Site muster export (status, hours, overtime hours, reason). No salary math | Built |
| Biometric consent ledger + alternate punch path | Built |
| ESS web portal | Built |
| Supervisor live board: who is in, late, or missing, plus a queue of three consecutive scheduled absences. Device fleet: last seen, online within 15 minutes, clock drift over five minutes | Built |

### Not in Release 1
- Platform admin console, plans, flags, editions → Release 2. Platform sign-in does not require MFA
- Payroll, PF/ESI/PT/TDS, payslips on the web, bank files, employee khata → Release 3. The API stays usable by a later phone client
- React Native employee app → Release 4, after payroll. Branch geofence and the Android face terminal stay in the current release (`Q28`)
- Live tracking → Release 5 · CCTV → Release 6 · student attendance, RFID, kiosk, more OEMs → Release 7 · HRMS → Release 8
- Multi-entity, SSO, WhatsApp, analytics beyond the muster, AI rostering → Later

## 11. Release plan (roadmap)

Order of R2 → R3 Payroll → R4 Mobile App is **CONFIRMED** (`Q27`, revised by the PO on 2026-12-14). Build the web and its APIs so the phone app can use them; do not start that app until payroll is done. Platform console MFA is not required. Order from R5 onward is **RECOMMENDED** — revisit after R4.

| Release | Name | Scope | Outcome | Status |
| :--- | :--- | :--- | :--- | :--- |
| **R1** | Attendance Core | §10 | Explainable paid day on the customer's own devices | Built. A physical terminal trial is still open |
| **R2** | Platform Foundation | M01 platform admin console + tenant lifecycle (MFA not required) · M02 plans & feature flags · M22 editions (Factory, Hospital, Education, Office) · Redis job queue (`ADR-11`) · object storage (`ADR-35`) · shared TypeScript API client for web now and mobile in R4 · R1 leftovers (live board, heartbeat) | Onboard a hospital, school, factory or office tenant from the console and each sees its own app | **In progress** (phase 2.1) |
| **R3** | Payroll | M12 OT pay, M13 allowances, M14 payroll wizard, EPF/ESI/PT/LWF/TDS, payslips on the web, bank/Tally export, employee khata for advances, loans, and settled amounts (`PAY-08`). Phone payslips wait for R4 | Exact-paisa India payroll | Planned |
| **R4** | Mobile App | M19 React Native app (`Q29`): ESS, payslips, an on-device match that submits one punch with geo and the match outcome, offline queue, push. The punch does not carry the face image or template. Branch geofence already gates the current mobile punch | Employees self-serve from their phone | Planned, after R3 |
| **R5** | Field & Live Tracking | M20 L1–L4 tracking for sales/field staff during duty hours, live map, visit logs; PostGIS | Managers see where field staff are, with consent | RECOMMENDED |
| **R6** | CCTV Attendance | Edge CCTV service (RTSP/ONVIF, local face match) → `adapter.cctv_frame` | Office/plant cameras mark attendance; cloud gets events only | RECOMMENDED |
| **R7** | Industry Depth | M23 student attendance + timetables, hospital duty packs, retail/security editions, RFID, kiosk, Matrix/Hikvision adapters | Editions feel native, not just relabelled | RECOMMENDED |
| **R8** | Full HRMS | H01–H10, M18 workflows depth, M21 lifecycle automation | Workforce platform becomes a full HRMS | RECOMMENDED |
| Later | — | SSO/SCIM, WhatsApp, analytics beyond muster, non-India payroll (`Q20`) | Command / enterprise | DEFERRED |

**Release 1 DoD (was "MVP DoD"):** RLS isolation · no punch drops · deterministic recalc · explanation trace every day · alternate punch path enabled · biometric consent/notice logged. **Release 3 adds:** paisa-exact statutory vectors.

**Every release DoD also requires:** feature behind its M02 flag · edition labels used (no hardcoded industry words) · works for all four launch editions · docs in §13 updated in the same PR.

---

## 12. Stable requirement IDs (from PR #1 catalog — do not renumber)

Normative prose lives in `docs/product/SRS.md`. These discovery IDs stay stable for traces and schema notes. Full narrative catalog was **not** restored (it duplicated SRS).

| Prefix | IDs kept | Meaning |
| :--- | :--- | :--- |
| PLT | 01–07 | RLS tenancy, provisioning, hierarchy, audit, flags, policies |
| IAM | 01–04 | RBAC, JWT, MFA; SSO deferred |
| ORG / EMP | ORG-01–02, EMP-01–04 | Org tree, holidays, master, encrypted bank, pay group, **device user-id map** |
| SHF / ROS | SHF-01–06, ROS-01–06, ROS-10 | Shift types, roster, N67, swaps; ROS-06 open shifts deferred |
| DEV / PCH | DEV-01–04, PCH-01–06 | Device catalog, heartbeat, kiosk, drift, immutable ingest, edge, CSV, OOO |
| ATT | 01–15 | Pairing through read/write decoupling |
| LVE / HOL | leave ledger, sandwich, holidays | See BUSINESS_RULES |
| PAY / STA | 10-step wizard, statutory tables, employee khata `PAY-08` | See BUSINESS_RULES |
| PRV / NFR | PRV-01–03, NFR-01–03 | DPDP, erasure, **minor/guardian consent**, 10k punches/min, 8-year ledger retention, ₹80 infra cap |
| PLT (new) | PLT-08–PLT-14 | Platform admin console, tenant lifecycle, plans, feature flags, support access (added 2026-11-29) |
| EDN | EDN-01–EDN-06 | Industry editions: edition per tenant, terminology, navigation, dashboards, default templates (added 2026-11-29) |
| MOB | MOB-01–MOB-07 | React Native mobile app: ESS, selfie punch, liveness, geofence, offline queue, push (added 2026-11-29) |

Schema (unique, not duplicated in prose): `docs/database/schema.dbml`. Punch sources include `CCTV_FRAME` and `RFID_CARD`.

---

## 13. Documentation map

| File | Role |
| :--- | :--- |
| **`CONTEXT.md`** | Master SSOT (this file) |
| `docs/market/MARKET_RESEARCH.md` | Competitor / hardware / WTP / legal evidence |
| `docs/database/schema.dbml` | Relational schema (unique; from PR #1, punch sources extended) |
| `docs/product/SRS.md` | Normative shall / should |
| `docs/requirements/BUSINESS_RULES.md` | Math & policy formulas |
| `docs/requirements/OPEN_QUESTIONS.md` | Q/N status board |
| `docs/decisions/DECISION_REGISTER.md` | ADR index |
| `docs/engineering/DEVELOPMENT_PLAN.md` | Engineering roadmap: release-by-release build sequence and gates (R1–R8) |
| `docs/engineering/SYSTEM_ARCHITECTURE.md` | Context, containers, processors |
| `docs/engineering/IAM_RBAC.md` | Permission keys and role bundles |
| `docs/engineering/MODULE_BUILD_ORDER.md` | M01–M23 mapped to releases |
| `docs/SANITATION_AUDIT.md` | Drift log |
| `AGENTS.md` / `README.md` | Agent & human entry |
