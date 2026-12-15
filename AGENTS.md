# APMS — Agent Development Instructions

## Product
**APMS** is an India-first multi-tenant B2B SaaS **workforce platform**: vendor-agnostic attendance capture, deterministic attendance, double-entry leave, statutory payroll, and later full HRMS. Each tenant sees it through an **industry edition** (Factory, Hospital, Education, Office) and a **platform admin console** controls editions, plans, and feature flags. Roadmap: `CONTEXT.md` §11.

**Master SSOT:** [`CONTEXT.md`](CONTEXT.md)  
**Requirements:** [`docs/product/SRS.md`](docs/product/SRS.md)  
**Formulas:** [`docs/requirements/BUSINESS_RULES.md`](docs/requirements/BUSINESS_RULES.md)  
**Glossary:** [`docs/GLOSSARY.md`](docs/GLOSSARY.md)  
**Decisions:** [`docs/requirements/OPEN_QUESTIONS.md`](docs/requirements/OPEN_QUESTIONS.md) · [`docs/decisions/DECISION_REGISTER.md`](docs/decisions/DECISION_REGISTER.md)

## Stack
Python 3.12+ FastAPI · PostgreSQL 16+ RLS · SQLAlchemy 2 async · Alembic · Redis · Celery (R2) · React 19 TS Vite (web) · React Native / Expo (mobile, R4, after payroll) · S3-compatible storage (R2) · Edge Sync Agent · Docker / K8s

## Invariants (never violate)
1. RLS + `app.current_tenant_id` on every tenant query  
2. Append-only `raw_envelope` / `punch_event`  
3. Attendance processor ≠ Payroll processor; payroll never mutates punches  
4. Immutable JSON explanation traces  
5. Double-entry leave ledger  
6. N65 mid-session gap exclusion  
7. Statutory ceilings from DB tables, not code constants  
8. Idempotent background jobs  
9. Device **adapters** isolated from attendance math  
10. No cloud storage of raw biometric templates  
11. From R2: every module route checks its feature flag as well as its permission key; no hardcoded industry words in UI (use edition terminology)  
12. Editions never change engine math — differences come from policies  

## Progressive disclosure
Load only what the task needs: `CONTEXT.md` first, then `SRS.md`, then `BUSINESS_RULES.md` / module code. For the next MVP 1 feature, read `docs/engineering/MVP1_COMPLETION_PLAN.md` and stop there unless the step names another file. Do not recreate deleted narrative docs.

## Status discipline
Never promote OPEN/RECOMMENDED → CONFIRMED without Product Owner approval. Keep requirement IDs stable once published.

## Git
Conventional commits (`feat`, `fix`, `docs`, `refactor`, `test`). No direct unreviewed pushes to `main`.
