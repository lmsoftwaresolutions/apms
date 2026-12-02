# ADR-35: S3-Compatible Object Storage

## Status
PROPOSED

## Context & Problem Statement
Coming releases produce files that do not belong in PostgreSQL: payslip PDFs (R4), CCTV evidence frames (R6), HR documents (R8), plus tenant logos and muster exports today. A face punch does not upload the face image (`Q28`). India data residency is CONFIRMED (`ARCH-07`).

## Decision Drivers
- India residency and encryption at rest.
- Different retention per file class (payslips 8 fiscal years; CCTV evidence and documents by their own class).
- Infra cost ceiling ₹80 / active employee / month (`NFR-04`).
- Local development without cloud accounts.

## Considered Options
1. **S3-compatible storage behind a small storage interface** (AWS S3 Mumbai / any S3-compatible India region in production; MinIO in Docker Compose locally).
2. Files as `bytea` in PostgreSQL.
3. Local disk on the API container.

## Decision Outcome
Chosen option: **Option 1**, because it scales cheaply, supports lifecycle rules for retention, and keeps the database small; option 2 bloats backups and partitions, option 3 breaks with more than one API instance.

Shape:
- `app/core/storage.py` interface (`put`, `get_signed_url`, `delete`); object keys always prefixed by `tenant_id`.
- Metadata row per object in a tenant table under RLS (owner, class, retention, hash); clients only receive short-lived signed URLs.
- Retention class per object type; deletion jobs are idempotent (`ADR-11`).

### Positive Consequences
- One mechanism for payslips, CCTV evidence, and documents.

### Negative Consequences / Trade-offs
- New infrastructure component and credentials to manage.
- Signed-URL access must be checked against RLS-protected metadata before issuing.

## Validation & Verification Plan
- Test: tenant A cannot obtain a signed URL for tenant B's object.
- Test: expired retention class objects are deleted exactly once.

## References
- Requirement IDs: `ARCH-07`, `MOB-03`, `PAY-05`, `NFR-04`
- Related ADRs: `ADR-26`, `ADR-34`
