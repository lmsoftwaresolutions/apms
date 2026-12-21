import { useEffect, useState } from "react";
import { AlertCircle, Check, Clock, Code2, Copy, FileText, ShieldCheck } from "lucide-react";
import { api, AttendanceTrace, DailyAttendanceRecord, Employee } from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { Modal } from "../../components/common/Modal";
import { Spinner } from "../../components/common/Spinner";
import { formatDuration } from "../shifts/shiftUtils";

export interface TraceInspectorModalProps {
  isOpen: boolean;
  onClose: () => void;
  record: DailyAttendanceRecord | null;
  employee: Employee | null;
}

type TraceSession = {
  session_order?: number;
  session_name?: string;
  scheduled_start?: string;
  scheduled_end?: string;
  scheduled_minutes?: number;
  window_start?: string;
  window_end?: string;
  matched_punches_count?: number;
  in_punch?: string | null;
  out_punch?: string | null;
  pairs?: Array<{ in_punch?: string; out_punch?: string | null }>;
  worked_minutes?: number;
  break_minutes_deducted?: number;
  late_minutes?: number;
  early_exit_minutes?: number;
  session_eligibility?: string;
};

type TracePolicySnapshot = {
  name?: string | null;
  code?: string | null;
  is_active?: boolean;
  deleted_at?: string | null;
  late_arrival_allow_minutes?: number | null;
  early_departure_allow_minutes?: number | null;
  ot_minimum_minutes?: number | null;
  ot_approval_mode?: string | null;
  max_free_lates_per_month?: number | null;
  late_penalty_action?: string | null;
};

type TracePayload = {
  engine_version?: string;
  evaluated_at?: string;
  calendar_date?: string;
  work_mode?: string | null;
  session_target?: string | null;
  is_on_duty_waived?: boolean;
  wfh_ot_suppressed?: boolean;
  late_penalty?: {
    prior_late_count?: number;
    max_free_lates_per_month?: number;
    exceeded?: boolean;
    penalty_action?: string | null;
  } | null;
  policy_bands?: {
    mode?: string;
    present_threshold_minutes?: number;
    half_day_threshold_minutes?: number;
    theta_present?: number;
    theta_half_day?: number;
  };
  applied_policy?: TracePolicySnapshot | null;
  linked_policy?: TracePolicySnapshot | null;
  sessions?: TraceSession[];
  summary?: {
    explanation?: string;
    anomaly_code?: string | null;
    worked_ratio?: number;
    assigned_status?: string;
    holiday_is_paid?: boolean | null;
    weekly_off_paid?: boolean | null;
    overtime_minutes?: number;
    total_late_minutes?: number;
    total_worked_minutes?: number;
    total_scheduled_minutes?: number;
    mid_gap_minutes_excluded?: number;
    total_early_exit_minutes?: number;
    is_single_punch?: boolean;
  };
};

