---
name: device-adapters
description: Builds, changes, and tests APMS punch-source adapters (ZKTeco ADMS, eTimeOffice, CSV bulk, future mobile geo / RFID / CCTV) and the factory Edge Sync Agent. Use when adding a new device vendor, changing how raw punch payloads are parsed, or touching backend/app/adapters or backend/edge_agent.
---

# APMS Device Adapters & Edge Agent Skill

## 1. Purpose
Adapters turn a vendor's raw payload into `CanonicalPunch` objects. That is all they do. Attendance math lives elsewhere (invariant 9), and raw biometric templates never reach the cloud (invariant 10).

## 2. When to Activate
- Adding a new punch source (new biometric vendor, mobile geo punch, RFID, CCTV frame connector).
- Fixing a parsing bug in an existing adapter.
- Changing the Edge Sync Agent buffer/upload behaviour.

## 3. Where the Code Lives
- `backend/app/adapters/base.py` — `CanonicalPunch` dataclass and `BasePunchAdapter.parse_payload()` contract.
- `backend/app/adapters/{zkteco,etimeoffice,csv_bulk}.py` — existing adapters; copy their shape.
- `backend/app/modules/punches/service.py` — picks the adapter, stores `raw_envelope` (append-only, hash de-dup), writes `punch_event`, applies biometric-consent status, then triggers the attendance rollup.
- `backend/edge_agent/buffer.py` — on-premise SQLite queue; buffers payloads until cloud ingest accepts them.
- Tests: `backend/tests/test_adapters.py`, `backend/tests/test_raw_punch.py`.

## 4. Rules
- **Adapters are pure parsers**: no DB access, no pairing, no status, no shift lookups. Input payload → `list[CanonicalPunch]`.
- **Times**: device local times are IST unless the vendor says otherwise; convert to UTC-aware `datetime` in the adapter.
- **Bad lines are skipped, not fatal**: one malformed row must not drop the whole batch. The raw payload is still kept in `raw_envelope`.
- **Direction**: map vendor status codes to `IN` / `OUT` / `UNKNOWN`; when unsure use `UNKNOWN` and let the pairing engine decide.
- **Never store biometric templates** (fingerprint/face data) in cloud tables, logs, or payload copies. Only the punch event (who, when, which device).
- **New biometric vendors** must be added to `BIOMETRIC_SOURCES` in `punches/service.py` so consent withdrawal applies to them.
- **Edge agent** only queues and uploads. It must stay idempotent: re-uploading the same payload must be de-duplicated by the cloud envelope hash.
- Cite requirement IDs (`CAP-*`, `PCH-*`, `ARCH-*`) in docstrings for new adapters.

## 5. Workflow for a New Adapter
1. Get a real (anonymised) sample payload from the vendor and save it as a test fixture.
2. Create `backend/app/adapters/<vendor>.py` subclassing `BasePunchAdapter`.
3. Register it where `punches/service.py` selects adapters by source.
4. Add tests in `test_adapters.py`: happy path, malformed line, timezone conversion, duplicate payload, unknown direction.
5. If biometric, add the source to `BIOMETRIC_SOURCES` and add a consent-withdrawn test.

## 6. Validation Checklist
- [ ] Adapter imports nothing from `app.modules.attendance` or DB layers.
- [ ] All returned `punch_time` values are timezone-aware UTC.
- [ ] Malformed input yields fewer punches, not an exception.
- [ ] Replaying the same payload creates no new `punch_event` rows.
- [ ] No template/biometric blob is persisted or logged.
