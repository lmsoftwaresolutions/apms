import { FormEvent, useEffect, useState } from "react";
import { api, OvertimeRecord } from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { useAuth } from "../../context/AuthContext";

type Queue = "UNREVIEWED" | "APPROVED_FOR_PAY" | "CONVERTED_TO_COMPOFF" | "REJECTED";

const QUEUE_LABEL: Record<Queue, string> = {
  UNREVIEWED: "Pending",
  APPROVED_FOR_PAY: "Approved for pay",
  CONVERTED_TO_COMPOFF: "Comp-off",
  REJECTED: "Rejected",
};

function statusVariant(status: string): "success" | "danger" | "warning" | "info" | "neutral" {
  if (status === "APPROVED_FOR_PAY") return "success";
  if (status === "CONVERTED_TO_COMPOFF") return "info";
  if (status === "REJECTED") return "danger";
  if (status === "UNREVIEWED") return "warning";
  return "neutral";
}

function minutesLabel(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  const hours = Math.floor(value / 60);
  const minutes = value % 60;
  if (hours === 0) return `${minutes} min`;
  if (minutes === 0) return `${hours} h`;
  return `${hours} h ${minutes} min`;
}

function payLabel(row: OvertimeRecord): string {
  const amount = row.extra_hours_amount === null ? null : Number(row.extra_hours_amount);
  if (amount !== null && amount > 0) {
    const unit = row.extra_hours_amount_unit ? row.extra_hours_amount_unit.toLowerCase() : "unit";
    return `${amount} per ${unit}`;
  }
  const multiplier = row.rate_multiplier === null ? null : Number(row.rate_multiplier);
  if (multiplier !== null && multiplier > 0) return `${multiplier}× the policy rate`;
  return "No pay rate on this record";
}

function person(row: OvertimeRecord): string {
  if (row.employee_code && row.employee_name) return `${row.employee_code} · ${row.employee_name}`;
  return row.employee_name || row.employee_code || "Unknown employee";
}

function compOffDays(minutes: number, minutesPerDay: number | null): string | null {
  if (minutesPerDay === null || minutesPerDay <= 0) return null;
  // Same half-even rounding as Decimal round(..., 1) on the server.
  const scaled = minutes * 10;
  const tenths = Math.floor(scaled / minutesPerDay);
  const remainder = scaled % minutesPerDay;
  const halfway = remainder * 2 === minutesPerDay;
  const roundUp = remainder * 2 > minutesPerDay || (halfway && tenths % 2 === 1);
  return ((tenths + (roundUp ? 1 : 0)) / 10).toFixed(1);
}

function overtimeMinutes(row: OvertimeRecord): { primary: string; recorded: string } {
  if (row.status === "UNREVIEWED") {
    return { primary: minutesLabel(row.raw_overtime_minutes), recorded: "" };
  }
  const recorded =
    row.approved_overtime_minutes === row.raw_overtime_minutes
      ? ""
      : `of ${minutesLabel(row.raw_overtime_minutes)} recorded`;
  return { primary: minutesLabel(row.approved_overtime_minutes), recorded };
}

