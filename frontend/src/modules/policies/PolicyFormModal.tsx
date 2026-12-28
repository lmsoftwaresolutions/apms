import { FormEvent, ReactNode, useEffect, useState } from "react";
import {
  api,
  AttendancePolicy,
  ExtraHoursUnit,
  LatePenaltyAction,
  LeaveType,
  OtApprovalMode,
  PolicyVersion,
  PolicyWriteInput,
} from "../../api";
import { Button } from "../../components/common/Button";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";

const OT_MODES: { value: OtApprovalMode; label: string }[] = [
  { value: "ALWAYS_REQUIRE_APPROVAL", label: "Always require approval" },
  { value: "AUTO_APPROVE_ALL", label: "Auto-approve all" },
  { value: "AUTO_APPROVE_BELOW_THRESHOLD", label: "Auto-approve below a threshold" },
  { value: "WFH_ONLY", label: "Work from home only" },
  { value: "THRESHOLD_BASED", label: "Threshold based" },
  { value: "DISABLED", label: "Disabled" },
];

type Draft = {
  code: string;
  name: string;
  description: string;
  isActive: boolean;
  lateArrival: string;
  earlyDeparture: string;
  earlyArrivalIgnore: string;
  lateDepartureIgnore: string;
  halfDayLateCutoff: string;
  absentLateCutoff: string;
  otMinimum: string;
  otMultiplier: string;
  extraAmount: string;
  extraUnit: "" | ExtraHoursUnit;
  maxOtPerDay: string;
  inOutRule: "FIRST_IN_LAST_OUT" | "ALL_IN_OUT";
  allowWfh: boolean;
  wfhAuto: boolean;
  wfhWeeklyQuota: string;
  wfhQuota: string;
  wfhWeekStartDay: "MONDAY" | "TUESDAY" | "WEDNESDAY" | "THURSDAY" | "FRIDAY" | "SATURDAY" | "SUNDAY";
  wfhRequireLocation: boolean;
  allowOvertime: boolean;
  overtimeAuto: boolean;
  allowWfhOvertime: boolean;
  wfhOtRequiresApproval: boolean;
  otMode: OtApprovalMode;
  otThreshold: string;
  quarterlyCap: string;
  compOff: string;
  freeLates: string;
  latePenalty: LatePenaltyAction;
  leaveTypeId: string;
};

const EMPTY_DRAFT: Draft = {
  code: "",
  name: "",
  description: "",
  isActive: true,
  lateArrival: "0",
  earlyDeparture: "0",
  earlyArrivalIgnore: "0",
  lateDepartureIgnore: "0",
  halfDayLateCutoff: "",
  absentLateCutoff: "",
  otMinimum: "",
  otMultiplier: "",
  extraAmount: "",
  extraUnit: "",
  maxOtPerDay: "",
  inOutRule: "FIRST_IN_LAST_OUT",
  allowWfh: false,
  wfhAuto: false,
  wfhWeeklyQuota: "",
  wfhQuota: "",
  wfhWeekStartDay: "MONDAY",
  wfhRequireLocation: false,
  allowOvertime: true,
  overtimeAuto: false,
  allowWfhOvertime: false,
  wfhOtRequiresApproval: true,
  otMode: "ALWAYS_REQUIRE_APPROVAL",
  otThreshold: "",
  quarterlyCap: "",
  compOff: "",
  freeLates: "",
  latePenalty: "WARNING",
  leaveTypeId: "",
};

function textOf(value: string | number | null | undefined): string {
  if (value === null || value === undefined) return "";
  return String(value);
}

