import {
  DailyAttendanceRecord,
  Department,
  Employee,
} from "../../api";
import { formatDuration } from "../shifts/shiftUtils";

/* ------------------------------------------------------------------ */
/* Types                                                              */
/* ------------------------------------------------------------------ */

export type RollupStatus = "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY";

export interface KpiCardDef {
  key: RollupStatus;
  label: string;
  color: "success" | "warning" | "danger" | "info";
}

export interface EmployeeSummary {
  id: string;
  employee_code: string;
  full_name: string;
  department: string | null;
  designation: string | null;
  branch: string | null;
  days: number;
  present: number;
  halfDay: number;
  absent: number;
  anomaly: number;
  workedMinutes: number;
  otMinutes: number;
  lateMinutes: number;
  earlyMinutes: number;
}

export interface ExceptionRow {
  id: string;
  employee_id: string;
  employee_code: string;
  full_name: string;
  department: string | null;
  calendar_date: string;
  type: "anomaly" | "single-punch";
  detail: string;
  record: DailyAttendanceRecord;
}

export interface FilterState {
  search: string;
  startDate: string;
  endDate: string;
  status: string;
  department: string;
  branch: string;
  shift: string;
  designation: string;
  exceptionOnly: boolean;
}

export const DEFAULT_FILTER_STATE: FilterState = {
  search: "",
  startDate: istToday(),
  endDate: istToday(),
  status: "ALL",
  department: "ALL",
  branch: "ALL",
  shift: "ALL",
  designation: "ALL",
  exceptionOnly: false,
};

/* ------------------------------------------------------------------ */
/* KPI cards                                                          */
/* ------------------------------------------------------------------ */

export const KPI_CARDS: KpiCardDef[] = [
  { key: "PRESENT", label: "Present", color: "success" },
  { key: "HALF_DAY", label: "Half Day", color: "warning" },
  { key: "ABSENT", label: "Absent", color: "danger" },
  { key: "ANOMALY", label: "Anomalies", color: "info" },
];

/* ------------------------------------------------------------------ */
/* Helpers                                                            */
/* ------------------------------------------------------------------ */

