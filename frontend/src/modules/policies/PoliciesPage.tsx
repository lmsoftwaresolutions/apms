import { FormEvent, useEffect, useMemo, useState } from "react";
import { History, Pencil, Plus, Search, SlidersHorizontal, Trash2, Users } from "lucide-react";
import {
  api,
  AttendancePolicy,
  Branch,
  Department,
  Designation,
  EffectivePolicy,
  Employee,
  OtApprovalMode,
  PolicyOverride,
  PolicyScopeType,
} from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { ConfirmModal } from "../../components/common/ConfirmModal";
import { EmptyState } from "../../components/common/EmptyState";
import { Field } from "../../components/common/Field";
import { LoadingRow } from "../../components/common/Spinner";
import { Modal } from "../../components/common/Modal";
import { useAuth } from "../../context/AuthContext";
import { PolicyFormModal } from "./PolicyFormModal";
import { PolicyVersionHistoryModal } from "./PolicyVersionHistoryModal";
import { BulkAssignPolicyModal } from "../employees/BulkAssignPolicyModal";
import { EmployeePolicyHistoryModal } from "../employees/EmployeePolicyHistoryModal";

const SCOPE_RANK: Record<PolicyScopeType, string> = {
  EMPLOYEE: "1 · Employee",
  DESIGNATION: "2 · Designation",
  DEPARTMENT: "3 · Department",
};

