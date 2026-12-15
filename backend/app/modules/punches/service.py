from datetime import UTC, date, datetime
import hashlib
import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import IntegrityError
from zoneinfo import ZoneInfo

from app.adapters.android_face_geo import AndroidFaceGeoAdapter
from app.adapters.base import BasePunchAdapter, CanonicalPunch
from app.adapters.csv_bulk import CSVBulkAdapter
from app.adapters.etimeoffice import ETimeOfficeAdapter
from app.adapters.mobile_geo import MobileGeoAdapter
from app.adapters.zkteco import ZKTecoADMSAdapter
from app.core.errors import ProblemError
from app.models.iam import Tenant
from app.models.punch import DeviceUserMap, PunchEvent, RawEnvelope
from app.modules.attendance.cutoff import record_rollup_failure
from app.modules.attendance.service import calculate_and_save_daily_attendance
from app.modules.attendance.session_cleanup import discard_objects_added_since, tracked_object_ids
from app.modules.privacy.repository import latest_consent_action
from app.modules.punches.face_terminal import FACE_SOURCE, face_punch_block_reason
from app.modules.punches.repository import (
    find_envelope_by_hash,
    find_recent_punch_within_window,
    get_device_user_map,
    get_employee_id_by_code,
    insert_punch_events,
    insert_raw_envelope,
    list_device_user_maps,
    list_device_user_maps_for_pins,
)
from app.modules.punches.schemas import PunchIngestResult

IST = ZoneInfo("Asia/Kolkata")
BIOMETRIC_SOURCES = frozenset({"ZKTECO", "ADMS", "ETIMEOFFICE", "ETIME", "ESSL", FACE_SOURCE})


def punch_status_for_consent(source: str, consent_withdrawn: bool, duplicate: bool) -> str:
    """A withdrawn biometric consent keeps the alternate punch path open.

    Employees with no consent ledger row keep the existing device path. Only an
    explicit WITHDRAWN event blocks ZKTeco, eSSL, and eTimeOffice punches.
    """
    if source.upper() in BIOMETRIC_SOURCES and consent_withdrawn:
        return "CONSENT_WITHDRAWN"
    if duplicate:
        return "DUPLICATE_IGNORED"
    return "ACTIVE"


def get_adapter_for_source(source: str) -> BasePunchAdapter:
    src = source.upper()
    if src in ("ETIMEOFFICE", "ETIME", "ESSL"):
        return ETimeOfficeAdapter()
    elif src in ("ZKTECO", "ADMS"):
        return ZKTecoADMSAdapter()
    elif src in ("CSV_BULK", "CSV", "EXCEL"):
        return CSVBulkAdapter()
    elif src in ("MOBILE_GEO", "ESS_MOBILE"):
        return MobileGeoAdapter()
    elif src == FACE_SOURCE:
        return AndroidFaceGeoAdapter()
    # Default to eTime if JSON, CSV otherwise
    return ETimeOfficeAdapter()


def choose_device_user(
    maps: list[tuple[str, str, UUID]],
    device_identifier: str | None,
    vendor_user_id: str,
) -> UUID | None:
    """Return the employee for a device PIN.

    A row whose device identifier matches this terminal wins. A blank device
    identifier is the tenant-wide fallback. CAP-01.
    """
    device = (device_identifier or "").strip()
    pin = vendor_user_id.strip()
    for mapped_device, mapped_pin, employee_id in maps:
        if mapped_pin == pin and mapped_device == device:
            return employee_id
    if device:
        for mapped_device, mapped_pin, employee_id in maps:
            if mapped_pin == pin and mapped_device == "":
                return employee_id
    return None