export function OvertimePage() {
  const { canAny } = useAuth();
  const canReview = canAny("overtime.record.update", "overtime_record:update");

  const [queue, setQueue] = useState<Queue>("UNREVIEWED");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [appliedStart, setAppliedStart] = useState("");
  const [appliedEnd, setAppliedEnd] = useState("");
  const [rows, setRows] = useState<OvertimeRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [noticeIsError, setNoticeIsError] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [approveRow, setApproveRow] = useState<OvertimeRecord | null>(null);
  const [approveMinutes, setApproveMinutes] = useState("");
  const [approveReason, setApproveReason] = useState("");
  const [approveError, setApproveError] = useState("");

  const [convertRow, setConvertRow] = useState<OvertimeRecord | null>(null);
  const [convertError, setConvertError] = useState("");
  const [rejectRow, setRejectRow] = useState<OvertimeRecord | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [rejectError, setRejectError] = useState("");

  async function load(status: Queue, start: string, end: string) {
    setLoading(true);
    setError("");
    try {
      setRows(
        await api.overtimeRecords({
          status,
          start_date: start || undefined,
          end_date: end || undefined,
        }),
      );
    } catch (err) {
      setRows([]);
      setError(err instanceof Error ? err.message : "Overtime records could not be loaded");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load(queue, appliedStart, appliedEnd);
  }, [queue, appliedStart, appliedEnd]);

  async function openApprove(row: OvertimeRecord) {
    setApproveError("");
    setApproveReason("");
    setBusyId(row.id);
    try {
      const detail = await api.overtimeRecord(row.id);
      setApproveRow(detail);
      const starting = detail.approved_overtime_minutes > 0 ? detail.approved_overtime_minutes : detail.raw_overtime_minutes;
      setApproveMinutes(String(starting));
    } catch (err) {
      setNoticeIsError(true);
      setNotice(err instanceof Error ? err.message : "The overtime record could not be opened");
    } finally {
      setBusyId(null);
    }
  }

  async function openConvert(row: OvertimeRecord) {
    setBusyId(row.id);
    setNotice("");
    setNoticeIsError(false);
    setConvertError("");
    try {
      setConvertRow(await api.overtimeRecord(row.id));
    } catch (err) {
      setNoticeIsError(true);
      setNotice(err instanceof Error ? err.message : "The overtime record could not be opened");
    } finally {
      setBusyId(null);
    }
  }

  async function submitApprove(event: FormEvent) {
    event.preventDefault();
    if (!approveRow) return;
    const minutes = Number(approveMinutes);
    if (!Number.isInteger(minutes) || minutes < 1) {
      setApproveError("Enter a whole number of minutes, at least 1.");
      return;
    }
    setBusyId(approveRow.id);
    setApproveError("");
    setNotice("");
    setNoticeIsError(false);
    try {
      await api.approveOvertime(approveRow.id, minutes, approveReason.trim() || undefined);
      setApproveRow(null);
      setNoticeIsError(false);
      setNotice("Overtime approved for pay. Recorded punches were not changed.");
      await load(queue, appliedStart, appliedEnd);
    } catch (err) {
      setApproveError(err instanceof Error ? err.message : "The approval could not be saved");
    } finally {
      setBusyId(null);
    }
  }

  async function submitConvert() {
    if (!convertRow) return;
    setBusyId(convertRow.id);
    setNotice("");
    setNoticeIsError(false);
    setConvertError("");
    try {
      await api.convertOvertimeCompOff(convertRow.id);
      setConvertRow(null);
      setNoticeIsError(false);
      setNotice("Overtime converted to comp-off. Recorded punches were not changed.");
      await load(queue, appliedStart, appliedEnd);
    } catch (err) {
      setConvertError(err instanceof Error ? err.message : "The comp-off conversion could not be saved");
    } finally {
      setBusyId(null);
    }
  }

  function submitReject(event: FormEvent) {
    event.preventDefault();
    const trimmed = rejectReason.trim();
    if (trimmed.length < 1) {
      setRejectError("Enter a reason.");
      return;
    }
    if (!rejectRow) return;
    setBusyId(rejectRow.id);
    setRejectError("");
    setNotice("");
    setNoticeIsError(false);
    void api
      .rejectOvertime(rejectRow.id, trimmed)
      .then(async () => {
        setRejectRow(null);
        setRejectReason("");
        setNoticeIsError(false);
        setNotice("Overtime rejected. Recorded punches were not changed.");
        await load(queue, appliedStart, appliedEnd);
      })
      .catch((err: unknown) => {
        setRejectError(err instanceof Error ? err.message : "The rejection could not be saved");
      })
      .finally(() => setBusyId(null));
  }

  const approveMinutesNumber = Number(approveMinutes);
  const cap = approveRow?.quarterly_ot_cap_minutes ?? null;
  const dailyCap = approveRow?.max_ot_minutes_per_day ?? null;
  const countedOnThisRecord =
    approveRow && (approveRow.status === "APPROVED_FOR_PAY" || approveRow.status === "CONVERTED_TO_COMPOFF")
      ? approveRow.approved_overtime_minutes
      : 0;
  const otherUsed = Math.max(0, (approveRow?.quarterly_ot_minutes_used ?? 0) - countedOnThisRecord);
  const projected = otherUsed + (Number.isInteger(approveMinutesNumber) ? approveMinutesNumber : 0);
  const capWarning =
    approveRow && cap !== null && Number.isInteger(approveMinutesNumber) && projected > cap
      ? `This approval is ${minutesLabel(projected)} and the quarterly cap is ${minutesLabel(cap)}. It will be refused.`
      : approveRow && cap !== null && Number.isInteger(approveMinutesNumber) && projected >= cap * 0.8
        ? `This approval reaches ${minutesLabel(projected)} of the ${minutesLabel(cap)} quarterly cap on the policy.`
        : "";
  const dailyWarning =
    approveRow && dailyCap !== null && Number.isInteger(approveMinutesNumber) && approveMinutesNumber > dailyCap
      ? `This approval is ${minutesLabel(approveMinutesNumber)} and the daily cap is ${minutesLabel(dailyCap)}. It will be refused.`
      : "";

  const convertMinutes =
    convertRow && convertRow.approved_overtime_minutes > 0
      ? convertRow.approved_overtime_minutes
      : convertRow?.raw_overtime_minutes ?? 0;
  const convertDays = convertRow ? compOffDays(convertMinutes, convertRow.comp_off_minutes_per_day) : null;

  function canAct(status: string): boolean {
    return canReview && (status === "UNREVIEWED" || status === "APPROVED_FOR_PAY");
  }

  return (
    <div>
      <div className="card-header" style={{ marginBottom: "1rem", flexWrap: "wrap", gap: "0.75rem" }}>
        <div>
          <h2 className="card-title">Overtime</h2>
          <p style={{ margin: "0.25rem 0 0", fontSize: "0.875rem", color: "var(--text-muted)" }}>
            Review extra hours already calculated for the day. Pay uses the rate on the policy. Comp-off uses the day length on the policy. Recorded punches stay as they are.
          </p>
        </div>
      </div>

      <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap", marginBottom: "0.75rem" }}>
        {(Object.keys(QUEUE_LABEL) as Queue[]).map((item) => (
          <Button key={item} size="sm" variant={queue === item ? "primary" : "secondary"} onClick={() => setQueue(item)}>
            {QUEUE_LABEL[item]}
          </Button>
        ))}
      </div>

      <form
        style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "end", marginBottom: "1rem" }}
        onSubmit={(event) => {
          event.preventDefault();
          setAppliedStart(startDate);
          setAppliedEnd(endDate);
        }}
      >
        <Field label="From" htmlFor="ot-from">
          <input id="ot-from" className="input" type="date" value={startDate} onChange={(event) => setStartDate(event.target.value)} />
        </Field>
        <Field label="To" htmlFor="ot-to">
          <input id="ot-to" className="input" type="date" value={endDate} onChange={(event) => setEndDate(event.target.value)} />
        </Field>
        <Button type="submit" variant="secondary">
          Apply dates
        </Button>
      </form>

      {notice ? (
        <p style={{ color: noticeIsError ? "var(--color-danger)" : "var(--text-secondary)", marginTop: 0 }} role={noticeIsError ? "alert" : "status"}>
          {notice}
        </p>
      ) : null}

      <section className="card-panel">
        {loading ? (
          <p style={{ color: "var(--text-muted)" }}>Loading overtime…</p>
        ) : error ? (
          <p style={{ color: "var(--color-danger)" }} role="alert">
            {error}
          </p>
        ) : rows.length === 0 ? (
          <EmptyState title="No overtime in this queue" description="Nothing matches this status and date range." />
        ) : (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Date</th>
                  <th>Scheduled</th>
                  <th>Worked</th>
                  <th>Overtime</th>
                  <th>Pay rate</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const overtime = overtimeMinutes(row);
                  return (
                  <tr key={row.id}>
                    <td>{person(row)}</td>
                    <td>{row.overtime_date}</td>
                    <td>{minutesLabel(row.scheduled_minutes)}</td>
                    <td>{minutesLabel(row.worked_minutes)}</td>
                    <td>
                      {overtime.primary}
                      {overtime.recorded ? (
                        <div style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>{overtime.recorded}</div>
                      ) : null}
                    </td>
                    <td>{payLabel(row)}</td>
                    <td>
                      <Badge variant={statusVariant(row.status)} size="sm">
                        {QUEUE_LABEL[row.status as Queue] ?? row.status}
                      </Badge>
                      {row.decision_reason ? (
                        <div style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>{row.decision_reason}</div>
                      ) : null}
                    </td>
                    <td>
                      {canAct(row.status) ? (
                        <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                          <Button size="sm" variant="primary" loading={busyId === row.id} onClick={() => void openApprove(row)}>
                            Approve pay
                          </Button>
                          <Button size="sm" variant="secondary" loading={busyId === row.id} onClick={() => void openConvert(row)}>
                            Comp-off
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            loading={busyId === row.id}
                            onClick={() => {
                              setRejectReason("");
                              setRejectError("");
                              setRejectRow(row);
                            }}
                          >
                            Reject
                          </Button>
                        </div>
                      ) : null}
                    </td>
                  </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <Modal isOpen={approveRow !== null} onClose={() => setApproveRow(null)} title="Approve overtime for pay" size="lg">
        {approveRow ? (
          <form id="approve-overtime" onSubmit={submitApprove}>
            <p style={{ marginTop: 0 }}>
              {person(approveRow)} on {approveRow.overtime_date}. The day already recorded {minutesLabel(approveRow.raw_overtime_minutes)} of overtime.
              Pay rate: {payLabel(approveRow)}.
            </p>
            {dailyCap === null ? (
              <p style={{ color: "var(--text-muted)" }}>This policy has no daily overtime cap.</p>
            ) : (
              <p>Daily cap on this policy: {minutesLabel(dailyCap)}.</p>
            )}
            {cap === null ? (
              <p style={{ color: "var(--text-muted)" }}>This policy has no quarterly overtime cap.</p>
            ) : (
              <p>
                Other approved overtime this quarter: {minutesLabel(otherUsed)} of {minutesLabel(cap)}.
              </p>
            )}
            {dailyWarning ? (
              <p style={{ color: "var(--color-danger)" }} role="alert">
                {dailyWarning}
              </p>
            ) : null}
            {capWarning ? (
              <p style={{ color: "var(--color-warning, var(--color-danger))" }} role="status">
                {capWarning}
              </p>
            ) : null}
            <Field label="Minutes to approve" required error={approveError} htmlFor="ot-minutes">
              <input
                id="ot-minutes"
                className="input"
                inputMode="numeric"
                value={approveMinutes}
                onChange={(event) => {
                  setApproveMinutes(event.target.value);
                  setApproveError("");
                }}
              />
            </Field>
            <Field label="Note" htmlFor="ot-note">
              <textarea id="ot-note" className="input" rows={2} value={approveReason} onChange={(event) => setApproveReason(event.target.value)} />
            </Field>
          </form>
        ) : null}
        <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem", marginTop: "1rem" }}>
          <Button variant="secondary" onClick={() => setApproveRow(null)}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" form="approve-overtime" loading={busyId !== null}>
            Approve pay
          </Button>
        </div>
      </Modal>

      <Modal isOpen={convertRow !== null} onClose={() => setConvertRow(null)} title="Convert to comp-off" size="lg">
        {convertRow ? (
          <>
            <p style={{ marginTop: 0 }}>
              {person(convertRow)} on {convertRow.overtime_date}. {minutesLabel(convertMinutes)} will be converted.
            </p>
            {convertDays && convertRow.comp_off_minutes_per_day ? (
              <p>
                The policy counts {convertRow.comp_off_minutes_per_day} minutes as one comp-off day. This is about {convertDays} day
                {convertDays === "1.0" ? "" : "s"}.
              </p>
            ) : (
              <p style={{ color: "var(--color-danger)" }} role="alert">
                Set how many minutes equal one comp-off day on the shift policy before converting.
              </p>
            )}
            {convertError ? (
              <p style={{ color: "var(--color-danger)" }} role="alert">
                {convertError}
              </p>
            ) : null}
            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
              <Button variant="secondary" onClick={() => setConvertRow(null)}>
                Cancel
              </Button>
              <Button
                variant="primary"
                loading={busyId !== null}
                disabled={convertDays === null}
                onClick={() => void submitConvert()}
              >
                Convert
              </Button>
            </div>
          </>
        ) : null}
      </Modal>

      <Modal isOpen={rejectRow !== null} onClose={() => setRejectRow(null)} title="Reject overtime" size="lg">
        <form id="reject-overtime" onSubmit={submitReject}>
          <p style={{ marginTop: 0 }}>{rejectRow ? `Reject overtime for ${person(rejectRow)} on ${rejectRow.overtime_date}.` : ""}</p>
          <Field label="Reason" required error={rejectError} htmlFor="ot-reject">
            <textarea
              id="ot-reject"
              className="input"
              rows={3}
              value={rejectReason}
              onChange={(event) => {
                setRejectReason(event.target.value);
                setRejectError("");
              }}
            />
          </Field>
        </form>
        <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem", marginTop: "1rem" }}>
          <Button variant="secondary" onClick={() => setRejectRow(null)}>
            Cancel
          </Button>
          <Button variant="danger" type="submit" form="reject-overtime" loading={busyId !== null}>
            Reject
          </Button>
        </div>
      </Modal>
    </div>
  );
}
