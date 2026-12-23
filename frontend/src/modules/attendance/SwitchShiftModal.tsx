import { FormEvent, useEffect, useMemo, useState } from "react";
import { CalendarClock, Sparkles } from "lucide-react";
import {
  api,
  DatedShiftInstance,
  PunchEvent,
  ShiftTemplate,
  UnassignedPunch,
} from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { Spinner } from "../../components/common/Spinner";
import { useAuth } from "../../context/AuthContext";
import {
  formatIstHHMM,
  rankShiftTemplatesForPunches,
  shiftIsoDate,
} from "./anomalyResolution";

export interface SwitchShiftModalProps {
  punch: UnassignedPunch | null;
  templates: ShiftTemplate[];
  onClose: () => void;
  onResolved: () => Promise<void> | void;
}

export function SwitchShiftModal({
  punch,
  templates,
  onClose,
  onResolved,
}: SwitchShiftModalProps) {
  const { can } = useAuth();
  const canCreateRoster = can("roster.instance.create");
  const [applyPrevDay, setApplyPrevDay] = useState(false);
  const [dayPunches, setDayPunches] = useState<PunchEvent[]>([]);
  const [existingInstance, setExistingInstance] = useState<DatedShiftInstance | null>(null);
  const [selectedTemplateId, setSelectedTemplateId] = useState("");
  const [reason, setReason] = useState("Assigned worked shift from anomaly queue");
  const [loadingContext, setLoadingContext] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const targetDate = punch
    ? applyPrevDay
      ? shiftIsoDate(punch.calendar_date, -1)
      : punch.calendar_date
    : "";

  useEffect(() => {
    if (!punch) return;
    setApplyPrevDay(false);
    setReason("Assigned worked shift from anomaly queue");
    setError("");
  }, [punch?.punch_id]);

  useEffect(() => {
    if (!punch || !targetDate) return;
    let cancelled = false;
    setSelectedTemplateId("");
    setLoadingContext(true);
    setError("");

    const startUtc = new Date(`${shiftIsoDate(targetDate, -1)}T00:00:00+05:30`).toISOString();
    const endUtc = new Date(`${shiftIsoDate(targetDate, 1)}T23:59:59+05:30`).toISOString();

    Promise.all([
      api
        .punches({
          employee_id: punch.employee_id,
          start_time: startUtc,
          end_time: endUtc,
          status: "ACTIVE",
          limit: 50,
        })
        .catch(() => [] as PunchEvent[]),
      api
        .rosterInstances({
          employee_id: punch.employee_id,
          start_date: targetDate,
          end_date: targetDate,
        })
        .catch(() => [] as DatedShiftInstance[]),
    ])
      .then(([punches, instances]) => {
        if (cancelled) return;
        setDayPunches(punches);
        setExistingInstance(instances[0] ?? null);
      })
      .finally(() => {
        if (!cancelled) setLoadingContext(false);
      });

    return () => {
      cancelled = true;
    };
  }, [punch?.punch_id, punch?.employee_id, targetDate]);

  const rankedTemplates = useMemo(() => {
    if (!targetDate) return [];
    const punchIsos =
      dayPunches.length > 0
        ? dayPunches.map((p) => p.punch_time)
        : punch
          ? [punch.punch_time]
          : [];
    return rankShiftTemplatesForPunches(templates, punchIsos, targetDate);
  }, [templates, dayPunches, punch, targetDate]);

  useEffect(() => {
    if (rankedTemplates.length === 0) {
      setSelectedTemplateId("");
      return;
    }
    if (
      !selectedTemplateId ||
      !rankedTemplates.some((r) => r.template.id === selectedTemplateId)
    ) {
      setSelectedTemplateId(rankedTemplates[0].template.id);
    }
  }, [rankedTemplates, selectedTemplateId]);

  if (!punch) return null;

  const currentTpl = existingInstance?.shift_template_id
    ? templates.find((t) => t.id === existingInstance.shift_template_id)
    : null;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!punch || !selectedTemplateId || !targetDate) return;

    setSaving(true);
    setError("");
    try {
      if (existingInstance) {
        await api.overrideShiftInstance(existingInstance.id, {
          shift_template_id: selectedTemplateId,
          is_rest_day: false,
          reason: reason.trim() || "Shift switched from anomalies queue",
        });
      } else {
        await api.materializeRoster({
          employee_ids: [punch.employee_id],
          start_date: targetDate,
          days: 1,
          shift_template_id: selectedTemplateId,
        });
      }

      await api.publishRoster({
        start_date: targetDate,
        end_date: targetDate,
        employee_ids: [punch.employee_id],
      });

      await api.recalculateAttendance(punch.employee_id, targetDate);
      if (applyPrevDay && punch.calendar_date !== targetDate) {
        await api.recalculateAttendance(punch.employee_id, punch.calendar_date).catch(() => {});
      }

      await onResolved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to switch shift and recalculate.");
    } finally {
      setSaving(false);
    }
  }

  const missingCreatePerm = !loadingContext && existingInstance === null && !canCreateRoster;

  return (
    <Modal
      isOpen={Boolean(punch)}
      onClose={onClose}
      size="md"
      title={
        <span style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <CalendarClock size={18} color="var(--color-primary)" />
          Switch / Assign Shift & Recalculate
        </span>
      }
      description={`${punch.full_name} (${punch.employee_code}) • Target Date: ${targetDate}`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="switch-shift-form"
            variant="primary"
            loading={saving}
            disabled={!selectedTemplateId || loadingContext || missingCreatePerm}
          >
            Save & Recalculate
          </Button>
        </>
      }
    >
      <form
        id="switch-shift-form"
        onSubmit={(e) => void handleSubmit(e)}
        style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}
      >
        {error ? <div className="alert alert-error">{error}</div> : null}
        {missingCreatePerm ? (
          <div className="alert alert-error">
            Creating a new shift on an unscheduled day requires the <code>roster.instance.create</code> permission.
          </div>
        ) : null}

        {/* Employee's actual punches around this date */}
        <div
          style={{
            padding: "0.75rem",
            borderRadius: "var(--radius)",
            background: "var(--bg-subtle)",
            border: "1px solid var(--border-default)",
            display: "flex",
            flexDirection: "column",
            gap: "0.45rem",
          }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: "0.74rem", fontWeight: 700, textTransform: "uppercase", color: "var(--text-muted)" }}>
              Recorded Punches ({targetDate} ± 1d)
            </span>
            <span style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>
              Current:{" "}
              <strong>
                {existingInstance
                  ? existingInstance.is_rest_day
                    ? "Rest Day"
                    : currentTpl
                      ? `${currentTpl.code} (${currentTpl.name})`
                      : "Custom Shift"
                  : "Unscheduled"}
              </strong>
            </span>
          </div>

          {loadingContext ? (
            <div style={{ padding: "0.5rem 0" }}>
              <Spinner size="sm" />
            </div>
          ) : dayPunches.length === 0 ? (
            <div style={{ fontSize: "0.82rem", color: "var(--text-secondary)" }}>
              Punch at <strong style={{ fontFamily: "var(--font-mono)" }}>{formatIstHHMM(punch.punch_time)} IST</strong> ({punch.calendar_date})
            </div>
          ) : (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
              {dayPunches.map((dp) => {
                const dpDate = new Date(dp.punch_time).toLocaleDateString("en-CA", {
                  timeZone: "Asia/Kolkata",
                });
                const isThisPunch = dp.id === punch.punch_id;
                return (
                  <Badge
                    key={dp.id}
                    variant={isThisPunch ? "warning" : "neutral"}
                    size="sm"
                  >
                    {dpDate} {formatIstHHMM(dp.punch_time)} IST
                  </Badge>
                );
              })}
            </div>
          )}
        </div>

        <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.82rem", cursor: "pointer" }}>
          <input
            type="checkbox"
            checked={applyPrevDay}
            onChange={(e) => setApplyPrevDay(e.target.checked)}
          />
          <span>
            Apply to previous day (<strong>{shiftIsoDate(punch.calendar_date, -1)}</strong>) — use for post-midnight overnight shift punches
          </span>
        </label>

        <Field
          label="Select Shift Template"
          required
          help="Ranked by how many recorded punches fall inside each shift's window."
        >
          <select
            className="select"
            value={selectedTemplateId}
            onChange={(e) => setSelectedTemplateId(e.target.value)}
            required
          >
            {rankedTemplates.map((r) => {
              const first = r.template.sessions[0];
              const span = first
                ? `${first.start_time.slice(0, 5)}–${first.end_time.slice(0, 5)}`
                : "";
              const matchNote =
                r.totalPunches > 0
                  ? r.isBestMatch
                    ? ` ★ Best match (${r.matchedCount}/${r.totalPunches} punches)`
                    : ` (${r.matchedCount}/${r.totalPunches} punches)`
                  : "";
              return (
                <option key={r.template.id} value={r.template.id}>
                  {r.template.code} — {r.template.name} ({span}){matchNote}
                </option>
              );
            })}
          </select>
        </Field>

        {rankedTemplates[0]?.isBestMatch && (
          <div style={{ display: "flex", alignItems: "center", gap: "0.4rem", fontSize: "0.78rem", color: "var(--color-primary)" }}>
            <Sparkles size={14} />
            <span>
              Suggested: <strong>{rankedTemplates[0].template.code}</strong> fits{" "}
              {rankedTemplates[0].matchedCount} of {rankedTemplates[0].totalPunches} recorded punches.
            </span>
          </div>
        )}

        <Field label="Reason" required>
          <input
            type="text"
            className="input"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            minLength={3}
            maxLength={255}
            required
          />
        </Field>
      </form>
    </Modal>
  );
}

