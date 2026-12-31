import { useEffect, useState } from "react";
import { api, AttendancePolicy, PolicyVersion } from "../../api";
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

function versionStatus(from: string, to: string | null): { label: string; variant: "success" | "info" | "neutral" } {
  const today = todayLocalDate();
  if (from > today) return { label: "Scheduled", variant: "info" };
  if (to !== null && to < today) return { label: "Ended", variant: "neutral" };
  return { label: "Current", variant: "success" };
}

function otRateLabel(v: PolicyVersion): string {
  if (v.extra_hours_amount && Number(v.extra_hours_amount) > 0 && v.extra_hours_amount_unit) {
    return `${v.extra_hours_amount} / ${v.extra_hours_amount_unit.toLowerCase()}`;
  }
  if (v.ot_multiplier && Number(v.ot_multiplier) > 0) {
    return `${v.ot_multiplier}x`;
  }
  return "None";
}

export function PolicyVersionHistoryModal({
  isOpen,
  policy,
  onClose,
}: {
  isOpen: boolean;
  policy: AttendancePolicy | null;
  onClose: () => void;
}) {
  const [versions, setVersions] = useState<PolicyVersion[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isOpen || !policy) return;
    setLoading(true);
    setError("");
    api
      .policyVersions(policy.id)
      .then((rows) => setVersions([...rows].sort((a, b) => b.version_number - a.version_number)))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load policy history"))
      .finally(() => setLoading(false));
  }, [isOpen, policy]);

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      size="lg"
      title={policy ? `Version history · ${policy.name} (${policy.code})` : "Version history"}
      description="Each rule change creates an immutable version effective from its chosen date."
      footer={
        <Button variant="secondary" onClick={onClose}>
          Close
        </Button>
      }
    >
      {error ? <div className="alert alert-error" style={{ marginBottom: "1rem" }}>{error}</div> : null}
      {loading ? (
        <div style={{ padding: "1rem", color: "var(--text-muted)", fontSize: "0.875rem" }}>Loading versions…</div>
      ) : versions.length === 0 ? (
        <div style={{ padding: "1rem", color: "var(--text-muted)", fontSize: "0.875rem" }}>No version history found.</div>
      ) : (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Version</th>
                <th>Effective period</th>
                <th>Late grace</th>
                <th>OT min</th>
                <th>OT rate</th>
                <th>WFH / OT</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {versions.map((v) => (
                <tr key={v.id}>
                  <td>
                    {(() => {
                      const status = versionStatus(v.effective_from, v.effective_to);
                      return (
                        <div style={{ display: "flex", alignItems: "center", gap: "0.35rem" }}>
                          <Badge variant={status.variant} size="sm">
                            v{v.version_number}
                          </Badge>
                          {status.label === "Scheduled" ? (
                            <span style={{ fontSize: "0.72rem", color: "var(--text-muted)" }}>Scheduled</span>
                          ) : null}
                        </div>
                      );
                    })()}
                  </td>
                  <td style={{ whiteSpace: "nowrap", fontSize: "0.85rem" }}>
                    {formatRange(v.effective_from, v.effective_to)}
                  </td>
                  <td>{v.late_arrival_allow_minutes} min</td>
                  <td>{v.ot_minimum_minutes} min</td>
                  <td>{otRateLabel(v)}</td>
                  <td style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
                    WFH {v.allow_wfh ? "On" : "Off"} · OT {v.allow_overtime ? "On" : "Off"}
                  </td>
                  <td style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
                    {v.change_reason || "—"}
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