function minutesLabel(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${value} min`;
}

function otSummaryChip(policy: AttendancePolicy): { label: string; variant: "success" | "warning" | "neutral" } {
  if (!policy.allow_overtime) return { label: "OT Off", variant: "neutral" };
  if (policy.extra_hours_amount && Number(policy.extra_hours_amount) > 0 && policy.extra_hours_amount_unit) {
    return {
      label: `OT ${policy.extra_hours_amount}/${policy.extra_hours_amount_unit.toLowerCase()}`,
      variant: "success",
    };
  }
  if (policy.ot_multiplier && Number(policy.ot_multiplier) > 0) {
    return { label: `OT ${policy.ot_multiplier}x (${policy.ot_minimum_minutes}m+)`, variant: "success" };
  }
  return { label: "OT rate not set", variant: "warning" };
}

function wfhSummaryLabel(policy: AttendancePolicy): string {
  if (!policy.allow_wfh) return "WFH Off";
  if (policy.wfh_weekly_auto_quota != null) return `WFH ${policy.wfh_weekly_auto_quota}/wk`;
  if (policy.wfh_monthly_auto_quota != null) return `WFH ${policy.wfh_monthly_auto_quota}/mo`;
  return "WFH On";
}

function flagLabel(value: boolean | null): string {
  if (value === null) return "Inherit";
  return value ? "Yes" : "No";
}

function TriState({
  label,
  value,
  onChange,
}: {
  label: string;
  value: "" | "true" | "false";
  onChange: (value: "" | "true" | "false") => void;
}) {
  return (
    <Field label={label}>
      <select className="select" value={value} onChange={(e) => onChange(e.target.value as "" | "true" | "false")}>
        <option value="">Inherit</option>
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    </Field>
  );
}

function toNullableBool(value: "" | "true" | "false"): boolean | null {
  if (value === "") return null;
  return value === "true";
}

function triFromBool(value: boolean | null): "" | "true" | "false" {
  if (value === null) return "";
  return value ? "true" : "false";
}

export function PoliciesPage() {
  const { can, canAny } = useAuth();
  const canCreate = can("policy.master.create");
  const canUpdate = can("policy.master.update");
  const canDelete = can("policy.master.delete");
  const canCreateOverride = canAny("policy.override.create", "policy.master.create");
  const canUpdateOverride = canAny("policy.override.update", "policy.master.update");
  const canDeleteOverride = canAny("policy.override.delete", "policy.master.delete");

  const [policies, setPolicies] = useState<AttendancePolicy[]>([]);
  const [duplicateGroups, setDuplicateGroups] = useState<{ codes: string[] }[]>([]);
  const [overrides, setOverrides] = useState<PolicyOverride[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [designations, setDesignations] = useState<Designation[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState(true);
  const [policyEmployeesOpen, setPolicyEmployeesOpen] = useState(false);
  const [selectedPolicy, setSelectedPolicy] = useState<AttendancePolicy | null>(null);
  const [policyEmployeeSearch, setPolicyEmployeeSearch] = useState("");
  const [historyPolicy, setHistoryPolicy] = useState<AttendancePolicy | null>(null);
  const [historyEmployee, setHistoryEmployee] = useState<Employee | null>(null);
  const [isBulkAssignOpen, setIsBulkAssignOpen] = useState(false);
  const [error, setError] = useState("");
  const [activeTab, setActiveTab] = useState<"policies" | "overrides" | "preview">("policies");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"ALL" | "ACTIVE" | "INACTIVE">("ACTIVE");
  const [editing, setEditing] = useState<AttendancePolicy | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [deactivateTarget, setDeactivateTarget] = useState<AttendancePolicy | null>(null);
  const [deactivateSaving, setDeactivateSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<AttendancePolicy | null>(null);
  const [deleteSaving, setDeleteSaving] = useState(false);

  const [overrideOpen, setOverrideOpen] = useState(false);
  const [editingOverride, setEditingOverride] = useState<PolicyOverride | null>(null);
  const [removeOverrideTarget, setRemoveOverrideTarget] = useState<PolicyOverride | null>(null);
  const [removeOverrideSaving, setRemoveOverrideSaving] = useState(false);
  const [previewEmployeeId, setPreviewEmployeeId] = useState("");
  const [previewDate, setPreviewDate] = useState(() => {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    const d = String(now.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  });
  const [preview, setPreview] = useState<EffectivePolicy | null>(null);
  const [previewError, setPreviewError] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);
  const [scopeType, setScopeType] = useState<PolicyScopeType>("EMPLOYEE");
  const [scopeId, setScopeId] = useState("");
  const [overridePolicyId, setOverridePolicyId] = useState("");
  const [allowWfh, setAllowWfh] = useState<"" | "true" | "false">("");
  const [wfhAutoApproval, setWfhAutoApproval] = useState<"" | "true" | "false">("");
  const [wfhRequireLocation, setWfhRequireLocation] = useState<"" | "true" | "false">("");
  const [allowOvertime, setAllowOvertime] = useState<"" | "true" | "false">("");
  const [allowWfhOt, setAllowWfhOt] = useState<"" | "true" | "false">("");
  const [wfhOtApproval, setWfhOtApproval] = useState<"" | "true" | "false">("");
  const [otMode, setOtMode] = useState<"" | OtApprovalMode>("");
  const [wfhWeeklyQuota, setWfhWeeklyQuota] = useState("");
  const [weeklyQuotaMode, setWeeklyQuotaMode] = useState<"ABSOLUTE" | "ADDITIVE">("ABSOLUTE");
  const [wfhQuota, setWfhQuota] = useState("");
  const [quotaMode, setQuotaMode] = useState<"ABSOLUTE" | "ADDITIVE">("ABSOLUTE");
  const [overrideError, setOverrideError] = useState("");
  const [overrideSaving, setOverrideSaving] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const [
        policyRows,
        overrideRows,
        departmentRows,
        designationRows,
        employeeRows,
        branchRows,
        duplicateRows,
      ] = await Promise.all([
        api.policies(),
        api.policyOverrides().catch(() => [] as PolicyOverride[]),
        api.departments().catch(() => [] as Department[]),
        api.designations().catch(() => [] as Designation[]),
        api.employeesList({ is_active: true }).catch(() => [] as Employee[]),
        api.branches().catch(() => [] as Branch[]),
        api.policyDuplicates().catch(() => []),
      ]);
      setPolicies(policyRows);
      setDuplicateGroups(duplicateRows);
      setOverrides(overrideRows);
      setDepartments(departmentRows);
      setDesignations(designationRows);
      setEmployees(employeeRows);
      setBranches(branchRows);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load attendance policies");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const filtered = policies.filter((policy) => {
    const isDeleted = policy.deleted_at != null;
    if (statusFilter === "ACTIVE" && (!policy.is_active || isDeleted)) return false;
    if (statusFilter === "INACTIVE" && (policy.is_active || isDeleted)) return false;
    if (search.trim()) {
      const query = search.trim().toLowerCase();
      if (!policy.code.toLowerCase().includes(query) && !policy.name.toLowerCase().includes(query)) return false;
    }
    return true;
  });

  const departmentName = useMemo(() => new Map(departments.map((row) => [row.id, `${row.code} · ${row.name}`])), [departments]);
  const branchName = useMemo(() => new Map(branches.map((row) => [row.id, row.name])), [branches]);
  const designationName = useMemo(
    () => new Map(designations.map((row) => [row.id, `${row.code} · ${row.name}`])),
    [designations],
  );
  const employeeName = useMemo(
    () => new Map(employees.map((row) => [row.id, `${row.employee_code} · ${row.full_name}`])),
    [employees],
  );
  const policyName = useMemo(() => new Map(policies.map((row) => [row.id, `${row.code} · ${row.name}`])), [policies]);
  const employeesByPolicy = useMemo(() => {
    const grouped = new Map<string, Employee[]>();
    for (const emp of employees) {
      if (!emp.policy_id) continue;
      const current = grouped.get(emp.policy_id) ?? [];
      current.push(emp);
      grouped.set(emp.policy_id, current);
    }
    return grouped;
  }, [employees]);

  const policyEmployees = useMemo(() => {
    const rows = employeesByPolicy.get(selectedPolicy?.id ?? "") ?? [];
    const q = policyEmployeeSearch.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter(
      (emp) =>
        emp.employee_code.toLowerCase().includes(q) || emp.full_name.toLowerCase().includes(q),
    );
  }, [employeesByPolicy, selectedPolicy, policyEmployeeSearch]);

  function assignedToCell(policy: AttendancePolicy) {
    const assigned = employeesByPolicy.get(policy.id) ?? [];
    const count = assigned.length;
    if (count === 0) {
      return <span style={{ color: "var(--text-muted)", fontSize: "0.875rem" }}>No employees</span>;
    }
    return (
      <Button
        variant="ghost"
        size="sm"
        onClick={() => {
          setSelectedPolicy(policy);
          setPolicyEmployeeSearch("");
          setPolicyEmployeesOpen(true);
        }}
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: "0.4rem",
          fontSize: "0.85rem",
          padding: "0.22rem 0.65rem",
          borderRadius: "9999px",
          border: "1px solid var(--border-default)",
          background: "var(--bg-surface)",
        }}
      >
        <Users size={14} style={{ marginRight: "0.2rem" }} />
        {count} {count === 1 ? "employee" : "employees"}
      </Button>
    );
  }

  function scopeLabel(override: PolicyOverride): string {
    if (override.scope_type === "EMPLOYEE") return employeeName.get(override.scope_id) ?? override.scope_id;
    if (override.scope_type === "DESIGNATION") return designationName.get(override.scope_id) ?? override.scope_id;
    return departmentName.get(override.scope_id) ?? override.scope_id;
  }

  const scopeOptions =
    scopeType === "EMPLOYEE"
      ? employees.map((row) => ({ id: row.id, label: `${row.employee_code} · ${row.full_name}` }))
      : scopeType === "DESIGNATION"
        ? designations.map((row) => ({ id: row.id, label: `${row.code} · ${row.name}` }))
        : departments.map((row) => ({ id: row.id, label: `${row.code} · ${row.name}` }));

  function openCreate() {
    setEditing(null);
    setFormOpen(true);
  }

  function openEdit(policy: AttendancePolicy) {
    setEditing(policy);
    setFormOpen(true);
  }

  async function confirmDeactivate() {
    if (!deactivateTarget) return;
    setDeactivateSaving(true);
    try {
      await api.updatePolicy(deactivateTarget.id, { is_active: false });
      setDeactivateTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not deactivate the policy");
    } finally {
      setDeactivateSaving(false);
    }
  }

  async function activate(policy: AttendancePolicy) {
    try {
      await api.updatePolicy(policy.id, { is_active: true });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not activate the policy");
    }
  }

  function fillOverride(override: PolicyOverride | null) {
    setEditingOverride(override);
    setScopeType(override?.scope_type ?? "EMPLOYEE");
    setScopeId(override?.scope_id ?? "");
    setOverridePolicyId(override?.policy_id ?? "");
    setAllowWfh(override ? triFromBool(override.allow_wfh) : "");
    setWfhAutoApproval(override ? triFromBool(override.wfh_auto_approval_enabled) : "");
    setWfhRequireLocation(override ? triFromBool(override.wfh_require_location) : "");
    setAllowOvertime(override ? triFromBool(override.allow_overtime) : "");
    setAllowWfhOt(override ? triFromBool(override.allow_wfh_overtime) : "");
    setWfhOtApproval(override ? triFromBool(override.wfh_ot_requires_approval) : "");
    setOtMode(override?.ot_approval_mode ?? "");
    setWfhWeeklyQuota(override?.wfh_weekly_quota == null ? "" : String(override.wfh_weekly_quota));
    setWeeklyQuotaMode(override?.wfh_weekly_quota_mode ?? "ABSOLUTE");
    setWfhQuota(override?.wfh_monthly_quota == null ? "" : String(override.wfh_monthly_quota));
    setQuotaMode(override?.wfh_quota_mode ?? "ABSOLUTE");
    setOverrideError("");
    setOverrideOpen(true);
  }

  async function saveOverride(event: FormEvent) {
    event.preventDefault();
    if (!scopeId) {
      setOverrideError("Choose who this override applies to.");
      return;
    }
    const weeklyQuota = wfhWeeklyQuota.trim();
    if (weeklyQuota && (!Number.isInteger(Number(weeklyQuota)) || Number(weeklyQuota) < 0)) {
      setOverrideError("Weekly work-from-home quota must be a whole number, or left blank.");
      return;
    }
    const quota = wfhQuota.trim();
    if (quota && (!Number.isInteger(Number(quota)) || Number(quota) < 0)) {
      setOverrideError("Work-from-home quota must be a whole number, or left blank.");
      return;
    }
    setOverrideSaving(true);
    setOverrideError("");
    try {
      const payload = {
        policy_id: overridePolicyId || null,
        allow_wfh: toNullableBool(allowWfh),
        wfh_auto_approval_enabled: toNullableBool(wfhAutoApproval),
        wfh_require_location: toNullableBool(wfhRequireLocation),
        allow_overtime: toNullableBool(allowOvertime),
        allow_wfh_overtime: toNullableBool(allowWfhOt),
        wfh_ot_requires_approval: toNullableBool(wfhOtApproval),
        ot_approval_mode: otMode || null,
        wfh_weekly_quota: weeklyQuota ? Number(weeklyQuota) : null,
        wfh_weekly_quota_mode: weeklyQuotaMode,
        wfh_monthly_quota: quota ? Number(quota) : null,
        wfh_quota_mode: quotaMode,
        is_active: editingOverride ? editingOverride.is_active : true,
      };
      if (editingOverride) {
        await api.updatePolicyOverride(editingOverride.id, payload);
      } else {
        await api.createPolicyOverride({ ...payload, scope_type: scopeType, scope_id: scopeId });
      }
      setOverrideOpen(false);
      await load();
    } catch (err) {
      setOverrideError(err instanceof Error ? err.message : "Could not save the override.");
    } finally {
      setOverrideSaving(false);
    }
  }

  async function toggleOverride(override: PolicyOverride) {
    try {
      await api.updatePolicyOverride(override.id, { is_active: !override.is_active });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update the override");
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setDeleteSaving(true);
    try {
      await api.deletePolicy(deleteTarget.id);
      setDeleteTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete the policy");
      setDeleteTarget(null);
    } finally {
      setDeleteSaving(false);
    }
  }

  async function confirmRemoveOverride() {
    if (!removeOverrideTarget) return;
    setRemoveOverrideSaving(true);
    try {
      await api.deletePolicyOverride(removeOverrideTarget.id);
      setRemoveOverrideTarget(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove the override");
      setRemoveOverrideTarget(null);
    } finally {
      setRemoveOverrideSaving(false);
    }
  }

  async function showPreview() {
    if (!previewEmployeeId) {
      setPreviewError("Choose an employee.");
      setPreview(null);
      return;
    }
    setPreviewLoading(true);
    setPreviewError("");
    try {
      setPreview(await api.effectivePolicy(previewEmployeeId, previewDate || undefined));
    } catch (err) {
      setPreview(null);
      setPreviewError(err instanceof Error ? err.message : "Could not resolve the policy");
    } finally {
      setPreviewLoading(false);
    }
  }

  return (
    <div>
      <div className="card-header" style={{ marginBottom: "1rem", flexWrap: "wrap", gap: "0.75rem" }}>
        <div>
          <h2 className="card-title">Attendance policies</h2>
          <p style={{ margin: "0.25rem 0 0", fontSize: "0.875rem", color: "var(--text-muted)" }}>
            Policies define grace periods, late penalties, IN/OUT pairing, and overtime rules assigned to employees.
          </p>
        </div>
        {canCreate ? (
          <Button variant="primary" icon={<Plus size={16} />} onClick={openCreate}>
            Add policy
          </Button>
        ) : null}
      </div>

      {duplicateGroups.length > 0 ? (
        <div className="alert alert-error" style={{ marginBottom: "1rem" }}>
          Duplicate rules: {duplicateGroups.map((group) => group.codes.join(", ")).join("; ")}. Keep one policy and assign employees to it.
        </div>
      ) : null}

      {error ? (
        <div className="alert alert-error" style={{ marginBottom: "1rem" }}>
          {error}
        </div>
      ) : null}

      <div
        role="tablist"
        aria-label="Policy sections"
        style={{
          display: "flex",
          gap: "0.25rem",
          borderBottom: "1px solid var(--border-default)",
          marginBottom: "1.25rem",
          overflowX: "auto",
          whiteSpace: "nowrap",
        }}
      >
        {(
          [
            { id: "policies", label: `Policies (${policies.filter((p) => p.is_active && p.deleted_at == null).length})` },
            { id: "overrides", label: `Scoped Overrides (${overrides.length})` },
            { id: "preview", label: "Effective Rules Preview" },
          ] as const
        ).map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => setActiveTab(tab.id)}
              style={{
                padding: "0.65rem 1rem",
                fontSize: "0.875rem",
                fontWeight: isActive ? 600 : 500,
                border: "none",
                borderBottom: isActive ? "2px solid var(--color-primary)" : "2px solid transparent",
                background: "transparent",
                color: isActive ? "var(--color-primary)" : "var(--text-muted)",
                cursor: "pointer",
              }}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === "policies" ? (
      <>
      <div style={{ marginBottom: "0.875rem", display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "center" }}>
        <div style={{ position: "relative", flex: "1 1 260px", maxWidth: "340px" }}>
          <Search
            size={15}
            color="var(--text-muted)"
            style={{ position: "absolute", left: "0.75rem", top: "50%", transform: "translateY(-50%)" }}
          />
          <input
            className="input"
            placeholder="Search policy code or name"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ paddingLeft: "2.2rem" }}
          />
        </div>
        <select
          className="select"
          style={{ width: "auto", minWidth: "140px" }}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as "ALL" | "ACTIVE" | "INACTIVE")}
        >
          <option value="ACTIVE">Active</option>
          <option value="INACTIVE">Inactive</option>
          <option value="ALL">All statuses</option>
        </select>
        <div style={{ fontSize: "0.78rem", color: "var(--text-muted)", marginLeft: "auto" }}>
          Delete is enabled only for policies never assigned to any employee.
        </div>
      </div>

      {loading ? (
        <div className="table-container">
          <table className="data-table">
            <tbody>
              <LoadingRow cols={5} />
            </tbody>
          </table>
        </div>
      ) : filtered.length === 0 ? (
        <EmptyState
          icon={<SlidersHorizontal size={36} />}
          title="No attendance policies"
          description="Create an attendance policy, then attach it to an employee policy."
          action={canCreate ? { label: "Add policy", onClick: openCreate, icon: <Plus size={16} /> } : undefined}
        />
      ) : (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Policy</th>
                <th>Rules summary</th>
                <th>Assigned</th>
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {filtered.map((policy) => {
                const otChip = otSummaryChip(policy);
                return (
                <tr key={policy.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{policy.name}</div>
                    <div style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>{policy.code}</div>
                  </td>
                  <td>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
                      <Badge variant="neutral" size="sm">
                        {minutesLabel(policy.late_arrival_allow_minutes)} grace
                      </Badge>
                      <Badge variant={otChip.variant} size="sm">
                        {otChip.label}
                      </Badge>
                      <Badge variant={policy.allow_wfh ? "info" : "neutral"} size="sm">
                        {wfhSummaryLabel(policy)}
                      </Badge>
                      {!policy.has_assignment_history && (employeesByPolicy.get(policy.id) ?? []).length === 0 ? (
                        <Badge variant="neutral" size="sm">
                          Never assigned
                        </Badge>
                      ) : null}
                    </div>
                  </td>
                  <td>{assignedToCell(policy)}</td>
                  <td>
                    <Badge variant={policy.is_active ? "success" : "neutral"} size="sm">
                      {policy.deleted_at ? "Deleted" : policy.is_active ? "Active" : "Inactive"}
                    </Badge>
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: "0.35rem", justifyContent: "flex-end" }}>
                      <Button variant="ghost" icon={<History size={14} />} onClick={() => setHistoryPolicy(policy)}>
                        History
                      </Button>
                      {canUpdate && policy.deleted_at == null ? (
                        <Button variant="secondary" icon={<Pencil size={14} />} onClick={() => openEdit(policy)}>
                          Edit
                        </Button>
                      ) : null}
                      {canUpdate && policy.is_active && policy.deleted_at == null ? (
                        <Button
                          variant="secondary"
                          disabled={(employeesByPolicy.get(policy.id) ?? []).length > 0}
                          title={
                            (employeesByPolicy.get(policy.id) ?? []).length > 0
                              ? "Reassign assigned employees before deactivating this policy."
                              : undefined
                          }
                          onClick={() => setDeactivateTarget(policy)}
                        >
                          Deactivate
                        </Button>
                      ) : null}
                      {canUpdate && !policy.is_active ? (
                        <Button variant="secondary" onClick={() => void activate(policy)}>
                          {policy.deleted_at != null ? "Restore" : "Activate"}
                        </Button>
                      ) : null}
                      {canDelete && policy.deleted_at == null ? (
                        <Button
                          variant="secondary"
                          icon={<Trash2 size={14} />}
                          disabled={
                            Boolean(policy.has_assignment_history) ||
                            (employeesByPolicy.get(policy.id) ?? []).length > 0
                          }
                          title={
                            Boolean(policy.has_assignment_history) ||
                            (employeesByPolicy.get(policy.id) ?? []).length > 0
                              ? "Cannot delete a policy that has been assigned to employees. Deactivate it after reassigning instead."
                              : undefined
                          }
                          onClick={() => setDeleteTarget(policy)}
                        >
                          Delete
                        </Button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              );
              })}
            </tbody>
          </table>
        </div>
      )}
      </>
      ) : null}

      {activeTab === "overrides" ? (
      <div className="card-panel">
        <div className="card-header" style={{ flexWrap: "wrap", gap: "0.75rem" }}>
          <div>
            <h3 className="card-title">Scoped overrides</h3>
            <p style={{ margin: "0.25rem 0 0", fontSize: "0.875rem", color: "var(--text-muted)" }}>
              Priority: Employee &gt; Designation &gt; Department &gt; Base Policy. Blank fields inherit each employee&apos;s own policy.
            </p>
          </div>
          {canCreateOverride ? (
            <Button variant="secondary" icon={<Plus size={16} />} onClick={() => fillOverride(null)}>
              Add override
            </Button>
          ) : null}
        </div>
        {overrides.length === 0 ? (
          <p style={{ margin: "0.75rem 0 0", color: "var(--text-muted)" }}>No overrides yet.</p>
        ) : (
          <div className="table-container" style={{ marginTop: "0.75rem" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Priority</th>
                  <th>Applies to</th>
                  <th>WFH</th>
                  <th>Overtime</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {overrides.map((override) => (
                  <tr key={override.id}>
                    <td>
                      <Badge variant="neutral" size="sm">
                        {SCOPE_RANK[override.scope_type] ?? override.scope_type}
                      </Badge>
                    </td>
                    <td>
                      <div style={{ fontWeight: 500 }}>{scopeLabel(override)}</div>
                      {override.scope_type !== "EMPLOYEE" ? (
                        <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                          Applies to all employees in scope
                        </div>
                      ) : null}
                    </td>
                    <td>
                      <div>{flagLabel(override.allow_wfh)}</div>
                      <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", marginTop: "0.15rem" }}>
                        {[
                          override.wfh_auto_approval_enabled != null
                            ? `Auto: ${override.wfh_auto_approval_enabled ? "On" : "Off"}`
                            : null,
                          override.wfh_weekly_quota != null
                            ? `Wk: ${override.wfh_weekly_quota_mode === "ADDITIVE" ? "+" : ""}${override.wfh_weekly_quota}`
                            : null,
                          override.wfh_monthly_quota != null
                            ? `Mo: ${override.wfh_quota_mode === "ADDITIVE" ? "+" : ""}${override.wfh_monthly_quota}`
                            : null,
                          override.wfh_require_location != null
                            ? `GPS: ${override.wfh_require_location ? "Req" : "Opt"}`
                            : null,
                        ]
                          .filter(Boolean)
                          .join(" · ") || "—"}
                      </div>
                    </td>
                    <td>{flagLabel(override.allow_overtime)}</td>
                    <td>
                      <Badge variant={override.is_active ? "success" : "neutral"} size="sm">
                        {override.is_active ? "Active" : "Inactive"}
                      </Badge>
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: "0.35rem", justifyContent: "flex-end" }}>
                        {canUpdateOverride ? (
                          <Button variant="secondary" icon={<Pencil size={14} />} onClick={() => fillOverride(override)}>
                            Edit
                          </Button>
                        ) : null}
                        {canUpdateOverride ? (
                          <Button variant="secondary" onClick={() => void toggleOverride(override)}>
                            {override.is_active ? "Deactivate" : "Activate"}
                          </Button>
                        ) : null}
                        {canDeleteOverride ? (
                          <Button variant="secondary" icon={<Trash2 size={14} />} onClick={() => setRemoveOverrideTarget(override)}>
                            Remove
                          </Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      ) : null}

      {activeTab === "preview" ? (
      <div className="card-panel" style={{ display: "grid", gap: "1rem" }}>
        <div>
          <h3 className="card-title">Effective rules preview</h3>
          <p style={{ margin: "0.25rem 0 0", fontSize: "0.875rem", color: "var(--text-muted)" }}>
            Check which policy version and override rules apply to an employee on any specific date.
          </p>
        </div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem", alignItems: "flex-end" }}>
          <div style={{ flex: "1.4 1 240px", minWidth: 220 }}>
            <Field label="Employee">
              <select
                className="select"
                style={{ height: "42px" }}
                value={previewEmployeeId}
                onChange={(e) => setPreviewEmployeeId(e.target.value)}
              >
                <option value="">Choose</option>
                {employees.map((employee) => (
                  <option key={employee.id} value={employee.id}>
                    {employee.employee_code} · {employee.full_name}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <div style={{ flex: "1 1 180px", minWidth: 180 }}>
            <Field label="As of date">
              <input
                type="date"
                className="input"
                style={{ height: "42px" }}
                value={previewDate}
                onChange={(e) => setPreviewDate(e.target.value)}
              />
            </Field>
          </div>
          <div style={{ flex: "0 0 auto" }}>
            <Field label={<span>&nbsp;</span>}>
              <Button
                type="button"
                variant="primary"
                loading={previewLoading}
                style={{ height: "42px", whiteSpace: "nowrap" }}
                onClick={() => void showPreview()}
              >
                Show resolved rules
              </Button>
            </Field>
          </div>
        </div>
        {previewError ? <div className="alert alert-error">{previewError}</div> : null}
        {preview ? (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: "0.75rem" }}>
            {[
              {
                label: "Policy version",
                value:
                  preview.policy_version_number != null
                    ? `v${preview.policy_version_number}${preview.policy_effective_from ? ` (from ${preview.policy_effective_from})` : ""}`
                    : "—",
                source: "ASSIGNMENT",
              },
              {
                label: "Work from home",
                value: preview.effective_allow_wfh ? "Allowed" : "Not allowed",
                source: preview.sources?.allow_wfh,
              },
              {
                label: "WFH auto-approval",
                value: preview.effective_wfh_auto_approval_enabled ? "Enabled" : "Off",
                source: preview.sources?.wfh_auto_approval_enabled,
              },
              {
                label: "WFH weekly quota",
                value:
                  preview.effective_wfh_weekly_quota == null
                    ? "None"
                    : `${preview.effective_wfh_weekly_quota} / week (${preview.effective_wfh_week_start_day})`,
                source: preview.sources?.wfh_weekly_quota,
              },
              {
                label: "WFH monthly quota",
                value: preview.effective_wfh_quota == null ? "None" : `${preview.effective_wfh_quota} / month`,
                source: preview.sources?.wfh_monthly_quota,
              },
              {
                label: "WFH location",
                value: preview.effective_wfh_require_location ? "Required" : "Optional",
                source: preview.sources?.wfh_require_location,
              },
              {
                label: "Overtime",
                value: preview.effective_allow_overtime ? "Allowed" : "Not allowed",
                source: preview.sources?.allow_overtime,
              },
              {
                label: "OT approval",
                value: preview.effective_ot_approval_mode.replaceAll("_", " ").toLowerCase(),
                source: preview.sources?.ot_approval_mode,
              },
            ].map((item) => (
              <div
                key={item.label}
                style={{
                  padding: "0.75rem 0.9rem",
                  borderRadius: "0.5rem",
                  border: "1px solid var(--border-default)",
                  background: "var(--bg-surface)",
                  display: "grid",
                  gap: "0.3rem",
                }}
              >
                <div style={{ color: "var(--text-muted)", fontSize: "0.78rem" }}>{item.label}</div>
                <div style={{ fontWeight: 500, fontSize: "0.9rem" }}>{item.value}</div>
                {item.source ? (
                  <div>
                    <Badge variant="neutral" size="sm">
                      {item.source}
                    </Badge>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        ) : null}
      </div>
      ) : null}

      <PolicyFormModal
        isOpen={formOpen}
        policy={editing}
        onClose={() => setFormOpen(false)}
        onSaved={load}
      />

      <ConfirmModal
        isOpen={deactivateTarget !== null}
        onClose={() => setDeactivateTarget(null)}
        onConfirm={confirmDeactivate}
        title="Deactivate policy"
        message={
          deactivateTarget
            ? `${deactivateTarget.name} will no longer be available for new employee policy assignments. Existing employee policy assignments keep the link until you change them.`
            : ""
        }
        confirmText="Deactivate"
        loading={deactivateSaving}
      />

      <ConfirmModal
        isOpen={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        onConfirm={confirmDelete}
        title="Delete policy"
        message={
          deleteTarget
            ? `Delete ${deleteTarget.name}? Only unused policies with no employee assignment history can be deleted.`
            : ""
        }
        confirmText="Delete"
        loading={deleteSaving}
      />

      <ConfirmModal
        isOpen={removeOverrideTarget !== null}
        onClose={() => setRemoveOverrideTarget(null)}
        onConfirm={confirmRemoveOverride}
        title="Remove override"
        message="This person, designation, or department will follow the employee policy again."
        confirmText="Remove"
        loading={removeOverrideSaving}
      />

      <Modal
        isOpen={overrideOpen}
        onClose={() => setOverrideOpen(false)}
        title={editingOverride ? "Edit scoped override" : "Add a scoped override"}
        size="lg"
        footer={
          <>
            <Button type="button" variant="secondary" onClick={() => setOverrideOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="override-form" variant="primary" loading={overrideSaving}>
              {editingOverride ? "Update override" : "Save override"}
            </Button>
          </>
        }
      >
        <form id="override-form" onSubmit={saveOverride} style={{ display: "grid", gap: "0.85rem" }}>
          {overrideError ? <div className="alert alert-error">{overrideError}</div> : null}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: "0.75rem" }}>
            <Field label="Who it applies to" required>
              <select
                className="select"
                value={scopeType}
                disabled={editingOverride !== null}
                onChange={(e) => {
                  setScopeType(e.target.value as PolicyScopeType);
                  setScopeId("");
                }}
              >
                <option value="EMPLOYEE">Employee (highest)</option>
                <option value="DESIGNATION">Designation</option>
                <option value="DEPARTMENT">Department</option>
              </select>
            </Field>
            <Field label="Record" required>
              <select
                className="select"
                value={scopeId}
                disabled={editingOverride !== null}
                onChange={(e) => setScopeId(e.target.value)}
                required
              >
                <option value="">Choose</option>
                {scopeOptions.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Replace the employee policy" help="Leave as the employee policy to change only the flags below.">
              <select className="select" value={overridePolicyId} onChange={(e) => setOverridePolicyId(e.target.value)}>
                <option value="">Use the employee policy</option>
                {policies
                  .filter((policy) => policy.is_active)
                  .map((policy) => (
                    <option key={policy.id} value={policy.id}>
                      {policy.code} · {policy.name}
                    </option>
                  ))}
              </select>
            </Field>
            <TriState label="Allow work from home" value={allowWfh} onChange={setAllowWfh} />
            <TriState label="WFH auto-approval" value={wfhAutoApproval} onChange={setWfhAutoApproval} />
            <TriState label="Require location for WFH punch" value={wfhRequireLocation} onChange={setWfhRequireLocation} />
            <TriState label="Allow overtime" value={allowOvertime} onChange={setAllowOvertime} />
            <TriState label="Allow WFH overtime" value={allowWfhOt} onChange={setAllowWfhOt} />
            <TriState label="WFH overtime needs approval" value={wfhOtApproval} onChange={setWfhOtApproval} />
            <Field label="Overtime approval mode">
              <select className="select" value={otMode} onChange={(e) => setOtMode(e.target.value as "" | OtApprovalMode)}>
                <option value="">Inherit</option>
                <option value="ALWAYS_REQUIRE_APPROVAL">Always require approval</option>
                <option value="AUTO_APPROVE_ALL">Auto-approve all</option>
                <option value="AUTO_APPROVE_BELOW_THRESHOLD">Auto-approve below a threshold</option>
                <option value="WFH_ONLY">Work from home only</option>
                <option value="THRESHOLD_BASED">Threshold based</option>
                <option value="DISABLED">Disabled</option>
              </select>
            </Field>
            <Field label="WFH weekly quota" help="Blank inherits the policy weekly quota.">
              <input className="input" inputMode="numeric" value={wfhWeeklyQuota} onChange={(e) => setWfhWeeklyQuota(e.target.value)} />
            </Field>
            <Field label="Weekly quota mode">
              <select
                className="select"
                value={weeklyQuotaMode}
                onChange={(e) => setWeeklyQuotaMode(e.target.value as "ABSOLUTE" | "ADDITIVE")}
              >
                <option value="ABSOLUTE">Replace the policy quota</option>
                <option value="ADDITIVE">Add to the policy quota</option>
              </select>
            </Field>
            <Field label="WFH monthly quota" help="Blank inherits the policy quota.">
              <input className="input" inputMode="numeric" value={wfhQuota} onChange={(e) => setWfhQuota(e.target.value)} />
            </Field>
            <Field label="Quota mode">
              <select
                className="select"
                value={quotaMode}
                onChange={(e) => setQuotaMode(e.target.value as "ABSOLUTE" | "ADDITIVE")}
              >
                <option value="ABSOLUTE">Replace the policy quota</option>
                <option value="ADDITIVE">Add to the policy quota</option>
              </select>
            </Field>
          </div>
        </form>
      </Modal>
      <Modal
        isOpen={policyEmployeesOpen}
        onClose={() => setPolicyEmployeesOpen(false)}
        title={
          selectedPolicy
            ? `Employees on ${selectedPolicy.name} (${selectedPolicy.code}) · ${
                (employeesByPolicy.get(selectedPolicy.id) ?? []).length
              }`
            : ""
        }
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setPolicyEmployeesOpen(false)}>
              Close
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                setPolicyEmployeesOpen(false);
                setIsBulkAssignOpen(true);
              }}
            >
              Bulk Assign Policy
            </Button>
          </>
        }
      >
        <div
          style={{
            display: "flex",
            gap: "0.75rem",
            marginBottom: "1rem",
            alignItems: "center",
          }}
        >
          <Search size={15} color="var(--text-muted)" style={{ flexShrink: 0 }} />
          <input
            className="input"
            placeholder="Search employees by name or code..."
            value={policyEmployeeSearch}
            onChange={(e) => setPolicyEmployeeSearch(e.target.value)}
            style={{ flex: 1, minWidth: 220, paddingLeft: "2.2rem" }}
          />
        </div>
        <div
          style={{
            maxHeight: "440px",
            overflowY: "auto",
            border: "1px solid var(--border-default)",
            borderRadius: "0.5rem",
            display: "grid",
          }}
        >
          {policyEmployees.length === 0 ? (
            <div style={{ padding: "1rem", color: "var(--text-muted)", fontSize: "0.875rem" }}>
              No employees found.
            </div>
          ) : (
            <>
              {policyEmployees.map((emp) => (
                <div
                  key={emp.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: "0.75rem",
                    padding: "0.6rem 0.8rem",
                    borderBottom: "1px solid var(--border-default)",
                    fontSize: "0.875rem",
                  }}
                >
                  <div style={{ color: "var(--text-muted)", minWidth: "120px", flexShrink: 0 }}>
                    {emp.employee_code}
                  </div>
                  <div style={{ flex: 1, fontWeight: 500 }}>{emp.full_name}</div>
                  <div
                    style={{
                      color: "var(--text-muted)",
                      fontSize: "0.85rem",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {branchName.get(emp.branch_id) ?? "—"} /
                    {emp.department_id ? departmentName.get(emp.department_id) ?? "—" : "—"}
                  </div>
                  <Button
                    variant="ghost"
                    size="sm"
                    icon={<History size={13} />}
                    onClick={() => {
                      setPolicyEmployeesOpen(false);
                      setHistoryEmployee(emp);
                    }}
                  >
                    History
                  </Button>
                </div>
              ))}
            </>
          )}
        </div>
      </Modal>

      <BulkAssignPolicyModal
        isOpen={isBulkAssignOpen}
        onClose={() => setIsBulkAssignOpen(false)}
        onAssigned={load}
        defaultPolicyId={selectedPolicy?.id ?? undefined}
        employees={employees}
        branches={branches}
        departments={departments}
        designations={designations}
        policies={policies}
      />

      <PolicyVersionHistoryModal
        isOpen={historyPolicy !== null}
        policy={historyPolicy}
        onClose={() => setHistoryPolicy(null)}
      />

      <EmployeePolicyHistoryModal
        isOpen={historyEmployee !== null}
        employee={historyEmployee}
        onClose={() => {
          setHistoryEmployee(null);
          if (selectedPolicy) setPolicyEmployeesOpen(true);
        }}
      />
    </div>
  );
}
