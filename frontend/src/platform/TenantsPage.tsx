import { FormEvent, useCallback, useEffect, useState } from "react";
import { platformApi, PlatformTenant } from "./api";
import { formatDateTime, tenantStatusLabel } from "./format";

export function TenantsPage({
  onOpenTenant,
}: {
  onOpenTenant: (id: string, message?: string, setupUrl?: string) => void;
}) {
  const [items, setItems] = useState<PlatformTenant[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showAdd, setShowAdd] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const page = await platformApi.listTenants({
        search: search.trim() || undefined,
        status: status || undefined,
        limit: 50,
        offset: 0,
      });
      setItems(page.items);
      setTotal(page.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load tenants.");
    } finally {
      setLoading(false);
    }
  }, [search, status]);

  useEffect(() => {
    void load();
  }, [load]);

  function badgeClass(t: PlatformTenant): string {
    if (t.is_suspended) return "portal-badge portal-badge-suspended";
    if (!t.is_active) return "portal-badge portal-badge-inactive";
    return "portal-badge portal-badge-active";
  }

  return (
    <div className="portal-card">
      <div className="portal-toolbar" style={{ marginBottom: "1rem" }}>
        <div className="portal-filters">
          <input
            className="portal-input"
            type="search"
            placeholder="Search name, subdomain, or owner email"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ minWidth: 260 }}
          />
          <select
            className="portal-select"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            aria-label="Filter by status"
          >
            <option value="">All statuses</option>
            <option value="ACTIVE">Active</option>
            <option value="SUSPENDED">Suspended</option>
            <option value="INACTIVE">Inactive</option>
          </select>
        </div>
        <button className="portal-btn portal-btn-primary" type="button" onClick={() => setShowAdd(true)}>
          Add tenant
        </button>
      </div>

      {error && (
        <div className="portal-notice portal-notice-error" style={{ marginBottom: "1rem" }}>
          {error}
        </div>
      )}

      {loading ? (
        <p className="portal-muted">Loading tenants…</p>
      ) : items.length === 0 ? (
        <p className="portal-muted">No tenants found.</p>
      ) : (
        <>
          <table className="portal-table">
            <thead>
              <tr>
                <th>Tenant</th>
                <th>Subdomain</th>
                <th>Owner</th>
                <th>Status</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {items.map((t) => (
                <tr key={t.id}>
                  <td>
                    <button className="portal-link" type="button" onClick={() => onOpenTenant(t.id)}>
                      {t.display_name}
                    </button>
                    {t.display_name !== t.name && <div className="portal-muted">{t.name}</div>}
                  </td>
                  <td>
                    <code>{t.subdomain}</code>
                  </td>
                  <td>
                    <div>{t.owner_name || "—"}</div>
                    <div className="portal-muted">{t.owner_email || ""}</div>
                  </td>
                  <td>
                    <span className={badgeClass(t)}>{tenantStatusLabel(t)}</span>
                  </td>
                  <td>{formatDateTime(t.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="portal-muted" style={{ marginTop: "0.75rem" }}>
            Showing {items.length} of {total} tenant{total === 1 ? "" : "s"}.
          </p>
        </>
      )}

      {showAdd && (
        <AddTenantModal
          onClose={() => setShowAdd(false)}
          onCreated={(id, inviteSent, setupUrl) => {
            setShowAdd(false);
            onOpenTenant(
              id,
              inviteSent
                ? "Tenant created and password setup link emailed to the owner."
                : setupUrl
                  ? "Tenant created (SMTP not configured). Use the password setup link below."
                  : "Tenant created, but the invite email could not be sent (check SMTP settings).",
              setupUrl || undefined,
            );
          }}
        />
      )}
    </div>
  );
}

function AddTenantModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (id: string, inviteSent: boolean, setupUrl?: string | null) => void;
}) {
  const [name, setName] = useState("");
  const [subdomain, setSubdomain] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [branchName, setBranchName] = useState("Main Office");
  const [branchCode, setBranchCode] = useState("MAIN");
  const [faceEnabled, setFaceEnabled] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const res = await platformApi.createTenant({
        name,
        subdomain: subdomain.trim().toLowerCase(),
        display_name: displayName.trim() || undefined,
        owner_name: ownerName,
        owner_email: ownerEmail,
        branch_name: branchName,
        branch_code: branchCode,
        android_face_terminal_enabled: faceEnabled,
      });
      onCreated(res.id, res.invite_sent, res.setup_url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create tenant.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="portal-modal-backdrop" role="dialog" aria-modal="true" aria-label="Add tenant">
      <div className="portal-modal">
        <div className="portal-toolbar">
          <h3 style={{ margin: 0 }}>Add tenant</h3>
          <button className="portal-btn" type="button" onClick={onClose}>
            Close
          </button>
        </div>

        {error && <div className="portal-notice portal-notice-error">{error}</div>}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <div className="portal-grid">
            <label className="portal-field">
              <span>Company name</span>
              <input className="portal-input" required value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label className="portal-field">
              <span>Subdomain (company code)</span>
              <input
                className="portal-input"
                required
                pattern="([a-z0-9][a-z0-9-]*[a-z0-9]|[a-z0-9]{2})"
                placeholder="e.g. palve-hospital"
                value={subdomain}
                onChange={(e) =>
                  setSubdomain(
                    e.target.value
                      .toLowerCase()
                      .replace(/\s+/g, "-")
                      .replace(/[^a-z0-9-]/g, ""),
                  )
                }
              />
              <span className="portal-muted" style={{ fontSize: "0.75rem" }}>
                Lowercase letters, numbers, and hyphens only (no spaces).
              </span>
            </label>
          </div>
          <label className="portal-field">
            <span>Display name (optional)</span>
            <input className="portal-input" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
          </label>
          <div className="portal-grid">
            <label className="portal-field">
              <span>Owner full name</span>
              <input
                className="portal-input"
                required
                value={ownerName}
                onChange={(e) => setOwnerName(e.target.value)}
              />
            </label>
            <label className="portal-field">
              <span>Owner email</span>
              <input
                className="portal-input"
                type="email"
                required
                value={ownerEmail}
                onChange={(e) => setOwnerEmail(e.target.value)}
              />
            </label>
          </div>
          <div className="portal-grid">
            <label className="portal-field">
              <span>Initial branch name</span>
              <input
                className="portal-input"
                required
                value={branchName}
                onChange={(e) => setBranchName(e.target.value)}
              />
            </label>
            <label className="portal-field">
              <span>Initial branch code</span>
              <input
                className="portal-input"
                required
                value={branchCode}
                onChange={(e) => setBranchCode(e.target.value.toUpperCase())}
              />
            </label>
          </div>
          <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.875rem" }}>
            <input type="checkbox" checked={faceEnabled} onChange={(e) => setFaceEnabled(e.target.checked)} />
            Enable Android Face Terminal
          </label>
          <p className="portal-muted" style={{ margin: 0 }}>
            An email with a one-time password setup link will be sent to the owner.
          </p>
          <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
            <button className="portal-btn" type="button" onClick={onClose}>
              Cancel
            </button>
            <button className="portal-btn portal-btn-primary" type="submit" disabled={saving}>
              {saving ? "Creating…" : "Create tenant"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

