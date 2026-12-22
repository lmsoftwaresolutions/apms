import { useEffect, useState } from "react";
import { AlertTriangle, Download, User } from "lucide-react";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { api, Branch, DailyAttendanceRecord, Department, Employee } from "../../api";
import { formatDuration } from "../shifts/shiftUtils";
import {
  aggregateEmployeeSummaries,
  EmployeeSummary,
  exportSummariesToCsv,
  istToday,
} from "./rollupUtils";

export interface EmployeeSummaryTabProps {
  employees: Employee[];
  departments: Department[];
  branches: Branch[];
}

function boundsFromMonth(ym: string): { start: string; end: string } {
  const [yearText, monthText] = ym.split("-");
  const year = Number(yearText);
  const month = Number(monthText);
  const lastDay = String(new Date(year, month, 0).getDate()).padStart(2, "0");
  return {
    start: `${yearText}-${monthText}-01`,
    end: `${yearText}-${monthText}-${lastDay}`,
  };
}

export function EmployeeSummaryTab({
  employees,
  departments,
  branches,
}: EmployeeSummaryTabProps) {
  const defaultMonth = istToday().slice(0, 7); // current IST month, YYYY-MM
  const [month, setMonth] = useState(defaultMonth);
  const [startDate, setStartDate] = useState(boundsFromMonth(defaultMonth).start);
  const [endDate, setEndDate] = useState(boundsFromMonth(defaultMonth).end);
  const [branch, setBranch] = useState("ALL");
  const [department, setDepartment] = useState("ALL");
  const [searchQuery, setSearchQuery] = useState("");
  const [records, setRecords] = useState<DailyAttendanceRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const employeeMap = new Map(employees.map((e) => [e.id, e]));
  const deptMap = new Map(departments.map((d) => [d.id, d]));

  async function fetchRecords() {
    if (startDate > endDate) {
      setRecords([]);
      setError("Start date must be on or before the end date.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const data = await api.dailyAttendance({ start_date: startDate, end_date: endDate });
      setRecords(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load employee summary");
      setRecords([]);
    } finally {
      setLoading(false);
    }
  }

  // Fetch whenever the selected month's date range changes (and on mount).
  useEffect(() => {
    void fetchRecords();
  }, [startDate, endDate]);

  function handleMonthChange(value: string) {
    if (!value) return;
    const bounds = boundsFromMonth(value);
    setMonth(value);
    setStartDate(bounds.start);
    setEndDate(bounds.end);
  }

  // Aggregate all statuses — never filtered by Daily Rollup's Status or Single Day.
  // Branch and Department are applied client-side here.
  const filteredRecords = records.filter((rec) => {
    const emp = employeeMap.get(rec.employee_id);
    if (!emp) return false;
    if (branch !== "ALL" && (emp.branch_id || "") !== branch) return false;
    if (department !== "ALL" && (emp.department_id || "") !== department) return false;
    const searchLower = searchQuery.toLowerCase();
    const matchesSearch =
      (emp.full_name && emp.full_name.toLowerCase().includes(searchLower)) ||
      (emp.employee_code && emp.employee_code.toLowerCase().includes(searchLower));
    if (searchQuery && !matchesSearch) return false;
    return true;
  });

  const summaries = aggregateEmployeeSummaries(filteredRecords, employees, departments);

  const handleExportCsv = () => {
    exportSummariesToCsv(summaries, `employee_summary_${startDate}_${endDate}.csv`);
  };

  return (
    <section className="attendance-rollup" style={{ minWidth: 0 }}>
      {error ? (
        <div
          style={{
            padding: "0.75rem 1rem",
            borderRadius: "0.5rem",
            background: "var(--color-danger-bg)",
            border: "1px solid var(--color-danger-border)",
            color: "var(--color-danger-fg)",
            marginBottom: "0.6rem",
            display: "flex",
            alignItems: "center",
            gap: "0.5rem",
            fontSize: "0.875rem",
          }}
        >
          <AlertTriangle size={16} />
          <span>{error}</span>
        </div>
      ) : null}

      {loading ? (
        <div className="table-container">
          <table className="data-table">
            <tbody>
              <tr>
                <td colSpan={8}>
                  <div style={{ padding: "2rem", textAlign: "center" }}>
                    <div className="skeleton" style={{ width: "40%", height: "1rem", margin: "0 auto 1rem" }} />
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      ) : (
        <>
          {/* Compact summary toolbar — independent of Daily Rollup's day/status filters */}
          <div className="summary-toolbar">
            <div className="toolbar-section">
              <label className="field-label">Month</label>
              <input
                type="month"
                className="input"
                value={month}
                onChange={(e) => handleMonthChange(e.target.value)}
                aria-label="Month"
              />
            </div>
            <div className="toolbar-section">
              <label className="field-label">Branch</label>
              <select
                className="select"
                value={branch}
                onChange={(e) => setBranch(e.target.value)}
              >
                <option value="ALL">All Branches</option>
                {branches.filter((b) => b.is_active).map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </div>
            <div className="toolbar-section">
              <label className="field-label">Department</label>
              <select
                className="select"
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
              >
                <option value="ALL">All Departments</option>
                {departments.filter((d) => d.is_active).map((d) => (
                  <option key={d.id} value={d.id}>{d.name}</option>
                ))}
              </select>
            </div>
            <div className="toolbar-section">
              <label className="field-label">Search</label>
              <input
                type="text"
                className="input"
                placeholder="Search employee, code..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label="Search employee or employee code"
              />
            </div>
            <div className="toolbar-actions">
              <Button
                variant="primary"
                size="sm"
                icon={<Download size={14} />}
                onClick={handleExportCsv}
                loading={loading}
              >
                Export CSV
              </Button>
            </div>
          </div>

          {summaries.length === 0 ? (
            <EmptyState
              icon={<User size={36} />}
              title="No employee summaries found"
              description="No attendance records available to aggregate per employee."
            />
          ) : (
            <div className="table-container">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Employee</th>
                    <th>Code / Dept</th>
                    <th>Designation</th>
                    <th>Days</th>
                    <th>Present</th>
                    <th>Half Day</th>
                    <th>Absent</th>
                    <th>Anomalies</th>
                    <th style={{ textAlign: "right" }}>Worked</th>
                    <th style={{ textAlign: "right" }}>OT</th>
                  </tr>
                </thead>
                <tbody>
                  {summaries.map((s) => {
                    const deptLabel = s.department || "—";
                    const desigLabel = s.designation || "—";
                    return (
                      <tr key={s.id} className="rollup-row">
                        <td>
                          <div className="emp-cell">
                            <div className="emp-avatar" aria-hidden="true">
                              {s.full_name.charAt(0).toUpperCase()}
                            </div>
                            <div className="emp-info">
                              <span className="emp-name">{s.full_name}</span>
                              <span className="emp-meta">{s.employee_code}</span>
                            </div>
                          </div>
                        </td>
                        <td>
                          <span className="emp-meta">{s.employee_code} • {deptLabel}</span>
                        </td>
                        <td className="emp-meta">{desigLabel}</td>
                        <td style={{ fontFamily: "var(--font-mono, ui-monospace)", fontSize: "0.825rem" }}>
                          {s.days}
                        </td>
                        <td style={{ color: "var(--color-success)", fontWeight: 600 }}>{s.present}</td>
                        <td style={{ color: "var(--color-warning)", fontWeight: 600 }}>{s.halfDay}</td>
                        <td style={{ color: "var(--color-danger)", fontWeight: 600 }}>{s.absent}</td>
                        <td style={{ color: "var(--color-primary)", fontWeight: 600 }}>{s.anomaly}</td>
                        <td style={{ textAlign: "right", fontFamily: "var(--font-mono, ui-monospace)", fontSize: "0.825rem" }}>
                          {formatDuration(s.workedMinutes)}
                        </td>
                        <td style={{ textAlign: "right", fontFamily: "var(--font-mono, ui-monospace)", fontSize: "0.825rem" }}>
                          {formatDuration(s.otMinutes)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}
