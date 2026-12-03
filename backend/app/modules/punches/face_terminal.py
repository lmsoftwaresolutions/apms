"""Android face terminal capture rules (Q28, BR-BIO-02).

The phone enrolls and matches. These checks decide whether a punch may be
written. A face image or template is refused before any row is stored.
"""

FACE_SOURCE = "ANDROID_FACE_GEO"

FORBIDDEN_PAYLOAD_KEYS = frozenset(
    {
        "template",
        "face_template",
        "face_image",
        "image",
        "photo",
        "embedding",
        "biometric",
        "biometric_template",
        "face_encoding",
    }
)


def forbidden_payload_keys(payload: object) -> list[str]:
    found: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            if str(key).strip().lower() in FORBIDDEN_PAYLOAD_KEYS:
                found.append(str(key))
            found.extend(forbidden_payload_keys(value))
    elif isinstance(payload, list):
        for item in payload:
            found.extend(forbidden_payload_keys(item))
    return found


def face_punch_block_reason(enabled: bool, payload: object) -> str | None:
    """Return why this face punch must not be stored, or None when it may be written."""
    if forbidden_payload_keys(payload):
        return "biometric"
    if not isinstance(payload, dict):
        return "unmatched"
    outcome = str(payload.get("match_outcome") or "").strip().upper()
    if outcome != "MATCHED":
        return "unmatched"
    if not enabled:
        return "disabled"
    return None
