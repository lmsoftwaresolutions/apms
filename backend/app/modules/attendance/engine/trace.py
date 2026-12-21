from datetime import UTC, datetime
from typing import Any

from app.modules.attendance.engine.pairing import DailyPairingResult
from app.modules.attendance.engine.rollup import day_length_thresholds
from app.modules.attendance.engine.rollup import DailyRollupDecision


def _trace_number(value: object) -> float | None:
    if value is None:
        return None
    return float(str(value))


def _policy_snapshot(policy: object | None) -> dict[str, Any] | None:
    policy_id = getattr(policy, "id", None)
    if policy is None or policy_id is None:
        return None
    deleted_at = getattr(policy, "deleted_at", None)
    return {
        "policy_id": str(policy_id),
        "code": getattr(policy, "code", None),
        "name": getattr(policy, "name", None),
        "is_active": bool(getattr(policy, "is_active", True)),
        "deleted_at": deleted_at.isoformat() if deleted_at is not None else None,
        "late_arrival_allow_minutes": getattr(policy, "late_arrival_allow_minutes", 0),
        "early_departure_allow_minutes": getattr(policy, "early_departure_allow_minutes", 0),
        "half_day_late_cutoff_minutes": getattr(policy, "half_day_late_cutoff_minutes", None),
        "absent_late_cutoff_minutes": getattr(policy, "absent_late_cutoff_minutes", None),
        "ot_minimum_minutes": getattr(policy, "ot_minimum_minutes", 30),
        "ot_multiplier": _trace_number(getattr(policy, "ot_multiplier", None)),
        "extra_hours_amount": _trace_number(getattr(policy, "extra_hours_amount", None)),
        "extra_hours_amount_unit": getattr(policy, "extra_hours_amount_unit", None),
        "wfh_monthly_auto_quota": getattr(policy, "wfh_monthly_auto_quota", None),
        "quarterly_ot_cap_minutes": getattr(policy, "quarterly_ot_cap_minutes", None),
        "comp_off_minutes_per_day": getattr(policy, "comp_off_minutes_per_day", None),
        "allow_wfh_overtime": getattr(policy, "allow_wfh_overtime", False),
        "wfh_auto_approval_enabled": bool(getattr(policy, "wfh_auto_approval_enabled", False)),
        "overtime_auto_approval_enabled": bool(getattr(policy, "overtime_auto_approval_enabled", False)),
        "ot_approval_mode": getattr(policy, "ot_approval_mode", "ALWAYS_REQUIRE_APPROVAL"),
        "max_free_lates_per_month": getattr(policy, "max_free_lates_per_month", 3),
        "late_penalty_action": getattr(policy, "late_penalty_action", "WARNING"),
    }


def _policy_bands(
    pairing: DailyPairingResult,
    policy: object | None,
    theta_present: float,
    theta_half_day: float,
) -> dict[str, Any]:
    half_day_minutes, present_minutes, mode = day_length_thresholds(
        pairing, policy, theta_present, theta_half_day
    )
    return {
        "mode": mode,
        "present_threshold_minutes": present_minutes,
        "half_day_threshold_minutes": half_day_minutes,
        "theta_present": theta_present,
        "theta_half_day": theta_half_day,
    }


def build_explanation_trace(
    pairing: DailyPairingResult,
    decision: DailyRollupDecision,
    theta_present: float = 1.0,
    theta_half_day: float = 0.50,
    policy: object | None = None,
    linked_policy: object | None = None,
    work_mode: str | None = None,
    session_target: str | None = None,
    late_penalty: dict[str, Any] | None = None,
    holiday_is_paid: bool | None = None,
    weekly_off_paid: bool | None = None,
) -> dict[str, Any]:
    """Generates immutable JSON audit trace payload per Invariant 4 and ATT-09."""

    session_traces = []
    for s in pairing.sessions:
        session_traces.append(
            {
                "session_order": s.session_order,
                "session_name": s.session_name,
                "scheduled_start": s.scheduled_start.isoformat(),
                "scheduled_end": s.scheduled_end.isoformat(),
                "scheduled_minutes": s.scheduled_minutes,
                "window_start": s.window_start.isoformat(),
                "window_end": s.window_end.isoformat(),
                "matched_punches_count": len(s.matched_punches),
                "in_punch": s.in_punch.isoformat() if s.in_punch else None,
                "out_punch": s.out_punch.isoformat() if s.out_punch else None,
                "pairs": [
                    {
                        "in_punch": p_in.isoformat(),
                        "out_punch": p_out.isoformat() if p_out else None,
                    }
                    for p_in, p_out in s.pairs
                ],
                "worked_minutes": s.worked_minutes,
                "break_minutes_deducted": s.break_minutes,
                "late_minutes": s.late_minutes,
                "early_exit_minutes": s.early_exit_minutes,
                "session_eligibility": s.status,  # COMPLETED or BELOW_MIN
            }
        )

    applied_policy_trace = _policy_snapshot(policy)
    linked_policy_trace = _policy_snapshot(linked_policy if linked_policy is not None else policy)

    return {
        "engine_version": "v1.0",
        "evaluated_at": datetime.now(UTC).isoformat(),
        "calendar_date": pairing.calendar_date,
        "work_mode": work_mode,
        "session_target": session_target,
        "is_on_duty_waived": work_mode == "ON_DUTY",
        "wfh_ot_suppressed": work_mode == "WFH",
        "late_penalty": late_penalty,
        "policy_bands": _policy_bands(pairing, policy, theta_present, theta_half_day),
        "applied_policy": applied_policy_trace,
        "linked_policy": linked_policy_trace,
        "sessions": session_traces,
        "summary": {
            "total_scheduled_minutes": pairing.total_scheduled_minutes,
            "total_worked_minutes": pairing.total_worked_minutes,
            "mid_gap_minutes_excluded": pairing.mid_gap_minutes_excluded,  # N65 gap
            "worked_ratio": decision.worked_ratio,
            "total_late_minutes": decision.late_minutes,
            "total_early_exit_minutes": decision.early_exit_minutes,
            "overtime_minutes": decision.overtime_minutes,
            "is_single_punch": decision.is_single_punch,
            "anomaly_code": decision.anomaly_code,
            "assigned_status": decision.status,
            "explanation": decision.explanation,
            "holiday_is_paid": holiday_is_paid,
            "weekly_off_paid": weekly_off_paid,
        },
    }
