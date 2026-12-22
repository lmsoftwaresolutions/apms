import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CalendarCheck,
  CheckCircle2,
  FileText,
  Play,
  RefreshCw,
  Users,
} from "lucide-react";
import {
  api,
  Branch,
  DailyAttendanceRecord,
  Department,
  Designation,
  Employee,
  RecalculateRangeResult,
  ShiftTemplate,
} from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { useAuth } from "../../context/AuthContext";
import {
  RollupKpiCards,
  RollupKpiCardsProps,
} from "./RollupKpiCards";
import { RollupFilters } from "./RollupFilters";
import { RollupTable } from "./RollupTable";
import { EmployeeSummaryTab } from "./EmployeeSummaryTab";
import { ExceptionsTab } from "./ExceptionsTab";
import { TraceInspectorModal } from "./TraceInspectorModal";
import { RecalculateModal } from "./RecalculateModal";
import {
  computeKpiCounts,
  DEFAULT_FILTER_STATE,
  FilterState,
  istToday,
} from "./rollupUtils";

function statusBadgeVariant(status: string): "success" | "warning" | "danger" | "info" | "neutral" {
  if (status === "PRESENT") return "success";
  if (status === "HALF_DAY" || status === "NEEDS_REVIEW") return "warning";
  if (status === "ABSENT" || status === "UNPAID_HOLIDAY" || status === "UNPAID_WEEKLY_OFF") return "danger";
  if (status === "REST_DAY") return "info";
  return "neutral";
}

