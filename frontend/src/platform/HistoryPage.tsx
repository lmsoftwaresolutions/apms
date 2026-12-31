import { useEffect, useState } from "react";
import { platformApi, PlatformEvent } from "./api";
import { actionLabel, formatDateTime } from "./format";

export function HistoryPage({ onOpenTenant }: { onOpenTenant: (id: string) => void }) {
  const [items, setItems] = useState<PlatformEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const limit = 50;

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    platformApi
      .getHistory({ limit, offset })
      .then((page) => {
        if (!active) return;
        setItems(page.items);
        setTotal(page.total);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Could not load history.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [offset]);

  return (
    <div className="portal-card">
      <h2 style={{ margin: "0 0 1rem" }}>Audit history</h2>
      {error && (
        <div className="portal-notice portal-notice-error" style={{ marginBottom: "1rem" }}>
          {error}
        </div>
      )}
      {loading ? (
        <p className="portal-muted">Loading…</p>
      ) : items.length === 0 ? (
        <p className="portal-muted">No platform events yet.</p>
      ) : (
        <table className="portal-table">
          <thead>
            <tr>
              <th>When</th>
              <th>Admin</th>
              <th>Action</th>
              <th>Tenant</th>
              <th>Note</th>
            </tr>
          </thead>
          <tbody>
            {items.map((ev) => (
              <tr key={ev.id}>
                <td>{formatDateTime(ev.at)}</td>
                <td>{ev.admin_name}</td>
                <td>{actionLabel(ev.action)}</td>
                <td>
                  {ev.tenant_id ? (
                    <button className="portal-link" type="button" onClick={() => onOpenTenant(ev.tenant_id!)}>
                      {ev.tenant_name || ev.tenant_id}
                    </button>
                  ) : (
                    "—"
                  )}
                </td>
                <td>{ev.note || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {total > limit && (
        <div style={{ display: "flex", gap: "0.5rem", justifyContent: "flex-end", marginTop: "1rem" }}>
          <button
            className="portal-btn"
            type="button"
            disabled={offset === 0}
            onClick={() => setOffset((o) => Math.max(0, o - limit))}
          >
            Previous
          </button>
          <span className="portal-muted" style={{ alignSelf: "center" }}>
            {offset + 1}–{Math.min(offset + limit, total)} of {total}
          </span>
          <button
            className="portal-btn"
            type="button"
            disabled={offset + limit >= total}
            onClick={() => setOffset((o) => o + limit)}
          >
            Next
          </button>
        </div>
      )}
    </div>
  );
}

