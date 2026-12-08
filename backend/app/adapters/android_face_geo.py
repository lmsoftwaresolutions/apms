"""Android face terminal adapter (Q28, BR-BIO-02, CAP-06).

The phone has already matched the face. This parser emits one canonical punch
with geo and the match outcome. It drops any image or template field.
"""

from datetime import UTC, datetime
import json
from typing import Any
from zoneinfo import ZoneInfo

from app.adapters.base import BasePunchAdapter, CanonicalPunch

FACE_SOURCE = "ANDROID_FACE_GEO"

IST = ZoneInfo("Asia/Kolkata")

_META_KEYS = (
    "latitude",
    "longitude",
    "accuracy_m",
    "match_outcome",
    "biometric_method",
    "distance_m",
    "geofence_verified",
    "geofence_applied",
    "branch_id",
    "branch_radius_m",
)


class AndroidFaceGeoAdapter(BasePunchAdapter):
    def parse_payload(self, raw_payload: Any, device_identifier: str | None = None) -> list[CanonicalPunch]:
        if isinstance(raw_payload, str):
            try:
                raw_payload = json.loads(raw_payload)
            except json.JSONDecodeError:
                return []
        if not isinstance(raw_payload, dict):
            return []

        emp_code = str(raw_payload.get("employee_code") or "").strip()
        if not emp_code:
            return []
        if str(raw_payload.get("match_outcome") or "").strip().upper() != "MATCHED":
            return []

        punch_time_val = raw_payload.get("punch_time")
        if isinstance(punch_time_val, str) and punch_time_val.strip():
            try:
                parsed = datetime.fromisoformat(punch_time_val.strip().replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=IST)
                utc_dt = parsed.astimezone(UTC)
            except ValueError:
                return []
        else:
            return []

        direction = str(raw_payload.get("punch_direction") or "UNKNOWN").upper()
        if direction not in ("IN", "OUT", "UNKNOWN"):
            direction = "UNKNOWN"

        meta: dict[str, Any] = {}
        for key in _META_KEYS:
            if raw_payload.get(key) is not None:
                meta[key] = raw_payload[key]
        meta["match_outcome"] = "MATCHED"

        return [
            CanonicalPunch(
                employee_code=emp_code,
                punch_time=utc_dt,
                source=FACE_SOURCE,
                punch_direction=direction,
                device_identifier=device_identifier or "android_face_terminal",
                location_meta=meta,
            )
        ]
