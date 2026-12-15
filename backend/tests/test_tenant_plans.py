"""Plan bundles and sign-in lifecycle. No database."""

from datetime import UTC, datetime, timedelta

from app.modules.tenancy.features import (
    CAPTURE,
    DEFAULT_EDITION,
    DEFAULT_PLAN,
    PLAN_FEATURES,
    WORKFORCE,
    effective_features,
    sign_in_allowed,
)


def test_existing_tenants_use_factory_and_workforce():
    assert DEFAULT_EDITION == "FACTORY"
    assert DEFAULT_PLAN == "WORKFORCE"
    assert "leave" in PLAN_FEATURES["WORKFORCE"]
    assert "leave" not in CAPTURE
    assert "payroll" not in WORKFORCE


def test_sign_in_stays_open_for_trial_and_active_only():
    assert sign_in_allowed("TRIAL")
    assert sign_in_allowed("ACTIVE")
    assert not sign_in_allowed("SUSPENDED")
    assert not sign_in_allowed("CLOSED")


def test_effective_features_apply_overrides_and_skip_expired_ones():
    now = datetime(2026, 12, 15, tzinfo=UTC)
    enabled = effective_features(
        set(PLAN_FEATURES["CAPTURE"]),
        [
            ("leave", True, None),
            ("muster", False, None),
            ("payroll", True, now - timedelta(days=1)),
        ],
        now,
    )
    assert "leave" in enabled
    assert "muster" not in enabled
    assert "payroll" not in enabled
    assert "attendance" in enabled
