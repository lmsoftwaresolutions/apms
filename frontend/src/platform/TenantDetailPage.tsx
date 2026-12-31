import { FormEvent, useCallback, useEffect, useState } from "react";
import {
  DeviceProvider,
  platformApi,
  PlatformBranch,
  PlatformDevice,
  PlatformTenantDetail,
} from "./api";
import { actionLabel, formatDateTime, providerLabel, tenantStatusLabel } from "./format";

export function TenantDetailPage({
  id,
  initialNotice,
  initialSetupUrl,
  onBack,
}: {
  id: string;
  initialNotice?: string;
  initialSetupUrl?: string;
  onBack: () => void;
}) {
  const [detail, setDetail] = useState<PlatformTenantDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(initialNotice || "");
  const [setupUrl, setSetupUrl] = useState(initialSetupUrl || "");
  const [busy, setBusy] = useState(false);
  const [suspendReason, setSuspendReason] = useState("");
  const [showDeviceModal, setShowDeviceModal] = useState(false);
  const [editingDevice, setEditingDevice] = useState<PlatformDevice | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setDetail(await platformApi.getTenant(id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load tenant.");
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  async function toggleFaceTerminal() {
    if (!detail) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const next = !detail.tenant.android_face_terminal_enabled;
      await platformApi.updateTenant(id, {
        android_face_terminal_enabled: next,
        note: `Android Face Terminal ${next ? "enabled" : "disabled"}`,
      });
      setNotice(`Android Face Terminal ${next ? "enabled" : "disabled"}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update feature flag.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSuspend(event: FormEvent) {
    event.preventDefault();
    if (!suspendReason.trim()) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await platformApi.suspendTenant(id, suspendReason.trim());
      setSuspendReason("");
      setNotice("Tenant suspended. All active sessions have been invalidated.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not suspend tenant.");
    } finally {
      setBusy(false);
    }
  }

  async function handleResume() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await platformApi.resumeTenant(id);
      setNotice("Tenant resumed.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resume tenant.");
    } finally {
      setBusy(false);
    }
  }

  async function handleResendInvite() {
    setBusy(true);
    setError("");
    setNotice("");
    setSetupUrl("");
    try {
      const res = await platformApi.resendInvite(id);
      if (res.invite_sent) {
        setNotice("Password setup link emailed to the tenant owner.");
      } else if (res.setup_url) {
        setSetupUrl(res.setup_url);
        setNotice("SMTP is not configured. Share this one-time password setup link with the owner:");
      } else {
        setNotice("Could not send the email (check SMTP settings).");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate setup link.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteDevice(device: PlatformDevice) {
    if (!window.confirm(`Delete device "${device.display_name}"?`)) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await platformApi.deleteDevice(id, device.id);
      setNotice(`Deleted device "${device.display_name}".`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete device.");
    } finally {
      setBusy(false);
    }
  }

  if (loading && !detail) {
    return <p className="portal-muted">Loading tenant…</p>;
  }
  if (!detail) {
    return (
      <div className="portal-card">
        <div className="portal-notice portal-notice-error">{error || "Tenant not found."}</div>
        <button className="portal-btn" type="button" onClick={onBack} style={{ marginTop: "1rem" }}>
          Back to tenants
        </button>
      </div>
    );
  }

  const { tenant, setup, branches, devices, history } = detail;

  return (
    <>
      <div>
        <button className="portal-btn" type="button" onClick={onBack}>
          ← Back to tenants
        </button>
      </div>

      {notice && (
        <div className="portal-notice portal-notice-ok" style={{ flexDirection: "column", alignItems: "stretch" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}>
            <span>{notice}</span>
            <button className="portal-link" type="button" onClick={() => { setNotice(""); setSetupUrl(""); }}>
              Dismiss
            </button>
          </div>
          {setupUrl && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", alignItems: "center", marginTop: "0.4rem" }}>
              <input
                className="portal-input"
                readOnly
                value={setupUrl}
                style={{ flex: 1, minWidth: 260, fontFamily: "monospace", fontSize: "0.8rem" }}
                onFocus={(e) => e.currentTarget.select()}
              />
              <button
                className="portal-btn"
                type="button"
                onClick={() => void navigator.clipboard?.writeText(setupUrl)}
              >
                Copy link
              </button>
              <a className="portal-btn portal-btn-primary" href={setupUrl} target="_blank" rel="noreferrer">
                Open link
              </a>
            </div>
          )}
        </div>
      )}
      {error && (
        <div className="portal-notice portal-notice-error">
          <span>{error}</span>
          <button className="portal-link" type="button" onClick={() => setError("")}>
            Dismiss
          </button>
        </div>
      )}

      <div className="portal-card">
        <div className="portal-toolbar" style={{ marginBottom: "1rem" }}>
          <div>
            <h2 style={{ margin: 0 }}>{tenant.display_name}</h2>
            <div className="portal-muted">
              <code>{tenant.subdomain}</code> · Created {formatDateTime(tenant.created_at)}
              {tenant.owner_email ? ` · Owner: ${tenant.owner_name || ""} (${tenant.owner_email})` : ""}
            </div>
          </div>
          <span
            className={`portal-badge ${
              tenant.is_suspended
                ? "portal-badge-suspended"
                : tenant.is_active
                  ? "portal-badge-active"
                  : "portal-badge-inactive"
            }`}
          >
            {tenantStatusLabel(tenant)}
          </span>
        </div>

        <div className="portal-stats">
          <div className="portal-stat">
            <span>Branches</span>
            <strong>{setup.branches}</strong>
          </div>
          <div className="portal-stat">
            <span>Departments</span>
            <strong>{setup.departments}</strong>
          </div>
          <div className="portal-stat">
            <span>Designations</span>
            <strong>{setup.designations}</strong>
          </div>
          <div className="portal-stat">
            <span>Users</span>
            <strong>{setup.users}</strong>
          </div>
          <div className="portal-stat">
            <span>Employees</span>
            <strong>{setup.employees}</strong>
          </div>
          <div className="portal-stat">
            <span>Active devices</span>
            <strong>{setup.devices}</strong>
          </div>
          <div className="portal-stat">
            <span>Shifts</span>
            <strong>{setup.shift_templates}</strong>
          </div>
          <div className="portal-stat">
            <span>Policies</span>
            <strong>{setup.policies}</strong>
          </div>
        </div>
      </div>

      <div className="portal-card">
        <div className="portal-toolbar" style={{ marginBottom: "0.75rem" }}>
          <div>
            <h3 style={{ margin: 0 }}>Devices & integrations</h3>
            <div className="portal-muted">
              Register eTimeOffice, Edge agents, or biometric terminals. Credentials are stored encrypted and never shown again.
            </div>
          </div>
          <button
            className="portal-btn portal-btn-primary"
            type="button"
            onClick={() => {
              setEditingDevice(null);
              setShowDeviceModal(true);
            }}
          >
            Add device
          </button>
        </div>

        {devices.length === 0 ? (
          <p className="portal-muted">No devices registered for this tenant.</p>
        ) : (
          <table className="portal-table">
            <thead>
              <tr>
                <th>Device</th>
                <th>Provider</th>
                <th>Branch</th>
                <th>Credentials</th>
                <th>Status</th>
                <th>Last seen</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {devices.map((d) => (
                <tr key={d.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{d.display_name}</div>
                    <div className="portal-muted">
                      <code>{d.device_identifier}</code>
                    </div>
                  </td>
                  <td>{providerLabel(d.provider)}</td>
                  <td>{d.branch_name || "All / Unassigned"}</td>
                  <td>{d.has_credentials ? "Configured" : "None"}</td>
                  <td>
                    <span className={`portal-badge ${d.is_active ? "portal-badge-active" : "portal-badge-inactive"}`}>
                      {d.is_active ? "Active" : "Inactive"}
                    </span>
                  </td>
                  <td>{formatDateTime(d.last_seen_at || d.last_sync_at)}</td>
                  <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                    <button
                      className="portal-link"
                      type="button"
                      onClick={() => {
                        setEditingDevice(d);
                        setShowDeviceModal(true);
                      }}
                      style={{ marginRight: "0.75rem" }}
                    >
                      Edit
                    </button>
                    <button
                      className="portal-link"
                      type="button"
                      style={{ color: "#b91c1c" }}
                      disabled={busy}
                      onClick={() => void handleDeleteDevice(d)}
                    >
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="portal-card">
        <h3 style={{ margin: "0 0 0.75rem" }}>Features & access control</h3>
        <div className="portal-toolbar" style={{ marginBottom: "1rem" }}>
          <div>
            <strong>Owner password setup link</strong>
            <div className="portal-muted">
              Generate a new one-time password setup link for {tenant.owner_email || "the owner"}.
            </div>
          </div>
          <button className="portal-btn" type="button" disabled={busy} onClick={() => void handleResendInvite()}>
            Send / copy setup link
          </button>
        </div>

        <hr style={{ border: 0, borderTop: "1px solid var(--border-subtle, #e5e7eb)", margin: "1rem 0" }} />

        <div className="portal-toolbar" style={{ marginBottom: "1rem" }}>
          <div>
            <strong>Android Face Terminal</strong>
            <div className="portal-muted">Allow this tenant to use Android face terminal check-ins.</div>
          </div>
          <button className="portal-btn" type="button" disabled={busy} onClick={() => void toggleFaceTerminal()}>
            {tenant.android_face_terminal_enabled ? "Disable" : "Enable"}
          </button>
        </div>

        <hr style={{ border: 0, borderTop: "1px solid var(--border-subtle, #e5e7eb)", margin: "1rem 0" }} />

        {tenant.is_suspended ? (
          <div className="portal-toolbar">
            <div>
              <strong>Tenant is suspended</strong>
              <div className="portal-muted">
                {tenant.suspended_reason ? `Reason: ${tenant.suspended_reason}` : ""}
                {tenant.suspended_at ? ` · Since ${formatDateTime(tenant.suspended_at)}` : ""}
              </div>
            </div>
            <button className="portal-btn portal-btn-primary" type="button" disabled={busy} onClick={() => void handleResume()}>
              Resume tenant
            </button>
          </div>
        ) : (
          <form onSubmit={handleSuspend} style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", alignItems: "center" }}>
            <input
              className="portal-input"
              style={{ flex: 1, minWidth: 240 }}
              required
              minLength={3}
              placeholder="Reason for suspending this tenant…"
              value={suspendReason}
              onChange={(e) => setSuspendReason(e.target.value)}
            />
            <button className="portal-btn portal-btn-danger" type="submit" disabled={busy}>
              Suspend tenant
            </button>
          </form>
        )}
      </div>

      <div className="portal-card">
        <h3 style={{ margin: "0 0 0.75rem" }}>Recent history</h3>
        {history.length === 0 ? (
          <p className="portal-muted">No events recorded for this tenant.</p>
        ) : (
          <table className="portal-table">
            <thead>
              <tr>
                <th>When</th>
                <th>Admin</th>
                <th>Action</th>
                <th>Note</th>
              </tr>
            </thead>
            <tbody>
              {history.map((ev) => (
                <tr key={ev.id}>
                  <td>{formatDateTime(ev.at)}</td>
                  <td>{ev.admin_name}</td>
                  <td>{actionLabel(ev.action)}</td>
                  <td>{ev.note || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showDeviceModal && (
        <DeviceModal
          tenantId={id}
          branches={branches}
          device={editingDevice}
          onClose={() => setShowDeviceModal(false)}
          onSaved={(msg) => {
            setShowDeviceModal(false);
            setNotice(msg);
            void load();
          }}
        />
      )}
    </>
  );
}

function DeviceModal({
  tenantId,
  branches,
  device,
  onClose,
  onSaved,
}: {
  tenantId: string;
  branches: PlatformBranch[];
  device: PlatformDevice | null;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const isEdit = device !== null;
  const [provider, setProvider] = useState<DeviceProvider>(
    (device?.provider as DeviceProvider) || "ETIME_OFFICE",
  );
  const [displayName, setDisplayName] = useState(device?.display_name || "");
  const [deviceIdentifier, setDeviceIdentifier] = useState(device?.device_identifier || "");
  const [branchId, setBranchId] = useState(device?.branch_id || "");
  const [isActive, setIsActive] = useState(device?.is_active ?? true);

  const initialConfig = (device?.config_json || {}) as Record<string, string>;
  const [corporateId, setCorporateId] = useState(initialConfig.corporate_id || "");
  const [username, setUsername] = useState(initialConfig.username || "");
  const [endpointUrl, setEndpointUrl] = useState(initialConfig.endpoint_url || "");
  const [serialNumber, setSerialNumber] = useState(initialConfig.serial_number || "");

  const [apiKey, setApiKey] = useState("");
  const [secretPassword, setSecretPassword] = useState("");
  const [clearCredentials, setClearCredentials] = useState(false);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError("");
    const config_json: Record<string, string> = {};
    if (corporateId.trim()) config_json.corporate_id = corporateId.trim();
    if (username.trim()) config_json.username = username.trim();
    if (endpointUrl.trim()) config_json.endpoint_url = endpointUrl.trim();
    if (serialNumber.trim()) config_json.serial_number = serialNumber.trim();

    const credentials: Record<string, string> = {};
    if (apiKey.trim()) credentials.api_key = apiKey.trim();
    if (secretPassword.trim()) credentials.password = secretPassword.trim();
    const hasNewCreds = Object.keys(credentials).length > 0;

    try {
      if (isEdit) {
        await platformApi.updateDevice(tenantId, device.id, {
          branch_id: branchId || null,
          display_name: displayName.trim(),
          config_json,
          credentials: hasNewCreds ? credentials : undefined,
          clear_credentials: clearCredentials,
          is_active: isActive,
        });
        onSaved(`Updated device "${displayName.trim()}".`);
      } else {
        await platformApi.createDevice(tenantId, {
          branch_id: branchId || null,
          device_identifier: deviceIdentifier.trim(),
          display_name: displayName.trim(),
          provider,
          config_json,
          credentials: hasNewCreds ? credentials : undefined,
        });
        onSaved(`Added device "${displayName.trim()}".`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save device.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="portal-modal-backdrop" role="dialog" aria-modal="true" aria-label={isEdit ? "Edit device" : "Add device"}>
      <div className="portal-modal">
        <div className="portal-toolbar">
          <h3 style={{ margin: 0 }}>{isEdit ? "Edit device" : "Add device"}</h3>
          <button className="portal-btn" type="button" onClick={onClose}>
            Close
          </button>
        </div>

        {error && <div className="portal-notice portal-notice-error">{error}</div>}

        <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
          <div className="portal-grid">
            <label className="portal-field">
              <span>Provider</span>
              <select
                className="portal-select"
                value={provider}
                disabled={isEdit}
                onChange={(e) => setProvider(e.target.value as DeviceProvider)}
              >
                <option value="ETIME_OFFICE">eTimeOffice</option>
                <option value="EDGE">Edge Agent</option>
                <option value="ANDROID_FACE_TERMINAL">Android Face Terminal</option>
                <option value="BIOMETRIC">Biometric</option>
              </select>
            </label>
            <label className="portal-field">
              <span>Branch</span>
              <select className="portal-select" value={branchId} onChange={(e) => setBranchId(e.target.value)}>
                <option value="">All / Unassigned</option>
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.code})
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="portal-grid">
            <label className="portal-field">
              <span>Display name</span>
              <input
                className="portal-input"
                required
                placeholder="e.g. Main Gate eTime"
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
              />
            </label>
            <label className="portal-field">
              <span>Device identifier</span>
              <input
                className="portal-input"
                required
                disabled={isEdit}
                placeholder="e.g. ETIME-CORP-01"
                value={deviceIdentifier}
                onChange={(e) => setDeviceIdentifier(e.target.value)}
              />
            </label>
          </div>

          {provider === "ETIME_OFFICE" && (
            <div className="portal-grid">
              <label className="portal-field">
                <span>Corporate ID</span>
                <input
                  className="portal-input"
                  value={corporateId}
                  onChange={(e) => setCorporateId(e.target.value)}
                />
              </label>
              <label className="portal-field">
                <span>Username</span>
                <input className="portal-input" value={username} onChange={(e) => setUsername(e.target.value)} />
              </label>
            </div>
          )}

          <div className="portal-grid">
            <label className="portal-field">
              <span>Serial number (optional)</span>
              <input
                className="portal-input"
                value={serialNumber}
                onChange={(e) => setSerialNumber(e.target.value)}
              />
            </label>
            <label className="portal-field">
              <span>Endpoint URL (optional)</span>
              <input
                className="portal-input"
                placeholder="https://api.etimeoffice.com/..."
                value={endpointUrl}
                onChange={(e) => setEndpointUrl(e.target.value)}
              />
            </label>
          </div>

          <div className="portal-grid">
            <label className="portal-field">
              <span>{isEdit ? "New API key / token (optional)" : "API key / token (optional)"}</span>
              <input
                className="portal-input"
                type="password"
                autoComplete="new-password"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
              />
            </label>
            <label className="portal-field">
              <span>{isEdit ? "New password (optional)" : "Password (optional)"}</span>
              <input
                className="portal-input"
                type="password"
                autoComplete="new-password"
                value={secretPassword}
                onChange={(e) => setSecretPassword(e.target.value)}
              />
            </label>
          </div>

          {isEdit && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "1rem", fontSize: "0.875rem" }}>
              <label style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
                Active
              </label>
              {device.has_credentials && (
                <label style={{ display: "flex", alignItems: "center", gap: "0.4rem" }}>
                  <input
                    type="checkbox"
                    checked={clearCredentials}
                    onChange={(e) => setClearCredentials(e.target.checked)}
                  />
                  Clear saved credentials
                </label>
              )}
            </div>
          )}

          <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
            <button className="portal-btn" type="button" onClick={onClose}>
              Cancel
            </button>
            <button className="portal-btn portal-btn-primary" type="submit" disabled={saving}>
              {saving ? "Saving…" : isEdit ? "Save changes" : "Add device"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