export function DailyAttendancePage() {
  const { can } = useAuth();
  const today = istToday();

  const [records, setRecords] = useState<DailyAttendanceRecord[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [designations, setDesignations] = useState<Designation[]>([]);
  const [shifts, setShifts] = useState<ShiftTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [cutoffBanner, setCutoffBanner] = useState("");
  const [runningCutoff, setRunningCutoff] = useState(false);
  const [recalcBanner, setRecalcBanner] = useState("");
  const [lastCalculated, setLastCalculated] = useState<string | null>(null);

  // Filters (default to today's records only)
  const [filter, setFilter] = useState<FilterState>({
    ...DEFAULT_FILTER_STATE,
    startDate: today,
    endDate: today,
  });

  // View tabs
  const [activeTab, setActiveTab] = useState<"daily" | "summary" | "exceptions">("daily");

  // Keep kpiSelectedKey in sync when filter.status or filter.exceptionOnly changes
  useEffect(() => {
    if (filter.exceptionOnly && filter.status === "ALL") {
      setKpiSelectedKey("ANOMALY");
    } else if (filter.status === "ALL") {
      setKpiSelectedKey("ALL");
    } else {
      setKpiSelectedKey(filter.status as "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY" | "ALL");
    }
  }, [filter.status, filter.exceptionOnly]);

  // KPI card selection state
  const [kpiSelectedKey, setKpiSelectedKey] = useState<
    "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY" | "ALL"
  >("ALL");

  // Modals
  const [traceRecord, setTraceRecord] = useState<DailyAttendanceRecord | null>(null);
  const [isRecalcOpen, setIsRecalcOpen] = useState(false);

  // Pagination state
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);

  async function loadData() {
    if (filter.startDate > filter.endDate) {
      setRecords([]);
      setError("Start date must be on or before the end date.");
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [recList, empList, deptList, branchList, desigList, shiftList] = await Promise.all([
        api.dailyAttendance({
          start_date: filter.startDate,
          end_date: filter.endDate,
        }),
        employees.length > 0 ? Promise.resolve(employees) : api.employeesList(),
        departments.length > 0 ? Promise.resolve(departments) : api.departments(),
        branches.length > 0 ? Promise.resolve(branches) : api.branches(),
        designations.length > 0 ? Promise.resolve(designations) : api.designations(),
        shifts.length > 0 ? Promise.resolve(shifts) : api.shiftTemplates(),
      ]);
      setRecords(recList);
      if (employees.length === 0) setEmployees(empList);
      if (departments.length === 0) setDepartments(deptList);
      if (branches.length === 0) setBranches(branchList);
      if (designations.length === 0) setDesignations(desigList);
      if (shifts.length === 0) setShifts(shiftList);
      setLastCalculated(new Date().toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }));
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load daily attendance");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadData();
  }, [filter.startDate, filter.endDate]);

  // Reset page to 1 whenever filteredRecords length or filters change
  useEffect(() => {
    setPage(1);
  }, [filter.startDate, filter.endDate, filter.status, filter.department, filter.branch, filter.designation, filter.exceptionOnly, filter.search]);

  const employeeMap = new Map(employees.map((e) => [e.id, e]));
  const deptMap = new Map(departments.map((d) => [d.id, d]));

  // baseFilteredRecords: filtered by search, department, branch, designation only
  // (NOT status or exceptionOnly) — used for KPI counts so clicking a KPI card
  // does NOT change "All Records" or zero out other KPI counts.
  const baseFilteredRecords = records.filter((rec) => {
    const emp = employeeMap.get(rec.employee_id);
    if (filter.department !== "ALL" && (emp?.department_id || "") !== filter.department) return false;
    if (filter.branch !== "ALL" && (emp?.branch_id || "") !== filter.branch) return false;
    if (filter.designation !== "ALL" && (emp?.designation_id || "") !== filter.designation) return false;
    if (filter.shift !== "ALL" && (rec.shift_template_id || "") !== filter.shift) return false;
    if (filter.search.trim()) {
      const q = filter.search.trim().toLowerCase();
      const name = emp?.full_name.toLowerCase() || "";
      const code = emp?.employee_code.toLowerCase() || "";
      const dept = emp?.department_id ? deptMap.get(emp.department_id)?.name.toLowerCase() : "";
      if (!name.includes(q) && !code.includes(q) && !dept?.includes(q)) return false;
    }
    return true;
  });

  // filteredRecords: further filtered by status and exceptionOnly
  const filteredRecords = baseFilteredRecords.filter((rec) => {
    const emp = employeeMap.get(rec.employee_id);
    if (filter.status !== "ALL" && rec.status !== filter.status) return false;
    if (filter.exceptionOnly) {
      const isAnom =
        Boolean(rec.is_single_punch || rec.anomaly_code || rec.status === "NEEDS_REVIEW");
      if (!isAnom) return false;
    }
    return true;
  });

  const pageInfo =
    filteredRecords.length > 0
      ? `Showing ${(page - 1) * pageSize + 1} to ${Math.min(page * pageSize, filteredRecords.length)} of ${filteredRecords.length} (Page ${page} of ${Math.ceil(filteredRecords.length / pageSize)})`
      : `Showing 0 of ${filteredRecords.length} records`;

  const counts = computeKpiCounts(baseFilteredRecords);

  const activeFilterCount =
    (filter.search.trim() ? 1 : 0) +
    (filter.startDate !== today ? 1 : 0) +
    (filter.endDate !== today ? 1 : 0) +
    (filter.status !== "ALL" ? 1 : 0) +
    (filter.department !== "ALL" ? 1 : 0) +
    (filter.branch !== "ALL" ? 1 : 0) +
    (filter.shift !== "ALL" ? 1 : 0) +
    (filter.designation !== "ALL" ? 1 : 0) +
    (filter.exceptionOnly ? 1 : 0);

  const canRecalculate = can("attendance.daily.recalculate");
  const canTrace = can("attendance.trace.read");

  async function handleRunCutoff() {
    setRunningCutoff(true);
    setCutoffBanner("");
    setError("");
    try {
      const res = await api.runAttendanceCutoff();
      setCutoffBanner(`Cutoff rollup complete: ${res.evaluated} closed shift instance(s) evaluated.`);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run cutoff rollup");
    } finally {
      setRunningCutoff(false);
    }
  }

  async function handleQuickRecalculate(rec: DailyAttendanceRecord) {
    try {
      await api.recalculateAttendance(rec.employee_id, rec.calendar_date);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to recalculate record");
    }
  }

  async function handleRecalculated(result: RecalculateRangeResult) {
    const span =
      result.start_date === result.end_date
        ? result.start_date
        : `${result.start_date} to ${result.end_date}`;
    setRecalcBanner(
      `Recalculation queued for ${span}. Press Refresh after the worker finishes to load the new days.`,
    );
  }

  const handleExportCsv = () => {
    const filename = `attendance_rollup_${filter.startDate}_${filter.endDate}.csv`;
    const csvLines = [
      "calendar_date,employee_id,employee_code,full_name,department,status,worked_duration_minutes,scheduled_duration_minutes,late_minutes,early_departure_minutes,overtime_minutes,is_single_punch,anomaly_code",
      ...filteredRecords.map((rec) => {
        const emp = employeeMap.get(rec.employee_id);
        const dept = emp?.department_id ? deptMap.get(emp.department_id)?.name : "";
        const esc = (v: unknown) => {
          const s = String(v ?? "");
          return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
        };
        return [
          esc(rec.calendar_date),
          esc(rec.employee_id),
          esc(emp?.employee_code || ""),
          esc(emp?.full_name || ""),
          esc(dept),
          esc(rec.status),
          esc(rec.worked_duration_minutes),
          esc(rec.scheduled_duration_minutes),
          esc(rec.late_minutes),
          esc(rec.early_departure_minutes),
          esc(rec.overtime_minutes),
          esc(rec.is_single_punch),
          esc(rec.anomaly_code || ""),
        ].join(",");
      }),
    ].join("\n");
    const blob = new Blob([csvLines], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.style.visibility = "hidden";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="attendance-rollup">
      {/* Header */}
      <div className="rollup-header">
        <div className="rollup-top">
          <div className="rollup-icon">
            <Users size={20} color="var(--color-primary-fg)" />
          </div>
          <div>
            <h2 className="rollup-title">Attendance Rollup</h2>
            <p className="rollup-subtitle">
              Deterministic session pairing, N65 mid-shift gap exclusion, and immutable JSON explanation traces (M10).
            </p>
          </div>
          <div className="rollup-actions">
            <Button
              variant="secondary"
              size="sm"
              icon={<RefreshCw size={15} />}
              onClick={() => void loadData()}
            >
              Refresh
            </Button>
            {canRecalculate ? (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<Play size={15} />}
                  loading={runningCutoff}
                  onClick={() => void handleRunCutoff()}
                >
                  Run Cutoff
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setIsRecalcOpen(true)}
                >
                  Recalculate
                </Button>
              </>
            ) : null}
          </div>
        </div>
        <div className="rollup-meta">
          <div className="meta-item">
            <span style={{ fontWeight: 600 }}>Last calculated:</span>
            <span>{lastCalculated || "—"}</span>
          </div>
          <span
            className={`status-badge ${
              runningCutoff ? "status-badge--processing" : "status-badge--ok"
            }`}
          >
            {runningCutoff ? "Processing" : "Processing complete"}
          </span>
        </div>
      </div>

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

      {cutoffBanner ? (
        <div
          style={{
            padding: "0.75rem 1rem",
            borderRadius: "0.5rem",
            background: "var(--color-success-bg)",
            border: "1px solid var(--color-success-border)",
            color: "var(--color-success-fg)",
            marginBottom: "0.6rem",
            display: "flex",
            alignItems: "center",
            gap: "0.5rem",
            fontSize: "0.875rem",
          }}
        >
          <CheckCircle2 size={16} />
          <span>{cutoffBanner}</span>
        </div>
      ) : null}

      {recalcBanner ? (
        <div
          style={{
            padding: "0.75rem 1rem",
            borderRadius: "0.5rem",
            background: "var(--color-success-bg)",
            border: "1px solid var(--color-success-border)",
            color: "var(--color-success-fg)",
            marginBottom: "0.6rem",
            display: "flex",
            alignItems: "center",
            gap: "0.5rem",
            fontSize: "0.875rem",
          }}
        >
          <CheckCircle2 size={16} />
          <span>{recalcBanner}</span>
        </div>
      ) : null}

      {/* View Tabs */}
      <div className="view-tabs">
        <button
          type="button"
          className={`view-tab ${activeTab === "daily" ? "active" : ""}`}
          onClick={() => setActiveTab("daily")}
        >
          <CalendarCheck size={16} />
          <span>Daily Rollup</span>
          <span className="view-tab-count">{filteredRecords.length}</span>
        </button>
        <button
          type="button"
          className={`view-tab ${activeTab === "summary" ? "active" : ""}`}
          onClick={() => setActiveTab("summary")}
        >
          <Users size={16} />
          <span>Employee Summary</span>
          <span className="view-tab-count">{employees.length}</span>
        </button>
        <button
          type="button"
          className={`view-tab ${activeTab === "exceptions" ? "active" : ""}`}
          onClick={() => setActiveTab("exceptions")}
        >
          <AlertTriangle size={16} />
          <span>Exceptions</span>
          <span className="view-tab-count">{filteredRecords.filter((r) => Boolean(r.is_single_punch || r.anomaly_code || r.status === "NEEDS_REVIEW")).length}</span>
        </button>
      </div>

      {/* Tab Content */}
      {/* Daily Rollup KPI cards & filters apply to Daily Rollup and Exceptions, NOT Employee Summary */}
      {activeTab === "daily" && (
        <>
          <RollupKpiCards
            counts={counts}
            onStatusSelect={(key) => {
              if (key === "ANOMALY") {
                setFilter({ ...filter, status: "ALL", exceptionOnly: true });
              } else if (key === "ALL") {
                setFilter({ ...filter, status: "ALL", exceptionOnly: false });
              } else if (key === "PRESENT" || key === "HALF_DAY" || key === "ABSENT") {
                setFilter({ ...filter, status: key, exceptionOnly: false });
              }
              setKpiSelectedKey(key);
            }}
            selectedKey={kpiSelectedKey}
            onRefresh={() => void loadData()}
            refreshing={runningCutoff}
          />
          <RollupFilters
            filter={filter}
            onFilterChange={setFilter}
            onClearAll={() => {
              setFilter({ ...DEFAULT_FILTER_STATE, startDate: today, endDate: today });
              setKpiSelectedKey("ALL");
            }}
            departments={departments}
            branches={branches}
            designations={designations}
            shifts={shifts}
            activeFilterCount={activeFilterCount}
          />
        </>
      )}

      {activeTab === "daily" && (
        <>
          <RollupTable
            records={filteredRecords.slice((page - 1) * pageSize, page * pageSize)}
            employees={employees}
            departments={departments}
            loading={loading}
            onExportCsv={handleExportCsv}
            onTrace={(rec) => setTraceRecord(rec)}
            onRecalculate={handleQuickRecalculate}
            onOpenRecalculate={() => setIsRecalcOpen(true)}
            canTrace={canTrace}
            canRecalculate={canRecalculate}
          />
          <div className="pagination">
            <span className="pagination-info">
              {pageInfo}
            </span>
            <div className="pagination-controls">
              <select
                className="input page-size-select"
                value={pageSize}
                onChange={(e) => setPageSize(Number(e.target.value))}
              >
                <option value="25">25 / page</option>
                <option value="50">50 / page</option>
                <option value="100">100 / page</option>
              </select>
            </div>
            <div className="pagination-nav">
              <Button
                variant="ghost"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
              >
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  width={14}
                  height={14}
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M15 18l-6-6-6 6" />
                </svg>
              </Button>
              <span className="pagination-page">Page {page}</span>
              <Button
                variant="ghost"
                size="sm"
                disabled={page >= Math.ceil(filteredRecords.length / pageSize) || filteredRecords.length === 0}
                onClick={() => setPage(page + 1)}
              >
                <svg
                  xmlns="http://www.w3.org/2000/svg"
                  width={14}
                  height={14}
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M9 18l6-6 6 6" />
                </svg>
              </Button>
            </div>
          </div>
        </>
      )}

      {activeTab === "summary" && (
        <EmployeeSummaryTab
          employees={employees}
          departments={departments}
          branches={branches}
        />
      )}

      {activeTab === "exceptions" && (
        <ExceptionsTab
          records={filteredRecords}
          employees={employees}
          departments={departments}
          loading={loading}
          onTrace={(rec) => setTraceRecord(rec)}
          canTrace={canTrace}
        />
      )}

      {/* Explanation Trace Inspector Modal */}
      <TraceInspectorModal
        isOpen={Boolean(traceRecord)}
        onClose={() => setTraceRecord(null)}
        record={traceRecord}
        employee={traceRecord ? employeeMap.get(traceRecord.employee_id) || null : null}
      />

      {/* Recalculate Modal */}
      <RecalculateModal
        isOpen={isRecalcOpen}
        onClose={() => setIsRecalcOpen(false)}
        employees={employees}
        branches={branches}
        departments={departments}
        designations={designations}
        defaultDate={filter.startDate}
        defaultEndDate={filter.endDate}
        onRecalculated={handleRecalculated}
      />
    </div>
  );
}