function formatIstTime(iso?: string | null): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function TraceInspectorModal({
  isOpen,
  onClose,
  record,
  employee,
}: TraceInspectorModalProps) {
  const [trace, setTrace] = useState<AttendanceTrace | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [viewMode, setViewMode] = useState<"breakdown" | "raw">("breakdown");

  useEffect(() => {
    if (!isOpen || !record) return;
    setLoading(true);
    setError("");
    setTrace(null);
    setCopied(false);
    setViewMode("breakdown");

    void api
      .attendanceTrace(record.id)
      .then((res) => setTrace(res))
      .catch((err) =>
        setError(err instanceof Error ? err.message : "Failed to load explanation trace"),
      )
      .finally(() => setLoading(false));
  }, [isOpen, record?.id]);

  if (!record) return null;

  async function handleCopyJson() {
    if (!trace) return;
    try {
      await navigator.clipboard.writeText(JSON.stringify(trace.trace_payload, null, 2));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      /* ignore clipboard failures */
    }
  }

  const ratioPct = Math.round(record.worked_ratio * 100);
  const payload = (trace?.trace_payload ?? {}) as TracePayload;
  const summary = payload.summary;
  const sessions = Array.isArray(payload.sessions) ? payload.sessions : [];
  const bands = payload.policy_bands;
  const appliedPolicy = payload.applied_policy;
  const linkedPolicy = payload.linked_policy;
  const activePolicy = appliedPolicy ?? linkedPolicy;

  const workedMins = summary?.total_worked_minutes ?? record.worked_duration_minutes;
  const presentBar = bands?.present_threshold_minutes ?? record.scheduled_duration_minutes;
  const halfDayBar = bands?.half_day_threshold_minutes ?? Math.round(presentBar * 0.5);
  const progressPct = presentBar > 0 ? Math.min(100, Math.round((workedMins / presentBar) * 100)) : 0;

  const statusTone =
    record.status === "PRESENT"
      ? "var(--color-success)"
      : record.status === "HALF_DAY" || record.status === "NEEDS_REVIEW"
        ? "var(--color-warning)"
        : record.status === "ABSENT"
          ? "var(--color-danger)"
          : "var(--color-info)";

  const contextFlags: string[] = [];
  if (payload.work_mode) contextFlags.push(`Work Mode: ${payload.work_mode}`);
  if (payload.is_on_duty_waived) contextFlags.push("On-Duty Waived");
  if (payload.wfh_ot_suppressed) contextFlags.push("WFH OT Suppressed");
  if (summary?.holiday_is_paid != null) {
    contextFlags.push(summary.holiday_is_paid ? "Paid Holiday" : "Unpaid Holiday");
  }
  if (summary?.weekly_off_paid != null) {
    contextFlags.push(summary.weekly_off_paid ? "Paid Weekly Off" : "Unpaid Weekly Off");
  }
  if (summary?.is_single_punch) contextFlags.push("Single Punch");
  if (summary?.anomaly_code) contextFlags.push(`Anomaly: ${summary.anomaly_code}`);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
      title={
        <span style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <FileText size={18} color="var(--color-primary)" />
          Audit Explanation Trace
        </span>
      }
      description={
        employee
          ? `${employee.full_name} (${employee.employee_code}) • ${record.calendar_date}`
          : record.calendar_date
      }
      footer={
        <>
          {trace ? (
            <Button
              variant="secondary"
              size="sm"
              icon={copied ? <Check size={14} /> : <Copy size={14} />}
              onClick={() => void handleCopyJson()}
            >
              {copied ? "Copied JSON" : "Copy Raw JSON"}
            </Button>
          ) : null}
          <Button variant="primary" onClick={onClose}>
            Close
          </Button>
        </>
      }
    >
      {/* Deterministic Rollup Summary Strip */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))",
          gap: "0.65rem",
          marginBottom: "1rem",
        }}
      >
        <div
          style={{
            padding: "0.65rem",
            borderRadius: "var(--radius)",
            background: "var(--bg-subtle)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", textTransform: "uppercase" }}>
            Decision
          </div>
          <div style={{ marginTop: "0.25rem" }}>
            <Badge
              variant={
                record.status === "PRESENT"
                  ? "success"
                  : record.status === "HALF_DAY" || record.status === "NEEDS_REVIEW"
                    ? "warning"
                    : record.status === "ABSENT"
                      ? "danger"
                      : "info"
              }
            >
              {record.status}
            </Badge>
          </div>
        </div>

        <div
          style={{
            padding: "0.65rem",
            borderRadius: "var(--radius)",
            background: "var(--bg-subtle)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", textTransform: "uppercase" }}>
            Worked / Sched
          </div>
          <div style={{ fontWeight: 600, fontSize: "0.9rem", marginTop: "0.2rem" }}>
            {formatDuration(record.worked_duration_minutes)} /{" "}
            {formatDuration(record.scheduled_duration_minutes)}
          </div>
        </div>

        <div
          style={{
            padding: "0.65rem",
            borderRadius: "var(--radius)",
            background: "var(--bg-subtle)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", textTransform: "uppercase" }}>
            Worked Ratio
          </div>
          <div style={{ fontWeight: 600, fontSize: "0.9rem", marginTop: "0.2rem" }}>
            {ratioPct}% ({record.worked_ratio.toFixed(2)})
          </div>
        </div>

        <div
          style={{
            padding: "0.65rem",
            borderRadius: "var(--radius)",
            background: "var(--bg-subtle)",
            border: "1px solid var(--border-subtle)",
          }}
        >
          <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", textTransform: "uppercase" }}>
            Late / Early / OT
          </div>
          <div style={{ fontWeight: 600, fontSize: "0.85rem", marginTop: "0.2rem" }}>
            {record.late_minutes}m / {record.early_departure_minutes}m / {record.overtime_minutes}m
          </div>
        </div>
      </div>

      {loading ? (
        <div style={{ padding: "2rem", textAlign: "center" }}>
          <Spinner size="md" />
        </div>
      ) : error ? (
        <div className="alert alert-error">{error}</div>
      ) : trace ? (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
          {/* View Mode Switcher + Evaluated Timestamp */}
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: "0.5rem",
            }}
          >
            <div
              style={{
                display: "inline-flex",
                padding: "0.15rem",
                borderRadius: "var(--radius)",
                background: "var(--bg-subtle)",
                border: "1px solid var(--border-default)",
              }}
            >
              <button
                type="button"
                onClick={() => setViewMode("breakdown")}
                style={{
                  border: "none",
                  borderRadius: "calc(var(--radius) - 2px)",
                  padding: "0.3rem 0.7rem",
                  fontSize: "0.78rem",
                  fontWeight: 600,
                  cursor: "pointer",
                  background: viewMode === "breakdown" ? "var(--color-primary)" : "transparent",
                  color: viewMode === "breakdown" ? "#ffffff" : "var(--text-secondary)",
                }}
              >
                Breakdown
              </button>
              <button
                type="button"
                onClick={() => setViewMode("raw")}
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "0.3rem",
                  border: "none",
                  borderRadius: "calc(var(--radius) - 2px)",
                  padding: "0.3rem 0.7rem",
                  fontSize: "0.78rem",
                  fontWeight: 600,
                  cursor: "pointer",
                  background: viewMode === "raw" ? "var(--color-primary)" : "transparent",
                  color: viewMode === "raw" ? "#ffffff" : "var(--text-secondary)",
                }}
              >
                <Code2 size={13} />
                Raw JSON
              </button>
            </div>

            <span style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
              Evaluated:{" "}
              {new Date(trace.evaluated_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}
            </span>
          </div>

          {viewMode === "raw" ? (
            <pre
              style={{
                margin: 0,
                padding: "0.875rem",
                borderRadius: "var(--radius)",
                background: "var(--bg-subtle)",
                border: "1px solid var(--border-default)",
                fontSize: "0.78rem",
                maxHeight: "340px",
                overflow: "auto",
                fontFamily: "var(--font-mono)",
              }}
            >
              {JSON.stringify(trace.trace_payload, null, 2)}
            </pre>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              {/* 1. Plain-English Explanation Banner */}
              <div
                style={{
                  padding: "0.8rem 0.95rem",
                  borderRadius: "var(--radius)",
                  background: "var(--bg-subtle)",
                  border: "1px solid var(--border-default)",
                  borderLeft: `4px solid ${statusTone}`,
                  display: "flex",
                  flexDirection: "column",
                  gap: "0.45rem",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "0.4rem",
                    fontSize: "0.74rem",
                    fontWeight: 700,
                    textTransform: "uppercase",
                    letterSpacing: "0.04em",
                    color: "var(--text-muted)",
                  }}
                >
                  <AlertCircle size={14} color={statusTone} />
                  Why this status was assigned
                </div>
                <div style={{ fontSize: "0.9rem", fontWeight: 500, color: "var(--text-primary)", lineHeight: 1.45 }}>
                  {summary?.explanation || "No explanation recorded."}
                </div>
                {contextFlags.length > 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginTop: "0.15rem" }}>
                    {contextFlags.map((flag) => (
                      <Badge key={flag} variant="neutral" size="sm">
                        {flag}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>

              {/* 2. Session Breakdown */}
              <div
                style={{
                  borderRadius: "var(--radius)",
                  border: "1px solid var(--border-default)",
                  background: "var(--bg-surface)",
                  overflow: "hidden",
                }}
              >
                <div
                  style={{
                    padding: "0.6rem 0.9rem",
                    background: "var(--bg-subtle)",
                    borderBottom: "1px solid var(--border-subtle)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    fontSize: "0.78rem",
                    fontWeight: 600,
                    color: "var(--text-secondary)",
                  }}
                >
                  <span style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                    <Clock size={14} color="var(--color-primary)" />
                    Session Breakdown ({sessions.length})
                  </span>
                  {summary?.mid_gap_minutes_excluded ? (
                    <span style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                      Mid-gap excluded: {summary.mid_gap_minutes_excluded}m
                    </span>
                  ) : null}
                </div>

                {sessions.length === 0 ? (
                  <div style={{ padding: "0.85rem 0.9rem", fontSize: "0.84rem", color: "var(--text-muted)" }}>
                    No scheduled work sessions on this date (rest day, holiday, or cancelled shift).
                  </div>
                ) : (
                  <div style={{ display: "flex", flexDirection: "column" }}>
                    {sessions.map((s, idx) => {
                      const matchedCount = s.matched_punches_count ?? 0;
                      const eligibility = s.session_eligibility ?? "BELOW_MIN";
                      return (
                        <div
                          key={`${s.session_order ?? idx}-${s.session_name ?? "session"}`}
                          style={{
                            padding: "0.8rem 0.9rem",
                            borderTop: idx > 0 ? "1px solid var(--border-subtle)" : "none",
                            display: "flex",
                            flexDirection: "column",
                            gap: "0.5rem",
                          }}
                        >
                          <div
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              flexWrap: "wrap",
                              gap: "0.5rem",
                            }}
                          >
                            <div style={{ fontSize: "0.86rem", fontWeight: 600, color: "var(--text-primary)" }}>
                              {s.session_name || `Session ${s.session_order ?? idx + 1}`} ·{" "}
                              <span style={{ fontFamily: "var(--font-mono)", fontWeight: 500 }}>
                                {formatIstTime(s.scheduled_start)} – {formatIstTime(s.scheduled_end)}
                              </span>{" "}
                              <span style={{ color: "var(--text-muted)", fontWeight: 400, fontSize: "0.8rem" }}>
                                ({formatDuration(s.scheduled_minutes ?? 0)})
                              </span>
                            </div>
                            <Badge variant={eligibility === "COMPLETED" ? "success" : "danger"} size="sm">
                              {eligibility.replace("_", " ")}
                            </Badge>
                          </div>

                          <div
                            style={{
                              display: "grid",
                              gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
                              gap: "0.5rem",
                              fontSize: "0.8rem",
                            }}
                          >
                            <div>
                              <span style={{ color: "var(--text-muted)" }}>Punch Window: </span>
                              <span style={{ fontFamily: "var(--font-mono)", color: "var(--text-secondary)" }}>
                                {formatIstTime(s.window_start)} – {formatIstTime(s.window_end)}
                              </span>
                            </div>
                            <div>
                              <span style={{ color: "var(--text-muted)" }}>Matched Punches: </span>
                              {matchedCount === 0 ? (
                                <span style={{ color: "var(--text-secondary)" }}>No punches matched</span>
                              ) : matchedCount === 1 ? (
                                <span style={{ fontFamily: "var(--font-mono)", color: "var(--text-primary)", fontWeight: 600 }}>
                                  {formatIstTime(s.in_punch)} (1 punch)
                                </span>
                              ) : (
                                <span style={{ fontFamily: "var(--font-mono)", color: "var(--text-primary)", fontWeight: 600 }}>
                                  {formatIstTime(s.in_punch)} → {formatIstTime(s.out_punch)} ({matchedCount})
                                </span>
                              )}
                            </div>
                          </div>

                          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.85rem", fontSize: "0.77rem", color: "var(--text-muted)" }}>
                            <span>Worked: <strong style={{ color: "var(--text-primary)" }}>{s.worked_minutes ?? 0}m</strong></span>
                            <span>Break Deducted: <strong style={{ color: "var(--text-primary)" }}>{s.break_minutes_deducted ?? 0}m</strong></span>
                            <span>Late: <strong style={{ color: "var(--text-primary)" }}>{s.late_minutes ?? 0}m</strong></span>
                            <span>Early Exit: <strong style={{ color: "var(--text-primary)" }}>{s.early_exit_minutes ?? 0}m</strong></span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* 3. Decision Thresholds & Policy Applied */}
              <div
                style={{
                  borderRadius: "var(--radius)",
                  border: "1px solid var(--border-default)",
                  background: "var(--bg-surface)",
                  overflow: "hidden",
                }}
              >
                <div
                  style={{
                    padding: "0.6rem 0.9rem",
                    background: "var(--bg-subtle)",
                    borderBottom: "1px solid var(--border-subtle)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    fontSize: "0.78rem",
                    fontWeight: 600,
                    color: "var(--text-secondary)",
                  }}
                >
                  <span style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                    <ShieldCheck size={14} color="var(--color-primary)" />
                    Decision Thresholds & Policy
                  </span>
                  {bands?.mode ? (
                    <span style={{ fontSize: "0.72rem", fontFamily: "var(--font-mono)", color: "var(--text-muted)" }}>
                      {bands.mode}
                    </span>
                  ) : null}
                </div>

                <div
                  style={{
                    padding: "0.85rem 0.9rem",
                    display: "grid",
                    gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
                    gap: "1rem",
                  }}
                >
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8rem" }}>
                      <span style={{ color: "var(--text-muted)" }}>Present bar</span>
                      <span style={{ fontWeight: 600 }}>≥ {presentBar}m</span>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8rem" }}>
                      <span style={{ color: "var(--text-muted)" }}>Half-day bar</span>
                      <span style={{ fontWeight: 600 }}>≥ {halfDayBar}m</span>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8rem" }}>
                      <span style={{ color: "var(--text-muted)" }}>Worked</span>
                      <span style={{ fontWeight: 600 }}>{workedMins}m</span>
                    </div>
                    <div
                      style={{
                        height: 6,
                        borderRadius: "9999px",
                        background: "var(--bg-subtle)",
                        overflow: "hidden",
                        marginTop: "0.15rem",
                      }}
                    >
                      <div
                        style={{
                          height: "100%",
                          width: `${progressPct}%`,
                          background: statusTone,
                        }}
                      />
                    </div>
                  </div>

                  <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem", fontSize: "0.8rem" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                      <span style={{ color: "var(--text-muted)" }}>Policy</span>
                      <span style={{ fontWeight: 600, textAlign: "right" }}>
                        {activePolicy?.name
                          ? `${activePolicy.name}${appliedPolicy ? "" : " (Inactive — not applied)"}`
                          : "Default Engine Rules"}
                      </span>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                      <span style={{ color: "var(--text-muted)" }}>Late / Early Grace</span>
                      <span style={{ fontWeight: 600 }}>
                        {appliedPolicy
                          ? `${appliedPolicy.late_arrival_allow_minutes ?? 0}m / ${appliedPolicy.early_departure_allow_minutes ?? 0}m`
                          : "0m / 0m"}
                      </span>
                    </div>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                      <span style={{ color: "var(--text-muted)" }}>OT Minimum</span>
                      <span style={{ fontWeight: 600 }}>
                        {appliedPolicy ? `${appliedPolicy.ot_minimum_minutes ?? 0}m` : "0m"}
                      </span>
                    </div>
                    {payload.late_penalty ? (
                      <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                        <span style={{ color: "var(--text-muted)" }}>Monthly Late Count</span>
                        <span style={{ fontWeight: 600 }}>
                          {payload.late_penalty.prior_late_count ?? 0} /{" "}
                          {payload.late_penalty.max_free_lates_per_month ?? 0}
                          {payload.late_penalty.exceeded && payload.late_penalty.penalty_action
                            ? ` (${payload.late_penalty.penalty_action})`
                            : ""}
                        </span>
                      </div>
                    ) : null}
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      ) : null}
    </Modal>
  );
}
