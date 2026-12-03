"""Android face terminal rules that do not need a database (Q28, BR-BIO-02)."""

from datetime import UTC, datetime

from app.adapters.android_face_geo import AndroidFaceGeoAdapter
from app.modules.punches.face_terminal import face_punch_block_reason, forbidden_payload_keys


def test_disabled_matched_face_is_refused():
    reason = face_punch_block_reason(
        False,
        {"employee_code": "E-1", "match_outcome": "MATCHED", "latitude": 1, "longitude": 2},
    )
    assert reason == "disabled"


def test_enabled_matched_face_may_be_written():
    assert (
        face_punch_block_reason(
            True,
            {"employee_code": "E-1", "match_outcome": "MATCHED"},
        )
        is None
    )


def test_unmatched_face_is_refused_even_when_enabled():
    assert face_punch_block_reason(True, {"match_outcome": "UNMATCHED"}) == "unmatched"


def test_template_is_refused_before_the_switch_is_considered():
    payload = {"match_outcome": "MATCHED", "face_template": "abc", "nested": [{"image": "jpeg"}]}
    assert forbidden_payload_keys(payload) == ["face_template", "image"]
    assert face_punch_block_reason(False, payload) == "biometric"
    assert face_punch_block_reason(True, payload) == "biometric"


def test_adapter_emits_one_punch_without_the_template():
    when = datetime(2026, 12, 2, 9, 0, tzinfo=UTC).isoformat()
    punches = AndroidFaceGeoAdapter().parse_payload(
        {
            "employee_code": "E-1",
            "punch_time": when,
            "punch_direction": "IN",
            "latitude": 18.52,
            "longitude": 73.85,
            "match_outcome": "MATCHED",
            "face_template": "must-not-pass",
            "image": "must-not-pass",
        }
    )
    assert len(punches) == 1
    punch = punches[0]
    assert punch.source == "ANDROID_FACE_GEO"
    assert punch.punch_time.tzinfo is not None
    assert punch.location_meta is not None
    assert punch.location_meta["match_outcome"] == "MATCHED"
    assert punch.location_meta["latitude"] == 18.52
    assert "face_template" not in punch.location_meta
    assert "image" not in punch.location_meta


def test_adapter_drops_an_unmatched_face():
    when = datetime(2026, 12, 2, 9, 0, tzinfo=UTC).isoformat()
    assert (
        AndroidFaceGeoAdapter().parse_payload(
            {"employee_code": "E-1", "punch_time": when, "match_outcome": "UNMATCHED"}
        )
        == []
    )


def test_adapter_skips_a_malformed_time():
    assert (
        AndroidFaceGeoAdapter().parse_payload(
            {"employee_code": "E-1", "punch_time": "not-a-time", "match_outcome": "MATCHED"}
        )
        == []
    )
