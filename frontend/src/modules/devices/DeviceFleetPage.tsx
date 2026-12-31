import { useCallback, useEffect, useState } from "react";
import { Cpu, RefreshCw } from "lucide-react";
import { api, DeviceFleetRow } from "../../api";
import { Badge } from "../../components/common/Badge";
import { Button } from "../../components/common/Button";
import { EmptyState } from "../../components/common/EmptyState";
import { LoadingRow } from "../../components/common/Spinner";

function clock(value: string | null | undefined): string {
  if (!value) return "–";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function statusBadge(status: string): { variant: "success" | "neutral" | "warning"; label: string } {
  if (status === "ONLINE") return { variant: "success", label: "Online" };
  if (status === "PENDING") return { variant: "warning", label: "Pending" };
  return { variant: "neutral", label: "Offline" };
}

export function DeviceFleetPage() {
  const [rows, setRows] = useState<DeviceFleetRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [syncingId, setSyncingId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      setRows(await api.deviceFleet());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Device health could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSync(deviceIdentifier: string) {
    setSyncingId(deviceIdentifier);
    setError("");
    setNotice("");
    try {
      const res = await api.syncDevice(deviceIdentifier);
      setNotice(`${deviceIdentifier}: ${res.status}`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sync failed.");
    } finally {
      setSyncingId(null);
    }
  }

  if (loading) {
    return (
      <div className="table-container">
        <table className="data-table">
          <tbody>
            <LoadingRow cols={7} />
          </tbody>
        </table>
      </div>
    );
  }

  if (rows.length === 0 && !error) {
    return (
      <EmptyState
        icon={<Cpu size={28} />}
        title="No terminal has checked in"
        description="A terminal appears here after it is registered by platform admin, sends a punch, or posts a heartbeat."
      />
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
      {error && <p style={{ color: "var(--color-danger-fg)", margin: 0 }}>{error}</p>}
      {notice && <p style={{ color: "var(--color-success-fg, #166534)", margin: 0 }}>{notice}</p>}

      <div className="table-container">
        <table className="data-table">
          <thead>
            <tr>
              <th>Terminal</th>
              <th>Source</th>
              <th>Last seen</th>
              <th>Last punch</th>
              <th>Link</th>
              <th>Sync / Clock</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const badge = statusBadge(row.status);
              return (
                <tr key={row.device_identifier}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{row.display_name || row.device_identifier}</div>
                    {row.display_name && (
                      <div style={{ fontSize: "0.75rem", color: "var(--text-muted)" }}>
                        {row.device_identifier}
                      </div>
                    )}
                  </td>
                  <td>{row.source}</td>
                  <td>{clock(row.last_seen_at)}</td>
                  <td>{clock(row.last_punch_at)}</td>
                  <td>
                    <Badge variant={badge.variant} size="sm">
                      {badge.label}
                    </Badge>
                  </td>
                  <td>
                    {row.last_sync_status ? (
                      <span
                        style={{
                          fontSize: "0.8125rem",
                          color: row.last_sync_status.startsWith("ERROR:")
                            ? "var(--color-danger-fg)"
                            : "var(--text-muted)",
                        }}
                      >
                        {row.last_sync_status}
                      </span>
                    ) : row.clock_drift ? (
                      <Badge variant="warning" size="sm">
                        Off by {row.drift_seconds ?? "?"}s
                      </Badge>
                    ) : (
                      "OK"
                    )}
                  </td>
                  <td style={{ textAlign: "right" }}>
                    {row.can_sync && (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={syncingId === row.device_identifier}
                        onClick={() => void handleSync(row.device_identifier)}
                      >
                        <RefreshCw size={14} />
                        {syncingId === row.device_identifier ? "Syncing…" : "Sync now"}
                      </Button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
