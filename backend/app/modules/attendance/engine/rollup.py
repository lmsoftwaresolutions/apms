from dataclasses import dataclass

from app.modules.attendance.engine.pairing import DailyPairingResult, apply_session_waiver


@dataclass
class DailyRollupDecision:
    status: str  # PRESENT, HALF_DAY, ABSENT, NEEDS_REVIEW, REST_DAY
    worked_ratio: float
    worked_minutes: int
    scheduled_minutes: int
    late_minutes: int
    early_exit_minutes: int
    overtime_minutes: int
    is_single_punch: bool
    anomaly_code: str | None
    explanation: str
    # Minutes that qualified as overtime before the daily cap. Auto-approval
    # checks this figure so a day over the cap stays unreviewed. The payable
    # overtime_minutes field stays capped.
    raw_overtime_minutes: int = 0


def day_length_thresholds(
    pairing: DailyPairingResult,
    policy: object | None,
    theta_present: float,
    theta_half_day: float,
) -> tuple[int, int, str]:
    """Return half-day minutes, present minutes, and the rule that produced them.

    Day-length thresholds always resolve from the shift duration
    (half = theta_half_day * scheduled). The present bar is the scheduled
    duration minus the linked policy's late arrival and early departure
    grace allowances, floored at half_day + 1 so a short day can never jump
    straight from below half to present. When a linked policy carries a
    positive grace allowance the mode is SHIFT_POLICY_GRACE; otherwise it is
    DURATION_RATIO (100% of scheduled minutes required for PRESENT).
    """
    scheduled = max(1, pairing.total_scheduled_minutes)
    half_day_minutes = round(scheduled * theta_half_day)
    if policy is not None:
        late_allow = max(0, int(getattr(policy, "late_arrival_allow_minutes", 0) or 0))
        early_allow = max(0, int(getattr(policy, "early_departure_allow_minutes", 0) or 0))
    else:
        late_allow = 0
        early_allow = 0
    if scheduled > half_day_minutes:
        present_minutes = max(half_day_minutes + 1, scheduled - late_allow - early_allow)
    else:
        present_minutes = scheduled
    threshold_mode = "SHIFT_POLICY_GRACE" if late_allow + early_allow > 0 else "DURATION_RATIO"
    return half_day_minutes, present_minutes, threshold_mode


