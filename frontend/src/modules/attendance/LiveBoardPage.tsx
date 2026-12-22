import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CalendarClock,
  Clock,
  Download,
  FileText,
  RefreshCw,
  Search,
  UserCheck,
  UserX,
  Users,
  Wrench,
} from "lucide-react";
import {
  api,
  Branch,
  DailyAttendanceRecord,
  Department,
  Employee,
  LiveBoard,
  LiveBoardCard,
  ShiftTemplate,
  UnassignedPunch,
} from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { LoadingRow } from "../../components/common/Spinner";
import { useAuth } from "../../context/AuthContext";
import { formatDuration } from "../shifts/shiftUtils";
import { FixMissingPunchModal } from "./FixMissingPunchModal";
import { SwitchShiftModal } from "./SwitchShiftModal";
import { TraceInspectorModal } from "./TraceInspectorModal";

const BUCKETS = [
  { id: "MISSING", label: "Missing", count: "missing_count", accent: "var(--color-danger)", icon: UserX },
  { id: "ABSENT_3_DAY", label: "Absent 3 days", count: "absent_3_day_count", accent: "var(--color-danger)", icon: AlertTriangle },
  { id: "LATE", label: "Late", count: "late_count", accent: "var(--color-warning)", icon: Clock },
  { id: "IN", label: "In", count: "in_count", accent: "var(--color-success)", icon: UserCheck },
] as const;

const TONE: Record<string, "danger" | "warning" | "info" | "success"> = {
  MISSING: "danger",
  ABSENT_3_DAY: "danger",
  LATE: "warning",
  IN: "success",
};

function isoDateDaysAgo(days: number): string {
  const dt = new Date();
  dt.setDate(dt.getDate() - days);
  return dt.toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });
}

