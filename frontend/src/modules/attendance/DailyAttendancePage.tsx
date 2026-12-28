import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  CalendarCheck,
  CheckCircle2,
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
  PaginatedDailyAttendance,
  RecalculateRangeResult,
  ShiftTemplate,
} from "../../api";
import { Button } from "../../components/common/Button";
import { useAuth } from "../../context/AuthContext";
import { RollupKpiCards } from "./RollupKpiCards";
import { RollupFilters } from "./RollupFilters";
import { RollupTable } from "./RollupTable";
import { EmployeeSummaryTab } from "./EmployeeSummaryTab";
import { TraceInspectorModal } from "./TraceInspectorModal";
import { RecalculateModal } from "./RecalculateModal";
import {
  DEFAULT_FILTER_STATE,
  FilterState,
  istToday,
  KpiCounts,
} from "./rollupUtils";

const PAGE_SIZE = 25;

function formatLastCalculated(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });
}

export function DailyAttendancePage() {
  const { can } = useAuth();
  const today = istToday();

  const [dailyData, setDailyData] = useState<PaginatedDailyAttendance | null>(null);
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
  const [activeRecalcJob, setActiveRecalcJob] = useState<{ jobId: string; span: string } | null>(null);
  const [lastCalculated, setLastCalculated] = useState<string | null>(null);

  // Filters (default to today's records only)
  const [filter, setFilter] = useState<FilterState>({
    ...DEFAULT_FILTER_STATE,
    startDate: today,
    endDate: today,
  });
  const [debouncedSearch, setDebouncedSearch] = useState("");

  // View tabs
  const [activeTab, setActiveTab] = useState<"daily" | "summary">("daily");
  const [dateMode, setDateMode] = useState<"single" | "range">("single");
  const [summaryCount, setSummaryCount] = useState<number | null>(null);
  const [summaryRefreshKey, setSummaryRefreshKey] = useState(0);

  // KPI card selection state
  const [kpiSelectedKey, setKpiSelectedKey] = useState<
    "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY" | "ALL"
  >("ALL");

  // Modals
  const [traceRecord, setTraceRecord] = useState<DailyAttendanceRecord | null>(null);
  const [isRecalcOpen, setIsRecalcOpen] = useState(false);

  const handleSummaryLastCalculated = useCallback(
    (ts: string | null) => setLastCalculated(formatLastCalculated(ts)),
    [],
  );

  // Server-side pagination state
  const [page, setPage] = useState(1);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedSearch(filter.search), 250);
    return () => window.clearTimeout(timer);
  }, [filter.search]);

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

  // Reset page to 1 whenever any filter changes
  useEffect(() => {
    setPage(1);
  }, [
    filter.startDate,
    filter.endDate,
    filter.status,
    filter.department,
    filter.branch,
    filter.shift,
    filter.designation,
    filter.exceptionOnly,
    debouncedSearch,
  ]);

  // Load org metadata once on mount
  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api.employeesList().catch(() => [] as Employee[]),
      api.departments().catch(() => [] as Department[]),
      api.branches().catch(() => [] as Branch[]),
      api.designations().catch(() => [] as Designation[]),
      api.shiftTemplates().catch(() => [] as ShiftTemplate[]),
    ]).then(([empList, deptList, branchList, desigList, shiftList]) => {
      if (cancelled) return;
      setEmployees(empList);
      setDepartments(deptList);
      setBranches(branchList);
      setDesignations(desigList);
      setShifts(shiftList);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const loadDailyPage = useCallback(async () => {
    const reqId = ++requestSeqRef.current;
    if (filter.startDate > filter.endDate) {
      setDailyData(null);
      setError("Start date must be on or before the end date.");
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const res = await api.dailyAttendancePaged({
        start_date: filter.startDate,
        end_date: filter.endDate,
        branch_id: filter.branch !== "ALL" ? filter.branch : undefined,
        department_id: filter.department !== "ALL" ? filter.department : undefined,
        designation_id: filter.designation !== "ALL" ? filter.designation : undefined,
        shift_template_id: filter.shift !== "ALL" ? filter.shift : undefined,
        search: debouncedSearch.trim() || undefined,
        status: filter.status !== "ALL" ? filter.status : undefined,
        exception_only: filter.exceptionOnly,
        page,
        page_size: PAGE_SIZE,
      });
      if (reqId !== requestSeqRef.current) return;
      const maxPage = Math.max(1, Math.ceil(res.total / PAGE_SIZE));
      if (page > maxPage) {
        setPage(maxPage);
        return;
      }
      setDailyData(res);
      setLastCalculated(formatLastCalculated(res.last_calculated_at));
      setError("");
    } catch (err) {
      if (reqId !== requestSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Failed to load daily attendance");
    } finally {
      if (reqId === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [
    filter.startDate,
    filter.endDate,
    filter.branch,
    filter.department,
    filter.designation,
    filter.shift,
    filter.status,
    filter.exceptionOnly,
    debouncedSearch,
    page,
  ]);

  useEffect(() => {
    if (activeTab === "daily") {
      void loadDailyPage();
    }
  }, [activeTab, loadDailyPage]);

  const employeeMap = new Map(employees.map((e) => [e.id, e]));
  const deptMap = new Map(departments.map((d) => [d.id, d]));

  const records = dailyData?.items ?? [];
  const total = dailyData?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const startItem = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const endItem = Math.min(total, page * PAGE_SIZE);

  const counts: KpiCounts = {
    present: dailyData?.counts.present ?? 0,
    halfDay: dailyData?.counts.half_day ?? 0,
    absent: dailyData?.counts.absent ?? 0,
    anomaly: dailyData?.counts.anomaly ?? 0,
    total: dailyData?.counts.total ?? 0,
  };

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
      if (activeTab === "daily") {
        await loadDailyPage();
      } else {
        setSummaryRefreshKey((k) => k + 1);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run cutoff rollup");
    } finally {
      setRunningCutoff(false);
    }
  }

  async function handleQuickRecalculate(rec: DailyAttendanceRecord) {
    try {
      await api.recalculateAttendance(rec.employee_id, rec.calendar_date);
      await loadDailyPage();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to recalculate record");
    }
  }

  async function handleRecalculated(result: RecalculateRangeResult) {
    const span =
      result.start_date === result.end_date
        ? result.start_date
        : `${result.start_date} to ${result.end_date}`;
    setError("");
    setActiveRecalcJob({ jobId: result.job_id, span });
    setRecalcBanner(`Recalculating ${span}… Waiting for worker to finish.`);
  }

  useEffect(() => {
    if (!activeRecalcJob) return;
    let cancelled = false;
    const { jobId, span } = activeRecalcJob;

    const poll = async () => {
      try {
        const res = await api.recalculateAttendanceRangeStatus(jobId);
        if (cancelled) return;
        if (res.status === "SUCCESS") {
          setActiveRecalcJob(null);
          const countNote =
            res.evaluated !== null && res.evaluated !== undefined
              ? ` (${res.evaluated} day(s) evaluated)`
              : "";
          setRecalcBanner(`Recalculation complete for ${span}${countNote}.`);
          if (activeTab === "daily") {
            await loadDailyPage();
          } else {
            setSummaryRefreshKey((k) => k + 1);
          }
        } else if (res.status === "FAILURE") {
          setActiveRecalcJob(null);
          setRecalcBanner("");
          setError(res.error || "Recalculation failed.");
        }
      } catch {
        // Keep polling on transient network errors
      }
    };

    const timer = window.setInterval(() => {
      void poll();
    }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [activeRecalcJob, activeTab, loadDailyPage]);

  const handleExportCsv = async () => {
    if (filter.startDate > filter.endDate) {
      setError("Start date must be on or before the end date.");
      return;
    }
    try {
      const filename = `attendance_rollup_${filter.startDate}_${filter.endDate}.csv`;
      const allItems: DailyAttendanceRecord[] = [];
      let nextPage = 1;
      while (true) {
        const res = await api.dailyAttendancePaged({
          start_date: filter.startDate,
          end_date: filter.endDate,
          branch_id: filter.branch !== "ALL" ? filter.branch : undefined,
          department_id: filter.department !== "ALL" ? filter.department : undefined,
          designation_id: filter.designation !== "ALL" ? filter.designation : undefined,
          shift_template_id: filter.shift !== "ALL" ? filter.shift : undefined,
          search: debouncedSearch.trim() || undefined,
          status: filter.status !== "ALL" ? filter.status : undefined,
          exception_only: filter.exceptionOnly,
          page: nextPage,
          page_size: 100,
        });
        allItems.push(...res.items);
        if (res.items.length < 100 || allItems.length >= res.total) break;
        nextPage += 1;
      }

      const esc = (v: unknown) => {
        const s = String(v ?? "");
        return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
      };
      const csvLines = [
        "calendar_date,employee_id,employee_code,full_name,department,status,worked_duration_minutes,scheduled_duration_minutes,late_minutes,early_departure_minutes,overtime_minutes,is_single_punch,anomaly_code",
        ...allItems.map((rec) => {
          const emp = employeeMap.get(rec.employee_id);
          const dept = emp?.department_id ? deptMap.get(emp.department_id)?.name : "";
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
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export CSV");
    }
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
              onClick={() => {
                if (activeTab === "daily") {
                  void loadDailyPage();
                } else {
                  setSummaryRefreshKey((k) => k + 1);
                }
              }}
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

        {/* Last Calculated Banner */}
        <div className="rollup-meta">
          <div className="meta-item">
            <span style={{ fontWeight: 600 }}>Last calculated:</span>
            <span>{lastCalculated || "—"}</span>
          </div>
          <span
            className={`status-badge ${
              runningCutoff || activeRecalcJob ? "status-badge--processing" : "status-badge--ok"
            }`}
          >
            {runningCutoff || activeRecalcJob ? "Processing" : "Processing complete"}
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
          <span className="view-tab-count">{total}</span>
        </button>
        <button
          type="button"
          className={`view-tab ${activeTab === "summary" ? "active" : ""}`}
          onClick={() => setActiveTab("summary")}
        >
          <Users size={16} />
          <span>Employee Summary</span>
          {summaryCount !== null && <span className="view-tab-count">{summaryCount}</span>}
        </button>
      </div>

      {/* Tab Content */}
      {/* Daily Rollup KPI cards & filters apply to Daily Rollup, NOT Employee Summary */}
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
            onRefresh={() => void loadDailyPage()}
            refreshing={runningCutoff}
          />
          <RollupFilters
            filter={filter}
            onFilterChange={setFilter}
            onClearAll={() => {
              setDateMode("single");
              setFilter({ ...DEFAULT_FILTER_STATE, startDate: today, endDate: today });
              setKpiSelectedKey("ALL");
            }}
            departments={departments}
            branches={branches}
            designations={designations}
            shifts={shifts}
            activeFilterCount={activeFilterCount}
            mode={dateMode}
            onModeChange={setDateMode}
          />
          <RollupTable
            records={records}
            employees={employees}
            departments={departments}
            loading={loading}
            onExportCsv={() => void handleExportCsv()}
            onTrace={(rec) => setTraceRecord(rec)}
            onRecalculate={handleQuickRecalculate}
            onOpenRecalculate={() => setIsRecalcOpen(true)}
            canTrace={canTrace}
            canRecalculate={canRecalculate}
          />
          {total > 0 && (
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
          )}
        </>
      )}

      {activeTab === "summary" && (
        <EmployeeSummaryTab
          departments={departments}
          branches={branches}
          refreshKey={summaryRefreshKey}
          onTotalChange={setSummaryCount}
          onLastCalculatedChange={handleSummaryLastCalculated}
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
