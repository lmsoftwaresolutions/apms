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

type FormTab = "basics" | "grace" | "overtime" | "wfh";
type PayRateBasis = "NONE" | "MULTIPLIER" | "FIXED";

const CLEAN_OT_MODES: { value: OtApprovalMode; label: string }[] = [
  { value: "ALWAYS_REQUIRE_APPROVAL", label: "Always require approval" },
  { value: "AUTO_APPROVE_ALL", label: "Auto-approve all" },
  { value: "AUTO_APPROVE_BELOW_THRESHOLD", label: "Auto-approve below threshold" },
];

const LEGACY_OT_MODE_LABELS: Partial<Record<OtApprovalMode, string>> = {
  WFH_ONLY: "Work from home only (legacy)",
  THRESHOLD_BASED: "Threshold based (legacy)",
  DISABLED: "Disabled (legacy)",
};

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
  payRateBasis: PayRateBasis;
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
  payRateBasis: "NONE",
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

function detectPayRateBasis(policy: AttendancePolicy): PayRateBasis {
  if (policy.extra_hours_amount && Number(policy.extra_hours_amount) > 0) return "FIXED";
  if (policy.ot_multiplier && Number(policy.ot_multiplier) > 0) return "MULTIPLIER";
  return "NONE";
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
    payRateBasis: detectPayRateBasis(policy),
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

function isThresholdMode(mode: OtApprovalMode): boolean {
  return mode === "AUTO_APPROVE_BELOW_THRESHOLD" || mode === "THRESHOLD_BASED";
}

function buildPayload(draft: Draft, includeCode: boolean): PolicyWriteInput {
  const halfCutoff = optionalMinutes("Half-day late cutoff", draft.halfDayLateCutoff);
  const absentCutoff = optionalMinutes("Absent late cutoff", draft.absentLateCutoff);
  if (halfCutoff !== null && absentCutoff !== null && halfCutoff >= absentCutoff) {
    throw new Error("The half-day late cutoff must be less than the absent late cutoff.");
  }

  let otMultiplier: string | null = null;
  let extraAmount: string | null = null;
  let extraUnit: ExtraHoursUnit | null = null;

  if (draft.payRateBasis === "MULTIPLIER") {
    otMultiplier = optionalAmount("Overtime multiplier", draft.otMultiplier);
  } else if (draft.payRateBasis === "FIXED") {
    extraAmount = optionalAmount("Extra-hours amount", draft.extraAmount);
    if (extraAmount && Number(extraAmount) > 0 && !draft.extraUnit) {
      throw new Error("Choose the extra-hours unit when an amount is entered.");
    }
    if (draft.extraUnit && (!extraAmount || Number(extraAmount) === 0)) {
      throw new Error("An extra-hours unit applies only when the amount is greater than zero.");
    }
    extraUnit = extraAmount && Number(extraAmount) > 0 ? (draft.extraUnit || null) : null;
  }

  const otMinimum = draft.otMinimum.trim()
    ? requiredMinutes("Overtime minimum", draft.otMinimum)
    : 30;
  const freeLates = draft.freeLates.trim()
    ? requiredMinutes("Free lates per month", draft.freeLates)
    : 3;

  const weeklyQuota = optionalMinutes("WFH weekly auto quota", draft.wfhWeeklyQuota);
  const monthlyQuota = optionalMinutes("WFH monthly auto quota", draft.wfhQuota);
  const otThreshold = isThresholdMode(draft.otMode)
    ? optionalMinutes("Auto-approve threshold", draft.otThreshold)
    : null;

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
    ot_multiplier: otMultiplier,
    extra_hours_amount: extraAmount,
    extra_hours_amount_unit: extraUnit,
    max_ot_minutes_per_day: optionalMinutes("Daily overtime cap", draft.maxOtPerDay),
    in_out_rule: draft.inOutRule,
    allow_wfh: draft.allowWfh,
    wfh_auto_approval_enabled: draft.allowWfh ? draft.wfhAuto : false,
    wfh_weekly_auto_quota: draft.allowWfh ? weeklyQuota : null,
    wfh_monthly_auto_quota: draft.allowWfh ? monthlyQuota : null,
    wfh_week_start_day: draft.wfhWeekStartDay,
    wfh_require_location: draft.allowWfh ? draft.wfhRequireLocation : false,
    allow_overtime: draft.allowOvertime,
    overtime_auto_approval_enabled: draft.allowOvertime ? draft.overtimeAuto : false,
    allow_wfh_overtime: draft.allowOvertime ? draft.allowWfhOvertime : false,
    wfh_ot_requires_approval: draft.wfhOtRequiresApproval,
    ot_approval_mode: draft.otMode,
    ot_auto_approve_threshold_minutes: draft.allowOvertime && draft.overtimeAuto ? otThreshold : null,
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
      <h3 style={{ margin: 0, fontSize: "0.9rem", fontWeight: 600 }}>{title}</h3>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.75rem" }}>
        {children}
      </div>
    </section>
  );
}