function fromPolicy(policy: AttendancePolicy): Draft {
  return {
    code: policy.code,
    name: policy.name,
    description: policy.description ?? "",
    isActive: policy.is_active,
    lateArrival: String(policy.late_arrival_allow_minutes),
    earlyDeparture: String(policy.early_departure_allow_minutes),
    earlyArrivalIgnore: String(policy.early_arrival_ignore_minutes),
    lateDepartureIgnore: String(policy.late_departure_ignore_minutes),
    halfDayLateCutoff: textOf(policy.half_day_late_cutoff_minutes),
    absentLateCutoff: textOf(policy.absent_late_cutoff_minutes),
    otMinimum: String(policy.ot_minimum_minutes),
    otMultiplier: textOf(policy.ot_multiplier),
    extraAmount: textOf(policy.extra_hours_amount),
    extraUnit: policy.extra_hours_amount_unit ?? "",
    maxOtPerDay: textOf(policy.max_ot_minutes_per_day),
    inOutRule: policy.in_out_rule,
    allowWfh: policy.allow_wfh,
    wfhAuto: policy.wfh_auto_approval_enabled,
    wfhWeeklyQuota: textOf(policy.wfh_weekly_auto_quota),
    wfhQuota: textOf(policy.wfh_monthly_auto_quota),
    wfhWeekStartDay: policy.wfh_week_start_day ?? "MONDAY",
    wfhRequireLocation: policy.wfh_require_location ?? false,
    allowOvertime: policy.allow_overtime,
    overtimeAuto: policy.overtime_auto_approval_enabled,
    allowWfhOvertime: policy.allow_wfh_overtime,
    wfhOtRequiresApproval: policy.wfh_ot_requires_approval,
    otMode: policy.ot_approval_mode,
    otThreshold: textOf(policy.ot_auto_approve_threshold_minutes),
    quarterlyCap: textOf(policy.quarterly_ot_cap_minutes),
    compOff: textOf(policy.comp_off_minutes_per_day),
    freeLates: String(policy.max_free_lates_per_month),
    latePenalty: policy.late_penalty_action,
    leaveTypeId: policy.late_penalty_leave_type_id ?? "",
  };
}

function requiredMinutes(label: string, value: string): number {
  const trimmed = value.trim();
  if (!trimmed) throw new Error(`${label} is required.`);
  const parsed = Number(trimmed);
  if (!Number.isInteger(parsed) || parsed < 0) {
    throw new Error(`${label} must be a whole number of minutes, 0 or more.`);
  }
  return parsed;
}

function optionalMinutes(label: string, value: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  if (!Number.isInteger(parsed) || parsed < 0) {
    throw new Error(`${label} must be a whole number of minutes, or left blank.`);
  }
  return parsed;
}

function optionalAmount(label: string, value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed < 0) {
    throw new Error(`${label} must be a number of 0 or more, or left blank.`);
  }
  return trimmed;
}