def evaluate_daily_rollup(
    pairing: DailyPairingResult,
    theta_present: float = 1.0,
    theta_half_day: float = 0.50,
    policy: object | None = None,
    work_mode: str | None = None,
    session_target: str | None = None,
) -> DailyRollupDecision:
    # 1. Employer-cancelled session (N66d / ROS-10)
    if pairing.is_cancelled_paid:
        return DailyRollupDecision(
            status="PRESENT",
            worked_ratio=1.0,
            worked_minutes=pairing.total_scheduled_minutes,
            scheduled_minutes=pairing.total_scheduled_minutes,
            late_minutes=0,
            early_exit_minutes=0,
            overtime_minutes=0,
            is_single_punch=False,
            anomaly_code=None,
            explanation="Employer-cancelled session credited as PRESENT per N66d",
        )

    # 2. Rest Day / Weekly Off
    if pairing.is_rest_day:
        return DailyRollupDecision(
            status="REST_DAY",
            worked_ratio=0.0,
            worked_minutes=0,
            scheduled_minutes=0,
            late_minutes=0,
            early_exit_minutes=0,
            overtime_minutes=0,
            is_single_punch=False,
            anomaly_code=None,
            explanation="Scheduled rest day",
        )

    waived = session_target in {"FIRST_HALF", "SECOND_HALF", "BOTH"}
    if waived:
        apply_session_waiver(pairing, session_target or "")

    # Approved full-day on-duty credits the scheduled day. It does not invent an 8-hour day.
    if work_mode == "ON_DUTY" and session_target in {None, "FULL"}:
        sched = pairing.total_scheduled_minutes
        return DailyRollupDecision(
            status="PRESENT",
            worked_ratio=1.0 if sched > 0 else 0.0,
            worked_minutes=sched,
            scheduled_minutes=sched,
            late_minutes=0,
            early_exit_minutes=0,
            overtime_minutes=0,
            is_single_punch=False,
            anomaly_code=None,
            explanation="Approved full-day on-duty request credits the scheduled day. Overtime stays at zero.",
        )

    # 3. Single-Punch Anomaly (Q4 / BR-ATT-04 / BR-ATT-16)
    # A full-day leave has already credited the scheduled day, so one stray punch does not wipe it.
    # A half-day leave keeps the waived session's minutes and leaves the other session in review.
    lone_punch = pairing.total_punches_matched == 1 or pairing.has_single_punch or (
        len(pairing.sessions) == 1 and pairing.sessions[0].is_single_punch
    )
    if lone_punch and session_target in {"FIRST_HALF", "SECOND_HALF"} and pairing.total_worked_minutes > 0:
        scheduled = max(1, pairing.total_scheduled_minutes)
        return DailyRollupDecision(
            status="NEEDS_REVIEW",
            worked_ratio=round(pairing.total_worked_minutes / scheduled, 4),
            worked_minutes=pairing.total_worked_minutes,
            scheduled_minutes=pairing.total_scheduled_minutes,
            late_minutes=pairing.total_late_minutes,
            early_exit_minutes=pairing.total_early_exit_minutes,
            overtime_minutes=0,
            is_single_punch=True,
            anomaly_code="LONE_PUNCH_ANOMALY",
            explanation=(
                "Approved leave credits the waived session. "
                "The other session has an unpaired punch and stays in review (N66c, Q4)."
            ),
        )
    if lone_punch and session_target != "BOTH":
        return DailyRollupDecision(
            status="NEEDS_REVIEW",
            worked_ratio=0.0,
            worked_minutes=0,
            scheduled_minutes=pairing.total_scheduled_minutes,
            late_minutes=pairing.total_late_minutes,
            early_exit_minutes=pairing.total_early_exit_minutes,
            overtime_minutes=0,  # Never auto-grant OT from lone punch
            is_single_punch=True,
            anomaly_code="LONE_PUNCH_ANOMALY",
            explanation="Single or unpaired punch recorded for shift session. Defaults to NEEDS_REVIEW per Q4.",
        )

    # 4. Zero punches matched. A waived session can credit time with no punches.
    if pairing.total_worked_minutes == 0 and (pairing.total_punches_matched == 0 or not waived):
        return DailyRollupDecision(
            status="ABSENT",
            worked_ratio=0.0,
            worked_minutes=0,
            scheduled_minutes=pairing.total_scheduled_minutes,
            late_minutes=0,
            early_exit_minutes=0,
            overtime_minutes=0,
            is_single_punch=False,
            anomaly_code=None,
            explanation="No valid punches recorded for scheduled shift.",
        )

    # 5. Severe Late Arrival Cutoff: if late_minutes >= absent_late_cutoff_minutes -> ABSENT
    absent_late_cutoff = getattr(policy, "absent_late_cutoff_minutes", None) if policy else None
    if absent_late_cutoff is not None and pairing.total_late_minutes >= absent_late_cutoff:
        return DailyRollupDecision(
            status="ABSENT",
            worked_ratio=round(pairing.total_worked_minutes / max(1, pairing.total_scheduled_minutes), 4),
            worked_minutes=pairing.total_worked_minutes,
            scheduled_minutes=pairing.total_scheduled_minutes,
            late_minutes=pairing.total_late_minutes,
            early_exit_minutes=pairing.total_early_exit_minutes,
            overtime_minutes=0,
            is_single_punch=False,
            anomaly_code="SEVERE_LATE_ABSENT",
            explanation=f"Marked ABSENT: late arrival ({pairing.total_late_minutes}m) exceeded cutoff ({absent_late_cutoff}m).",
        )

    # 6. Day length (BR-ROL-01/02). Thresholds always resolve from the shift
    # duration: present at theta_present of scheduled minutes and half day at
    # theta_half_day of scheduled minutes. Grace changes late and early-exit
    # minutes, not these bars.
    sched = max(1, pairing.total_scheduled_minutes)
    ratio = round(pairing.total_worked_minutes / sched, 4)
    half_day_minutes, present_minutes, threshold_mode = day_length_thresholds(
        pairing, policy, theta_present, theta_half_day
    )

    worked = pairing.total_worked_minutes
    if worked >= present_minutes:
        tentative_status = "PRESENT"
    elif worked >= half_day_minutes:
        tentative_status = "HALF_DAY"
    else:
        tentative_status = "ABSENT"

    policy_code = getattr(policy, "code", None) if policy else None
    named = f"Policy {policy_code} linked. " if policy_code else "No policy. "
    explanation = (
        f"{named}Worked {worked} of {pairing.total_scheduled_minutes} scheduled minutes. "
        f"{threshold_mode}: PRESENT >= {present_minutes}m, HALF_DAY >= {half_day_minutes}m."
    )

    # 7. Late Arrival Half Day Cutoff: if late_minutes >= half_day_late_cutoff_minutes -> cap at HALF_DAY
    half_day_late_cutoff = getattr(policy, "half_day_late_cutoff_minutes", None) if policy else None
    if half_day_late_cutoff is not None and pairing.total_late_minutes >= half_day_late_cutoff:
        if tentative_status == "PRESENT":
            tentative_status = "HALF_DAY"
            explanation += f" Capped at HALF_DAY: late arrival ({pairing.total_late_minutes}m) exceeded cutoff ({half_day_late_cutoff}m)."

    # 8. Session Minimum-Presence Eligibility Cap (Confirmed N66b)
    # In a multi-session split shift, if an employee is BELOW_MIN or absent for one full session,
    # daily status is strictly capped at HALF_DAY!
    status_cap_applied = False
    if len(pairing.sessions) >= 2 and any(s.status == "BELOW_MIN" for s in pairing.sessions):
        if tentative_status == "PRESENT":
            tentative_status = "HALF_DAY"
            status_cap_applied = True

    if status_cap_applied:
        explanation += " Capped at HALF_DAY because one or more split sessions were BELOW_MIN per N66b."

    if session_target == "BOTH" and lone_punch:
        explanation += " A stray punch is on this day. The approved leave still credits the scheduled day (N66c)."

    # 9. Overtime calculation with policy minimum qualifier & daily cap
    extra_minutes = max(0, pairing.total_worked_minutes - pairing.total_scheduled_minutes)
    ot_minimum = getattr(policy, "ot_minimum_minutes", 0) if policy else 0
    if ot_minimum is None:
        ot_minimum = 0

    qualified = extra_minutes if extra_minutes >= ot_minimum else 0
    payable = qualified

    max_ot = getattr(policy, "max_ot_minutes_per_day", None) if policy else None
    if max_ot is not None:
        payable = min(qualified, max_ot)

    allow_ot = getattr(policy, "allow_overtime", True) if policy else True
    if allow_ot is None:
        allow_ot = True
    if not allow_ot and (payable > 0 or qualified > 0):
        qualified = 0
        payable = 0
        explanation += " Overtime disabled by policy."

    allow_wfh_ot = getattr(policy, "allow_wfh_overtime", False) if policy else False
    if work_mode == "WFH" and not allow_wfh_ot and (payable > 0 or qualified > 0):
        qualified = 0
        payable = 0
        explanation += " Extra minutes stay unpayable until a supervisor authorizes overtime (N20)."

    return DailyRollupDecision(
        status=tentative_status,
        worked_ratio=ratio,
        worked_minutes=pairing.total_worked_minutes,
        scheduled_minutes=pairing.total_scheduled_minutes,
        late_minutes=pairing.total_late_minutes,
        early_exit_minutes=pairing.total_early_exit_minutes,
        overtime_minutes=payable,
        raw_overtime_minutes=qualified,
        is_single_punch=False,
        anomaly_code=None,
        explanation=explanation,
    )