function Notice({ children }: { children: ReactNode }) {
  return (
    <div
      style={{
        padding: "0.65rem 0.85rem",
        borderRadius: "0.5rem",
        border: "1px solid var(--border-default)",
        background: "var(--bg-active)",
        fontSize: "0.82rem",
        color: "var(--text-primary)",
      }}
    >
      {children}
    </div>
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
  const [activeTab, setActiveTab] = useState<FormTab>("basics");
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
    setActiveTab("basics");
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
      const msg = err instanceof Error ? err.message : "Could not save the policy.";
      setError(msg);
      if (msg.startsWith("Code ") || msg.startsWith("Name ")) {
        setActiveTab("basics");
      }
    } finally {
      setSaving(false);
    }
  }

  const missingOtRate =
    draft.allowOvertime &&
    (draft.payRateBasis === "NONE" ||
      (draft.payRateBasis === "MULTIPLIER" && !(Number(draft.otMultiplier) > 0)) ||
      (draft.payRateBasis === "FIXED" && !(Number(draft.extraAmount) > 0 && draft.extraUnit)));

  const missingWfhQuota =
    draft.allowWfh &&
    draft.wfhAuto &&
    !draft.wfhWeeklyQuota.trim() &&
    !draft.wfhQuota.trim();

  const missingThreshold =
    draft.allowOvertime &&
    draft.overtimeAuto &&
    isThresholdMode(draft.otMode) &&
    !draft.otThreshold.trim();

  const modeOptions = LEGACY_OT_MODE_LABELS[draft.otMode]
    ? [...CLEAN_OT_MODES, { value: draft.otMode, label: LEGACY_OT_MODE_LABELS[draft.otMode]! }]
    : CLEAN_OT_MODES;

  const tabs: { id: FormTab; label: string; warn?: boolean }[] = [
    { id: "basics", label: "Basics" },
    { id: "grace", label: "Grace & Penalties" },
    { id: "overtime", label: "Overtime & Comp-Off", warn: missingOtRate || missingThreshold },
    { id: "wfh", label: "Work From Home", warn: missingWfhQuota },
  ];

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="xl"
      title={policy ? `Edit ${policy.code}` : "New attendance policy"}
      description="Day length is always derived from the employee's shift. Rule changes create a new effective-dated version."
      footer={
        <>
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="policy-form" variant="primary" loading={saving}>
            {policy ? "Save version" : "Create policy"}
          </Button>
        </>
      }
    >
      <form id="policy-form" noValidate onSubmit={handleSubmit} style={{ display: "grid", gap: "1rem" }}>
        {error ? <div className="alert alert-error">{error}</div> : null}

        {policy ? (
          <div
            style={{
              display: "grid",
              gap: "0.75rem",
              padding: "0.85rem",
              borderRadius: "0.5rem",
              border: "1px solid var(--border-default)",
              background: "var(--bg-surface)",
            }}
          >
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.75rem" }}>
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
            </div>
            {scheduledVersions.length > 0 ? (
              <Notice>
                Scheduled future version{scheduledVersions.length > 1 ? "s" : ""}:{" "}
                {scheduledVersions
                  .map((v) => `v${v.version_number} (from ${v.effective_from})`)
                  .join(", ")}
                . The form below shows today&apos;s active rules.
              </Notice>
            ) : (
              <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                Rule changes create a new version starting on this date; the previous version closes the day before.
              </div>
            )}
          </div>
        ) : null}

        {/* Modal section tabs */}
        <div
          role="tablist"
          aria-label="Policy form sections"
          style={{
            display: "flex",
            gap: "0.25rem",
            borderBottom: "1px solid var(--border-default)",
            overflowX: "auto",
            whiteSpace: "nowrap",
          }}
        >
          {tabs.map((tab) => {
            const isActive = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => setActiveTab(tab.id)}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.4rem",
                  padding: "0.6rem 0.9rem",
                  fontSize: "0.85rem",
                  fontWeight: isActive ? 600 : 500,
                  border: "none",
                  borderBottom: isActive ? "2px solid var(--color-primary)" : "2px solid transparent",
                  background: "transparent",
                  color: isActive ? "var(--color-primary)" : "var(--text-muted)",
                  cursor: "pointer",
                }}
              >
                {tab.label}
                {tab.warn ? (
                  <span
                    aria-label="Needs attention"
                    style={{
                      width: "7px",
                      height: "7px",
                      borderRadius: "9999px",
                      background: "var(--color-warning, #d97706)",
                    }}
                  />
                ) : null}
              </button>
            );
          })}
        </div>

        {/* TAB 1: BASICS */}
        {activeTab === "basics" ? (
          <div style={{ display: "grid", gap: "1rem" }}>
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
          </div>
        ) : null}

        {/* TAB 2: GRACE & PENALTIES */}
        {activeTab === "grace" ? (
          <div style={{ display: "grid", gap: "1.1rem" }}>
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
            <Section title="Monthly late penalty">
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
          </div>
        ) : null}

        {/* TAB 3: OVERTIME & COMP-OFF */}
        {activeTab === "overtime" ? (
          <div style={{ display: "grid", gap: "1.1rem" }}>
            <Field label="Allow overtime">
              <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2rem" }}>
                <input
                  type="checkbox"
                  checked={draft.allowOvertime}
                  onChange={(e) => set("allowOvertime", e.target.checked)}
                />
                Overtime is enabled for this policy
              </label>
            </Field>

            {draft.allowOvertime ? (
              <>
                <Section title="Pay rate">
                  <Field label="Pay rate type">
                    <select
                      className="select"
                      value={draft.payRateBasis}
                      onChange={(e) => set("payRateBasis", e.target.value as PayRateBasis)}
                    >
                      <option value="NONE">None (no OT request created)</option>
                      <option value="MULTIPLIER">Multiplier (e.g. 1.5x)</option>
                      <option value="FIXED">Fixed amount per unit</option>
                    </select>
                  </Field>
                  {draft.payRateBasis === "MULTIPLIER" ? (
                    <Field label="Overtime multiplier" help="Tenant-configured multiplier applied to extra hours.">
                      <input
                        className="input"
                        inputMode="decimal"
                        placeholder="e.g. 1.5"
                        value={draft.otMultiplier}
                        onChange={(e) => set("otMultiplier", e.target.value)}
                      />
                    </Field>
                  ) : null}
                  {draft.payRateBasis === "FIXED" ? (
                    <>
                      <Field label="Extra-hours amount">
                        <input
                          className="input"
                          inputMode="decimal"
                          value={draft.extraAmount}
                          onChange={(e) => set("extraAmount", e.target.value)}
                        />
                      </Field>
                      <Field label="Extra-hours unit">
                        <select
                          className="select"
                          value={draft.extraUnit}
                          onChange={(e) => set("extraUnit", e.target.value as Draft["extraUnit"])}
                        >
                          <option value="">Choose unit</option>
                          <option value="MINUTE">Per minute</option>
                          <option value="HOUR">Per hour</option>
                          <option value="DAY">Per day</option>
                        </select>
                      </Field>
                    </>
                  ) : null}
                </Section>

                {missingOtRate ? (
                  <Notice>
                    No overtime pay rate is set — extra hours will still show on attendance records, but no overtime approval request will be created until you choose a multiplier or fixed amount with a unit.
                  </Notice>
                ) : null}

                <Section title="Thresholds and caps">
                  <Field label="Minimum overtime (minutes)" help="Blank uses 30 minutes.">
                    <input className="input" inputMode="numeric" value={draft.otMinimum} onChange={(e) => set("otMinimum", e.target.value)} />
                  </Field>
                  <Field label="Daily overtime cap (minutes)" help="Optional. Leave blank for no daily cap.">
                    <input className="input" inputMode="numeric" value={draft.maxOtPerDay} onChange={(e) => set("maxOtPerDay", e.target.value)} />
                  </Field>
                  <Field label="Quarterly overtime cap (minutes)" help="Optional. Leave blank for no quarterly cap.">
                    <input className="input" inputMode="numeric" value={draft.quarterlyCap} onChange={(e) => set("quarterlyCap", e.target.value)} />
                  </Field>
                  <Field label="Comp-off minutes per day" help="Optional. Required only before converting OT to comp-off.">
                    <input className="input" inputMode="numeric" value={draft.compOff} onChange={(e) => set("compOff", e.target.value)} />
                  </Field>
                </Section>

                <Section title="Auto-approval">
                  <Field label="Overtime auto-approval">
                    <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
                      <input
                        type="checkbox"
                        checked={draft.overtimeAuto}
                        onChange={(e) => set("overtimeAuto", e.target.checked)}
                      />
                      Enabled
                    </label>
                  </Field>
                  {draft.overtimeAuto ? (
                    <>
                      <Field label="Approval mode">
                        <select
                          className="select"
                          value={draft.otMode}
                          onChange={(e) => set("otMode", e.target.value as OtApprovalMode)}
                        >
                          {modeOptions.map((mode) => (
                            <option key={mode.value} value={mode.value}>
                              {mode.label}
                            </option>
                          ))}
                        </select>
                      </Field>
                      {isThresholdMode(draft.otMode) ? (
                        <Field label="Auto-approve below (minutes)" help="Records above this go to supervisor review.">
                          <input
                            className="input"
                            inputMode="numeric"
                            value={draft.otThreshold}
                            onChange={(e) => set("otThreshold", e.target.value)}
                          />
                        </Field>
                      ) : null}
                    </>
                  ) : null}
                </Section>

                {missingThreshold ? (
                  <Notice>
                    Set an auto-approve threshold (minutes) — while blank, all overtime records will stay pending for supervisor review.
                  </Notice>
                ) : null}

                <Section title="Work-from-home overtime">
                  <Field label="Allow WFH overtime">
                    <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
                      <input
                        type="checkbox"
                        checked={draft.allowWfhOvertime}
                        onChange={(e) => set("allowWfhOvertime", e.target.checked)}
                      />
                      Allowed on WFH days
                    </label>
                  </Field>
                  {draft.allowWfhOvertime ? (
                    <Field label="WFH overtime approval">
                      <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
                        <input
                          type="checkbox"
                          checked={draft.wfhOtRequiresApproval}
                          onChange={(e) => set("wfhOtRequiresApproval", e.target.checked)}
                        />
                        Always require supervisor approval
                      </label>
                    </Field>
                  ) : null}
                </Section>
              </>
            ) : (
              <Notice>Overtime is disabled for this policy — extra hours will not qualify or generate OT requests.</Notice>
            )}
          </div>
        ) : null}

        {/* TAB 4: WORK FROM HOME */}
        {activeTab === "wfh" ? (
          <div style={{ display: "grid", gap: "1.1rem" }}>
            <Field label="Allow work from home">
              <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2rem" }}>
                <input
                  type="checkbox"
                  checked={draft.allowWfh}
                  onChange={(e) => set("allowWfh", e.target.checked)}
                />
                Employees can apply for WFH
              </label>
            </Field>

            {draft.allowWfh ? (
              <>
                <Section title="Punch & location">
                  <Field label="Require GPS location" help="When enabled, GPS coordinates are required on remote WFH check-in/out.">
                    <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
                      <input
                        type="checkbox"
                        checked={draft.wfhRequireLocation}
                        onChange={(e) => set("wfhRequireLocation", e.target.checked)}
                      />
                      Required
                    </label>
                  </Field>
                </Section>

                <Section title="Auto-approval quotas">
                  <Field label="WFH auto-approval">
                    <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", minHeight: "2.4rem" }}>
                      <input
                        type="checkbox"
                        checked={draft.wfhAuto}
                        onChange={(e) => set("wfhAuto", e.target.checked)}
                      />
                      Enabled
                    </label>
                  </Field>
                  {draft.wfhAuto ? (
                    <>
                      <Field label="Weekly auto quota (days)" help="Optional. Leave blank for no weekly limit.">
                        <input
                          className="input"
                          inputMode="numeric"
                          value={draft.wfhWeeklyQuota}
                          onChange={(e) => set("wfhWeeklyQuota", e.target.value)}
                        />
                      </Field>
                      <Field label="Monthly auto quota (days)" help="Inclusive of weekly quota — both limits must have room.">
                        <input
                          className="input"
                          inputMode="numeric"
                          value={draft.wfhQuota}
                          onChange={(e) => set("wfhQuota", e.target.value)}
                        />
                      </Field>
                      <Field label="Week starts on">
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
                    </>
                  ) : null}
                </Section>

                {missingWfhQuota ? (
                  <Notice>
                    Set at least a weekly or monthly quota — while both are blank, all WFH requests will stay pending for supervisor approval.
                  </Notice>
                ) : null}
              </>
            ) : (
              <Notice>Work from home is disabled for this policy — new WFH requests will be rejected.</Notice>
            )}
          </div>
        ) : null}
      </form>
    </Modal>
  );
}
