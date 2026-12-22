import { FormEvent, useEffect, useState } from "react";
import { Clock } from "lucide-react";
import { api, DailyAttendanceRecord, Employee } from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { Spinner } from "../../components/common/Spinner";
import { buildIstTimestamp, formatIstHHMM, shiftIsoDate } from "./anomalyResolution";

export interface FixMissingPunchModalProps {
  record: DailyAttendanceRecord | null;
  employee: Employee | null;
  canApprove: boolean;
  onClose: () => void;
  onResolved: () => Promise<void> | void;
}

type TraceSessionLite = {
  scheduled_start?: string;
  scheduled_end?: string;
  in_punch?: string | null;
  out_punch?: string | null;
};

function formatIstDate(iso?: string | null): string {
  if (!iso) return "";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "";
  return dt.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

export function FixMissingPunchModal({
  record,
  employee,
  canApprove,
  onClose,
  onResolved,
}: FixMissingPunchModalProps) {
  const [requestType, setRequestType] = useState<"MISSED_OUT" | "MISSED_IN">("MISSED_OUT");
  const [missingTime, setMissingTime] = useState("18:00");
  const [isNextDay, setIsNextDay] = useState(false);
  const [existingPunchLabel, setExistingPunchLabel] = useState<string>("Loading...");
  const [reason, setReason] = useState("Missing punch resolved by supervisor");
  const [loadingTrace, setLoadingTrace] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!record) return;
    let cancelled = false;
    setLoadingTrace(true);
    setError("");
    setIsNextDay(false);
    setReason("Missing punch resolved by supervisor");

    api
      .attendanceTrace(record.id)
      .then((res) => {
        if (cancelled) return;
        const sessions = Array.isArray(res.trace_payload?.sessions)
          ? (res.trace_payload.sessions as TraceSessionLite[])
          : [];
        const s = sessions.find((item) => item.in_punch && !item.out_punch) ?? sessions[0];
        const schedEndDate = formatIstDate(s?.scheduled_end);
        const endsNextDay = Boolean(schedEndDate && schedEndDate > record.calendar_date);

        if (s?.in_punch && !s?.out_punch) {
          setRequestType("MISSED_OUT");
          setExistingPunchLabel(`IN at ${formatIstDate(s.in_punch)} ${formatIstHHMM(s.in_punch)} IST`);
          setMissingTime(s.scheduled_end ? formatIstHHMM(s.scheduled_end) : "18:00");
          setIsNextDay(endsNextDay);
        } else if (s?.out_punch && !s?.in_punch) {
          setRequestType("MISSED_IN");
          setExistingPunchLabel(`OUT at ${formatIstDate(s.out_punch)} ${formatIstHHMM(s.out_punch)} IST`);
          setMissingTime(s.scheduled_start ? formatIstHHMM(s.scheduled_start) : "09:00");
          setIsNextDay(false);
        } else {
          setRequestType("MISSED_OUT");
          setExistingPunchLabel("Single / unpaired punch");
          setMissingTime(s?.scheduled_end ? formatIstHHMM(s.scheduled_end) : "18:00");
          setIsNextDay(endsNextDay);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setExistingPunchLabel("Unable to load existing punch");
          setMissingTime("18:00");
          setIsNextDay(false);
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingTrace(false);
      });

    return () => {
      cancelled = true;
    };
  }, [record?.id]);

  if (!record) return null;

  const targetDate = isNextDay ? shiftIsoDate(record.calendar_date, 1) : record.calendar_date;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!record) return;
    setSaving(true);
    setError("");

    const ts = buildIstTimestamp(targetDate, missingTime);
    try {
      const created = await api.createRegularization({
        employee_id: record.employee_id,
        calendar_date: record.calendar_date,
        request_type: requestType,
        requested_in: requestType === "MISSED_IN" ? ts : null,
        requested_out: requestType === "MISSED_OUT" ? ts : null,
        reason: reason.trim() || "Missing punch resolved by supervisor",
      });
      if (canApprove && created.status === "PENDING") {
        await api.reviewRegularization(created.id, true, reason.trim() || "Approved on anomaly review");
      }
      await api.recalculateAttendance(record.employee_id, record.calendar_date);
      await onResolved();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit missing punch regularization.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      isOpen={Boolean(record)}
      onClose={onClose}
      size="sm"
      title={
        <span style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <Clock size={18} color="var(--color-primary)" />
          Fix Missing Punch
        </span>
      }
      description={`${employee?.full_name ?? "Employee"} (${employee?.employee_code ?? record.employee_id.slice(0, 8)}) • ${record.calendar_date}`}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="fix-missing-punch-form"
            variant="primary"
            loading={saving}
            disabled={loadingTrace}
          >
            {canApprove ? "Approve & Recalculate" : "Submit Regularization"}
          </Button>
        </>
      }
    >
      <form
        id="fix-missing-punch-form"
        onSubmit={(e) => void handleSubmit(e)}
        style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}
      >
        {error ? <div className="alert alert-error">{error}</div> : null}

        <div
          style={{
            padding: "0.7rem 0.85rem",
            borderRadius: "var(--radius)",
            background: "var(--bg-subtle)",
            border: "1px solid var(--border-default)",
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
          }}
        >
          <span style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>Recorded Punch</span>
          {loadingTrace ? (
            <Spinner size="sm" />
          ) : (
            <Badge variant="info" size="sm">
              {existingPunchLabel}
            </Badge>
          )}
        </div>

        <Field label="Missing Punch Type">
          <select
            className="select"
            value={requestType}
            onChange={(e) => {
              const next = e.target.value as "MISSED_OUT" | "MISSED_IN";
              setRequestType(next);
              if (next === "MISSED_IN") setIsNextDay(false);
            }}
          >
            <option value="MISSED_OUT">Missing OUT Punch</option>
            <option value="MISSED_IN">Missing IN Punch</option>
          </select>
        </Field>

        <Field
          label={requestType === "MISSED_OUT" ? "Actual OUT Time (IST)" : "Actual IN Time (IST)"}
          required
          help={`Will record punch at ${targetDate} ${missingTime || "--:--"} IST`}
        >
          <input
            type="time"
            className="input"
            value={missingTime}
            onChange={(e) => setMissingTime(e.target.value)}
            required
          />
        </Field>

        {requestType === "MISSED_OUT" && (
          <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.82rem", cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={isNextDay}
              onChange={(e) => setIsNextDay(e.target.checked)}
            />
            <span>
              Next day (<strong>{shiftIsoDate(record.calendar_date, 1)}</strong>) — for overnight shifts ending after midnight
            </span>
          </label>
        )}

        <Field label="Reason" required>
          <input
            type="text"
            className="input"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            minLength={3}
            maxLength={500}
            required
          />
        </Field>
      </form>
    </Modal>
  );
}
