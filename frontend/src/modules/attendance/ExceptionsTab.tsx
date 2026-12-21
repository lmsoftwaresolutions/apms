import { FileText, Download, TriangleAlert, Clock } from "lucide-react";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { DailyAttendanceRecord, Department, Employee } from "../../api";
import {
  buildExceptions,
  ExceptionRow,
  exportRecordsToCsv,
} from "./rollupUtils";

export interface ExceptionsTabProps {
  records: DailyAttendanceRecord[];
  employees: Employee[];
  departments: Department[];
  loading: boolean;
  onTrace: (rec: DailyAttendanceRecord) => void;
  canTrace: boolean;
}

export function ExceptionsTab({
  records,
  employees,
  departments,
  loading,
  onTrace,
  canTrace,
}: ExceptionsTabProps) {
  const exceptions = buildExceptions(records, employees, departments);

  if (loading) {
    return (
      <div className="table-container">
        <table className="data-table">
          <tbody>
            <tr>
              <td colSpan={6}>
                <div style={{ padding: "2rem", textAlign: "center" }}>
                  <div className="skeleton" style={{ width: "40%", height: "1rem", margin: "0 auto 1rem" }} />
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    );
  }

  if (exceptions.length === 0) {
    return (
      <EmptyState
        icon={<TriangleAlert size={36} color="var(--color-warning)" />}
        title="No exceptions found"
        description="All attendance records in the selected range are clean with no anomalies or single punches."
      />
    );
  }

  return (
    <section className="attendance-rollup" style={{ minWidth: 0 }}>
      <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", marginBottom: "0.75rem", flexWrap: "wrap" }}>
        <span style={{ fontSize: "0.875rem", color: "var(--text-secondary)" }}>
          {exceptions.length} exception(s) found
        </span>
        <Button variant="secondary" size="sm" icon={<Download size={14} />} onClick={() => {
          exportRecordsToCsv(exceptions.map((e) => e.record), "attendance_exceptions.csv");
        }}>
          Export CSV
        </Button>
      </div>

      <div className="table-container">
        <table className="data-table">
          <thead>
            <tr>
              <th>Employee</th>
              <th>Date</th>
              <th>Type</th>
              <th>Detail</th>
              <th>Department</th>
              <th style={{ textAlign: "right" }}>Audit</th>
            </tr>
          </thead>
          <tbody>
            {exceptions.map((exc: ExceptionRow) => (
              <tr key={exc.id} className="rollup-row">
                <td>
                  <div className="emp-cell">
                    <div className="emp-avatar" aria-hidden="true">
                      {exc.full_name.charAt(0).toUpperCase()}
                    </div>
                    <div className="emp-info">
                      <span className="emp-name">{exc.full_name}</span>
                      <span className="emp-meta">{exc.employee_code}</span>
                    </div>
                  </div>
                </td>
                <td style={{ fontFamily: "var(--font-mono, ui-monospace)", fontSize: "0.825rem" }}>
                  {exc.calendar_date}
                </td>
                <td>
                  <span
                    className={`exception-flag ${
                      exc.type === "anomaly"
                        ? "exception-flag--anomaly"
                        : "exception-flag--single-punch"
                    }`}
                  >
                    {exc.type === "anomaly" ? "Anomaly" : "Single Punch"}
                  </span>
                </td>
                <td className="exception-meta">
                  <span className="exception-detail">{exc.detail}</span>
                </td>
                <td className="emp-meta">{exc.department || "—"}</td>
                <td className="trace-cell">
                  {canTrace ? (
                    <Button variant="ghost" size="sm" icon={<FileText size={13} />} onClick={() => void onTrace(exc.record)}>
                      Trace
                    </Button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
