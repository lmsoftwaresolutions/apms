# APMS Rebuild

**Automated Payroll & Attendance Management System** — India-first, multi-tenant **workforce platform**: complex shifts, vendor-agnostic punch capture (biometric, on-device face match with geo, RFID, CCTV adapters), deterministic attendance, leave ledgers, statutory payroll, and later full HRMS. Each customer sees it in its own industry's language (Factory, Hospital, Education, Office editions), managed from a platform admin console.

## Start here

| Document | Purpose |
| :--- | :--- |
| [`CONTEXT.md`](CONTEXT.md) | **Single source of truth** — vision, competitors, WTP, compliance, roadmap |
| [`docs/market/MARKET_RESEARCH.md`](docs/market/MARKET_RESEARCH.md) | Global software + hardware market research (evidence) |
| [`docs/product/SRS.md`](docs/product/SRS.md) | Software requirements (shall / should) |
| [`docs/database/schema.dbml`](docs/database/schema.dbml) | Database schema (DBML) |
| [`docs/requirements/BUSINESS_RULES.md`](docs/requirements/BUSINESS_RULES.md) | Attendance & payroll formulas |
| [`docs/SANITATION_AUDIT.md`](docs/SANITATION_AUDIT.md) | What was removed and why |
| [`AGENTS.md`](AGENTS.md) | Rules for coding agents |
| [`docs/engineering/DEVELOPMENT_PLAN.md`](docs/engineering/DEVELOPMENT_PLAN.md) | Roadmap: R1 attendance core (built) → R2 platform foundation (in progress) → R3 payroll → R4 mobile → R5–R8 |

## Architecture (summary)

```text
Device Adapters → Raw Ingestion → Attendance Processor
                                      ├→ Payroll Processor
                                      └→ Analytics Processor
```

CCTV is a **separate connector + frame-extraction adapter**; it does not live inside the attendance engine.

## Status

Release 1 (attendance core) is built: IAM, org, employees, shifts, roster, punch ingest, attendance engine, regularization, leave, OT hours, muster, and ESS web. Release 2 (platform console, plans, feature flags, industry editions, job queue) is next. See `CONTEXT.md` §11.

Permissions are keys such as `org.branch.read`. A role is a bundle of those keys. Every tenant table has row-level security. The signed-in request sets `app.current_tenant_id`.

```bash
docker compose up --build
cd frontend && npm install && npm run dev
```

Compose also starts Redis and one Celery worker with beat. That worker runs the shift-cutoff rollup every 15 minutes. Punch ingest still calculates the day inside the request. Run only one beat process.

Sign in as `admin@northmill.example` / `ChangeMe-Admin-1` (all keys) or `supervisor@northmill.example` / `ChangeMe-Supervisor-1` (can read and update branches, cannot delete them or edit roles). `admin@southmill.example` uses the same admin password and cannot see North Mill.

`DATABASE_URL_MIGRATE` must be a PostgreSQL superuser. The API connects as `apms_app`, which cannot bypass row-level security.
