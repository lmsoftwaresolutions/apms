# ADR-34: React Native (Expo) Mobile App

## Status
PROPOSED (React Native itself is CONFIRMED by `Q29`; this ADR proposes the toolchain and structure)

## Context & Problem Statement
Release 4 delivers the mobile app, after payroll (R3): ESS, payslips, selfie punch with liveness, geofence, offline queue, push (`MOB-01`–`MOB-07`). R2 and R3 keep tenant and employee APIs usable by that app. Release 5 adds background live tracking for field staff. The team already writes React + TypeScript.

## Decision Drivers
- Reuse TypeScript skills and API types from the web app.
- Camera, location (including background), secure storage, push notifications.
- Over-the-air updates for fast fixes; Play Store / App Store builds without local Mac for every developer.

## Considered Options
1. **Expo (managed workflow with dev builds / config plugins)**.
2. Bare React Native CLI.
3. PWA only.

## Decision Outcome
Chosen option: **Expo**, because it covers camera, location, notifications, and secure storage with maintained modules, supports native modules through dev builds when needed (e.g. a liveness SDK or background-geolocation library), and gives cloud builds and OTA updates. A PWA cannot do reliable background location or strong device-integrity signals.

Shape:
- Repo layout: `mobile/` app; `packages/api-client/` generated from FastAPI OpenAPI and shared with `frontend/`.
- Tenant config (`PLT-13`) drives terminology and enabled features exactly as on web (`ADR-33`).
- Face match: on the phone. Submit one punch with geo and the match outcome. Do not upload the face image or the template (`Q28`, `BR-BIO-02`).
- Offline: local queue (SQLite) with client-generated idempotency keys; server dedupes like the Edge Agent.
- Punches go through `adapter.mobile_geo`; the app has no attendance math (`MOB-07`).

### Positive Consequences
- One language across web and mobile; shared API client prevents contract drift.

### Negative Consequences / Trade-offs
- Background location on Android is battery- and policy-sensitive; may need a paid library in Release 5.
- Liveness SDK vendor choice is open (`Q33`).

## Validation & Verification Plan
- Offline test: 50 punches queued offline upload exactly once.
- Mock-location test on Android emulator flags the punch.
- Contract test: generated client compiles against current OpenAPI in CI.

## References
- Requirement IDs: `MOB-01`–`MOB-07`, `CAP-06`, `CAP-07`, `ARCH-05`
- Related ADRs: `ADR-33`, `ADR-35`, `ADR-12`
- Decisions: `Q29`, `Q33`, `Q35`
