import { FileText, Download, RefreshCw, AlertTriangle } from "lucide-react";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { LoadingRow } from "../../components/common/Spinner";
import { DailyAttendanceRecord, Department, Employee } from "../../api";
import { formatDuration } from "../shifts/shiftUtils";
import { isAnomaly, statusBadgeVariant, avatarInitials } from "./rollupUtils";

export interface RollupTableProps {
  records: DailyAttendanceRecord[];
  employees: Employee[];
  departments: Department[];
  loading: boolean;
  onExportCsv: () => void;
  onTrace: (rec: DailyAttendanceRecord) => void;
  onRecalculate: (rec: DailyAttendanceRecord) => void;
  onOpenRecalculate: () => void;
  canTrace: boolean;
  canRecalculate: boolean;
}

const TABLE_COLUMNS = [
  { key: "date", label: "Date" },
  { key: "employee", label: "Employee" },
  { key: "shift", label: "Shift" },
  { key: "checkIn", label: "Check In" },
  { key: "checkOut", label: "Check Out" },
  { key: "worked", label: "Worked" },
  { key: "lateEarly", label: "Late/Early" },
  { key: "ot", label: "OT" },
  { key: "status", label: "Status" },
  { key: "trace", label: "Trace" },
] as const;

export type TableColumnKey = (typeof TABLE_COLUMNS)[number]["key"];

export function RollupTable({
  records,
  employees,
  departments,
  loading,
  onExportCsv,
  onTrace,
  onRecalculate,
  onOpenRecalculate,
  canTrace,
  canRecalculate,
}: RollupTableProps) {
  const employeeMap = new Map(employees.map((e) => [e.id, e]));
  const deptMap = new Map(departments.map((d) => [d.id, d]));

  const renderTimeStack = (times: (string | null)[]) => {
    if (times.length === 0) return "—";
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: "2px", lineHeight: 1.2 }}>
        {times.map((t, i) => (
          <div key={i} style={{ fontSize: "0.825rem", fontFamily: "var(--font-mono, ui-monospace)" }}>
            {t || "—"}
          </div>
        ))}
      </div>
    );
  };

  return (
    <section className="rollup-table-wrap">
      <div style={{ padding: "1rem 1.125rem", borderBottom: "1px solid var(--border-default)", display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
          <Button variant="secondary" size="sm" icon={<Download size={14} />} onClick={() => void onExportCsv()}>
            Export CSV
          </Button>
        </div>
      </div>

      {loading ? (
        <div className="table-container">
          <table className="data-table">
            <tbody>
              <LoadingRow cols={10} />
            </tbody>
          </table>
        </div>
      ) : records.length === 0 ? (
        <EmptyState
          icon={<FileText size={36} />}
          title="No attendance records found"
          description="No evaluated daily attendance records match this date range or filter."
          action={
            canRecalculate
              ? { label: "Recalculate", onClick: onOpenRecalculate, icon: <RefreshCw size={16} /> }
              : undefined
          }
        />
      ) : (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Employee</th>
                <th>Shift</th>
                <th>Check In</th>
                <th>Check Out</th>
                <th>Worked</th>
                <th>Late / Early</th>
                <th style={{ textAlign: "right" }}>OT</th>
                <th>Status</th>
                <th style={{ textAlign: "right" }}>Audit</th>
              </tr>
            </thead>
            <tbody>
              {records.map((rec) => {
                const emp = employeeMap.get(rec.employee_id);
                const dept = emp?.department_id ? deptMap.get(emp.department_id) : null;
                const ratioPct = Math.min(100, Math.round(rec.worked_ratio * 100));
                const sessions = rec.sessions ?? [];
                const checkIns = sessions.map((s) => s.check_in);
                const checkOuts = sessions.map((s) => s.check_out);

                return (
                  <tr key={rec.id} className="rollup-row">
                    <td style={{ fontFamily: "var(--font-mono, ui-monospace)", fontSize: "0.825rem" }}>
                      {rec.calendar_date}
                    </td>
                    <td>
                      <div className="emp-cell">
                        <div className="emp-avatar" aria-hidden="true">
                          {avatarInitials(emp?.full_name || rec.employee_id.slice(0, 8))}
                        </div>
                        <div className="emp-info">
                          <span className="emp-name">{emp?.full_name || rec.employee_id.slice(0, 8)}</span>
                          <span className="emp-meta">
                            {emp?.employee_code || ""}
                            {dept ? ` • ${dept.name}` : ""}
                          </span>
                        </div>
                      </div>
                    </td>
                    <td className="shift-cell">
                      <span className="shift-chip" title={rec.shift_name || undefined}>
                        {rec.shift_code || "—"}
                      </span>
                    </td>
                    <td className="time-cell">{renderTimeStack(checkIns)}</td>
                    <td className="time-cell">{renderTimeStack(checkOuts)}</td>
                    <td>
                      <div style={{ fontSize: "0.85rem", fontWeight: 500 }}>
                        {formatDuration(rec.worked_duration_minutes)}
                      </div>
                      <div
                        style={{
                          marginTop: "0.25rem",
                          height: "5px",
                          width: "100px",
                          borderRadius: "999px",
                          background: "var(--bg-active)",
                          overflow: "hidden",
                        }}
                      >
                        <div
                          style={{
                            height: "100%",
                            width: `${ratioPct}%`,
                            background:
                              rec.status === "PRESENT"
                                ? "var(--color-success)"
                                : rec.status === "HALF_DAY" || rec.status === "NEEDS_REVIEW"
                                  ? "var(--color-warning)"
                                  : rec.status === "ABSENT"
                                    ? "var(--color-danger)"
                                    : "var(--border-strong)",
                          }}
                        />
                      </div>
                    </td>
                    <td className="late-early-cell">
                      {rec.late_minutes > 0 ? `+${rec.late_minutes}m` : "0m"}
                      {rec.early_departure_minutes > 0 ? ` • -${rec.early_departure_minutes}m` : ""}
                    </td>
                    <td style={{ textAlign: "right" }}>
                      <span
                        className={`ot-pill ${rec.overtime_minutes > 0 ? "ot-pill--has" : "ot-pill--zero"}`}
                      >
                        {rec.overtime_minutes > 0 ? formatDuration(rec.overtime_minutes) : "0m"}
                      </span>
                    </td>
                    <td className="status-cell">
                      <div style={{ display: "flex", alignItems: "center", gap: "0.35rem", flexWrap: "wrap" }}>
                        <Badge variant={statusBadgeVariant(rec.status)}>{rec.status}</Badge>
                        {isAnomaly(rec) && (
                          <span
                            title={rec.anomaly_code || "Single Punch Anomaly"}
                            style={{ display: "inline-flex", alignItems: "center" }}
                          >
                            <AlertTriangle size={13} color="var(--color-warning)" />
                          </span>
                        )}
                      </div>
                    </td>
                    <td className="trace-cell">
                      {canTrace ? (
                        <Button variant="ghost" size="sm" icon={<FileText size={13} />} onClick={() => void onTrace(rec)}>
                          Trace
                        </Button>
                      ) : null}
                      {canRecalculate ? (
                        <Button variant="ghost" size="sm" title="Recalculate this record" onClick={() => void onRecalculate(rec)}>
                          <RefreshCw size={13} />
                        </Button>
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
  );
}
