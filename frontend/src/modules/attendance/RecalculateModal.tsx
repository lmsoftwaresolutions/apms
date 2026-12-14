import React, { FormEvent, useEffect, useState } from "react";
import { api, Branch, Designation, Department, Employee, RecalculateRangeResult } from "../../api";
import { Button } from "../../components/common/Button";
import { Field } from "../../components/common/Field";
import { Modal } from "../../components/common/Modal";
import { FilterMultiDropdown } from "./FilterMultiDropdown";
import { Calendar, List, RefreshCw } from "lucide-react";

export interface RecalculateModalProps {
  isOpen: boolean;
  onClose: () => void;
  employees: Employee[];
  branches: Branch[];
  departments: Department[];
  designations: Designation[];
  defaultDate: string;
  defaultEndDate?: string;
  onRecalculated: (result: RecalculateRangeResult) => void | Promise<void>;
}

type Scope = "all" | "select";
type DateMode = "single" | "range";

function istToday(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

export function RecalculateModal({
  isOpen,
  onClose,
  employees,
  branches,
  departments,
  designations,
  defaultDate,
  defaultEndDate,
  onRecalculated,
}: RecalculateModalProps) {
  const [scope, setScope] = useState<Scope>("all");
  const [dateMode, setDateMode] = useState<DateMode>("single");
  const [startDate, setStartDate] = useState(defaultDate);
  const [endDate, setEndDate] = useState(defaultEndDate ?? defaultDate);
  const [singleDate, setSingleDate] = useState("");
  const [selectedBranchIds, setSelectedBranchIds] = useState<Set<string>>(new Set());
  const [selectedDepartmentIds, setSelectedDepartmentIds] = useState<Set<string>>(new Set());
  const [selectedDesignationIds, setSelectedDesignationIds] = useState<Set<string>>(new Set());
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [search, setSearch] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const activeBranches = branches.filter((b) => b.is_active);
  const activeDepartments = departments.filter((d) => d.is_active);
  const activeDesignations = designations.filter((d) => d.is_active);

  const branchById = new Map(activeBranches.map((b) => [b.id, b.name]));
  const departmentById = new Map(activeDepartments.map((d) => [d.id, d.name]));

  // Narrowed option lists (a selection of N means "only these"; empty means All)
  const filteredDepartments =
    selectedBranchIds.size > 0
      ? activeDepartments.filter((d) => selectedBranchIds.has(d.branch_id))
      : activeDepartments;
  const filteredDesignations =
    selectedDepartmentIds.size > 0
      ? activeDesignations.filter((d) => selectedDepartmentIds.has(d.department_id))
      : activeDesignations;

  // Target employees matching branch/department/designation filters + search
  const targetEmployees = employees.filter((emp) => {
    if (!emp.is_active) return false;
    if (selectedBranchIds.size > 0 && !selectedBranchIds.has(emp.branch_id))
      return false;
    if (
      selectedDepartmentIds.size > 0 &&
      !selectedDepartmentIds.has(emp.department_id || "")
    )
      return false;
    if (
      selectedDesignationIds.size > 0 &&
      !selectedDesignationIds.has(emp.designation_id || "")
    )
      return false;
    const q = search.trim().toLowerCase();
    if (q) {
      const name = emp.full_name.toLowerCase();
      const code = emp.employee_code.toLowerCase();
      if (!name.includes(q) && !code.includes(q)) return false;
    }
    return true;
  });

  const allMatchSelected =
    targetEmployees.length > 0 &&
    targetEmployees.every((e) => selectedIds.has(e.id));
  const targetCount =
    scope === "select" ? targetEmployees.filter((e) => selectedIds.has(e.id)).length : targetEmployees.length;
  const canSubmit = targetCount > 0;

  const start = new Date(startDate);
  const end = new Date(endDate);
  const days =
    dateMode === "range" && end >= start
      ? Math.round((end.getTime() - start.getTime()) / 86400000) + 1
      : 1;
  const evaluations = targetCount * days;

  useEffect(() => {
    if (!isOpen) return;
    setError("");
    setStartDate(defaultDate);
    setEndDate(defaultEndDate ?? defaultDate);
    setSingleDate(istToday());
    setSelectedIds(new Set());
    setSelectedBranchIds(new Set());
    setSelectedDepartmentIds(new Set());
    setSelectedDesignationIds(new Set());
    setSearch("");
  }, [isOpen, defaultDate, defaultEndDate]);

  function toggleBranch(id: string) {
    setSelectedBranchIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    setSelectedDepartmentIds(new Set());
    setSelectedDesignationIds(new Set());
  }

  function toggleDepartment(id: string) {
    setSelectedDepartmentIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    setSelectedDesignationIds(new Set());
  }

  function toggleDesignation(id: string) {
    setSelectedDesignationIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleEmployee(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function handleSelectAll(list: Employee[], set: (v: Set<string>) => void, current: Set<string>) {
    const allSelected = list.length > 0 && list.every((e) => current.has(e.id));
    const next = new Set(current);
    if (allSelected) {
      list.forEach((e) => next.delete(e.id));
    } else {
      list.forEach((e) => next.add(e.id));
    }
    set(next);
  }

  function handleSelectAllBranches() {
    const allSelected =
      activeBranches.length > 0 &&
      activeBranches.every((b) => selectedBranchIds.has(b.id));
    const next = new Set(selectedBranchIds);
    if (allSelected) {
      activeBranches.forEach((b) => next.delete(b.id));
    } else {
      activeBranches.forEach((b) => next.add(b.id));
    }
    setSelectedBranchIds(next);
    setSelectedDepartmentIds(new Set());
    setSelectedDesignationIds(new Set());
  }

  function handleSelectAllDepartments() {
    const allSelected =
      filteredDepartments.length > 0 &&
      filteredDepartments.every((d) => selectedDepartmentIds.has(d.id));
    const next = new Set(selectedDepartmentIds);
    if (allSelected) {
      filteredDepartments.forEach((d) => next.delete(d.id));
    } else {
      filteredDepartments.forEach((d) => next.add(d.id));
    }
    setSelectedDepartmentIds(next);
    setSelectedDesignationIds(new Set());
  }

  function handleSelectAllDesignations() {
    const allSelected =
      filteredDesignations.length > 0 &&
      filteredDesignations.every((d) => selectedDesignationIds.has(d.id));
    const next = new Set(selectedDesignationIds);
    if (allSelected) {
      filteredDesignations.forEach((d) => next.delete(d.id));
    } else {
      filteredDesignations.forEach((d) => next.add(d.id));
    }
    setSelectedDesignationIds(next);
  }

  // In "All Matching" mode, clicking an employee row switches to "Select Specific"
  // and pre-selects all matching employees except the clicked one.
  function handleRowClickInAllMode(emp: Employee) {
    setScope("select");
    setSelectedIds(
      new Set(targetEmployees.filter((e) => e.id !== emp.id).map((e) => e.id))
    );
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    let employee_ids: string[] | null = null;
    if (scope === "select") {
      employee_ids = Array.from(selectedIds);
      if (employee_ids.length === 0) {
        setError("Select at least one active employee.");
        return;
      }
    }
    const submitStart = dateMode === "single" ? singleDate : startDate;
    const submitEnd = dateMode === "single" ? singleDate : endDate;
    if (dateMode === "range" && submitEnd < submitStart) {
      setError("End date must be on or after the start date.");
      return;
    }
    const payload: {
      start_date: string;
      end_date: string;
      employee_ids?: string[] | null;
      branch_ids?: string[] | null;
      department_ids?: string[] | null;
      designation_ids?: string[] | null;
    } = { start_date: submitStart, end_date: submitEnd };
    if (selectedBranchIds.size > 0) payload.branch_ids = Array.from(selectedBranchIds);
    if (selectedDepartmentIds.size > 0) payload.department_ids = Array.from(selectedDepartmentIds);
    if (selectedDesignationIds.size > 0) payload.designation_ids = Array.from(selectedDesignationIds);
    if (employee_ids !== null) payload.employee_ids = employee_ids;

    setSubmitting(true);
    try {
      const result = await api.recalculateAttendanceRange(payload);
      await onRecalculated(result);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to recalculate attendance");
    } finally {
      setSubmitting(false);
    }
  }

  const segmented = (buttons: React.ReactNode[]) => (
    <div
      style={{
        display: "flex",
        border: "1px solid var(--border-default)",
        borderRadius: "0.5rem",
        background: "var(--bg-surface)",
      }}
    >
      {buttons}
    </div>
  );

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
      title="Recalculate Attendance"
      description={
        <>
          Re-run deterministic session pairing across employees and dates.{" "}
          <List size={14} style={{ marginTop: "0.25rem", display: "block" }} />
          Each employee-day is evaluated in its own transaction, so a single
          failure does not abort the batch.
        </>
      }
      footer={
        <>
          <span style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>
            Target: {targetCount} employee(s) × {days} day(s) = {evaluations} evaluation(s)
          </span>
          <Button variant="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="recalc-range-form"
            variant="primary"
            loading={submitting}
            disabled={submitting || !canSubmit}
          >
            Run Recalculation
          </Button>
        </>
      }
    >
      <form id="recalc-range-form" onSubmit={handleSubmit}>
        {error ? (
          <div className="alert alert-error" style={{ marginBottom: "1rem" }}>
            {error}
          </div>
        ) : null}

        {/* Row 1: date mode toggle + date inputs */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "flex-end",
            gap: "1rem",
            marginBottom: "1rem",
          }}
        >
          <div style={{ minWidth: "170px" }}>
            <Field label="Date mode" required>
              {segmented([
                <Button
                  key="single"
                  variant={dateMode === "single" ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => setDateMode("single")}
                >
                  <Calendar size={14} style={{ marginRight: "0.4rem" }} />
                  Single Date
                </Button>,
                <Button
                  key="range"
                  variant={dateMode === "range" ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => setDateMode("range")}
                >
                  <RefreshCw size={14} style={{ marginRight: "0.4rem" }} />
                  Date Range
                </Button>,
              ])}
            </Field>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", alignItems: "flex-end" }}>
            {dateMode === "single" ? (
              <Field label="Date" required>
                <input
                  type="date"
                  className="input"
                  value={singleDate}
                  onChange={(e) => setSingleDate(e.target.value)}
                  required
                />
              </Field>
            ) : (
              <>
                <Field label="Start Date" required>
                  <input
                    type="date"
                    className="input"
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                    required
                  />
                </Field>
                <Field label="End Date" required>
                  <input
                    type="date"
                    className="input"
                    value={endDate}
                    onChange={(e) => setEndDate(e.target.value)}
                    required
                  />
                  {endDate < startDate ? (
                    <p className="field-error">End date must be on or after the start date.</p>
                  ) : null}
                </Field>
              </>
            )}
          </div>
        </div>

        {/* Row 2: compact filter strip */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "0.75rem",
            marginBottom: "1rem",
          }}
        >
          <FilterMultiDropdown
            style={{ flex: "1 1 220px", minWidth: 220 }}
            label="Branch"
            items={activeBranches.map((b) => ({ id: b.id, label: b.name }))}
            selectedIds={selectedBranchIds}
            onChange={setSelectedBranchIds}
          />
          <FilterMultiDropdown
            style={{ flex: "1 1 200px", minWidth: 200 }}
            label="Department"
            items={filteredDepartments.map((d) => ({ id: d.id, label: d.name }))}
            selectedIds={selectedDepartmentIds}
            onChange={setSelectedDepartmentIds}
          />
          <FilterMultiDropdown
            style={{ flex: "1 1 200px", minWidth: 200 }}
            label="Designation"
            items={filteredDesignations.map((d) => ({ id: d.id, label: d.name }))}
            selectedIds={selectedDesignationIds}
            onChange={setSelectedDesignationIds}
          />
        </div>

        {/* Row 3: Target Employees bordered card */}
        <div
          style={{
            border: "1px solid var(--border-default)",
            borderRadius: "0.5rem",
            background: "var(--bg-surface)",
            padding: "0.75rem 1rem",
            marginBottom: "1rem",
            display: "flex",
            flexDirection: "column",
            gap: "0.75rem",
          }}
        >
          <div
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: "0.75rem",
            }}
          >
            <div style={{ fontWeight: "600", fontSize: "0.95rem", color: "var(--text-primary)" }}>
              Target Employees
            </div>
            {segmented([
              <Button
                key="all"
                variant={scope === "all" ? "primary" : "secondary"}
                size="sm"
                onClick={() => setScope("all")}
              >
                All Matching ({targetEmployees.length})
              </Button>,
              <Button
                key="select"
                variant={scope === "select" ? "primary" : "secondary"}
                size="sm"
                onClick={() => setScope("select")}
              >
                <List size={14} style={{ marginRight: "0.4rem" }} />
                Select Specific
              </Button>,
            ])}
          </div>

          <Field label="Search" htmlFor="recalc-employee-search">
            <input
              id="recalc-employee-search"
              className="input"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search employees by name or code..."
            />
          </Field>

          {scope === "select" ? (
            <>
              <div
                style={{
                  display: "flex",
                  gap: "0.4rem",
                  alignItems: "center",
                  marginBottom: "0.5rem",
                }}
              >
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => handleSelectAll(targetEmployees, setSelectedIds, selectedIds)}
                >
                  {allMatchSelected && targetEmployees.length > 0 ? "Clear" : "Select All"}
                </Button>
                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                  {selectedIds.size > 0 ? `${selectedIds.size} of ${targetEmployees.length} selected` : ""}
                </span>
              </div>
            </>
          ) : null}

          <div
            style={{
              maxHeight: "260px",
              overflowY: "auto",
              border: "1px solid var(--border-default)",
              borderRadius: "0.5rem",
              padding: "0.5rem",
              display: "grid",
              gap: "0.3rem",
            }}
          >
            {targetEmployees.length === 0 ? (
              <div style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>
                No active employees match.
              </div>
            ) : (
              <>
                {targetEmployees.map((emp) => {
                  const checked = scope === "all" || selectedIds.has(emp.id);
                  return (
                    <label
                      key={emp.id}
                      onClick={
                        scope === "all" ? () => handleRowClickInAllMode(emp) : undefined
                      }
                      style={{
                        display: "flex",
                        alignItems: "center",
                        gap: "0.5rem",
                        padding: "0.35rem 0.5rem",
                        borderRadius: "0.4rem",
                        cursor: scope === "all" ? "pointer" : "default",
                        background: checked ? "var(--bg-active)" : "transparent",
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={scope === "all"}
                        onChange={(e) => {
                          e.stopPropagation();
                          toggleEmployee(emp.id);
                        }}
                        style={{ width: "16px", height: "16px", flexShrink: 0 }}
                      />
                      <div style={{ flex: 1, fontSize: "0.875rem" }}>
                        <div>{emp.full_name}</div>
                        <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                          {emp.employee_code} ·{" "}
                          {emp.department_id ? departmentById.get(emp.department_id) : ""}{" "}
                          {emp.branch_id ? branchById.get(emp.branch_id) : ""}
                        </div>
                      </div>
                    </label>
                  );
                })}
              </>
            )}
          </div>
        </div>
      </form>
    </Modal>
  );
}
