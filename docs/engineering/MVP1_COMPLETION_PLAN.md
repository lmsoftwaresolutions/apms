# MVP 1 completion plan

Remaining work only. Product truth stays in [`CONTEXT.md`](../../CONTEXT.md) §10 and Q28. Payroll stays in V2. Do not start a later step until the previous step’s gate is green.

`main` at `535e34f` already has organization, employees, shifts, roster, punch ingest, attendance and continuous duty, the policy, work-mode, overtime, and leave APIs, the muster screen and file export, and the employee portal.

## Step 1 — Land the open capture pull requests

1. Merge [PR 73](https://github.com/lmsoftwaresolutions/apms/pull/73), the branch geofence and employee mobile punch.
2. Rebase [PR 76](https://github.com/lmsoftwaresolutions/apms/pull/76), employee login and the ESS dashboard, and renumber its migration. Both pull requests currently add Alembic revision `019`. The second merge must revise the first.
3. Run the backend tests and the frontend build on the combined result.

**Gate:** one Alembic head, geofence punches refused outside the saved radius, and an employee can sign in to the portal.

## Step 2 — Finish the operator screens

Replace the placeholders, in this order:

1. Attendance policy screen (`/policies`, #57). It edits the policy the shift already uses. No new hour defaults.
2. Leave and regularization review (`/requests`, #45), including the half-day session waiver and sandwich path (#55).
3. Overtime and comp-off review (`/overtime`, #52). The multiplier stays a tenant policy value.

**Gate:** a supervisor can approve a leave, a missed punch, and an overtime request, and the affected day recalculates without changing the raw punch.

## Step 3 — Android face terminal

Build the phone as an attendance machine, per Q28 and BR-BIO-02.

1. Add a tenant switch that enables or disables this source. A disabled source writes no punch.
2. On the phone, enroll a face from a photo chosen on that phone or from a live capture. Keep the template on the phone.
3. Match on the phone and submit one punch with geo and the match outcome. Do not send the image or the template.
4. Keep a non-biometric way to punch at the same site (CAP-06 / ARCH-06).

**Gate:** with the source enabled, a matched face creates one canonical punch. With it disabled, the same request is refused. No face template is stored in Postgres.

The on-phone stack for this step:

- Face finding uses ML Kit face detection, which ships on current Android devices.
- Face recognition uses MobileFaceNet. That is the small embedding network used by most Android attendance terminals that are not locked to a vendor template. The embedding stays in the app's private storage.
- Fingerprint uses Android BiometricPrompt. The phone's secure hardware keeps the fingerprint template. The app receives only success or failure, which is the same split the phone sensor already uses. A custom fingerprint image is not available to an app and is not what the sensor stores.
- The punch posts `biometric_method` of `FACE` or `FINGERPRINT` plus `match_outcome`. It never posts an image or a template.

## Step 3b — Configuration integrity and geofence targeting

1. Refuse a policy save whose rules already exist on another policy, and list those duplicate groups.
2. When a shift has a policy, the stored attendance explanation names that policy. The day uses the policy's half-day and full-day minutes.
3. Show the branch geofence on a map. The admin can limit that circle to selected departments or employees. With no selection, the circle still applies to the whole branch.

**Gate:** two policies with the same rules cannot both be saved. A mobile punch outside the circle is refused only for an employee the fence applies to.

## Step 4 — Source adapters

1. Add `adapter.android_face_geo` beside the existing ZKTeco, eTimeOffice, CSV, and mobile-geo adapters. Done on `main` with the face terminal.
2. Map each new vendor fingerprint, face, or geo device in its own adapter to the same canonical punch: employee, time, direction, source, device, site, and geo when the device has it.
3. Finish device user-id mapping, the Excel punch import, and the ZKTeco `/iclock/cdata` endpoint (#59). A device PIN maps to an employee before the employee code is tried. Excel uses the same columns as CSV. `/punches/iclock/cdata` accepts an ATTLOG body and answers `OK`. The caller still needs `capture.punch.ingest`.

**Gate:** attendance pairing does not import an adapter module. Two sources for the same employee and shift produce the same daily result.

## Step 5 — Run the cutoff on a schedule

Deploy Redis and a Celery or ARQ worker (#60). The end-of-day cutoff already exists in code and must run as an idempotent job.

**Gate:** a second run of the same tenant and date does not duplicate absences or punches.

## Step 6 — Close the MVP 1 gate

1. Put mypy, ruff, and Vitest into CI, and cover the remaining hardcore cases (#61).
2. Confirm the definition of done: tenant isolation, no punch drops, deterministic recalculation, an explanation on every day, an alternate non-biometric punch path, and biometric consent recorded.
3. Leave biometric device telemetry (#29), platform tenant administration (#23), the full feature-flag module (#24), and payroll unstarted.

**Gate:** CI is green on `main` and the definition of done above is true for a seeded factory month.
