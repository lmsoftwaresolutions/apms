import { FormEvent, Fragment, useEffect, useMemo, useState } from "react";
import {
  CalendarDays,
  CalendarOff,
  Check,
  Coins,
  Layers,
  Pencil,
  Plus,
  Search,
  Trash2,
  Users,
} from "lucide-react";
import { api, Branch, Department, Employee, HolidayItem, LeaveBalance, LeaveType } from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { ConfirmModal } from "../../components/common/ConfirmModal";
import { EmptyState } from "../../components/common/EmptyState";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { LoadingRow } from "../../components/common/Spinner";
import { useAuth } from "../../context/AuthContext";

type ConfigTab = "types" | "allocation" | "weekly-offs" | "holidays";
type AllocationScope = "ALL" | "BRANCH" | "DEPARTMENT" | "CUSTOM";

const WEEKDAYS: { index: number; short: string; label: string }[] = [
  { index: 0, short: "Mon", label: "Monday" },
  { index: 1, short: "Tue", label: "Tuesday" },
  { index: 2, short: "Wed", label: "Wednesday" },
  { index: 3, short: "Thu", label: "Thursday" },
  { index: 4, short: "Fri", label: "Friday" },
  { index: 5, short: "Sat", label: "Saturday" },
  { index: 6, short: "Sun", label: "Sunday" },
];

const DAY_PRESETS = [0.5, 1, 5, 6, 12];

function formatWeeklyOffs(days?: number[]): string {
  const list = days && days.length > 0 ? [...days].sort((a, b) => a - b) : [];
  if (list.length === 0) return "None";
  return list
    .map((d) => WEEKDAYS.find((w) => w.index === d)?.short ?? String(d))
    .join(", ");
}

function weekdayLabel(isoDate: string): string {
  const dt = new Date(`${isoDate}T00:00:00`);
  if (Number.isNaN(dt.getTime())) return "";
  return dt.toLocaleDateString(undefined, { weekday: "short" });
}

