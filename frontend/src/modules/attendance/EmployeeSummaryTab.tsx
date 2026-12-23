import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Download, User } from "lucide-react";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import {
  api,
  Branch,
  Department,
  EmployeeSummaryItem,
  PaginatedEmployeeSummary,
} from "../../api";
import { formatDuration } from "../shifts/shiftUtils";
import { EmployeeSummary, exportSummariesToCsv, istToday } from "./rollupUtils";

export interface EmployeeSummaryTabProps {
  departments: Department[];
  branches: Branch[];
  refreshKey?: number;
  onTotalChange?: (total: number) => void;
  onLastCalculatedChange?: (ts: string | null) => void;
}

const PAGE_SIZE = 25;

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

function toExportSummary(item: EmployeeSummaryItem): EmployeeSummary {
  return {
    id: item.employee_id,
    employee_code: item.employee_code,
    full_name: item.full_name,
    department: item.department_name,
    designation: item.designation_name,
    branch: item.branch_id,
    days: item.days,
    present: item.present,
    halfDay: item.half_day,
    absent: item.absent,
    anomaly: item.anomalies,
    workedMinutes: item.worked_minutes,
    lateMinutes: 0,
    earlyMinutes: 0,
    otMinutes: item.overtime_minutes,
  };
}

export function EmployeeSummaryTab({
  departments,
  branches,
  refreshKey = 0,
  onTotalChange,
  onLastCalculatedChange,
}: EmployeeSummaryTabProps) {
  const defaultMonth = istToday().slice(0, 7); // current IST month, YYYY-MM
  const [month, setMonth] = useState(defaultMonth);
  const [startDate, setStartDate] = useState(boundsFromMonth(defaultMonth).start);
  const [endDate, setEndDate] = useState(boundsFromMonth(defaultMonth).end);
  const [branch, setBranch] = useState("ALL");
  const [department, setDepartment] = useState("ALL");
  const [employeeStatus, setEmployeeStatus] = useState<"active" | "all" | "inactive">("active");
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [page, setPage] = useState(1);

  const [data, setData] = useState<PaginatedEmployeeSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState("");

  const onTotalChangeRef = useRef(onTotalChange);
  onTotalChangeRef.current = onTotalChange;
  const onLastCalculatedChangeRef = useRef(onLastCalculatedChange);
  onLastCalculatedChangeRef.current = onLastCalculatedChange;
  const requestSeqRef = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(searchQuery), 250);
    return () => window.clearTimeout(timer);
  }, [searchQuery]);

  useEffect(() => {
    setPage(1);
  }, [startDate, endDate, branch, department, employeeStatus, debouncedSearch]);

  const fetchSummary = useCallback(async () => {
    const reqId = ++requestSeqRef.current;
    if (startDate > endDate) {
      setData(null);
      onTotalChangeRef.current?.(0);
      setError("Start date must be on or before the end date.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const res = await api.employeeSummary({
        start_date: startDate,
        end_date: endDate,
        branch_id: branch !== "ALL" ? branch : undefined,
        department_id: department !== "ALL" ? department : undefined,
        search: debouncedSearch.trim() || undefined,
        employee_status: employeeStatus,
        page,
        page_size: PAGE_SIZE,
      });
      if (reqId !== requestSeqRef.current) return;
      const maxPage = Math.max(1, Math.ceil(res.total / PAGE_SIZE));
      if (page > maxPage) {
        setPage(maxPage);
        return;
      }
      setData(res);
      onTotalChangeRef.current?.(res.total);
      onLastCalculatedChangeRef.current?.(res.last_calculated_at ?? null);
    } catch (err) {
      if (reqId !== requestSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Failed to load employee summary");
      setData(null);
    } finally {
      if (reqId === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [startDate, endDate, branch, department, employeeStatus, debouncedSearch, page, refreshKey]);

  useEffect(() => {
    void fetchSummary();
  }, [fetchSummary]);

  function handleMonthChange(value: string) {
    if (!value) return;
    const bounds = boundsFromMonth(value);
    setMonth(value);
    setStartDate(bounds.start);
    setEndDate(bounds.end);
  }

  async function handleExportCsv() {
    if (startDate > endDate) {
      setError("Start date must be on or before the end date.");
      return;
    }
    setExporting(true);
    setError("");
    try {
      const allItems: EmployeeSummary[] = [];
      let nextPage = 1;
      while (true) {
        const res = await api.employeeSummary({
          start_date: startDate,
          end_date: endDate,
          branch_id: branch !== "ALL" ? branch : undefined,
          department_id: department !== "ALL" ? department : undefined,
          search: debouncedSearch.trim() || undefined,
          employee_status: employeeStatus,
          page: nextPage,
          page_size: 100,
        });
        for (const item of res.items) {
          allItems.push(toExportSummary(item));
        }
        if (res.items.length < 100 || allItems.length >= res.total) break;
        nextPage += 1;
      }
      exportSummariesToCsv(allItems, `employee_summary_${startDate}_${endDate}.csv`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export CSV");
    } finally {
      setExporting(false);
    }
  }

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const startItem = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const endItem = Math.min(total, page * PAGE_SIZE);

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
          <label className="field-label">Employees</label>
          <select
            className="select"
            value={employeeStatus}
            onChange={(e) => setEmployeeStatus(e.target.value as "active" | "all" | "inactive")}
            aria-label="Employee status filter"
          >
            <option value="active">Active only</option>
            <option value="all">Include inactive</option>
            <option value="inactive">Inactive only</option>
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
            onClick={() => void handleExportCsv()}
            loading={exporting}
          >
            Export CSV
          </Button>
        </div>
      </div>

      {loading ? (
        <div className="table-container">
          <table className="data-table">
            <tbody>
              <tr>
                <td colSpan={10}>
                  <div style={{ padding: "2rem", textAlign: "center" }}>
                    <div className="skeleton" style={{ width: "40%", height: "1rem", margin: "0 auto 1rem" }} />
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          icon={<User size={36} />}
          title="No employee summaries found"
          description="No employees match the selected filters."
        />
      ) : (
        <>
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
                {items.map((s) => {
                  const deptLabel = s.department_name || "—";
                  const desigLabel = s.designation_name || "—";
                  return (
                    <tr key={s.employee_id} className="rollup-row">
                      <td>
                        <div className="emp-cell">
                          <div className="emp-avatar" aria-hidden="true">
                            {s.full_name.charAt(0).toUpperCase()}
                          </div>
                          <div className="emp-info">
                            <span className="emp-name" style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                              {s.full_name}
                              {!s.is_active && (
                                <Badge variant="neutral" size="sm">
                                  Inactive
                                </Badge>
                              )}
                            </span>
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
                      <td style={{ color: "var(--color-warning)", fontWeight: 600 }}>{s.half_day}</td>
                      <td style={{ color: "var(--color-danger)", fontWeight: 600 }}>{s.absent}</td>
                      <td style={{ color: "var(--color-primary)", fontWeight: 600 }}>{s.anomalies}</td>
                      <td style={{ textAlign: "right", fontFamily: "var(--font-mono, ui-monospace)", fontSize: "0.825rem" }}>
                        {formatDuration(s.worked_minutes)}
                      </td>
                      <td style={{ textAlign: "right", fontFamily: "var(--font-mono, ui-monospace)", fontSize: "0.825rem" }}>
                        {formatDuration(s.overtime_minutes)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              flexWrap: "wrap",
              gap: "0.75rem",
              padding: "0.65rem 0.25rem",
              fontSize: "0.82rem",
              color: "var(--text-secondary)",
            }}
          >
            <span>
              Showing <strong>{startItem}–{endItem}</strong> of <strong>{total}</strong>
            </span>
            <div style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
              <Button
                variant="secondary"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                Previous
              </Button>
              <span style={{ padding: "0 0.35rem", fontWeight: 600 }}>
                Page {page} of {totalPages}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
