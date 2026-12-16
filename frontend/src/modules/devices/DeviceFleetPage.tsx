import { useEffect, useState } from "react";
import { Cpu } from "lucide-react";
import { api, DeviceFleetRow } from "../../api";
import { Badge } from "../../components/common/Badge";
import { EmptyState } from "../../components/common/EmptyState";
import { LoadingRow } from "../../components/common/Spinner";

function clock(value: string | null): string {
  if (!value) return "–";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function DeviceFleetPage() {
  const [rows, setRows] = useState<DeviceFleetRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    api
      .deviceFleet()
      .then((next) => {
        if (!cancelled) setRows(next);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message || "Device health could not be loaded.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (error) {
    return <p style={{ color: "var(--color-danger-fg)" }}>{error}</p>;
  }
  if (loading) {
    return (
      <div className="table-container">
        <table className="data-table">
          <tbody>
            <LoadingRow cols={6} />
          </tbody>
        </table>
      </div>
    );
  }
  if (rows.length === 0) {
    return (
      <EmptyState
        icon={<Cpu size={28} />}
        title="No terminal has checked in"
        description="A terminal appears here after it sends a punch, or after the site computer posts a heartbeat."
      />
    );
  }

  return (
    <div className="table-container">
      <table className="data-table">
        <thead>
          <tr>
            <th>Terminal</th>
            <th>Source</th>
            <th>Last seen</th>
            <th>Last punch</th>
            <th>Link</th>
            <th>Clock</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.device_identifier}>
              <td style={{ fontWeight: 600 }}>{row.device_identifier}</td>
              <td>{row.source}</td>
              <td>{clock(row.last_seen_at)}</td>
              <td>{clock(row.last_punch_at)}</td>
              <td>
                <Badge variant={row.status === "ONLINE" ? "success" : "neutral"} size="sm">
                  {row.status === "ONLINE" ? "Online" : "Offline"}
                </Badge>
              </td>
              <td>
                {row.clock_drift ? (
                  <Badge variant="warning" size="sm">
                    Off by {row.drift_seconds ?? "?"}s
                  </Badge>
                ) : (
                  "OK"
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