export function LeaveConfigPage() {
  const { can } = useAuth();
  const canManageTypes = can("leave.type.manage");
  const canManageHolidays = can("leave.holiday.manage");
  const canCredit = can("leave.ledger.credit");
  const canManageBranchWeeklyOffs = can("org.branch.update");
  const canManageDeptWeeklyOffs = can("org.department.update");

  const [tab, setTab] = useState<ConfigTab>("types");
  const [leaveTypes, setLeaveTypes] = useState<LeaveType[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [flash, setFlash] = useState("");

  // Leave type modal state
  const [typeModalOpen, setTypeModalOpen] = useState(false);
  const [editingType, setEditingType] = useState<LeaveType | null>(null);
  const [typeCode, setTypeCode] = useState("");
  const [typeName, setTypeName] = useState("");
  const [allowNegative, setAllowNegative] = useState(false);
  const [sandwichEnabled, setSandwichEnabled] = useState(false);
  const [typeIsPaid, setTypeIsPaid] = useState(true);
  const [typeSaving, setTypeSaving] = useState(false);
  const [typeError, setTypeError] = useState("");
  const [deleteTypeTarget, setDeleteTypeTarget] = useState<LeaveType | null>(null);
  const [deleteTypeSaving, setDeleteTypeSaving] = useState(false);

  // Holiday state
  const [selectedBranchId, setSelectedBranchId] = useState("");
  const [selectedYear, setSelectedYear] = useState(() => String(new Date().getFullYear()));
  const [holidays, setHolidays] = useState<HolidayItem[]>([]);
  const [holidaysLoading, setHolidaysLoading] = useState(false);
  const [holidayModalOpen, setHolidayModalOpen] = useState(false);
  const [editingHoliday, setEditingHoliday] = useState<HolidayItem | null>(null);
  const [holidayBranchId, setHolidayBranchId] = useState("");
  const [holidayDate, setHolidayDate] = useState("");
  const [holidayName, setHolidayName] = useState("");
  const [holidayIsPaid, setHolidayIsPaid] = useState(true);
  const [holidaySaving, setHolidaySaving] = useState(false);
  const [holidayError, setHolidayError] = useState("");
  const [deleteHolidayTarget, setDeleteHolidayTarget] = useState<HolidayItem | null>(null);
  const [deleteHolidaySaving, setDeleteHolidaySaving] = useState(false);

  // Weekly off state
  const [weeklyScope, setWeeklyScope] = useState<"BRANCH" | "DEPARTMENT">("BRANCH");
  const [weeklyBranchId, setWeeklyBranchId] = useState("");
  const [weeklyDeptId, setWeeklyDeptId] = useState("");
  const [weeklyInheritBranch, setWeeklyInheritBranch] = useState(true);
  const [weeklyDaysDraft, setWeeklyDaysDraft] = useState<number[]>([]);
  const [weeklyPaidDraft, setWeeklyPaidDraft] = useState(true);
  const [weeklySaving, setWeeklySaving] = useState(false);

  // Simpler allocation state
  const [allocScope, setAllocScope] = useState<AllocationScope>("ALL");
  const [allocBranchId, setAllocBranchId] = useState("");
  const [allocDeptId, setAllocDeptId] = useState("");
  const [allocCustomIds, setAllocCustomIds] = useState<string[]>([]);
  const [allocSearch, setAllocSearch] = useState("");
  const [creditTypeId, setCreditTypeId] = useState("");
  const [creditDays, setCreditDays] = useState("1");
  const [creditDate, setCreditDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [creditEntryType, setCreditEntryType] = useState<"CREDIT" | "ACCRUAL">("CREDIT");
  const [creditSaving, setCreditSaving] = useState(false);

  // Balance lookup state
  const [inspectEmployeeId, setInspectEmployeeId] = useState("");
  const [balances, setBalances] = useState<LeaveBalance[]>([]);
  const [balancesLoading, setBalancesLoading] = useState(false);

  async function loadBase() {
    setLoading(true);
    setError("");
    try {
      const [typesRes, branchesRes, deptsRes, employeesRes] = await Promise.all([
        api.leaveTypes(),
        api.branches().catch(() => [] as Branch[]),
        api.departments().catch(() => [] as Department[]),
        api.employeesList({ is_active: true }).catch(() => [] as Employee[]),
      ]);
      setLeaveTypes(typesRes);
      const activeBranches = branchesRes.filter((b) => b.is_active);
      setBranches(activeBranches);
      const activeDepts = deptsRes.filter((d) => d.is_active);
      setDepartments(activeDepts);
      setEmployees(employeesRes);

      if (activeBranches.length > 0) {
        if (!selectedBranchId) setSelectedBranchId(activeBranches[0].id);
        if (!allocBranchId) setAllocBranchId(activeBranches[0].id);
        if (!weeklyBranchId) {
          setWeeklyBranchId(activeBranches[0].id);
          setWeeklyDaysDraft(activeBranches[0].weekly_off_days ?? []);
        }
      }
      if (!allocDeptId && activeDepts.length > 0) {
        setAllocDeptId(activeDepts[0].id);
      }
      if (!weeklyDeptId && activeDepts.length > 0) {
        setWeeklyDeptId(activeDepts[0].id);
      }
      if (!inspectEmployeeId && employeesRes.length > 0) {
        setInspectEmployeeId(employeesRes[0].id);
      }
      if (!creditTypeId && typesRes.length > 0) {
        setCreditTypeId(typesRes[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load leave configuration");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadBase();
  }, []);

  useEffect(() => {
    if (weeklyScope === "BRANCH") {
      const branch = branches.find((b) => b.id === weeklyBranchId);
      if (branch) {
        setWeeklyDaysDraft(branch.weekly_off_days ?? []);
        setWeeklyPaidDraft(branch.weekly_off_paid ?? true);
      }
      return;
    }
    const dept = departments.find((d) => d.id === weeklyDeptId);
    if (dept) {
      const parentBranch = branches.find((b) => b.id === dept.branch_id);
      const inherit = dept.weekly_off_days === null || dept.weekly_off_days === undefined;
      setWeeklyInheritBranch(inherit);
      setWeeklyDaysDraft(inherit ? (parentBranch?.weekly_off_days ?? []) : dept.weekly_off_days!);
      setWeeklyPaidDraft(
        dept.weekly_off_paid !== null && dept.weekly_off_paid !== undefined
          ? dept.weekly_off_paid
          : (parentBranch?.weekly_off_paid ?? true),
      );
    }
  }, [weeklyScope, weeklyBranchId, weeklyDeptId, branches, departments]);

  async function loadHolidays(branchId: string, year: string) {
    if (!branchId) {
      setHolidays([]);
      return;
    }
    setHolidaysLoading(true);
    setError("");
    try {
      const rows = await api.holidays(branchId, `${year}-01-01`, `${year}-12-31`);
      setHolidays(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load branch holidays");
    } finally {
      setHolidaysLoading(false);
    }
  }

  useEffect(() => {
    if (selectedBranchId) {
      void loadHolidays(selectedBranchId, selectedYear);
    }
  }, [selectedBranchId, selectedYear]);

  async function loadBalances(employeeId: string) {
    if (!employeeId) {
      setBalances([]);
      return;
    }
    setBalancesLoading(true);
    try {
      const rows = await api.leaveBalances(employeeId);
      setBalances(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load leave balances");
    } finally {
      setBalancesLoading(false);
    }
  }

  useEffect(() => {
    if (tab === "allocation" && inspectEmployeeId) {
      void loadBalances(inspectEmployeeId);
    }
  }, [tab, inspectEmployeeId]);

  const typeMap = useMemo(() => {
    const map = new Map<string, LeaveType>();
    for (const item of leaveTypes) map.set(item.id, item);
    return map;
  }, [leaveTypes]);

  const filteredCustomEmployees = useMemo(() => {
    const q = allocSearch.trim().toLowerCase();
    if (!q) return employees;
    return employees.filter(
      (e) =>
        e.full_name.toLowerCase().includes(q) ||
        e.employee_code.toLowerCase().includes(q),
    );
  }, [employees, allocSearch]);

  const targetEmployeeIds = useMemo(() => {
    if (allocScope === "ALL") return employees.map((e) => e.id);
    if (allocScope === "BRANCH") return employees.filter((e) => e.branch_id === allocBranchId).map((e) => e.id);
    if (allocScope === "DEPARTMENT") {
      return employees.filter((e) => e.department_id === allocDeptId).map((e) => e.id);
    }
    return allocCustomIds;
  }, [allocScope, employees, allocBranchId, allocDeptId, allocCustomIds]);

  const activeWeeklyBranch = branches.find((b) => b.id === weeklyBranchId) ?? branches[0] ?? null;

  function openCreateType() {
    setEditingType(null);
    setTypeCode("");
    setTypeName("");
    setAllowNegative(false);
    setSandwichEnabled(false);
    setTypeIsPaid(true);
    setTypeError("");
    setTypeModalOpen(true);
  }

  function openEditType(item: LeaveType) {
    setEditingType(item);
    setTypeCode(item.code);
    setTypeName(item.name);
    setAllowNegative(item.allow_negative_balance);
    setSandwichEnabled(item.sandwich_enabled);
    setTypeIsPaid(item.is_paid ?? true);
    setTypeError("");
    setTypeModalOpen(true);
  }

  async function handleSaveType(e: FormEvent) {
    e.preventDefault();
    setTypeSaving(true);
    setTypeError("");
    setFlash("");
    try {
      if (editingType) {
        await api.updateLeaveType(editingType.id, {
          code: typeCode.trim().toUpperCase(),
          name: typeName.trim(),
          allow_negative_balance: allowNegative,
          sandwich_enabled: sandwichEnabled,
          is_paid: typeIsPaid,
        });
        setFlash(`Updated leave type ${typeCode.trim().toUpperCase()}.`);
      } else {
        await api.createLeaveType({
          code: typeCode.trim().toUpperCase(),
          name: typeName.trim(),
          allow_negative_balance: allowNegative,
          sandwich_enabled: sandwichEnabled,
          is_paid: typeIsPaid,
        });
        setFlash(`Created leave type ${typeCode.trim().toUpperCase()}.`);
      }
      setTypeModalOpen(false);
      await loadBase();
    } catch (err) {
      setTypeError(err instanceof Error ? err.message : "Failed to save leave type");
    } finally {
      setTypeSaving(false);
    }
  }

  async function handleDeleteType() {
    if (!deleteTypeTarget) return;
    setDeleteTypeSaving(true);
    setError("");
    setFlash("");
    try {
      await api.deleteLeaveType(deleteTypeTarget.id);
      setFlash(`Deleted leave type ${deleteTypeTarget.code}.`);
      setDeleteTypeTarget(null);
      await loadBase();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete leave type");
      setDeleteTypeTarget(null);
    } finally {
      setDeleteTypeSaving(false);
    }
  }

  function openCreateHoliday() {
    setEditingHoliday(null);
    setHolidayBranchId(selectedBranchId);
    setHolidayDate(`${selectedYear}-01-26`);
    setHolidayName("");
    setHolidayIsPaid(true);
    setHolidayError("");
    setHolidayModalOpen(true);
  }

  function openEditHoliday(item: HolidayItem) {
    setEditingHoliday(item);
    setHolidayBranchId(item.branch_id || selectedBranchId);
    setHolidayDate(item.calendar_date);
    setHolidayName(item.name);
    setHolidayIsPaid(item.is_paid ?? true);
    setHolidayError("");
    setHolidayModalOpen(true);
  }

  async function handleSaveHoliday(e: FormEvent) {
    e.preventDefault();
    setHolidaySaving(true);
    setHolidayError("");
    setFlash("");
    try {
      if (editingHoliday) {
        await api.updateHoliday(editingHoliday.id, {
          branch_id: holidayBranchId,
          calendar_date: holidayDate,
          name: holidayName.trim(),
          is_paid: holidayIsPaid,
        });
        setFlash(`Updated holiday "${holidayName.trim()}".`);
      } else {
        await api.createHoliday({
          branch_id: holidayBranchId,
          calendar_date: holidayDate,
          name: holidayName.trim(),
          is_paid: holidayIsPaid,
        });
        setFlash(`Added holiday "${holidayName.trim()}".`);
      }
      setHolidayModalOpen(false);
      await loadHolidays(selectedBranchId, selectedYear);
    } catch (err) {
      setHolidayError(err instanceof Error ? err.message : "Failed to save holiday");
    } finally {
      setHolidaySaving(false);
    }
  }

  async function handleDeleteHoliday() {
    if (!deleteHolidayTarget) return;
    setDeleteHolidaySaving(true);
    setError("");
    setFlash("");
    try {
      await api.deleteHoliday(deleteHolidayTarget.id);
      setFlash(`Removed holiday "${deleteHolidayTarget.name}".`);
      setDeleteHolidayTarget(null);
      await loadHolidays(selectedBranchId, selectedYear);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete holiday");
      setDeleteHolidayTarget(null);
    } finally {
      setDeleteHolidaySaving(false);
    }
  }

  function toggleWeeklyDay(dayIndex: number) {
    setWeeklyDaysDraft((prev) =>
      prev.includes(dayIndex)
        ? prev.filter((d) => d !== dayIndex)
        : [...prev, dayIndex].sort((a, b) => a - b),
    );
  }

  async function handleSaveWeeklyOffs() {
    setWeeklySaving(true);
    setError("");
    setFlash("");
    try {
      if (weeklyScope === "BRANCH") {
        if (!weeklyBranchId) return;
        const updated = await api.updateBranch(weeklyBranchId, {
          weekly_off_days: weeklyDaysDraft,
          weekly_off_paid: weeklyPaidDraft,
        });
        setBranches((prev) => prev.map((b) => (b.id === updated.id ? updated : b)));
        setFlash(
          `Saved branch weekly offs for ${updated.name}: ${formatWeeklyOffs(updated.weekly_off_days)} (${updated.weekly_off_paid ? "Paid" : "Unpaid"}).`,
        );
      } else {
        if (!weeklyDeptId) return;
        const nextDays = weeklyInheritBranch ? null : weeklyDaysDraft;
        const nextPaid = weeklyInheritBranch ? null : weeklyPaidDraft;
        const updated = await api.updateDepartment(weeklyDeptId, {
          weekly_off_days: nextDays,
          weekly_off_paid: nextPaid,
        });
        setDepartments((prev) => prev.map((d) => (d.id === updated.id ? updated : d)));
        setFlash(
          updated.weekly_off_days == null
            ? `${updated.name} now inherits its branch weekly offs.`
            : `Saved weekly offs for ${updated.name}: ${formatWeeklyOffs(updated.weekly_off_days)} (${updated.weekly_off_paid ? "Paid" : "Unpaid"}).`,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update weekly offs");
    } finally {
      setWeeklySaving(false);
    }
  }

  function toggleCustomEmployee(id: string) {
    setAllocCustomIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  }

  async function handleAllocateLeave(e: FormEvent) {
    e.preventDefault();
    if (!creditTypeId || targetEmployeeIds.length === 0) return;
    const daysNum = Number(creditDays);
    if (!Number.isFinite(daysNum) || daysNum <= 0) {
      setError("Allocation days must be greater than 0.");
      return;
    }
    setCreditSaving(true);
    setError("");
    setFlash("");
    try {
      const res = await api.bulkCreditLeave({
        employee_ids: targetEmployeeIds,
        leave_type_id: creditTypeId,
        days: daysNum,
        calendar_date: creditDate,
        entry_type: creditEntryType,
      });
      const ltCode = typeMap.get(creditTypeId)?.code ?? "leave";
      setFlash(
        `Allocated ${res.days} ${ltCode} day(s) to ${res.credited_count} employee(s).`,
      );
      if (inspectEmployeeId && targetEmployeeIds.includes(inspectEmployeeId)) {
        await loadBalances(inspectEmployeeId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to allocate leave");
    } finally {
      setCreditSaving(false);
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
      <div className="page-header" style={{ marginBottom: 0 }}>
        <div>
          <h1 className="page-title">Leave & Calendar Configuration</h1>
          <p className="page-subtitle">
            Configure leave types, allocate leave balances in one click, set branch weekly offs, and manage holidays.
          </p>
        </div>
        {tab === "types" && canManageTypes ? (
          <Button variant="primary" onClick={openCreateType}>
            <Plus size={16} />
            New Leave Type
          </Button>
        ) : null}
        {tab === "holidays" && canManageHolidays ? (
          <Button variant="primary" onClick={openCreateHoliday} disabled={!selectedBranchId}>
            <Plus size={16} />
            Add Holiday
          </Button>
        ) : null}
      </div>

      {/* Summary Strip */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
          gap: "0.75rem",
        }}
      >
        <div className="card" style={{ padding: "0.9rem 1rem" }}>
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Leave Types</div>
          <div style={{ fontSize: "1.35rem", fontWeight: 700, marginTop: "0.2rem" }}>
            {leaveTypes.length}
          </div>
        </div>
        <div className="card" style={{ padding: "0.9rem 1rem" }}>
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
            Weekly Offs {activeWeeklyBranch ? `(${activeWeeklyBranch.code})` : ""}
          </div>
          <div style={{ fontSize: "1.1rem", fontWeight: 700, marginTop: "0.3rem" }}>
            {activeWeeklyBranch ? formatWeeklyOffs(activeWeeklyBranch.weekly_off_days) : "—"}
          </div>
        </div>
        <div className="card" style={{ padding: "0.9rem 1rem" }}>
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
            Holidays ({selectedYear})
          </div>
          <div style={{ fontSize: "1.35rem", fontWeight: 700, marginTop: "0.2rem" }}>
            {holidays.length}
          </div>
        </div>
        <div className="card" style={{ padding: "0.9rem 1rem" }}>
          <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Active Employees</div>
          <div style={{ fontSize: "1.35rem", fontWeight: 700, marginTop: "0.2rem" }}>
            {employees.length}
          </div>
        </div>
      </div>

      {error ? (
        <div className="alert alert-error" style={{ margin: 0 }}>
          {error}
        </div>
      ) : null}
      {flash ? (
        <div className="alert alert-success" style={{ margin: 0 }}>
          {flash}
        </div>
      ) : null}

      {/* Tabs */}
      <div
        style={{
          display: "flex",
          gap: "0.5rem",
          flexWrap: "wrap",
          borderBottom: "1px solid var(--border-default)",
          paddingBottom: "0.5rem",
        }}
      >
        <Button variant={tab === "types" ? "primary" : "ghost"} size="sm" onClick={() => setTab("types")}>
          <Layers size={15} />
          Leave Types ({leaveTypes.length})
        </Button>
        <Button variant={tab === "allocation" ? "primary" : "ghost"} size="sm" onClick={() => setTab("allocation")}>
          <Coins size={15} />
          Leave Allocation
        </Button>
        <Button variant={tab === "weekly-offs" ? "primary" : "ghost"} size="sm" onClick={() => setTab("weekly-offs")}>
          <CalendarOff size={15} />
          Weekly Offs
        </Button>
        <Button variant={tab === "holidays" ? "primary" : "ghost"} size="sm" onClick={() => setTab("holidays")}>
          <CalendarDays size={15} />
          Holidays ({holidays.length})
        </Button>
      </div>

      {/* Tab 1: Leave Types */}
      {tab === "types" ? (
        <div className="card">
          {loading ? (
            <table className="table">
              <tbody>
                <LoadingRow cols={6} />
              </tbody>
            </table>
          ) : leaveTypes.length === 0 ? (
            <EmptyState
              title="No leave types configured"
              description="Create leave types such as CL, SL, or EL so employees can apply for leave and policies can reference them."
              action={canManageTypes ? { label: "New Leave Type", onClick: openCreateType } : undefined}
            />
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Pay</th>
                  <th>Negative Balance</th>
                  <th>Sandwich Rule</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {leaveTypes.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Badge variant="neutral">{item.code}</Badge>
                    </td>
                    <td style={{ fontWeight: 500 }}>{item.name}</td>
                    <td>
                      <Badge variant={(item.is_paid ?? true) ? "success" : "warning"}>
                        {(item.is_paid ?? true) ? "Paid" : "Unpaid"}
                      </Badge>
                    </td>
                    <td>
                      <Badge variant={item.allow_negative_balance ? "warning" : "neutral"}>
                        {item.allow_negative_balance ? "Allowed" : "Disallowed"}
                      </Badge>
                    </td>
                    <td>
                      <Badge variant={item.sandwich_enabled ? "info" : "neutral"}>
                        {item.sandwich_enabled ? "Enabled" : "Off"}
                      </Badge>
                    </td>
                    <td style={{ textAlign: "right" }}>
                      {canManageTypes ? (
                        <div style={{ display: "inline-flex", gap: "0.4rem" }}>
                          <Button variant="ghost" size="sm" onClick={() => openEditType(item)} title="Edit leave type">
                            <Pencil size={14} />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setDeleteTypeTarget(item)}
                            title="Delete leave type"
                          >
                            <Trash2 size={14} />
                          </Button>
                        </div>
                      ) : (
                        <span style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>Read only</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}

      {/* Tab 2: Simpler Leave Allocation */}
      {tab === "allocation" ? (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: "1rem" }}>
          {canCredit ? (
            <form
              onSubmit={handleAllocateLeave}
              className="card"
              style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <h3 style={{ margin: 0, fontSize: "1rem" }}>Allocate Leave</h3>
                <Badge variant="info">
                  <Users size={12} style={{ marginRight: "0.25rem" }} />
                  {targetEmployeeIds.length} selected
                </Badge>
              </div>

              <div>
                <div style={{ fontSize: "0.8rem", fontWeight: 600, marginBottom: "0.4rem" }}>1. Who gets this leave?</div>
                <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                  {(
                    [
                      ["ALL", "All Employees"],
                      ["BRANCH", "By Branch"],
                      ["DEPARTMENT", "By Department"],
                      ["CUSTOM", "Pick Employees"],
                    ] as [AllocationScope, string][]
                  ).map(([scopeKey, label]) => (
                    <Button
                      key={scopeKey}
                      type="button"
                      size="sm"
                      variant={allocScope === scopeKey ? "primary" : "secondary"}
                      onClick={() => setAllocScope(scopeKey)}
                    >
                      {label}
                    </Button>
                  ))}
                </div>
              </div>

              {allocScope === "BRANCH" ? (
                <Field label="Branch">
                  <select className="select" value={allocBranchId} onChange={(e) => setAllocBranchId(e.target.value)}>
                    {branches.map((b) => (
                      <option key={b.id} value={b.id}>
                        {b.name} ({b.code})
                      </option>
                    ))}
                  </select>
                </Field>
              ) : null}

              {allocScope === "DEPARTMENT" ? (
                <Field label="Department">
                  <select className="select" value={allocDeptId} onChange={(e) => setAllocDeptId(e.target.value)}>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>
                        {d.name} ({d.code})
                      </option>
                    ))}
                  </select>
                </Field>
              ) : null}

              {allocScope === "CUSTOM" ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                  <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
                    <div style={{ position: "relative", flex: 1 }}>
                      <Search
                        size={14}
                        style={{ position: "absolute", left: "0.65rem", top: "50%", transform: "translateY(-50%)", color: "var(--text-muted)" }}
                      />
                      <input
                        type="text"
                        className="input"
                        placeholder="Search employee name or code..."
                        style={{ paddingLeft: "2rem" }}
                        value={allocSearch}
                        onChange={(e) => setAllocSearch(e.target.value)}
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={() => setAllocCustomIds(filteredCustomEmployees.map((e) => e.id))}
                    >
                      Select all
                    </Button>
                    <Button type="button" size="sm" variant="ghost" onClick={() => setAllocCustomIds([])}>
                      Clear
                    </Button>
                  </div>
                  <div
                    style={{
                      maxHeight: "160px",
                      overflowY: "auto",
                      border: "1px solid var(--border-default)",
                      borderRadius: "8px",
                      padding: "0.4rem",
                      display: "flex",
                      flexDirection: "column",
                      gap: "0.25rem",
                    }}
                  >
                    {filteredCustomEmployees.map((emp) => (
                      <label
                        key={emp.id}
                        style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.85rem", padding: "0.2rem 0.35rem", cursor: "pointer" }}
                      >
                        <input
                          type="checkbox"
                          checked={allocCustomIds.includes(emp.id)}
                          onChange={() => toggleCustomEmployee(emp.id)}
                        />
                        <span>
                          <strong>{emp.employee_code}</strong> — {emp.full_name}
                        </span>
                      </label>
                    ))}
                  </div>
                </div>
              ) : null}

              <div style={{ fontSize: "0.8rem", fontWeight: 600 }}>2. Leave & Days</div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <Field label="Leave Type" required>
                  <select
                    className="select"
                    value={creditTypeId}
                    onChange={(e) => setCreditTypeId(e.target.value)}
                    required
                  >
                    {leaveTypes.map((lt) => (
                      <option key={lt.id} value={lt.id}>
                        {lt.code} — {lt.name}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Days to Add" required>
                  <input
                    type="number"
                    step="0.5"
                    min="0.5"
                    className="input"
                    value={creditDays}
                    onChange={(e) => setCreditDays(e.target.value)}
                    required
                  />
                </Field>
              </div>

              <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap", alignItems: "center" }}>
                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Quick days:</span>
                {DAY_PRESETS.map((preset) => (
                  <Button
                    key={preset}
                    type="button"
                    size="sm"
                    variant={Number(creditDays) === preset ? "primary" : "secondary"}
                    onClick={() => setCreditDays(String(preset))}
                  >
                    +{preset}
                  </Button>
                ))}
              </div>

              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.75rem" }}>
                <Field label="Effective Date" required>
                  <input
                    type="date"
                    className="input"
                    value={creditDate}
                    onChange={(e) => setCreditDate(e.target.value)}
                    required
                  />
                </Field>
                <Field label="Allocation Type">
                  <select
                    className="select"
                    value={creditEntryType}
                    onChange={(e) => setCreditEntryType(e.target.value as "CREDIT" | "ACCRUAL")}
                  >
                    <option value="CREDIT">Opening / Manual Credit</option>
                    <option value="ACCRUAL">Periodic Accrual</option>
                  </select>
                </Field>
              </div>

              <div style={{ display: "flex", justifyContent: "flex-end" }}>
                <Button
                  type="submit"
                  variant="primary"
                  loading={creditSaving}
                  disabled={targetEmployeeIds.length === 0 || !creditTypeId}
                >
                  Allocate to {targetEmployeeIds.length} Employee{targetEmployeeIds.length === 1 ? "" : "s"}
                </Button>
              </div>
            </form>
          ) : null}

          {/* Balance Inspector */}
          <div className="card" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
            <h3 style={{ margin: 0, fontSize: "1rem" }}>Check Employee Balances</h3>
            <Field label="Employee">
              <select
                className="select"
                value={inspectEmployeeId}
                onChange={(e) => setInspectEmployeeId(e.target.value)}
              >
                {employees.map((emp) => (
                  <option key={emp.id} value={emp.id}>
                    {emp.employee_code} — {emp.full_name}
                  </option>
                ))}
              </select>
            </Field>

            {balancesLoading ? (
              <table className="table">
                <tbody>
                  <LoadingRow cols={2} />
                </tbody>
              </table>
            ) : leaveTypes.length === 0 ? (
              <p style={{ margin: 0, color: "var(--text-muted)", fontSize: "0.875rem" }}>
                Create leave types first to track balances.
              </p>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Leave Type</th>
                    <th style={{ textAlign: "right" }}>Balance (Days)</th>
                  </tr>
                </thead>
                <tbody>
                  {leaveTypes.map((lt) => {
                    const row = balances.find((b) => b.leave_type_id === lt.id);
                    const val = row ? row.balance_days ?? row.balance ?? "0" : "0";
                    return (
                      <tr key={lt.id}>
                        <td>
                          <Badge variant="neutral">{lt.code}</Badge>{" "}
                          <span style={{ marginLeft: "0.35rem" }}>{lt.name}</span>
                        </td>
                        <td style={{ textAlign: "right", fontWeight: 600 }}>{val}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </div>
      ) : null}

      {/* Tab 3: Weekly Off Configuration */}
      {tab === "weekly-offs" ? (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(340px, 1fr))", gap: "1rem" }}>
          <div className="card" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "1rem" }}>
            <div>
              <h3 style={{ margin: 0, fontSize: "1rem" }}>Configure Weekly Offs</h3>
              <p style={{ margin: "0.25rem 0 0", fontSize: "0.85rem", color: "var(--text-muted)" }}>
                Set default weekly offs per branch, or override them for specific departments.
              </p>
            </div>

            <div style={{ display: "flex", gap: "0.4rem" }}>
              <Button
                type="button"
                size="sm"
                variant={weeklyScope === "BRANCH" ? "primary" : "secondary"}
                onClick={() => setWeeklyScope("BRANCH")}
              >
                Branch Default
              </Button>
              <Button
                type="button"
                size="sm"
                variant={weeklyScope === "DEPARTMENT" ? "primary" : "secondary"}
                onClick={() => setWeeklyScope("DEPARTMENT")}
              >
                Department Override
              </Button>
            </div>

            {weeklyScope === "BRANCH" ? (
              <Field label="Branch">
                <select
                  className="select"
                  value={weeklyBranchId}
                  onChange={(e) => setWeeklyBranchId(e.target.value)}
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.code})
                    </option>
                  ))}
                </select>
              </Field>
            ) : (
              <>
                <Field label="Department">
                  <select
                    className="select"
                    value={weeklyDeptId}
                    onChange={(e) => setWeeklyDeptId(e.target.value)}
                  >
                    {departments.map((d) => {
                      const br = branches.find((b) => b.id === d.branch_id);
                      return (
                        <option key={d.id} value={d.id}>
                          {d.name} ({d.code}){br ? ` — ${br.code}` : ""}
                        </option>
                      );
                    })}
                  </select>
                </Field>
                <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.875rem" }}>
                  <input
                    type="checkbox"
                    checked={weeklyInheritBranch}
                    onChange={(e) => setWeeklyInheritBranch(e.target.checked)}
                    disabled={!canManageDeptWeeklyOffs}
                  />
                  Inherit from branch default
                </label>
              </>
            )}

            <div>
              <div style={{ fontSize: "0.8rem", fontWeight: 600, marginBottom: "0.25rem" }}>Weekly Off Days</div>
              <p style={{ margin: "0 0 0.5rem", fontSize: "0.75rem", color: "var(--text-muted)" }}>
                No weekday is off until you select it. A selected weekly off is paid unless you mark it unpaid.
              </p>
              <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                {WEEKDAYS.map((day) => {
                  const selected = weeklyDaysDraft.includes(day.index);
                  const canEdit =
                    weeklyScope === "BRANCH"
                      ? canManageBranchWeeklyOffs
                      : canManageDeptWeeklyOffs && !weeklyInheritBranch;
                  return (
                    <Button
                      key={day.index}
                      type="button"
                      size="sm"
                      variant={selected ? "primary" : "secondary"}
                      onClick={() => toggleWeeklyDay(day.index)}
                      disabled={!canEdit}
                    >
                      {selected ? <Check size={13} /> : null}
                      {day.short}
                    </Button>
                  );
                })}
              </div>
            </div>

            {(weeklyScope === "BRANCH" ? canManageBranchWeeklyOffs : canManageDeptWeeklyOffs) ? (
              <>
                {weeklyScope === "BRANCH" || !weeklyInheritBranch ? (
                  <>
                    <div>
                      <div style={{ fontSize: "0.8rem", fontWeight: 600, marginBottom: "0.4rem" }}>Pay Treatment</div>
                      <div style={{ display: "flex", gap: "0.45rem" }}>
                        <Button
                          type="button"
                          size="sm"
                          variant={weeklyPaidDraft ? "primary" : "secondary"}
                          onClick={() => setWeeklyPaidDraft(true)}
                        >
                          Paid Weekly Off
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant={!weeklyPaidDraft ? "primary" : "secondary"}
                          onClick={() => setWeeklyPaidDraft(false)}
                        >
                          Unpaid Weekly Off
                        </Button>
                      </div>
                    </div>
                    <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap", alignItems: "center" }}>
                      <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>Presets:</span>
                      <Button type="button" size="sm" variant="ghost" onClick={() => setWeeklyDaysDraft([6])}>
                        Sunday only
                      </Button>
                      <Button type="button" size="sm" variant="ghost" onClick={() => setWeeklyDaysDraft([5, 6])}>
                        Sat & Sun
                      </Button>
                      <Button type="button" size="sm" variant="ghost" onClick={() => setWeeklyDaysDraft([])}>
                        Clear
                      </Button>
                    </div>
                  </>
                ) : null}
                <div style={{ display: "flex", justifyContent: "flex-end" }}>
                  <Button
                    type="button"
                    variant="primary"
                    loading={weeklySaving}
                    disabled={weeklyScope === "BRANCH" ? !weeklyBranchId : !weeklyDeptId}
                    onClick={handleSaveWeeklyOffs}
                  >
                    Save Weekly Offs
                  </Button>
                </div>
              </>
            ) : null}
          </div>

          <div className="card" style={{ padding: "1.25rem", display: "flex", flexDirection: "column", gap: "0.75rem" }}>
            <h3 style={{ margin: 0, fontSize: "1rem" }}>Branches & Department Overrides</h3>
            <table className="table">
              <thead>
                <tr>
                  <th>Scope</th>
                  <th>Weekly Off Days</th>
                </tr>
              </thead>
              <tbody>
                {branches.map((b) => {
                  const branchDepts = departments.filter((d) => d.branch_id === b.id);
                  return (
                    <Fragment key={b.id}>
                      <tr>
                        <td>
                          <strong>{b.name}</strong>{" "}
                          <span style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>({b.code} · Branch)</span>
                        </td>
                        <td style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
                          <Badge variant="neutral">{formatWeeklyOffs(b.weekly_off_days)}</Badge>
                          <Badge variant={(b.weekly_off_paid ?? true) ? "success" : "warning"}>
                            {(b.weekly_off_paid ?? true) ? "Paid" : "Unpaid"}
                          </Badge>
                        </td>
                      </tr>
                      {branchDepts.map((d) => {
                        const isCustom = d.weekly_off_days !== null && d.weekly_off_days !== undefined;
                        const deptPaid =
                          d.weekly_off_paid !== null && d.weekly_off_paid !== undefined
                            ? d.weekly_off_paid
                            : (b.weekly_off_paid ?? true);
                        return (
                          <tr key={d.id}>
                            <td style={{ paddingLeft: "1.5rem", fontSize: "0.85rem" }}>
                              ↳ {d.name}{" "}
                              <span style={{ color: "var(--text-muted)", fontSize: "0.78rem" }}>({d.code})</span>
                            </td>
                            <td>
                              {isCustom ? (
                                <span style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center" }}>
                                  <Badge variant="info">{formatWeeklyOffs(d.weekly_off_days ?? [])} (Override)</Badge>
                                  <Badge variant={deptPaid ? "success" : "warning"}>
                                    {deptPaid ? "Paid" : "Unpaid"}
                                  </Badge>
                                </span>
                              ) : (
                                <span style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>
                                  Inherits ({formatWeeklyOffs(b.weekly_off_days)} · {(b.weekly_off_paid ?? true) ? "Paid" : "Unpaid"})
                                </span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {/* Tab 4: Branch Holidays */}
      {tab === "holidays" ? (
        <div className="card" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
          <div style={{ display: "flex", gap: "1rem", flexWrap: "wrap", padding: "1rem 1rem 0" }}>
            <div style={{ minWidth: "220px" }}>
              <Field label="Branch">
                <select
                  className="select"
                  value={selectedBranchId}
                  onChange={(e) => setSelectedBranchId(e.target.value)}
                >
                  {branches.map((b) => (
                    <option key={b.id} value={b.id}>
                      {b.name} ({b.code})
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div style={{ width: "130px" }}>
              <Field label="Year">
                <input
                  type="number"
                  className="input"
                  min={2020}
                  max={2100}
                  value={selectedYear}
                  onChange={(e) => setSelectedYear(e.target.value)}
                />
              </Field>
            </div>
          </div>

          {holidaysLoading ? (
            <table className="table">
              <tbody>
                <LoadingRow cols={4} />
              </tbody>
            </table>
          ) : holidays.length === 0 ? (
            <EmptyState
              title="No holidays for this branch & year"
              description="Add statutory or company holidays for the selected branch."
              action={
                canManageHolidays && selectedBranchId
                  ? { label: "Add Holiday", onClick: openCreateHoliday }
                  : undefined
              }
            />
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Holiday Name</th>
                  <th>Pay</th>
                  <th style={{ textAlign: "right" }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {holidays.map((item) => (
                  <tr key={item.id}>
                    <td style={{ fontFamily: "monospace" }}>
                      {item.calendar_date}{" "}
                      <Badge variant="neutral">{weekdayLabel(item.calendar_date)}</Badge>
                    </td>
                    <td style={{ fontWeight: 500 }}>{item.name}</td>
                    <td>
                      <Badge variant={(item.is_paid ?? true) ? "success" : "warning"}>
                        {(item.is_paid ?? true) ? "Paid" : "Unpaid"}
                      </Badge>
                    </td>
                    <td style={{ textAlign: "right" }}>
                      {canManageHolidays ? (
                        <div style={{ display: "inline-flex", gap: "0.4rem" }}>
                          <Button variant="ghost" size="sm" onClick={() => openEditHoliday(item)} title="Edit holiday">
                            <Pencil size={14} />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setDeleteHolidayTarget(item)}
                            title="Delete holiday"
                          >
                            <Trash2 size={14} />
                          </Button>
                        </div>
                      ) : (
                        <span style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>Read only</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ) : null}

      {/* Leave Type Create / Edit Modal */}
      <Modal
        isOpen={typeModalOpen}
        onClose={() => setTypeModalOpen(false)}
        title={editingType ? `Edit Leave Type (${editingType.code})` : "New Leave Type"}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setTypeModalOpen(false)} disabled={typeSaving}>
              Cancel
            </Button>
            <Button type="submit" form="leave-type-form" variant="primary" loading={typeSaving}>
              {editingType ? "Save Changes" : "Create Leave Type"}
            </Button>
          </>
        }
      >
        <form id="leave-type-form" onSubmit={handleSaveType} style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
          {typeError ? (
            <div className="alert alert-error" style={{ margin: 0 }}>
              {typeError}
            </div>
          ) : null}
          <Field label="Code" required help="Short code such as CL, SL, EL (2-30 chars)">
            <input
              type="text"
              className="input"
              value={typeCode}
              onChange={(e) => setTypeCode(e.target.value)}
              minLength={2}
              maxLength={30}
              required
            />
          </Field>
          <Field label="Name" required>
            <input
              type="text"
              className="input"
              value={typeName}
              onChange={(e) => setTypeName(e.target.value)}
              minLength={2}
              maxLength={120}
              required
            />
          </Field>
          <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.875rem" }}>
            <input
              type="checkbox"
              checked={typeIsPaid}
              onChange={(e) => setTypeIsPaid(e.target.checked)}
            />
            Paid leave (uncheck for unpaid / LOP leave types)
          </label>
          <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.875rem" }}>
            <input
              type="checkbox"
              checked={allowNegative}
              onChange={(e) => setAllowNegative(e.target.checked)}
            />
            Allow negative balance
          </label>
          <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.875rem" }}>
            <input
              type="checkbox"
              checked={sandwichEnabled}
              onChange={(e) => setSandwichEnabled(e.target.checked)}
            />
            Enable sandwich rule (count intervening weekly offs / holidays)
          </label>
        </form>
      </Modal>

      {/* Holiday Create / Edit Modal */}
      <Modal
        isOpen={holidayModalOpen}
        onClose={() => setHolidayModalOpen(false)}
        title={editingHoliday ? "Edit Holiday" : "Add Holiday"}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setHolidayModalOpen(false)} disabled={holidaySaving}>
              Cancel
            </Button>
            <Button type="submit" form="holiday-form" variant="primary" loading={holidaySaving}>
              {editingHoliday ? "Save Changes" : "Add Holiday"}
            </Button>
          </>
        }
      >
        <form id="holiday-form" onSubmit={handleSaveHoliday} style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
          {holidayError ? (
            <div className="alert alert-error" style={{ margin: 0 }}>
              {holidayError}
            </div>
          ) : null}
          <Field label="Branch" required>
            <select
              className="select"
              value={holidayBranchId}
              onChange={(e) => setHolidayBranchId(e.target.value)}
              required
            >
              {branches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name} ({b.code})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Date" required>
            <input
              type="date"
              className="input"
              value={holidayDate}
              onChange={(e) => setHolidayDate(e.target.value)}
              required
            />
          </Field>
          <Field label="Holiday Name" required>
            <input
              type="text"
              className="input"
              value={holidayName}
              onChange={(e) => setHolidayName(e.target.value)}
              minLength={2}
              maxLength={160}
              required
            />
          </Field>
          <label style={{ display: "flex", gap: "0.5rem", alignItems: "center", fontSize: "0.875rem" }}>
            <input
              type="checkbox"
              checked={holidayIsPaid}
              onChange={(e) => setHolidayIsPaid(e.target.checked)}
            />
            Paid holiday
          </label>
        </form>
      </Modal>

      <ConfirmModal
        isOpen={deleteTypeTarget !== null}
        onClose={() => setDeleteTypeTarget(null)}
        onConfirm={handleDeleteType}
        title="Delete Leave Type"
        message={`Delete leave type "${deleteTypeTarget?.code} — ${deleteTypeTarget?.name}"? Leave types referenced by requests, balances, or policies cannot be deleted.`}
        confirmText="Delete"
        confirmVariant="danger"
        loading={deleteTypeSaving}
      />

      <ConfirmModal
        isOpen={deleteHolidayTarget !== null}
        onClose={() => setDeleteHolidayTarget(null)}
        onConfirm={handleDeleteHoliday}
        title="Delete Holiday"
        message={`Remove holiday "${deleteHolidayTarget?.name}" on ${deleteHolidayTarget?.calendar_date}?`}
        confirmText="Delete"
        confirmVariant="danger"
        loading={deleteHolidaySaving}
      />
    </div>
  );
}
