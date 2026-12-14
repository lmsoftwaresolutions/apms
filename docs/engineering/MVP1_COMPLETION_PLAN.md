# MVP 1 continuation sheet

Read this file before any other engineering doc when continuing MVP 1. Product truth stays in [`CONTEXT.md`](../../CONTEXT.md). Do not reload the git history to reconstruct status.

`main` is `4a25d72` (#89). Alembic head is `030_policy_soft_delete`. Do not rewrite migrations `001`–`030`.

Attendance Core is closed except the live board and device heartbeat, which stay in Release 2 phase 2.6. The TCP 4370 upload program is optional and only for a terminal that cannot reach APMS (`python -m edge_agent`). It is not part of the cloud stack. The build underway is Release 2 phase 2.1 in [`DEVELOPMENT_PLAN.md`](DEVELOPMENT_PLAN.md): ingest and `recalculate-range` run on the Celery worker. Exports in that same phase are still open. Do not open payroll, the platform console, feature flags, or editions until phase 2.1 is finished.

## Done

| Step | Shipped | Where |
|---|---|---|
| 1 Capture PRs | Geofence mobile punch, employee login, ESS | #73, #76 |
| 2 Operator screens | Policy, leave and regularization review, overtime review | #78–#81 |
| 3 Face terminal | Tenant switch, `POST /api/v1/ess/face-punch`, no image or template stored. On-phone models stay ML Kit, MobileFaceNet, BiometricPrompt. Q33 is still OPEN. | #82 |
| 3b Config and geofence | Duplicate policy rules refused. Named policy on the day. Map plus department or employee targets. Empty target list means the whole branch. Weekly offs start empty and paid until an admin chooses them. Unpaid holiday or weekly off is `UNPAID_HOLIDAY` / `UNPAID_WEEKLY_OFF` and muster `UH` / `UWO`. | #83 |
| 4 Source adapters | `device_user_map` (RLS, composite employee FK). PIN match wins over employee code on every source. Excel uses the CSV columns via `xlsx_base64`. `GET`/`POST /api/v1/punches/iclock/cdata` accepts ATTLOG and answers `OK`. Caller needs `capture.punch.ingest`. | #84 |
| 5 Cutoff schedule | Celery beat every 15 minutes calls `run_cutoff_all_tenants`. Redis is the broker. Compose service `worker` runs one worker with `--beat`. Manual `POST /api/v1/attendance/rollup/cutoff` stays. | #85 |
| 6 MVP 1 gate | CI runs ruff (`E4`, `E7`, `E9`, `F`, `B`), `mypy --strict app`, and Vitest, then the existing pytest suite. A missing explanation trace returns HTTP 404. The duplicate weekly-off sync function is gone. | #86 |
| 7 Employee policy | The employee keeps `policy_id`. An active policy’s half-day and full-day minutes decide the day. No active policy: present at 100% of scheduled minutes, half day at 50%. Grace does not lower that bar. A deleted policy stays stored, linked, and in the audit, and does not decide new days until activated. | #87 |
| 8 Optional edge upload | Site program for a TCP 4370 terminal that cannot reach APMS. Queue, buffered read, backoff. Real-terminal trial, ingest test, and installer remain open. | #89 |

Step 6 checks that already exist in pytest, and that CI still runs: tenant isolation, append-only punches, deterministic recalculation, an explanation on every evaluated day, CSV as a non-biometric path, and recorded biometric consent. The full Postgres suite was not re-run on this machine.

## Now

Release 2 phase 2.1, this slice: after ingest commits, `attendance.recalculate_days` evaluates the affected days. `POST /api/v1/attendance/recalculate-range` returns 202 and `attendance.recalculate_range` does the work. A day already as new as its punches is skipped. Exports are still inside the request. Platform admin, feature flags, and editions are phases 2.2–2.5, after this phase. Platform sign-in does not require MFA. After R2, R3 is payroll on the web. The React Native app is R4. APIs built before that stay usable by the phone.

## Leave alone unless asked

- A tenant-wide PIN overrides an employee code of the same text, including CSV, Excel, eTime, and face punches. Deactivated employees are not rechecked on a mapped PIN. Excel number cells drop leading zeros. `/iclock/cdata` is not a raw device login; the terminal still needs an ingest caller. No RLS test covers `device_user_map`.
- Do not build a full Android app. The server contract is the shipped slice.
- Do not hardcode statutory ceilings, OT multipliers, or hour defaults. An inactive or deleted linked policy does not decide the day. A day with no active policy uses 100% of scheduled minutes for present and 50% for half day.
- Local Postgres is often down. DB-free tests: `cd backend && .venv/bin/python -m pytest --noconftest …`. Frontend check: `frontend/node_modules/.bin/tsc --noEmit`. Frontend tests: `cd frontend && npm test`.