function buildPayload(draft: Draft, includeCode: boolean): PolicyWriteInput {
  const halfCutoff = optionalMinutes("Half-day late cutoff", draft.halfDayLateCutoff);
  const absentCutoff = optionalMinutes("Absent late cutoff", draft.absentLateCutoff);
  if (halfCutoff !== null && absentCutoff !== null && halfCutoff >= absentCutoff) {
    throw new Error("The half-day late cutoff must be less than the absent late cutoff.");
  }
  const extraAmount = optionalAmount("Extra-hours amount", draft.extraAmount);
  if (extraAmount && Number(extraAmount) > 0 && !draft.extraUnit) {
    throw new Error("Choose the extra-hours unit when an amount is entered.");
  }
  if (draft.extraUnit && (!extraAmount || Number(extraAmount) === 0)) {
    throw new Error("An extra-hours unit applies only when the amount is greater than zero.");
  }
  const otMinimum = draft.otMinimum.trim()
    ? requiredMinutes("Overtime minimum", draft.otMinimum)
    : 30;
  const freeLates = draft.freeLates.trim()
    ? requiredMinutes("Free lates per month", draft.freeLates)
    : 3;

  const payload: PolicyWriteInput = {
    name: draft.name.trim(),
    description: draft.description.trim() || null,
    is_active: draft.isActive,
    late_arrival_allow_minutes: requiredMinutes("Late arrival allowance", draft.lateArrival),
    early_departure_allow_minutes: requiredMinutes("Early departure allowance", draft.earlyDeparture),
    early_arrival_ignore_minutes: requiredMinutes("Early arrival ignore", draft.earlyArrivalIgnore),
    late_departure_ignore_minutes: requiredMinutes("Late departure ignore", draft.lateDepartureIgnore),
    half_day_late_cutoff_minutes: halfCutoff,
    absent_late_cutoff_minutes: absentCutoff,
    ot_minimum_minutes: otMinimum,
    ot_multiplier: optionalAmount("Overtime multiplier", draft.otMultiplier),
    extra_hours_amount: extraAmount,
    extra_hours_amount_unit: extraAmount && Number(extraAmount) > 0 ? draft.extraUnit || null : null,
    max_ot_minutes_per_day: optionalMinutes("Daily overtime cap", draft.maxOtPerDay),
    in_out_rule: draft.inOutRule,
    allow_wfh: draft.allowWfh,
    wfh_auto_approval_enabled: draft.wfhAuto,
    wfh_weekly_auto_quota: optionalMinutes("WFH weekly auto quota", draft.wfhWeeklyQuota),
    wfh_monthly_auto_quota: optionalMinutes("Work-from-home quota", draft.wfhQuota),
    wfh_week_start_day: draft.wfhWeekStartDay,
    wfh_require_location: draft.wfhRequireLocation,
    allow_overtime: draft.allowOvertime,
    overtime_auto_approval_enabled: draft.overtimeAuto,
    allow_wfh_overtime: draft.allowWfhOvertime,
    wfh_ot_requires_approval: draft.wfhOtRequiresApproval,
    ot_approval_mode: draft.otMode,
    ot_auto_approve_threshold_minutes: optionalMinutes("Auto-approve threshold", draft.otThreshold),
    quarterly_ot_cap_minutes: optionalMinutes("Quarterly overtime cap", draft.quarterlyCap),
    comp_off_minutes_per_day: (() => {
      const minutes = optionalMinutes("Comp-off minutes per day", draft.compOff);
      if (minutes === 0) throw new Error("Comp-off minutes must be greater than zero, or left blank.");
      return minutes;
    })(),
    max_free_lates_per_month: freeLates,
    late_penalty_action: draft.latePenalty,
    late_penalty_leave_type_id:
      draft.latePenalty === "DEDUCT_LEAVE_HALF_DAY" && draft.leaveTypeId ? draft.leaveTypeId : null,
  };
  if (includeCode) payload.code = draft.code.trim().toUpperCase();
  if (!payload.name || payload.name.length < 2) throw new Error("Name must be at least 2 characters.");
  if (includeCode && (!payload.code || payload.code.length < 2)) {
    throw new Error("Code must be at least 2 characters.");
  }
  return payload;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section style={{ display: "grid", gap: "0.75rem" }}>
      <h3 style={{ margin: 0, fontSize: "0.95rem" }}>{title}</h3>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.75rem" }}>
        {children}
      </div>
    </section>
  );
}

function todayLocalDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function PolicyFormModal({
  isOpen,
  policy,
  onClose,
  onSaved,
}: {
  isOpen: boolean;
  policy: AttendancePolicy | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [effectiveFrom, setEffectiveFrom] = useState(todayLocalDate);
  const [changeReason, setChangeReason] = useState("");
  const [leaveTypes, setLeaveTypes] = useState<LeaveType[]>([]);
  const [scheduledVersions, setScheduledVersions] = useState<PolicyVersion[]>([]);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    setError("");
    const today = todayLocalDate();
    setEffectiveFrom(today);
    setChangeReason("");
    setScheduledVersions([]);
    setDraft(policy ? fromPolicy(policy) : EMPTY_DRAFT);
    void api.leaveTypes().then(setLeaveTypes).catch(() => setLeaveTypes([]));
    if (policy) {
      void api
        .policyVersions(policy.id)
        .then((rows) => setScheduledVersions(rows.filter((v) => v.effective_from > today)))
        .catch(() => setScheduledVersions([]));
    }
  }, [isOpen, policy]);

  function set<K extends keyof Draft>(key: K, value: Draft[K]) {
    setDraft((current) => ({ ...current, [key]: value }));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const payload = buildPayload(draft, policy === null);
      if (policy) {
        await api.updatePolicy(policy.id, {
          ...payload,
          effective_from: effectiveFrom || undefined,
          change_reason: changeReason.trim() || undefined,
        });
      } else {
        await api.createPolicy(payload);
      }
      await onSaved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save the policy.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="xl"
      title={policy ? `Edit ${policy.code}` : "New attendance policy"}
      description="An employee policy sets grace, late penalties, and overtime rules. Day length is always derived from the employee's shift. Caps stay blank until you set them."
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="policy-form" variant="primary" loading={saving}>
            Save policy
          </Button>
        </>
      }
    >
      <form id="policy-form" onSubmit={handleSubmit} style={{ display: "grid", gap: "1.25rem" }}>
        {error ? <div className="alert alert-error">{error}</div> : null}
        {policy && scheduledVersions.length > 0 ? (
          <div
            style={{
              padding: "0.7rem 0.9rem",
              borderRadius: "0.5rem",
              border: "1px solid var(--border-default)",
              background: "var(--bg-active)",
              fontSize: "0.85rem",
              color: "var(--text-primary)",
            }}
          >
            Scheduled future version
            {scheduledVersions.length > 1 ? "s" : ""}:{" "}
            {scheduledVersions
              .map((v) => `v${v.version_number} (from ${v.effective_from})`)
              .join(", ")}
            . The form below shows today&apos;s active rules.
          </div>
        ) : null}
        {policy ? (
          <Section title="Version effective date">
            <Field label="Effective from" required>
              <input
                type="date"
                className="input"
                value={effectiveFrom}
                onChange={(e) => setEffectiveFrom(e.target.value)}
                required
              />
            </Field>
            <Field label="Change reason">
              <input
                className="input"
                placeholder="Optional note for version history"
                value={changeReason}
                onChange={(e) => setChangeReason(e.target.value)}
              />
            </Field>
            <div style={{ gridColumn: "1 / -1", fontSize: "0.8rem", color: "var(--text-muted)" }}>
              Rule changes create a new version starting on this date; the previous version closes the day before. For past dates, recalculate attendance manually.
            </div>
          </Section>
        ) : null}
        <Section title="Identity">
          <Field label="Code" required>
            <input
              className="input"
              value={draft.code}
              onChange={(e) => set("code", e.target.value.toUpperCase())}
              disabled={policy !== null}
              maxLength={30}
              required
            />
          </Field>
          <Field label="Name" required>
            <input
              className="input"
              value={draft.name}
              onChange={(e) => set("name", e.target.value)}
              maxLength={120}
              required
            />
          </Field>
          <Field label="Description">
            <input
              className="input"
              value={draft.description}
              onChange={(e) => set("description", e.target.value)}
            />
          </Field>
          <Field label="Status">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input
                type="checkbox"
                checked={draft.isActive}
                onChange={(e) => set("isActive", e.target.checked)}
              />
              Active
            </label>
          </Field>
        </Section>
        <Section title="Late cutoffs">
          <Field label="Half-day late cutoff (minutes)" help="Optional. Leave blank when late arrival does not force a half day.">
            <input
              className="input"
              inputMode="numeric"
              value={draft.halfDayLateCutoff}
              onChange={(e) => set("halfDayLateCutoff", e.target.value)}
            />
          </Field>
          <Field label="Absent late cutoff (minutes)" help="Optional. Must be greater than the half-day cutoff when both are set.">
            <input
              className="input"
              inputMode="numeric"
              value={draft.absentLateCutoff}
              onChange={(e) => set("absentLateCutoff", e.target.value)}
            />
          </Field>
        </Section>
        <Section title="Grace and ignore windows">
          <Field label="Late arrival allowance (minutes)">
            <input className="input" inputMode="numeric" value={draft.lateArrival} onChange={(e) => set("lateArrival", e.target.value)} />
          </Field>
          <Field label="Early departure allowance (minutes)">
            <input className="input" inputMode="numeric" value={draft.earlyDeparture} onChange={(e) => set("earlyDeparture", e.target.value)} />
          </Field>
          <Field label="Ignore early arrival (minutes)">
            <input className="input" inputMode="numeric" value={draft.earlyArrivalIgnore} onChange={(e) => set("earlyArrivalIgnore", e.target.value)} />
          </Field>
          <Field label="Ignore late departure (minutes)">
            <input className="input" inputMode="numeric" value={draft.lateDepartureIgnore} onChange={(e) => set("lateDepartureIgnore", e.target.value)} />
          </Field>
        </Section>
        <Section title="Punch pairing">
          <Field label="In and out rule">
            <select
              className="select"
              value={draft.inOutRule}
              onChange={(e) => set("inOutRule", e.target.value as Draft["inOutRule"])}
            >
              <option value="FIRST_IN_LAST_OUT">First in, last out</option>
              <option value="ALL_IN_OUT">All in and out pairs</option>
            </select>
          </Field>
        </Section>
        <Section title="Overtime and comp-off">
          {draft.allowOvertime &&
          !(Number(draft.otMultiplier) > 0) &&
          !(Number(draft.extraAmount) > 0 && draft.extraUnit) ? (
            <div
              style={{
                gridColumn: "1 / -1",
                padding: "0.65rem 0.85rem",
                borderRadius: "0.5rem",
                border: "1px solid var(--border-default)",
                background: "var(--bg-active)",
                fontSize: "0.82rem",
                color: "var(--text-primary)",
              }}
            >
              No overtime pay rate is set — extra hours will still show on attendance records, but no overtime approval request will be created until you set a multiplier or an extra-hours amount with a unit.
            </div>
          ) : null}
          <Field label="Minimum overtime (minutes)" help="Blank uses 30 minutes, the existing policy default.">
            <input className="input" inputMode="numeric" value={draft.otMinimum} onChange={(e) => set("otMinimum", e.target.value)} />
          </Field>
          <Field label="Overtime multiplier" help="Leave blank. This is a tenant value, not a fixed rate.">
            <input className="input" inputMode="decimal" value={draft.otMultiplier} onChange={(e) => set("otMultiplier", e.target.value)} />
          </Field>
          <Field label="Extra-hours amount">
            <input className="input" inputMode="decimal" value={draft.extraAmount} onChange={(e) => set("extraAmount", e.target.value)} />
          </Field>
          <Field label="Extra-hours unit">
            <select
              className="select"
              value={draft.extraUnit}
              onChange={(e) => set("extraUnit", e.target.value as Draft["extraUnit"])}
            >
              <option value="">None</option>
              <option value="MINUTE">Per minute</option>
              <option value="HOUR">Per hour</option>
              <option value="DAY">Per day</option>
            </select>
          </Field>
          <Field label="Daily overtime cap (minutes)" help="Optional. Leave blank for no daily cap.">
            <input className="input" inputMode="numeric" value={draft.maxOtPerDay} onChange={(e) => set("maxOtPerDay", e.target.value)} />
          </Field>
          <Field label="Quarterly overtime cap (minutes)" help="Optional. Leave blank for no quarterly cap.">
            <input className="input" inputMode="numeric" value={draft.quarterlyCap} onChange={(e) => set("quarterlyCap", e.target.value)} />
          </Field>
          <Field label="Comp-off minutes per day" help="Optional. Leave blank until this policy grants comp-off.">
            <input className="input" inputMode="numeric" value={draft.compOff} onChange={(e) => set("compOff", e.target.value)} />
          </Field>
          <Field label="Approval mode">
            <select className="select" value={draft.otMode} onChange={(e) => set("otMode", e.target.value as OtApprovalMode)}>
              {OT_MODES.map((mode) => (
                <option key={mode.value} value={mode.value}>
                  {mode.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Auto-approve below (minutes)">
            <input className="input" inputMode="numeric" value={draft.otThreshold} onChange={(e) => set("otThreshold", e.target.value)} />
          </Field>
          <Field label="Allow overtime">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input type="checkbox" checked={draft.allowOvertime} onChange={(e) => set("allowOvertime", e.target.checked)} />
              Overtime can be requested
            </label>
          </Field>
          <Field label="Overtime auto-approval">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input type="checkbox" checked={draft.overtimeAuto} onChange={(e) => set("overtimeAuto", e.target.checked)} />
              Enabled
            </label>
          </Field>
          <Field label="Work-from-home overtime">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input type="checkbox" checked={draft.allowWfhOvertime} onChange={(e) => set("allowWfhOvertime", e.target.checked)} />
              Allowed
            </label>
          </Field>
          <Field label="WFH overtime approval">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input
                type="checkbox"
                checked={draft.wfhOtRequiresApproval}
                onChange={(e) => set("wfhOtRequiresApproval", e.target.checked)}
              />
              Requires approval
            </label>
          </Field>
        </Section>
        <Section title="Work from home and late penalty">
          <Field label="Allow work from home">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input type="checkbox" checked={draft.allowWfh} onChange={(e) => set("allowWfh", e.target.checked)} />
              Allowed
            </label>
          </Field>
          <Field label="WFH auto-approval">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input type="checkbox" checked={draft.wfhAuto} onChange={(e) => set("wfhAuto", e.target.checked)} />
              Enabled
            </label>
          </Field>
          <Field label="WFH weekly auto quota" help="Optional. Leave blank for no weekly automatic quota.">
            <input className="input" inputMode="numeric" value={draft.wfhWeeklyQuota} onChange={(e) => set("wfhWeeklyQuota", e.target.value)} />
          </Field>
          <Field label="WFH monthly auto quota" help="Optional. If both weekly and monthly are set, both limits must have room.">
            <input className="input" inputMode="numeric" value={draft.wfhQuota} onChange={(e) => set("wfhQuota", e.target.value)} />
          </Field>
          <Field label="WFH week start day" help="Start day used to calculate the weekly WFH quota window.">
            <select
              className="select"
              value={draft.wfhWeekStartDay}
              onChange={(e) => set("wfhWeekStartDay", e.target.value as Draft["wfhWeekStartDay"])}
            >
              <option value="MONDAY">Monday</option>
              <option value="TUESDAY">Tuesday</option>
              <option value="WEDNESDAY">Wednesday</option>
              <option value="THURSDAY">Thursday</option>
              <option value="FRIDAY">Friday</option>
              <option value="SATURDAY">Saturday</option>
              <option value="SUNDAY">Sunday</option>
            </select>
          </Field>
          <Field label="Require location for WFH punch" help="When enabled, GPS coordinates are required on remote WFH check-in/out.">
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
              <input
                type="checkbox"
                checked={draft.wfhRequireLocation}
                onChange={(e) => set("wfhRequireLocation", e.target.checked)}
              />
              Required
            </label>
          </Field>
          <Field label="Free lates per month" help="Blank uses 3, the existing policy default.">
            <input className="input" inputMode="numeric" value={draft.freeLates} onChange={(e) => set("freeLates", e.target.value)} />
          </Field>
          <Field label="Late penalty">
            <select
              className="select"
              value={draft.latePenalty}
              onChange={(e) => set("latePenalty", e.target.value as LatePenaltyAction)}
            >
              <option value="WARNING">Warning</option>
              <option value="DEDUCT_LEAVE_HALF_DAY">Deduct half day of leave</option>
              <option value="LOSS_OF_PAY">Loss of pay</option>
            </select>
          </Field>
          {draft.latePenalty === "DEDUCT_LEAVE_HALF_DAY" ? (
            <Field label="Leave type for the deduction">
              <select className="select" value={draft.leaveTypeId} onChange={(e) => set("leaveTypeId", e.target.value)}>
                <option value="">Choose a leave type</option>
                {leaveTypes.map((leaveType) => (
                  <option key={leaveType.id} value={leaveType.id}>
                    {leaveType.code} — {leaveType.name}
                  </option>
                ))}
              </select>
            </Field>
          ) : null}
        </Section>
      </form>
    </Modal>
  );
}