function csvEscape(value: string): string {
  if (/[",\n\r]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

export function LiveBoardPage() {
  const { can } = useAuth();
  const canRecalculate = can("attendance.daily.recalculate");
  const canUpdateRoster = can("roster.instance.update");
  const canRegularize = can("attendance.regularization.create") || can("attendance.regularization.review");
  const canApproveReg = can("attendance.regularization.review");

  const [activeTab, setActiveTab] = useState<"live" | "anomalies" | "unassigned">("live");
  const [board, setBoard] = useState<LiveBoard | null>(null);
  const [bucket, setBucket] = useState<string>("MISSING");
  const [startDate, setStartDate] = useState<string>("");
  const [endDate, setEndDate] = useState<string>("");
  const [dailyRecords, setDailyRecords] = useState<DailyAttendanceRecord[]>([]);
  const [unassignedPunches, setUnassignedPunches] = useState<UnassignedPunch[]>([]);
  const [unassignedReasonFilter, setUnassignedReasonFilter] = useState<string>("ALL");
  const [actionableOnly, setActionableOnly] = useState(false);
  const [selectedUnassignedIds, setSelectedUnassignedIds] = useState<Set<string>>(new Set());
  const [selectedAnomalyIds, setSelectedAnomalyIds] = useState<Set<string>>(new Set());
  const [bulkRecalculating, setBulkRecalculating] = useState(false);
  const [recalcKey, setRecalcKey] = useState<string | null>(null);
  const [templates, setTemplates] = useState<ShiftTemplate[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [flash, setFlash] = useState("");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(false);

  // Filters
  const [search, setSearch] = useState("");
  const [branchFilter, setBranchFilter] = useState("ALL");
  const [deptFilter, setDeptFilter] = useState("ALL");
  const [anomalyFilter, setAnomalyFilter] = useState<"ALL" | "NEEDS_REVIEW" | "SINGLE_PUNCH" | "LATE_PENALTY">("ALL");

  // Resolution Modals
  const [traceRecord, setTraceRecord] = useState<DailyAttendanceRecord | null>(null);
  const [switchShiftPunch, setSwitchShiftPunch] = useState<UnassignedPunch | null>(null);
  const [fixPunchRecord, setFixPunchRecord] = useState<DailyAttendanceRecord | null>(null);

  const loadData = useCallback(
    async (silent = false) => {
      if (silent) {
        setRefreshing(true);
      } else {
        setLoading(true);
      }
      try {
        const params = {
          start_date: startDate || undefined,
          end_date: endDate || undefined,
        };
        const [nextBoard, nextDaily, nextUnassigned, nextEmps, nextBranches, nextDepts, nextTpls] = await Promise.all([
          api.liveBoard(),
          api.dailyAttendance(params).catch(() => [] as DailyAttendanceRecord[]),
          api.unassignedPunches(params).catch(() => [] as UnassignedPunch[]),
          api.employeesList({ is_active: true }).catch(() => [] as Employee[]),
          api.branches().catch(() => [] as Branch[]),
          api.departments().catch(() => [] as Department[]),
          api.shiftTemplates(false).catch(() => [] as ShiftTemplate[]),
        ]);
        setBoard(nextBoard);
        setDailyRecords(nextDaily);
        setUnassignedPunches(nextUnassigned);
        setEmployees(nextEmps);
        setBranches(nextBranches);
        setDepartments(nextDepts);
        setTemplates(nextTpls);
        setSelectedUnassignedIds(new Set());
        setSelectedAnomalyIds(new Set());
        setLastUpdated(new Date());
        setError("");
      } catch (err) {
        setError(err instanceof Error ? err.message : "The live board could not be loaded.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [startDate, endDate],
  );

  useEffect(() => {
    void loadData(false);
  }, [loadData]);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = window.setInterval(() => {
      void loadData(true);
    }, 30_000);
    return () => window.clearInterval(timer);
  }, [autoRefresh, loadData]);

  const empMap = useMemo(() => new Map(employees.map((e) => [e.id, e])), [employees]);
  const branchMap = useMemo(() => new Map(branches.map((b) => [b.id, b])), [branches]);
  const deptMap = useMemo(() => new Map(departments.map((d) => [d.id, d])), [departments]);

  const branchOptions = useMemo(() => {
    const names = new Set<string>();
    for (const b of branches) {
      if (b.is_active) names.add(b.name);
    }
    for (const c of board?.cards ?? []) {
      if (c.branch_name) names.add(c.branch_name);
    }
    return Array.from(names).sort();
  }, [branches, board]);

  const deptOptions = useMemo(() => {
    const names = new Set<string>();
    for (const d of departments) {
      if (d.is_active) names.add(d.name);
    }
    for (const c of board?.cards ?? []) {
      if (c.department_name) names.add(c.department_name);
    }
    return Array.from(names).sort();
  }, [departments, board]);

  const filteredLiveCards = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (board?.cards ?? []).filter((card) => {
      if (card.bucket !== bucket) return false;
      if (branchFilter !== "ALL" && card.branch_name !== branchFilter) return false;
      if (deptFilter !== "ALL" && (card.department_name || "") !== deptFilter) return false;
      if (
        q &&
        !card.full_name.toLowerCase().includes(q) &&
        !card.employee_code.toLowerCase().includes(q) &&
        !card.detail.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [board, bucket, branchFilter, deptFilter, search]);

  const anomalyRecords = useMemo(() => {
    return dailyRecords
      .filter(
        (r) =>
          r.status === "NEEDS_REVIEW" ||
          r.is_single_punch ||
          (r.anomaly_code !== null && r.anomaly_code !== ""),
      )
      .sort((a, b) => b.calendar_date.localeCompare(a.calendar_date));
  }, [dailyRecords]);

  const filteredAnomalies = useMemo(() => {
    const q = search.trim().toLowerCase();
    return anomalyRecords.filter((rec) => {
      const emp = empMap.get(rec.employee_id);
      const bName = emp?.branch_id ? branchMap.get(emp.branch_id)?.name ?? "" : "";
      const dName = emp?.department_id ? deptMap.get(emp.department_id)?.name ?? "" : "";

      if (branchFilter !== "ALL" && bName !== branchFilter) return false;
      if (deptFilter !== "ALL" && dName !== deptFilter) return false;
      if (anomalyFilter === "NEEDS_REVIEW" && rec.status !== "NEEDS_REVIEW") return false;
      if (anomalyFilter === "SINGLE_PUNCH" && !rec.is_single_punch && rec.anomaly_code !== "SINGLE_PUNCH") {
        return false;
      }
      if (anomalyFilter === "LATE_PENALTY" && !(rec.anomaly_code ?? "").startsWith("LATE_PENALTY")) {
        return false;
      }

      if (q) {
        const name = emp?.full_name.toLowerCase() ?? "";
        const code = emp?.employee_code.toLowerCase() ?? "";
        const anom = (rec.anomaly_code ?? "").toLowerCase();
        if (!name.includes(q) && !code.includes(q) && !anom.includes(q) && !rec.calendar_date.includes(q)) {
          return false;
        }
      }
      return true;
    });
  }, [anomalyRecords, empMap, branchMap, deptMap, branchFilter, deptFilter, anomalyFilter, search]);

  const anomalyCounts = useMemo(() => {
    let needsReview = 0;
    let singlePunch = 0;
    let latePenalty = 0;
    for (const r of anomalyRecords) {
      if (r.status === "NEEDS_REVIEW") needsReview += 1;
      if (r.is_single_punch || r.anomaly_code === "SINGLE_PUNCH") singlePunch += 1;
      if ((r.anomaly_code ?? "").startsWith("LATE_PENALTY")) latePenalty += 1;
    }
    return { total: anomalyRecords.length, needsReview, singlePunch, latePenalty };
  }, [anomalyRecords]);

  const filteredUnassigned = useMemo(() => {
    const q = search.trim().toLowerCase();
    return unassignedPunches.filter((p) => {
      if (actionableOnly && p.reason === "PENDING_EVALUATION") return false;
      if (branchFilter !== "ALL" && p.branch_name !== branchFilter) return false;
      if (deptFilter !== "ALL" && (p.department_name || "") !== deptFilter) return false;
      if (unassignedReasonFilter === "NO_SHIFT") {
        if (p.reason !== "NO_SHIFT_SCHEDULED" && p.reason !== "UNPUBLISHED_ROSTER") return false;
      } else if (unassignedReasonFilter === "REST_OR_HOLIDAY") {
        if (p.reason !== "REST_DAY" && p.reason !== "HOLIDAY") return false;
      } else if (unassignedReasonFilter !== "ALL" && p.reason !== unassignedReasonFilter) {
        return false;
      }
      if (
        q &&
        !p.full_name.toLowerCase().includes(q) &&
        !p.employee_code.toLowerCase().includes(q) &&
        !p.reason_detail.toLowerCase().includes(q) &&
        !p.calendar_date.includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [unassignedPunches, actionableOnly, branchFilter, deptFilter, unassignedReasonFilter, search]);

  const unassignedCounts = useMemo(() => {
    let noShift = 0;
    let outsideWindow = 0;
    let restOrHoliday = 0;
    for (const p of unassignedPunches) {
      if (p.reason === "NO_SHIFT_SCHEDULED" || p.reason === "UNPUBLISHED_ROSTER") noShift += 1;
      else if (p.reason === "OUTSIDE_SHIFT_WINDOW") outsideWindow += 1;
      else if (p.reason === "REST_DAY" || p.reason === "HOLIDAY") restOrHoliday += 1;
    }
    return { total: unassignedPunches.length, noShift, outsideWindow, restOrHoliday };
  }, [unassignedPunches]);

  async function handleRecalculatePunch(p: UnassignedPunch) {
    setRecalcKey(p.punch_id);
    setError("");
    setFlash("");
    try {
      await api.recalculateAttendance(p.employee_id, p.calendar_date);
      setFlash(`Recalculated ${p.full_name} for ${p.calendar_date}.`);
      await loadData(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Recalculation failed");
    } finally {
      setRecalcKey(null);
    }
  }

  async function handleBulkRecalculate() {
    if (!canRecalculate) return;
    const targets = new Map<string, { employee_id: string; calendar_date: string }>();
    if (activeTab === "unassigned") {
      for (const p of filteredUnassigned) {
        if (selectedUnassignedIds.has(p.punch_id)) {
          targets.set(`${p.employee_id}::${p.calendar_date}`, {
            employee_id: p.employee_id,
            calendar_date: p.calendar_date,
          });
        }
      }
    } else if (activeTab === "anomalies") {
      for (const r of filteredAnomalies) {
        if (selectedAnomalyIds.has(r.id)) {
          targets.set(`${r.employee_id}::${r.calendar_date}`, {
            employee_id: r.employee_id,
            calendar_date: r.calendar_date,
          });
        }
      }
    }
    if (targets.size === 0) return;

    setBulkRecalculating(true);
    setError("");
    setFlash("");
    let ok = 0;
    let failed = 0;
    for (const item of targets.values()) {
      try {
        await api.recalculateAttendance(item.employee_id, item.calendar_date);
        ok += 1;
      } catch {
        failed += 1;
      }
    }
    setBulkRecalculating(false);
    setFlash(
      failed === 0
        ? `Recalculated ${ok} employee-day(s).`
        : `Recalculated ${ok} employee-day(s); ${failed} failed (e.g. unscheduled).`,
    );
    await loadData(true);
  }

  function handleExportCsv() {
    const rows: string[][] = [];
    if (activeTab === "live") {
      rows.push(["Bucket", "Employee Code", "Employee Name", "Branch", "Department", "Detail"]);
      for (const c of filteredLiveCards) {
        rows.push([c.bucket, c.employee_code, c.full_name, c.branch_name, c.department_name, c.detail]);
      }
    } else if (activeTab === "unassigned") {
      rows.push(["Date", "Punch Time", "Employee Code", "Employee Name", "Branch", "Department", "Source", "Reason", "Detail"]);
      for (const p of filteredUnassigned) {
        rows.push([
          p.calendar_date,
          p.punch_time,
          p.employee_code,
          p.full_name,
          p.branch_name,
          p.department_name,
          p.source,
          p.reason,
          p.reason_detail,
        ]);
      }
    } else {
      rows.push(["Date", "Employee Code", "Employee Name", "Branch", "Department", "Status", "Anomaly Code", "Worked (m)", "Scheduled (m)"]);
      for (const r of filteredAnomalies) {
        const emp = empMap.get(r.employee_id);
        const bName = emp?.branch_id ? branchMap.get(emp.branch_id)?.name ?? "" : "";
        const dName = emp?.department_id ? deptMap.get(emp.department_id)?.name ?? "" : "";
        rows.push([
          r.calendar_date,
          emp?.employee_code ?? "",
          emp?.full_name ?? r.employee_id,
          bName,
          dName,
          r.status,
          r.anomaly_code ?? (r.is_single_punch ? "SINGLE_PUNCH" : ""),
          String(r.worked_duration_minutes),
          String(r.scheduled_duration_minutes),
        ]);
      }
    }
    const csv = rows.map((r) => r.map(csvEscape).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download =
      activeTab === "live"
        ? `live-board-${bucket.toLowerCase()}.csv`
        : activeTab === "unassigned"
          ? `unassigned-punches${startDate || endDate ? `-${startDate || "start"}-to-${endDate || "today"}` : "-all"}.csv`
          : `attendance-anomalies${startDate || endDate ? `-${startDate || "start"}-to-${endDate || "today"}` : "-all"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
      {/* Header Row */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "0.75rem",
        }}
      >
        <div>
          <h1 style={{ fontSize: "1.3rem", fontWeight: 700, margin: 0, color: "var(--text-primary)" }}>
            Live Attendance & Anomalies
          </h1>
          <p style={{ margin: "0.2rem 0 0", fontSize: "0.85rem", color: "var(--text-secondary)" }}>
            Monitor today&apos;s live attendance floor and review evaluated daily exceptions.
          </p>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", flexWrap: "wrap" }}>
          {lastUpdated && (
            <span style={{ fontSize: "0.76rem", color: "var(--text-muted)", marginRight: "0.25rem" }}>
              Updated {lastUpdated.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
            </span>
          )}
          <Button
            variant={autoRefresh ? "primary" : "secondary"}
            size="sm"
            onClick={() => setAutoRefresh((v) => !v)}
          >
            Auto-refresh {autoRefresh ? "ON (30s)" : "OFF"}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void loadData(true)}
            disabled={loading || refreshing}
          >
            <RefreshCw size={14} className={refreshing ? "animate-spin" : ""} style={{ marginRight: "0.35rem" }} />
            Refresh
          </Button>
          <Button variant="secondary" size="sm" onClick={handleExportCsv}>
            <Download size={14} style={{ marginRight: "0.35rem" }} />
            Export CSV
          </Button>
        </div>
      </div>

      {/* Top-Level Underline Tabs */}
      <div
        style={{
          display: "flex",
          gap: "1.5rem",
          borderBottom: "1px solid var(--border-default)",
        }}
      >
        <button
          type="button"
          onClick={() => setActiveTab("live")}
          style={{
            padding: "0.65rem 0.25rem",
            background: "transparent",
            border: "none",
            borderBottom: activeTab === "live" ? "2px solid var(--color-primary)" : "2px solid transparent",
            color: activeTab === "live" ? "var(--color-primary)" : "var(--text-muted)",
            fontWeight: 600,
            fontSize: "0.875rem",
            cursor: "pointer",
          }}
        >
          Live Floor (Today)
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("anomalies")}
          style={{
            padding: "0.65rem 0.25rem",
            background: "transparent",
            border: "none",
            borderBottom: activeTab === "anomalies" ? "2px solid var(--color-primary)" : "2px solid transparent",
            color: activeTab === "anomalies" ? "var(--color-primary)" : "var(--text-muted)",
            fontWeight: 600,
            fontSize: "0.875rem",
            cursor: "pointer",
            display: "inline-flex",
            alignItems: "center",
            gap: "0.45rem",
          }}
        >
          Attendance Anomalies
          {anomalyCounts.total > 0 && (
            <Badge variant="warning" size="sm">
              {anomalyCounts.total}
            </Badge>
          )}
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("unassigned")}
          style={{
            padding: "0.65rem 0.25rem",
            background: "transparent",
            border: "none",
            borderBottom: activeTab === "unassigned" ? "2px solid var(--color-primary)" : "2px solid transparent",
            color: activeTab === "unassigned" ? "var(--color-primary)" : "var(--text-muted)",
            fontWeight: 600,
            fontSize: "0.875rem",
            cursor: "pointer",
            display: "inline-flex",
            alignItems: "center",
            gap: "0.45rem",
          }}
        >
          Unassigned Punches
          {unassignedCounts.total > 0 && (
            <Badge variant="danger" size="sm">
              {unassignedCounts.total}
            </Badge>
          )}
        </button>
      </div>

      {/* KPI Strip */}
      {activeTab === "live" ? (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
            gap: "0.75rem",
          }}
        >
          {BUCKETS.map((item) => {
            const Icon = item.icon;
            const active = bucket === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className="card-panel"
                onClick={() => setBucket(item.id)}
                style={{
                  padding: "0.9rem 1rem",
                  marginBottom: 0,
                  textAlign: "left",
                  borderColor: active ? "var(--color-primary)" : undefined,
                  borderTop: `3px solid ${item.accent}`,
                  cursor: "pointer",
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                }}
              >
                <div>
                  <div style={{ fontSize: "0.74rem", color: "var(--text-muted)", textTransform: "uppercase", fontWeight: 600 }}>
                    {item.label}
                  </div>
                  <div style={{ fontSize: "1.45rem", fontWeight: 700, marginTop: "0.15rem" }}>
                    {board ? board[item.count] : "–"}
                  </div>
                </div>
                <Icon size={20} style={{ color: item.accent, opacity: 0.85 }} />
              </button>
            );
          })}
        </div>
      ) : activeTab === "anomalies" ? (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
            gap: "0.75rem",
          }}
        >
          {[
            { id: "ALL", label: "All Anomalies", value: anomalyCounts.total, accent: "var(--color-primary)" },
            { id: "NEEDS_REVIEW", label: "Needs Review", value: anomalyCounts.needsReview, accent: "var(--color-warning)" },
            { id: "SINGLE_PUNCH", label: "Single Punch", value: anomalyCounts.singlePunch, accent: "var(--color-danger)" },
            { id: "LATE_PENALTY", label: "Late Penalty", value: anomalyCounts.latePenalty, accent: "var(--color-info)" },
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              className="card-panel"
              onClick={() => setAnomalyFilter(item.id as typeof anomalyFilter)}
              style={{
                padding: "0.9rem 1rem",
                marginBottom: 0,
                textAlign: "left",
                borderColor: anomalyFilter === item.id ? "var(--color-primary)" : undefined,
                borderTop: `3px solid ${item.accent}`,
                cursor: "pointer",
              }}
            >
              <div style={{ fontSize: "0.74rem", color: "var(--text-muted)", textTransform: "uppercase", fontWeight: 600 }}>
                {item.label}
              </div>
              <div style={{ fontSize: "1.45rem", fontWeight: 700, marginTop: "0.15rem" }}>
                {item.value}
              </div>
            </button>
          ))}
        </div>
      ) : (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
            gap: "0.75rem",
          }}
        >
          {[
            { id: "ALL", label: "All Unassigned", value: unassignedCounts.total, accent: "var(--color-primary)" },
            { id: "NO_SHIFT", label: "No Shift Scheduled", value: unassignedCounts.noShift, accent: "var(--color-danger)" },
            { id: "OUTSIDE_SHIFT_WINDOW", label: "Outside Window", value: unassignedCounts.outsideWindow, accent: "var(--color-warning)" },
            { id: "REST_OR_HOLIDAY", label: "Rest / Holiday", value: unassignedCounts.restOrHoliday, accent: "var(--color-info)" },
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              className="card-panel"
              onClick={() => setUnassignedReasonFilter(item.id)}
              style={{
                padding: "0.9rem 1rem",
                marginBottom: 0,
                textAlign: "left",
                borderColor: unassignedReasonFilter === item.id ? "var(--color-primary)" : undefined,
                borderTop: `3px solid ${item.accent}`,
                cursor: "pointer",
              }}
            >
              <div style={{ fontSize: "0.74rem", color: "var(--text-muted)", textTransform: "uppercase", fontWeight: 600 }}>
                {item.label}
              </div>
              <div style={{ fontSize: "1.45rem", fontWeight: 700, marginTop: "0.15rem" }}>
                {item.value}
              </div>
            </button>
          ))}
        </div>
      )}

      {/* Search & Filter Toolbar */}
      <div
        style={{
          display: "flex",
          gap: "0.75rem",
          alignItems: "center",
          flexWrap: "wrap",
        }}
      >
        <div style={{ position: "relative", flex: "1 1 240px", maxWidth: "340px" }}>
          <Search
            size={15}
            style={{
              position: "absolute",
              left: "0.75rem",
              top: "50%",
              transform: "translateY(-50%)",
              color: "var(--text-muted)",
            }}
          />
          <input
            type="text"
            className="input"
            placeholder="Search employee name, code, or reason..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ paddingLeft: "2.15rem" }}
          />
        </div>

        <select
          className="select"
          value={branchFilter}
          onChange={(e) => setBranchFilter(e.target.value)}
          style={{ width: "auto", minWidth: "160px" }}
        >
          <option value="ALL">All Branches</option>
          {branchOptions.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>

        <select
          className="select"
          value={deptFilter}
          onChange={(e) => setDeptFilter(e.target.value)}
          style={{ width: "auto", minWidth: "170px" }}
        >
          <option value="ALL">All Departments</option>
          {deptOptions.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>

        {(activeTab === "anomalies" || activeTab === "unassigned") && (
          <div style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem", flexWrap: "wrap" }}>
            <input
              type="date"
              className="input"
              aria-label="Start date"
              value={startDate}
              max={endDate || undefined}
              onChange={(e) => setStartDate(e.target.value)}
              style={{ width: "auto" }}
            />
            <span style={{ fontSize: "0.8rem", color: "var(--text-muted)" }}>to</span>
            <input
              type="date"
              className="input"
              aria-label="End date"
              value={endDate}
              min={startDate || undefined}
              onChange={(e) => setEndDate(e.target.value)}
              style={{ width: "auto" }}
            />
            {(startDate || endDate) && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => {
                  setStartDate("");
                  setEndDate("");
                }}
              >
                Clear
              </Button>
            )}
          </div>
        )}

        {activeTab === "unassigned" && (
          <label
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: "0.4rem",
              fontSize: "0.82rem",
              color: "var(--text-secondary)",
              cursor: "pointer",
            }}
          >
            <input
              type="checkbox"
              checked={actionableOnly}
              onChange={(e) => setActionableOnly(e.target.checked)}
            />
            Actionable only
          </label>
        )}

        {canRecalculate &&
          ((activeTab === "unassigned" && selectedUnassignedIds.size > 0) ||
            (activeTab === "anomalies" && selectedAnomalyIds.size > 0)) && (
            <Button
              variant="primary"
              size="sm"
              loading={bulkRecalculating}
              onClick={() => void handleBulkRecalculate()}
            >
              <RefreshCw size={13} style={{ marginRight: "0.3rem" }} />
              Bulk Recalculate (
              {activeTab === "unassigned" ? selectedUnassignedIds.size : selectedAnomalyIds.size})
            </Button>
          )}
      </div>

      {flash ? <div className="alert alert-success">{flash}</div> : null}

      {/* Table Content */}
      {error ? (
        <div className="alert alert-error">{error}</div>
      ) : loading ? (
        <div className="table-container">
          <table className="data-table">
            <tbody>
              <LoadingRow cols={5} />
            </tbody>
          </table>
        </div>
      ) : activeTab === "live" ? (
        filteredLiveCards.length === 0 ? (
          <EmptyState
            icon={<Users size={28} />}
            title="Nobody in this list"
            description="No employees match the current bucket and filters on today's live board."
          />
        ) : (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Employee</th>
                  <th>Branch</th>
                  <th>Department</th>
                  <th>Why</th>
                </tr>
              </thead>
              <tbody>
                {filteredLiveCards.map((card) => (
                  <BoardRow
                    key={`${card.bucket}-${card.employee_id}`}
                    card={card}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : activeTab === "unassigned" ? (
        filteredUnassigned.length === 0 ? (
          <EmptyState
            icon={<Clock size={28} />}
            title="No unassigned punches found"
            description={
              startDate || endDate
                ? `All active punches from ${startDate || "start"} to ${endDate || "today"} were matched to a scheduled shift.`
                : "All active punches were matched to a scheduled shift."
            }
          />
        ) : (
          <div className="table-container">
            <table className="data-table">
              <thead>
                <tr>
                  {canRecalculate && (
                    <th style={{ width: 34 }}>
                      <input
                        type="checkbox"
                        aria-label="Select all unassigned punches"
                        checked={
                          filteredUnassigned.length > 0 &&
                          filteredUnassigned.every((p) => selectedUnassignedIds.has(p.punch_id))
                        }
                        onChange={(e) => {
                          if (e.target.checked) {
                            setSelectedUnassignedIds(new Set(filteredUnassigned.map((p) => p.punch_id)));
                          } else {
                            setSelectedUnassignedIds(new Set());
                          }
                        }}
                      />
                    </th>
                  )}
                  <th>Punch Time (IST)</th>
                  <th>Employee</th>
                  <th>Branch / Dept</th>
                  <th>Source</th>
                  <th>Reason</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredUnassigned.map((p) => (
                  <tr key={p.punch_id}>
                    {canRecalculate && (
                      <td>
                        <input
                          type="checkbox"
                          checked={selectedUnassignedIds.has(p.punch_id)}
                          onChange={(e) => {
                            setSelectedUnassignedIds((prev) => {
                              const next = new Set(prev);
                              if (e.target.checked) next.add(p.punch_id);
                              else next.delete(p.punch_id);
                              return next;
                            });
                          }}
                        />
                      </td>
                    )}
                    <td style={{ fontFamily: "var(--font-mono)", fontSize: "0.82rem", whiteSpace: "nowrap" }}>
                      <div>{p.calendar_date}</div>
                      <div style={{ color: "var(--text-muted)", fontSize: "0.76rem" }}>
                        {new Date(p.punch_time).toLocaleTimeString("en-IN", {
                          timeZone: "Asia/Kolkata",
                          hour: "2-digit",
                          minute: "2-digit",
                          hour12: false,
                        })}
                      </div>
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{p.full_name}</div>
                      <div style={{ color: "var(--text-muted)", fontSize: "0.8rem", fontFamily: "var(--font-mono)" }}>
                        {p.employee_code}
                      </div>
                    </td>
                    <td>
                      <div>{p.branch_name || "–"}</div>
                      <div style={{ color: "var(--text-muted)", fontSize: "0.78rem" }}>{p.department_name || "–"}</div>
                    </td>
                    <td>
                      <Badge variant="neutral" size="sm">
                        {p.source}
                      </Badge>
                    </td>
                    <td>
                      <Badge
                        variant={
                          p.reason === "NO_SHIFT_SCHEDULED" || p.reason === "UNPUBLISHED_ROSTER"
                            ? "danger"
                            : p.reason === "OUTSIDE_SHIFT_WINDOW"
                              ? "warning"
                              : "info"
                        }
                        size="sm"
                      >
                        {p.reason.replace(/_/g, " ")}
                      </Badge>
                      <div style={{ fontSize: "0.76rem", color: "var(--text-muted)", marginTop: "0.2rem" }}>
                        {p.reason_detail}
                      </div>
                    </td>
                    <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      <div style={{ display: "inline-flex", gap: "0.4rem" }}>
                        {canUpdateRoster && canRecalculate && p.reason !== "PENDING_EVALUATION" && (
                          <Button
                            variant="primary"
                            size="sm"
                            onClick={() => setSwitchShiftPunch(p)}
                          >
                            <CalendarClock size={13} style={{ marginRight: "0.3rem" }} />
                            Switch Shift
                          </Button>
                        )}
                        {canRecalculate && (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => void handleRecalculatePunch(p)}
                            disabled={recalcKey === p.punch_id}
                          >
                            <RefreshCw
                              size={13}
                              className={recalcKey === p.punch_id ? "animate-spin" : ""}
                              style={{ marginRight: "0.3rem" }}
                            />
                            Recalculate
                          </Button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : filteredAnomalies.length === 0 ? (
        <EmptyState
          icon={<AlertTriangle size={28} />}
          title="No attendance anomalies found"
          description={
            startDate || endDate
              ? `No NEEDS_REVIEW, single-punch, or flagged records found from ${startDate || "start"} to ${endDate || "today"}.`
              : "No NEEDS_REVIEW, single-punch, or flagged records found."
          }
        />
      ) : (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                {canRecalculate && (
                  <th style={{ width: 34 }}>
                    <input
                      type="checkbox"
                      aria-label="Select all attendance anomalies"
                      checked={
                        filteredAnomalies.length > 0 &&
                        filteredAnomalies.every((r) => selectedAnomalyIds.has(r.id))
                      }
                      onChange={(e) => {
                        if (e.target.checked) {
                          setSelectedAnomalyIds(new Set(filteredAnomalies.map((r) => r.id)));
                        } else {
                          setSelectedAnomalyIds(new Set());
                        }
                      }}
                    />
                  </th>
                )}
                <th>Date</th>
                <th>Employee</th>
                <th>Branch / Dept</th>
                <th>Status / Anomaly</th>
                <th>Worked / Sched</th>
                <th style={{ textAlign: "right" }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredAnomalies.map((rec) => {
                const emp = empMap.get(rec.employee_id);
                const bName = emp?.branch_id ? branchMap.get(emp.branch_id)?.name : "";
                const dName = emp?.department_id ? deptMap.get(emp.department_id)?.name : "";
                const isSinglePunch = rec.is_single_punch || rec.status === "NEEDS_REVIEW";
                return (
                  <tr key={rec.id}>
                    {canRecalculate && (
                      <td>
                        <input
                          type="checkbox"
                          checked={selectedAnomalyIds.has(rec.id)}
                          onChange={(e) => {
                            setSelectedAnomalyIds((prev) => {
                              const next = new Set(prev);
                              if (e.target.checked) next.add(rec.id);
                              else next.delete(rec.id);
                              return next;
                            });
                          }}
                        />
                      </td>
                    )}
                    <td style={{ fontFamily: "var(--font-mono)", fontSize: "0.82rem", whiteSpace: "nowrap" }}>
                      {rec.calendar_date}
                    </td>
                    <td>
                      <div style={{ fontWeight: 600 }}>{emp?.full_name || "Employee"}</div>
                      <div style={{ color: "var(--text-muted)", fontSize: "0.8rem", fontFamily: "var(--font-mono)" }}>
                        {emp?.employee_code || rec.employee_id.slice(0, 8)}
                      </div>
                    </td>
                    <td>
                      <div>{bName || "–"}</div>
                      <div style={{ color: "var(--text-muted)", fontSize: "0.78rem" }}>{dName || "–"}</div>
                    </td>
                    <td>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
                        <Badge
                          variant={
                            rec.status === "NEEDS_REVIEW"
                              ? "warning"
                              : rec.status === "ABSENT"
                                ? "danger"
                                : "info"
                          }
                          size="sm"
                        >
                          {rec.status}
                        </Badge>
                        {(rec.anomaly_code || rec.is_single_punch) && (
                          <Badge variant="danger" size="sm">
                            {rec.anomaly_code || "SINGLE_PUNCH"}
                          </Badge>
                        )}
                      </div>
                    </td>
                    <td style={{ fontSize: "0.84rem" }}>
                      {formatDuration(rec.worked_duration_minutes)} / {formatDuration(rec.scheduled_duration_minutes)}
                    </td>
                    <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                      <div style={{ display: "inline-flex", gap: "0.4rem" }}>
                        {isSinglePunch && canRegularize && (
                          <Button
                            variant="primary"
                            size="sm"
                            onClick={() => setFixPunchRecord(rec)}
                          >
                            <Wrench size={13} style={{ marginRight: "0.3rem" }} />
                            Fix Punch
                          </Button>
                        )}
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setTraceRecord(rec)}
                        >
                          <FileText size={13} style={{ marginRight: "0.3rem" }} />
                          Trace
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <TraceInspectorModal
        isOpen={traceRecord !== null}
        onClose={() => setTraceRecord(null)}
        record={traceRecord}
        employee={traceRecord ? empMap.get(traceRecord.employee_id) ?? null : null}
      />

      <SwitchShiftModal
        punch={switchShiftPunch}
        templates={templates}
        onClose={() => setSwitchShiftPunch(null)}
        onResolved={async () => {
          setFlash("Shift updated and attendance recalculated.");
          await loadData(true);
        }}
      />

      <FixMissingPunchModal
        record={fixPunchRecord}
        employee={fixPunchRecord ? empMap.get(fixPunchRecord.employee_id) ?? null : null}
        canApprove={canApproveReg}
        onClose={() => setFixPunchRecord(null)}
        onResolved={async () => {
          setFlash("Missing punch regularized and attendance recalculated.");
          await loadData(true);
        }}
      />
    </div>
  );
}

function BoardRow({
  card,
}: {
  card: LiveBoardCard;
}) {
  const initials = card.full_name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");

  return (
    <tr>
      <td>
        <div style={{ display: "flex", alignItems: "center", gap: "0.65rem" }}>
          <div
            style={{
              width: 30,
              height: 30,
              borderRadius: "9999px",
              background: "var(--bg-subtle)",
              border: "1px solid var(--border-default)",
              color: "var(--text-secondary)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: "0.72rem",
              fontWeight: 700,
              flexShrink: 0,
            }}
          >
            {initials || "?"}
          </div>
          <div>
            <div style={{ fontWeight: 600 }}>{card.full_name}</div>
            <div style={{ color: "var(--text-muted)", fontSize: "0.8rem", fontFamily: "var(--font-mono)" }}>
              {card.employee_code}
            </div>
          </div>
        </div>
      </td>
      <td>{card.branch_name || "–"}</td>
      <td>{card.department_name || "–"}</td>
      <td>
        <Badge variant={TONE[card.bucket] ?? "info"} size="sm">
          {card.detail}
        </Badge>
      </td>
    </tr>
  );
}