def compute_payload_hash(raw_payload: Any) -> str:
    if isinstance(raw_payload, str):
        payload_bytes = raw_payload.encode("utf-8")
    elif isinstance(raw_payload, bytes):
        payload_bytes = raw_payload
    else:
        payload_bytes = json.dumps(raw_payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(payload_bytes).hexdigest()


async def process_and_ingest_punches(
    session: Any,
    tenant_id: UUID,
    source: str,
    raw_payload: Any,
    device_identifier: str | None = None,
) -> PunchIngestResult:
    if source.strip().upper() == FACE_SOURCE:
        tenant = await session.get(Tenant, tenant_id)
        enabled = bool(tenant.android_face_terminal_enabled) if tenant is not None else False
        reason = face_punch_block_reason(enabled, raw_payload)
        if reason == "biometric":
            raise ProblemError(
                422,
                "Face image was not stored",
                "A face punch cannot include an image or a template. Nothing was recorded.",
            )
        if reason == "unmatched":
            raise ProblemError(
                422,
                "Face was not recognized",
                "Only a match on the phone can record a punch. Nothing was recorded.",
            )
        if reason == "disabled":
            raise ProblemError(
                403,
                "Face terminal is off",
                "This company has turned off the Android face terminal. Nothing was recorded.",
            )

    # 1. Compute SHA-256 hash for deduplication
    payload_hash = compute_payload_hash(raw_payload)

    # Check if duplicate envelope already ingested
    existing = await find_envelope_by_hash(session, tenant_id, payload_hash)
    if existing:
        return PunchIngestResult(
            raw_envelope_id=existing.id,
            source=source,
            total_received=0,
            active_punches=0,
            duplicates_ignored=0,
            unmatched_employees=[],
            is_duplicate=True,
        )

    # 2. Append-only persistence into raw_envelope (BR-ING-01)
    if isinstance(raw_payload, dict):
        normalized_payload = raw_payload
    elif isinstance(raw_payload, bytes):
        normalized_payload = {"data": raw_payload.decode("utf-8", errors="replace")}
    else:
        normalized_payload = {"data": str(raw_payload)}

    envelope = RawEnvelope(
        id=uuid4(),
        tenant_id=tenant_id,
        source=source.upper(),
        device_identifier=device_identifier,
        raw_payload=normalized_payload,
        payload_hash=payload_hash,
        received_at=datetime.now(UTC),
    )
    await insert_raw_envelope(session, envelope)

    # 3. Parse with Adapter SPI
    adapter = get_adapter_for_source(source)
    canonical_punches: list[CanonicalPunch] = adapter.parse_payload(raw_payload, device_identifier)

    active_count = 0
    duplicate_count = 0
    unmatched_codes: list[str] = []
    events_to_insert: list[PunchEvent] = []

    # Cache code to employee_id lookups. An explicit device PIN wins over a
    # coincidental employee code so terminal numbers stay stable.
    employee_cache: dict[str, UUID | None] = {}
    withdrawn_cache: dict[UUID, bool] = {}
    pin_rows = await list_device_user_maps_for_pins(
        session,
        tenant_id,
        list({punch.employee_code.strip() for punch in canonical_punches if punch.employee_code.strip()}),
    )
    pin_maps = [(row.device_identifier, row.vendor_user_id, row.employee_id) for row in pin_rows]

    for punch in canonical_punches:
        code = punch.employee_code.strip()
        if not code:
            continue
        punch_device = punch.device_identifier or device_identifier
        cache_key = f"{(punch_device or '').strip()}|{code}"
        if cache_key not in employee_cache:
            mapped = choose_device_user(pin_maps, punch_device, code)
            employee_cache[cache_key] = mapped or await get_employee_id_by_code(session, tenant_id, code)

        emp_id = employee_cache[cache_key]
        if not emp_id:
            if code not in unmatched_codes:
                unmatched_codes.append(code)
            continue

        # Clock drift warning (ENH-02): flag if punch_time deviates > 300s from ingest received_at
        loc_meta = dict(punch.location_meta) if punch.location_meta else {}
        if abs((punch.punch_time - envelope.received_at).total_seconds()) > 300:
            loc_meta["clock_drift_warning"] = True

        # 4. Debounce Engine: BR-PCH-01 (60-second window deduplication)
        recent = await find_recent_punch_within_window(
            session=session,
            tenant_id=tenant_id,
            employee_id=emp_id,
            punch_time=punch.punch_time,
            window_seconds=60,
        )

        if emp_id not in withdrawn_cache:
            withdrawn_cache[emp_id] = await latest_consent_action(session, tenant_id, emp_id) == "WITHDRAWN"
        punch_status = punch_status_for_consent(punch.source, withdrawn_cache[emp_id], recent is not None)
        if punch_status == "DUPLICATE_IGNORED":
            duplicate_count += 1
        elif punch_status == "ACTIVE":
            active_count += 1

        events_to_insert.append(
            PunchEvent(
                id=uuid4(),
                tenant_id=tenant_id,
                raw_envelope_id=envelope.id,
                employee_id=emp_id,
                punch_time=punch.punch_time,
                punch_direction=punch.punch_direction,
                source=punch.source,
                status=punch_status,
                location_meta=loc_meta if loc_meta else None,
                created_at=datetime.now(UTC),
            )
        )

    if events_to_insert:
        await insert_punch_events(session, events_to_insert)

        # 5. Auto-trigger attendance recalculation for affected dates (ENH-03)
        affected_dates: set[tuple[UUID, date]] = set()
        for p in events_to_insert:
            if p.status == "ACTIVE":
                cal_date = p.punch_time.astimezone(IST).date()
                affected_dates.add((p.employee_id, cal_date))

        for emp_id, cal_date in affected_dates:
            before = tracked_object_ids(session)
            try:
                async with session.begin_nested():
                    await calculate_and_save_daily_attendance(
                        session=session,
                        tenant_id=tenant_id,
                        employee_id=emp_id,
                        calendar_date=cal_date,
                    )
            except Exception as exc:
                # The savepoint rolled back. Drop only this day's new objects.
                # The punches just inserted stay on the outer session.
                discard_objects_added_since(session, before)
                await record_rollup_failure(session, tenant_id, emp_id, cal_date, exc)

    return PunchIngestResult(
        raw_envelope_id=envelope.id,
        source=source.upper(),
        total_received=len(canonical_punches),
        active_punches=active_count,
        duplicates_ignored=duplicate_count,
        unmatched_employees=unmatched_codes,
        is_duplicate=False,
    )


def _blank_device(device_identifier: str | None) -> str:
    return (device_identifier or "").strip()


async def list_device_users(session: Any, tenant_id: UUID) -> list[DeviceUserMap]:
    rows = await list_device_user_maps(session, tenant_id)
    return list(rows)


async def create_device_user(
    session: Any,
    tenant_id: UUID,
    employee_id: UUID,
    vendor_user_id: str,
    device_identifier: str | None,
) -> DeviceUserMap:
    from app.modules.employees.repository import get_employee_by_id

    pin = vendor_user_id.strip()
    if not pin:
        raise ProblemError(422, "PIN is required", "Enter the user id the attendance terminal sends.")
    employee = await get_employee_by_id(session, tenant_id, employee_id)
    if employee is None or not employee.is_active:
        raise ProblemError(422, "Employee is not active", "Choose an active employee for this device PIN.")
    row = DeviceUserMap(
        id=uuid4(),
        tenant_id=tenant_id,
        device_identifier=_blank_device(device_identifier),
        vendor_user_id=pin,
        employee_id=employee_id,
        created_at=datetime.now(UTC),
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError as exc:
        raise ProblemError(
            409,
            "PIN is already mapped",
            "That device already sends this user id to someone. Remove the existing map first.",
        ) from exc
    return row


async def delete_device_user(session: Any, tenant_id: UUID, map_id: UUID) -> None:
    row = await get_device_user_map(session, tenant_id, map_id)
    if row is None:
        raise ProblemError(404, "PIN map not found", "No device user map with that id exists in this tenant.")
    await session.delete(row)
    await session.flush()
