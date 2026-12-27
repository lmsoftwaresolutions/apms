import { FormEvent, useEffect, useMemo, useState } from "react";
import { api, LeaveRequestItem, LeaveType, RegularizationItem, WorkModeRequest } from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { ConfirmModal } from "../../components/common/ConfirmModal";
import { EmptyState } from "../../components/common/EmptyState";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { useAuth } from "../../context/AuthContext";

type Queue = "PENDING" | "APPROVED" | "REJECTED" | "ALL";
type Kind = "leave" | "regularization" | "work_mode";

const PORTION_LABEL: Record<string, string> = {
  FULL: "Full day",
  FIRST_HALF: "First half",
  SECOND_HALF: "Second half",
};

function statusVariant(status: string): "success" | "danger" | "warning" | "neutral" {
  if (status === "APPROVED") return "success";
  if (status === "REJECTED") return "danger";
  if (status === "PENDING") return "warning";
  return "neutral";
}

function formatWhen(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString();
}

export function RequestsPage() {
  const { can } = useAuth();
  const canReviewLeave = can("leave.request.review");
  const canReviewRegularization = can("attendance.regularization.review");
  const canReviewWorkMode = can("work_mode.request.review");

  const [queue, setQueue] = useState<Queue>("PENDING");
  const [leaveRows, setLeaveRows] = useState<LeaveRequestItem[]>([]);
  const [regularizationRows, setRegularizationRows] = useState<RegularizationItem[]>([]);
  const [workModeRows, setWorkModeRows] = useState<WorkModeRequest[]>([]);
  const [leaveTypes, setLeaveTypes] = useState<LeaveType[]>([]);
  const [loading, setLoading] = useState(true);
  const [leaveError, setLeaveError] = useState("");
  const [regularizationError, setRegularizationError] = useState("");
  const [workModeError, setWorkModeError] = useState("");
  const [notice, setNotice] = useState("");
  const [noticeIsError, setNoticeIsError] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [approveTarget, setApproveTarget] = useState<{ kind: Kind; id: string; label: string } | null>(null);
  const [rejectTarget, setRejectTarget] = useState<{ kind: Kind; id: string; label: string } | null>(null);
  const [remark, setRemark] = useState("");
  const [remarkError, setRemarkError] = useState("");

  async function load() {
    setLoading(true);
    const [leaveResult, regularizationResult, typeResult, workModeResult] = await Promise.allSettled([
      api.leaveRequests(),
      api.regularizations(),
      api.leaveTypes(),
      api.workModeRequests(),
    ]);
    if (leaveResult.status === "fulfilled") {
      setLeaveRows(leaveResult.value);
      setLeaveError("");
    } else {
      setLeaveRows([]);
      setLeaveError(leaveResult.reason instanceof Error ? leaveResult.reason.message : "Leave requests could not be loaded");
    }
    if (regularizationResult.status === "fulfilled") {
      setRegularizationRows(regularizationResult.value);
      setRegularizationError("");
    } else {
      setRegularizationRows([]);
      setRegularizationError(
        regularizationResult.reason instanceof Error
          ? regularizationResult.reason.message
          : "Regularization requests could not be loaded",
      );
    }
    if (typeResult.status === "fulfilled") setLeaveTypes(typeResult.value);
    if (workModeResult.status === "fulfilled") {
      setWorkModeRows(workModeResult.value);
      setWorkModeError("");
    } else {
      setWorkModeRows([]);
      setWorkModeError(
        workModeResult.reason instanceof Error
          ? workModeResult.reason.message
          : "Work mode requests could not be loaded",
      );
    }
    setLoading(false);
  }

  useEffect(() => {
    void load();
  }, []);

  const leaveTypeName = useMemo(() => {
    const names = new Map<string, string>();
    for (const leaveType of leaveTypes) names.set(leaveType.id, leaveType.code);
    return names;
  }, [leaveTypes]);

  const visibleLeave = leaveRows.filter((row) => queue === "ALL" || row.status === queue);
  const visibleRegularization = regularizationRows.filter((row) => queue === "ALL" || row.status === queue);
  const visibleWorkMode = workModeRows.filter((row) => queue === "ALL" || row.status === queue);

  function person(code?: string, name?: string): string {
    if (code && name) return `${code} · ${name}`;
    if (name) return name;
    if (code) return code;
    return "Unknown employee";
  }

  async function decide(kind: Kind, id: string, approve: boolean, comment?: string) {
    setBusyId(id);
    setNotice("");
    setNoticeIsError(false);
    try {
      if (kind === "leave") {
        const result = await api.reviewLeaveRequest(id, approve, comment);
        if (result.skipped_dates.length > 0) {
          setNotice(
            `Leave saved. These dates have no roster shift, so attendance was not recalculated: ${result.skipped_dates.join(", ")}.`,
          );
        }
      } else if (kind === "work_mode") {
        if (approve) {
          await api.approveWorkModeRequest(id, comment);
        } else {
          await api.rejectWorkModeRequest(id, comment || "");
        }
      } else {
        await api.reviewRegularization(id, approve, comment);
      }
      setApproveTarget(null);
      setRejectTarget(null);
      setRemark("");
      await load();
    } catch (err) {
      setNoticeIsError(true);
      setNotice(err instanceof Error ? err.message : "The review could not be saved");
    } finally {
      setBusyId(null);
    }
  }

  function submitReject(event: FormEvent) {
    event.preventDefault();
    const trimmed = remark.trim();
    if (trimmed.length < 3) {
      setRemarkError("Enter a remark of at least 3 characters.");
      return;
    }
    if (!rejectTarget) return;
    void decide(rejectTarget.kind, rejectTarget.id, false, trimmed);
  }

  function actions(kind: Kind, id: string, status: string, label: string, allowed: boolean) {
    if (!allowed || status !== "PENDING") return null;
    return (
      <div style={{ display: "flex", gap: "0.4rem" }}>
        <Button size="sm" variant="primary" loading={busyId === id} onClick={() => setApproveTarget({ kind, id, label })}>
          Approve
        </Button>
        <Button
          size="sm"
          variant="danger"
          loading={busyId === id}
          onClick={() => {
            setRemark("");
            setRemarkError("");
            setRejectTarget({ kind, id, label });
          }}
        >
          Reject
        </Button>
      </div>
    );
  }

  return (
    <div>
      <div className="card-header" style={{ marginBottom: "1rem", flexWrap: "wrap", gap: "0.75rem" }}>
        <div>
          <h2 className="card-title">Leaves and regularization</h2>
          <p style={{ margin: "0.25rem 0 0", fontSize: "0.875rem", color: "var(--text-muted)" }}>
            Approving leave recalculates the covered days. Approving a missed punch adds the requested punches and recalculates that day. Existing punches stay as they were.
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
          {(["PENDING", "APPROVED", "REJECTED", "ALL"] as Queue[]).map((item) => (
            <Button key={item} size="sm" variant={queue === item ? "primary" : "secondary"} onClick={() => setQueue(item)}>
              {item === "ALL" ? "All" : item[0] + item.slice(1).toLowerCase()}
            </Button>
          ))}
        </div>
      </div>

      {notice ? (
        <p style={{ color: noticeIsError ? "var(--color-danger)" : "var(--text-secondary)", marginTop: 0 }} role={noticeIsError ? "alert" : "status"}>
          {notice}
        </p>
      ) : null}

      <section className="card-panel" style={{ marginBottom: "1rem" }}>
        <div className="card-header">
          <h3 className="card-title">Leave</h3>
        </div>
        {loading ? (
          <p style={{ color: "var(--text-muted)" }}>Loading leave requests…</p>
        ) : leaveError ? (
          <p style={{ color: "var(--color-danger)" }} role="alert">
            {leaveError}
          </p>
        ) : visibleLeave.length === 0 ? (
          <EmptyState title="No leave requests" description="Nothing in this queue." />
        ) : (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Type</th>
                  <th>Dates</th>
                  <th>Portion</th>
                  <th>Days</th>
                  <th>Reason</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {visibleLeave.map((row) => (
                  <tr key={row.id}>
                    <td>{person(row.employee_code, row.employee_name)}</td>
                    <td>{row.leave_type_id ? leaveTypeName.get(row.leave_type_id) ?? "—" : "—"}</td>
                    <td>
                      {row.start_date}
                      {row.end_date !== row.start_date ? ` – ${row.end_date}` : ""}
                    </td>
                    <td>{PORTION_LABEL[row.portion] ?? row.portion}</td>
                    <td>{row.days}</td>
                    <td>
                      {row.reason || "—"}
                      {row.approver_comment ? (
                        <div style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>{row.approver_comment}</div>
                      ) : null}
                    </td>
                    <td>
                      <Badge variant={statusVariant(row.status)} size="sm">
                        {row.status}
                      </Badge>
                    </td>
                    <td>{actions("leave", row.id, row.status, person(row.employee_code, row.employee_name), canReviewLeave)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card-panel">
        <div className="card-header">
          <h3 className="card-title">Regularization</h3>
        </div>
        {loading ? (
          <p style={{ color: "var(--text-muted)" }}>Loading regularization requests…</p>
        ) : regularizationError ? (
          <p style={{ color: "var(--color-danger)" }} role="alert">
            {regularizationError}
          </p>
        ) : visibleRegularization.length === 0 ? (
          <EmptyState title="No regularization requests" description="Nothing in this queue." />
        ) : (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Date</th>
                  <th>Type</th>
                  <th>In</th>
                  <th>Out</th>
                  <th>Reason</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {visibleRegularization.map((row) => (
                  <tr key={row.id}>
                    <td>{person(row.employee_code, row.employee_name)}</td>
                    <td>{row.calendar_date}</td>
                    <td>{row.request_type}</td>
                    <td>{formatWhen(row.requested_in)}</td>
                    <td>{formatWhen(row.requested_out)}</td>
                    <td>
                      {row.reason}
                      {row.approver_comment ? (
                        <div style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>{row.approver_comment}</div>
                      ) : null}
                    </td>
                    <td>
                      <Badge variant={statusVariant(row.status)} size="sm">
                        {row.status}
                      </Badge>
                    </td>
                    <td>
                      {actions(
                        "regularization",
                        row.id,
                        row.status,
                        person(row.employee_code, row.employee_name),
                        canReviewRegularization,
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card-panel" style={{ marginTop: "1rem" }}>
        <div className="card-header" style={{ marginBottom: "0.75rem" }}>
          <div>
            <h3 className="card-title" style={{ margin: 0 }}>WFH & On-Duty requests</h3>
            <p style={{ margin: "0.2rem 0 0", fontSize: "0.82rem", color: "var(--text-muted)" }}>
              Requests beyond quota or with auto-approval disabled wait here for supervisor review.
            </p>
          </div>
          <Badge variant="neutral">{visibleWorkMode.length}</Badge>
        </div>
        {workModeError ? (
          <div className="alert alert-error">{workModeError}</div>
        ) : visibleWorkMode.length === 0 ? (
          <EmptyState title="No WFH / On-Duty requests" description="No work mode requests match the selected filter." />
        ) : (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Mode</th>
                  <th>Date</th>
                  <th>Session</th>
                  <th>Reason</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {visibleWorkMode.map((row) => (
                  <tr key={row.id}>
                    <td>{person(row.employee_code ?? undefined, row.employee_name ?? undefined)}</td>
                    <td><Badge variant="info">{row.work_mode}</Badge></td>
                    <td>{row.calendar_date}</td>
                    <td>{PORTION_LABEL[row.session_target] ?? row.session_target}</td>
                    <td>{row.reason}</td>
                    <td>
                      <Badge variant={statusVariant(row.status)}>
                        {row.status}{row.is_auto_approved ? " (auto)" : ""}
                      </Badge>
                    </td>
                    <td>
                      {actions(
                        "work_mode",
                        row.id,
                        row.status,
                        `${row.work_mode} (${row.calendar_date})`,
                        canReviewWorkMode,
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ConfirmModal
        isOpen={approveTarget !== null}
        onClose={() => setApproveTarget(null)}
        onConfirm={() => {
          if (!approveTarget) return;
          return decide(approveTarget.kind, approveTarget.id, true);
        }}
        title="Approve request"
        message={
          approveTarget?.kind === "leave"
            ? `Approve this leave for ${approveTarget.label}? Each covered day that has a roster shift is recalculated. Punches already recorded stay as they are. A day with no shift is approved and is not recalculated.`
            : approveTarget?.kind === "work_mode"
              ? `Approve this ${approveTarget.label} request? The day's attendance is recalculated when a roster shift exists.`
              : approveTarget
                ? `Approve this regularization for ${approveTarget.label}? The requested punches are added and that day is recalculated. Punches already on the day stay as they are. If the day has no roster shift, nothing is saved and the request stays pending.`
                : ""
        }
        confirmText="Approve"
        confirmVariant="primary"
        loading={busyId !== null}
      />

      <Modal
        isOpen={rejectTarget !== null}
        onClose={() => setRejectTarget(null)}
        title="Reject request"
        size="lg"
      >
        <form id="reject-request" onSubmit={submitReject}>
          <p style={{ marginTop: 0 }}>
            {rejectTarget ? `Reject this request for ${rejectTarget.label}.` : ""} A remark is required and is stored
            on the request.
          </p>
          <Field label="Remark" required error={remarkError} htmlFor="reject-remark">
            <textarea
              id="reject-remark"
              className="input"
              rows={3}
              value={remark}
              onChange={(event) => {
                setRemark(event.target.value);
                setRemarkError("");
              }}
            />
          </Field>
        </form>
        <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem", marginTop: "1rem" }}>
          <Button variant="secondary" onClick={() => setRejectTarget(null)}>
            Cancel
          </Button>
          <Button variant="danger" type="submit" form="reject-request" loading={busyId !== null}>
            Reject
          </Button>
        </div>
      </Modal>
    </div>
  );
}
