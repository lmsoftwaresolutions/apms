# MVP 1 continuation sheet

Read this file before any other engineering doc when continuing MVP 1. Product truth stays in [`CONTEXT.md`](../../CONTEXT.md). Do not reload the git history to reconstruct status.

`main` was `cec9c0b` (#84) when Step 5 landed in the working tree. Alembic head is still `026_device_user_map`. Do not edit migrations `001`–`026`.

Do not move punch recalculation onto the queue. Do not open payroll, platform admin (#23), feature flags (#24), or biometric telemetry (#29).

Step 5 check: `backend/tests/test_cutoff_worker.py` (no database). A day that already matches its punches is skipped by `evaluation_is_current` before a second trace is written. A live second run of one tenant still needs Postgres.

## Done

| Step | Shipped | Where |
|---|---|---|
| 1 Capture PRs | Geofence mobile punch, employee login, ESS | #73, #76 |
| 2 Operator screens | Policy, leave and regularization review, overtime review | #78–#81 |
| 3 Face terminal | Tenant switch, `POST /api/v1/ess/face-punch`, no image or template stored. On-phone models stay ML Kit, MobileFaceNet, BiometricPrompt. Q33 is still OPEN. | #82 |
| 3b Config and geofence | Duplicate policy rules refused. Named policy on the day. Map plus department or employee targets. Empty target list means the whole branch. Weekly offs start empty and paid until an admin chooses them. Unpaid holiday or weekly off is `UNPAID_HOLIDAY` / `UNPAID_WEEKLY_OFF` and muster `UH` / `UWO`. | #83 |
| 4 Source adapters | `device_user_map` (RLS, composite employee FK). PIN match wins over employee code on every source. Excel uses the CSV columns via `xlsx_base64`. `GET`/`POST /api/v1/punches/iclock/cdata` accepts ATTLOG and answers `OK`. Caller needs `capture.punch.ingest`. | #84 |
| 5 Cutoff schedule | Celery beat every 15 minutes calls `run_cutoff_all_tenants`. Redis is the broker. Compose service `worker` runs one worker with `--beat`. Manual `POST /api/v1/attendance/rollup/cutoff` stays. Ingest still recalculates inside the request. | working tree |

## Next: Step 6 — MVP 1 gate (#61)

Add mypy, ruff, and Vitest to CI. Confirm tenant isolation, no dropped punches, deterministic recalculation, an explanation on every day, a non-biometric punch path, and recorded biometric consent. Leave #29, #23, #24, and payroll unstarted.

## Leave alone unless asked

- A tenant-wide PIN overrides an employee code of the same text, including CSV, Excel, eTime, and face punches. Deactivated employees are not rechecked on a mapped PIN. Excel number cells drop leading zeros. `/iclock/cdata` is not a raw device login; the terminal still needs an ingest caller. No RLS test covers `device_user_map`.
- Do not build a full Android app. The server contract is the shipped slice.
- Do not hardcode statutory ceilings, OT multipliers, or hour defaults. Inactive linked policy stays `None`. Unlinked days use N66a ratio bands.
- Local Postgres is often down. DB-free tests: `cd backend && .venv/bin/python -m pytest --noconftest …`. Frontend check: `frontend/node_modules/.bin/tsc --noEmit`.
