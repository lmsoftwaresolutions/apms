import React, { FormEvent, useEffect, useMemo, useState } from "react";
import { api, Branch, Department, Designation, Employee, PolicySummary } from "../../api";
import { Button } from "../../components/common/Button";
import { Field } from "../../components/common/Field";
import { Badge } from "../../components/common/Badge";
import { Modal } from "../../components/common/Modal";
import { FilterMultiDropdown } from "../attendance/FilterMultiDropdown";
import { List, User, UserCheck } from "lucide-react";

export interface BulkAssignPolicyModalProps {
  isOpen: boolean;
  onClose: () => void;
  onAssigned?: (result: { updated: number; policy_id: string }) => void | Promise<void>;
  defaultPolicyId?: string;
  employees: Employee[];
  branches: Branch[];
  departments: Department[];
  designations: Designation[];
  policies: PolicySummary[];
}

function todayLocalDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function BulkAssignPolicyModal({
  isOpen,
  onClose,
  onAssigned,
  defaultPolicyId,
  employees,
  branches,
  departments,
  designations,
  policies,
}: BulkAssignPolicyModalProps) {
  const [policyId, setPolicyId] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState(todayLocalDate);
  const [reason, setReason] = useState("");
  const [selectedBranchIds, setSelectedBranchIds] = useState<Set<string>>(new Set());
  const [selectedDepartmentIds, setSelectedDepartmentIds] = useState<Set<string>>(new Set());
  const [selectedDesignationIds, setSelectedDesignationIds] = useState<Set<string>>(new Set());
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [scope, setScope] = useState<"all" | "select">("all");
  const [search, setSearch] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const activeBranches = branches.filter((b) => b.is_active);
  const activeDepartments = departments.filter((d) => d.is_active);
  const activeDesignations = designations.filter((d) => d.is_active);
  const activePolicies = policies.filter((p) => p.is_active);

  const branchById = new Map(branches.map((b) => [b.id, b]));
  const departmentById = new Map(departments.map((d) => [d.id, d]));
  const policyById = new Map(policies.map((p) => [p.id, p]));

  // Cascading: departments narrowed by selected branches; designations narrowed by selected departments
  const filteredDepartments = useMemo(
    () =>
      selectedBranchIds.size > 0
        ? activeDepartments.filter((d) => selectedBranchIds.has(d.branch_id))
        : activeDepartments,
    [activeDepartments, selectedBranchIds],
  );
  const filteredDesignations = useMemo(
    () =>
      selectedDepartmentIds.size > 0
        ? activeDesignations.filter((d) => selectedDepartmentIds.has(d.department_id))
        : activeDesignations,
    [activeDesignations, selectedDepartmentIds],
  );

  // Target employees matching branch/department/designation filters + search
  const targetEmployees = useMemo(() => {
    return employees.filter((emp) => {
      if (!emp.is_active) return false;
      if (selectedBranchIds.size > 0 && !selectedBranchIds.has(emp.branch_id)) return false;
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
  }, [employees, selectedBranchIds, selectedDepartmentIds, selectedDesignationIds, search]);

  const allMatchSelected =
    targetEmployees.length > 0 && targetEmployees.every((e) => selectedIds.has(e.id));
  const targetCount =
    scope === "select" ? targetEmployees.filter((e) => selectedIds.has(e.id)).length : targetEmployees.length;
  const canSubmit = Boolean(policyId && targetCount > 0);

  useEffect(() => {
    if (!isOpen) return;
    setPolicyId(defaultPolicyId ?? "");
    setEffectiveFrom(todayLocalDate());
    setReason("");
    setSelectedBranchIds(new Set());
    setSelectedDepartmentIds(new Set());
    setSelectedDesignationIds(new Set());
    setSelectedIds(new Set());
    setScope("all");
    setSearch("");
    setError("");
  }, [isOpen, defaultPolicyId]);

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

  function handleRowClickInAllMode(emp: Employee) {
    setScope("select");
    setSelectedIds(
      new Set(targetEmployees.filter((e) => e.id !== emp.id).map((e) => e.id)),
    );
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError("");
    if (!policyId) {
      setError("Please select a policy");
      return;
    }
    let employee_ids: string[] | undefined;
    let branch_ids: string[] | undefined;
    let department_ids: string[] | undefined;
    let designation_ids: string[] | undefined;

    if (scope === "select") {
      employee_ids = Array.from(selectedIds);
      if (employee_ids.length === 0) {
        setError("Select at least one employee.");
        return;
      }
    } else {
      if (selectedBranchIds.size > 0) branch_ids = Array.from(selectedBranchIds);
      if (selectedDepartmentIds.size > 0) department_ids = Array.from(selectedDepartmentIds);
      if (selectedDesignationIds.size > 0) designation_ids = Array.from(selectedDesignationIds);
    }

    setSubmitting(true);
    try {
      const result = await api.assignEmployeesPolicy({
        policy_id: policyId,
        effective_from: effectiveFrom || undefined,
        reason: reason.trim() || undefined,
        employee_ids,
        branch_ids,
        department_ids,
        designation_ids,
      });
      await onAssigned?.(result);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to assign policy");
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
      title="Bulk Assign Attendance Policy"
      description={
        <>
          Assign one active attendance policy to multiple employees at once. Use the filters below to
          narrow the target set, then choose whether to update all matching employees or select specific ones.
        </>
      }
      footer={
        <>
          <span style={{ fontSize: "0.875rem", color: "var(--text-muted)" }}>
            Target: {targetCount} employee(s)
          </span>
          <Button variant="secondary" onClick={onClose} disabled={submitting}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="bulk-assign-policy-form"
            variant="primary"
            loading={submitting}
            disabled={submitting || !canSubmit}
          >
            Assign Policy
          </Button>
        </>
      }
    >
      <form id="bulk-assign-policy-form" onSubmit={handleSubmit}>
        {error ? (
          <div className="alert alert-error" style={{ marginBottom: "1rem" }}>{error}</div>
        ) : null}

        {/* Row 1: Attendance Policy select */}
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "0.75rem",
            marginBottom: "1rem",
          }}
        >
          <Field label="Attendance Policy *" required>
            <select
              className="select"
              value={policyId}
              onChange={(e) => setPolicyId(e.target.value)}
              disabled={submitting}
              style={{ width: "100%", minWidth: "260px" }}
            >
              <option value="">— Select policy —</option>
              {activePolicies.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.code})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Effective From *" required>
            <input
              type="date"
              className="input"
              value={effectiveFrom}
              onChange={(e) => setEffectiveFrom(e.target.value)}
              disabled={submitting}
              required
            />
          </Field>
          <Field label="Reason">
            <input
              className="input"
              placeholder="Optional note"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              disabled={submitting}
            />
          </Field>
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

        {/* Row 3: Target Employees card */}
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
                <UserCheck size={14} style={{ marginRight: "0.4rem" }} />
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

          <Field label="Search" htmlFor="bulk-assign-employee-search">
            <input
              id="bulk-assign-employee-search"
              className="input"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search employees by name or code..."
            />
          </Field>

          {scope === "all" ? (
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
              All {targetEmployees.length} matching employees will be updated.
            </div>
          ) : null}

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
                  const branch = branchById.get(emp.branch_id);
                  const dept = emp.department_id ? departmentById.get(emp.department_id) : null;
                  const pol = emp.policy_id ? policyById.get(emp.policy_id) : null;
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
                          {emp.employee_code} · {dept?.name ?? "—"} / {branch?.name ?? "—"}
                        </div>
                      </div>
                      {pol ? (
                        <Badge variant="info" size="sm" style={{ fontSize: "0.7rem" }}>
                          {pol.name}
                        </Badge>
                      ) : (
                        <Badge variant="neutral" size="sm" style={{ fontSize: "0.7rem" }}>
                          No policy
                        </Badge>
                      )}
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