export function istToday(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

export function getMonthBounds(): { start: string; end: string } {
  const today = istToday();
  const [yearText, monthText] = today.split("-");
  const year = Number(yearText);
  const month = Number(monthText);
  const lastDay = String(new Date(year, month, 0).getDate()).padStart(2, "0");
  return {
    start: `${yearText}-${monthText}-01`,
    end: `${yearText}-${monthText}-${lastDay}`,
  };
}

export function avatarInitials(fullName: string): string {
  return fullName
    .split(" ")
    .map((part) => part.charAt(0))
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase() || "?";
}

export function statusBadgeVariant(status: string): "success" | "warning" | "danger" | "info" | "neutral" {
  if (status === "PRESENT") return "success";
  if (status === "HALF_DAY" || status === "NEEDS_REVIEW") return "warning";
  if (status === "ABSENT" || status === "UNPAID_HOLIDAY" || status === "UNPAID_WEEKLY_OFF") return "danger";
  if (status === "REST_DAY") return "info";
  return "neutral";
}

export function isAnomaly(rec: DailyAttendanceRecord): boolean {
  return Boolean(rec.is_single_punch || rec.anomaly_code || rec.status === "NEEDS_REVIEW");
}

/* ------------------------------------------------------------------ */
/* KPI counts                                                         */
/* ------------------------------------------------------------------ */

export interface KpiCounts {
  present: number;
  halfDay: number;
  absent: number;
  anomaly: number;
  total: number;
}

export function computeKpiCounts(records: DailyAttendanceRecord[]): KpiCounts {
  const present = records.filter((r) => r.status === "PRESENT").length;
  const halfDay = records.filter((r) => r.status === "HALF_DAY").length;
  const absent = records.filter((r) => r.status === "ABSENT").length;
  const anomaly = records.filter(isAnomaly).length;
  return { present, halfDay, absent, anomaly, total: records.length };
}

export function kpiPct(count: number, total: number): number {
  return total === 0 ? 0 : Math.round((count / total) * 100);
}

/* ------------------------------------------------------------------ */
/* Filtering                                                          */
/* ------------------------------------------------------------------ */

export function filterRecords(
  records: DailyAttendanceRecord[],
  employees: Employee[],
  departments: Department[],
  filter: FilterState,
): DailyAttendanceRecord[] {
  const employeeMap = new Map(employees.map((e) => [e.id, e]));
  const deptMap = new Map(departments.map((d) => [d.id, d]));

  return records.filter((rec) => {
    const emp = employeeMap.get(rec.employee_id);
    const dept = emp?.department_id ? deptMap.get(emp.department_id) : null;

    if (filter.status !== "ALL" && rec.status !== filter.status) return false;
    if (filter.department !== "ALL" && (emp?.department_id || "") !== filter.department) return false;
    if (filter.branch !== "ALL" && (emp?.branch_id || "") !== filter.branch) return false;
    if (filter.exceptionOnly && !isAnomaly(rec)) return false;

    if (filter.search.trim()) {
      const q = filter.search.trim().toLowerCase();
      const name = emp?.full_name.toLowerCase() || "";
      const code = emp?.employee_code.toLowerCase() || "";
      const deptName = dept?.name.toLowerCase() || "";
      if (!name.includes(q) && !code.includes(q) && !deptName.includes(q)) return false;
    }

    return true;
  });
}

/* ------------------------------------------------------------------ */
/* Employee summary aggregation                                       */
/* ------------------------------------------------------------------ */

export function aggregateEmployeeSummaries(
  records: DailyAttendanceRecord[],
  employees: Employee[],
  departments: Department[],
): EmployeeSummary[] {
  const employeeMap = new Map(employees.map((e) => [e.id, e]));
  const deptMap = new Map(departments.map((d) => [d.id, d]));

  const byEmp = new Map<string, EmployeeSummary>();

  for (const rec of records) {
    const emp = employeeMap.get(rec.employee_id);
    if (!emp) continue;

    let summary = byEmp.get(emp.id);
    if (!summary) {
      summary = {
        id: emp.id,
        employee_code: emp.employee_code,
        full_name: emp.full_name,
        department: emp.department_id ? deptMap.get(emp.department_id)?.name ?? null : null,
        designation: emp.designation ?? null,
        branch: emp.branch_id,
        days: 0,
        present: 0,
        halfDay: 0,
        absent: 0,
        anomaly: 0,
        workedMinutes: 0,
        otMinutes: 0,
        lateMinutes: 0,
        earlyMinutes: 0,
      };
      byEmp.set(emp.id, summary);
    }

    summary.days += 1;
    summary.workedMinutes += rec.worked_duration_minutes;
    summary.otMinutes += rec.overtime_minutes;
    summary.lateMinutes += rec.late_minutes;
    summary.earlyMinutes += rec.early_departure_minutes;

    if (rec.status === "PRESENT") summary.present += 1;
    else if (rec.status === "HALF_DAY") summary.halfDay += 1;
    else if (rec.status === "ABSENT") summary.absent += 1;

    if (isAnomaly(rec)) summary.anomaly += 1;
  }

  return Array.from(byEmp.values()).sort((a, b) => a.full_name.localeCompare(b.full_name));
}

/* ------------------------------------------------------------------ */
/* Exceptions filtering                                               */
/* ------------------------------------------------------------------ */

export function buildExceptions(
  records: DailyAttendanceRecord[],
  employees: Employee[],
  departments: Department[],
): ExceptionRow[] {
  const employeeMap = new Map(employees.map((e) => [e.id, e]));
  const deptMap = new Map(departments.map((d) => [d.id, d]));

  return records
    .filter(isAnomaly)
    .map((rec) => {
      const emp = employeeMap.get(rec.employee_id);
      const dept = emp?.department_id ? deptMap.get(emp.department_id) : null;
      const type = rec.is_single_punch ? ("single-punch" as const) : ("anomaly" as const);
      const detail = rec.anomaly_code || "Single punch anomaly";
      return {
        id: rec.id,
        employee_id: rec.employee_id,
        employee_code: emp?.employee_code ?? "",
        full_name: emp?.full_name ?? "",
        department: dept?.name ?? null,
        calendar_date: rec.calendar_date,
        type,
        detail,
        record: rec,
      };
    })
    .sort((a, b) => b.calendar_date.localeCompare(a.calendar_date));
}

/* ------------------------------------------------------------------ */
/* CSV export                                                         */
/* ------------------------------------------------------------------ */

export function exportRecordsToCsv(records: DailyAttendanceRecord[], filename: string): void {
  const headers = [
    "calendar_date",
    "employee_id",
    "status",
    "worked_duration_minutes",
    "scheduled_duration_minutes",
    "worked_ratio",
    "late_minutes",
    "early_departure_minutes",
    "overtime_minutes",
    "is_single_punch",
    "anomaly_code",
  ];

  const escapeCsv = (val: unknown): string => {
    const s = String(val ?? "");
    if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  };

  const lines = [headers.join(","), ...records.map((r) => headers.map((h) => escapeCsv((r as any)[h])).join(","))];
  const csvContent = lines.join("\n");

  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.setAttribute("href", url);
  link.setAttribute("download", filename);
  link.style.visibility = "hidden";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

/* ------------------------------------------------------------------ */
/* Summary CSV export                                                 */
/* ------------------------------------------------------------------ */

export function exportSummariesToCsv(summaries: EmployeeSummary[], filename: string): void {
  const columns: { header: string; value: (s: EmployeeSummary) => unknown }[] = [
    { header: "employee_code", value: (s) => s.employee_code },
    { header: "full_name", value: (s) => s.full_name },
    { header: "department", value: (s) => s.department },
    { header: "designation", value: (s) => s.designation },
    { header: "days", value: (s) => s.days },
    { header: "present", value: (s) => s.present },
    { header: "half_day", value: (s) => s.halfDay },
    { header: "absent", value: (s) => s.absent },
    { header: "anomaly", value: (s) => s.anomaly },
    { header: "worked", value: (s) => formatDuration(s.workedMinutes) },
    { header: "ot", value: (s) => formatDuration(s.otMinutes) },
  ];

  const escapeCsv = (val: unknown): string => {
    const s = String(val ?? "");
    if (/[",\n\r]/.test(s)) return `"${s.replace(/"/g, '""')}"`;
    return s;
  };

  const lines = [
    columns.map((c) => c.header).join(","),
    ...summaries.map((s) => columns.map((c) => escapeCsv(c.value(s))).join(",")),
  ];
  const csvContent = lines.join("\n");

  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.setAttribute("href", url);
  link.setAttribute("download", filename);
  link.style.visibility = "hidden";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}
