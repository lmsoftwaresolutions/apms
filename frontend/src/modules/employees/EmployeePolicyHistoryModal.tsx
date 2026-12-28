import { useEffect, useState } from "react";
import { api, Employee, EmployeePolicyAssignment } from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { Modal } from "../../components/common/Modal";

function todayLocalDate(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function formatRange(from: string, to: string | null): string {
  return to ? `${from} → ${to}` : `${from} → Present`;
}

function rangeStatus(from: string, to: string | null): { label: string; variant: "success" | "info" | "neutral" } {
  const today = todayLocalDate();
  if (from > today) return { label: "Scheduled", variant: "info" };
  if (to !== null && to < today) return { label: "Ended", variant: "neutral" };
  return { label: "Current", variant: "success" };
}

export function EmployeePolicyHistoryModal({
  isOpen,
  employee,
  onClose,
}: {
  isOpen: boolean;
  employee: Employee | null;
  onClose: () => void;
}) {
  const [rows, setRows] = useState<EmployeePolicyAssignment[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen || !employee) return;
    setLoading(true);
    setError("");
    api
      .employeePolicyHistory(employee.id)
      .then(setRows)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load policy history"))
      .finally(() => setLoading(false));
  }, [isOpen, employee]);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="md"
      title={employee ? `Policy history · ${employee.full_name} (${employee.employee_code})` : "Policy history"}
      description="Effective-dated attendance policy assignments for this employee."
      footer={
        <Button variant="secondary" onClick={onClose}>
          Close
        </Button>
      }
    >
      {error ? <div className="alert alert-error" style={{ marginBottom: "1rem" }}>{error}</div> : null}
      {loading ? (
        <div style={{ padding: "1rem", color: "var(--text-muted)", fontSize: "0.875rem" }}>Loading assignments…</div>
      ) : rows.length === 0 ? (
        <div style={{ padding: "1rem", color: "var(--text-muted)", fontSize: "0.875rem" }}>No policy assignments recorded.</div>
      ) : (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Policy</th>
                <th>Effective period</th>
                <th>Status</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{row.policy_name ?? row.policy_id}</div>
                    {row.policy_code ? (
                      <div style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>{row.policy_code}</div>
                    ) : null}
                  </td>
                  <td style={{ whiteSpace: "nowrap", fontSize: "0.85rem" }}>
                    {formatRange(row.effective_from, row.effective_to)}
                  </td>
                  <td>
                    {(() => {
                      const status = rangeStatus(row.effective_from, row.effective_to);
                      return (
                        <Badge variant={status.variant} size="sm">
                          {status.label}
                        </Badge>
                      );
                    })()}
                  </td>
                  <td style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
                    {row.reason || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Modal>
  );
}

