import { FormEvent, useState } from "react";
import { Outlet } from "react-router-dom";
import { KeyRound } from "lucide-react";
import { api } from "../../api";
import { useAuth } from "../../context/AuthContext";
import { Button } from "../common/Button";
import { Field } from "../common/Field";
import { Modal } from "../common/Modal";
import { Sidebar } from "./Sidebar";
import { TopBar } from "./TopBar";

export function AppShell() {
  const { me, refreshMe } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [pwSaving, setPwSaving] = useState(false);
  const [pwError, setPwError] = useState("");

  async function handleForcePasswordChange(e: FormEvent) {
    e.preventDefault();
    if (newPassword.length < 8) {
      setPwError("New password must be at least 8 characters.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwError("Passwords do not match.");
      return;
    }
    setPwSaving(true);
    setPwError("");
    try {
      await api.changePassword(currentPassword, newPassword);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      await refreshMe();
    } catch (err) {
      setPwError(err instanceof Error ? err.message : "Failed to update password");
    } finally {
      setPwSaving(false);
    }
  }
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem("apms.sidebar_collapsed") === "true";
    } catch {
      return false;
    }
  });

  const [mobileOpen, setMobileOpen] = useState(false);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("apms.sidebar_collapsed", String(next));
      } catch {
        /* ignore */
      }
      return next;
    });
  };

  const toggleMobile = () => setMobileOpen((prev) => !prev);
  const closeMobile = () => setMobileOpen(false);

  return (
    <div className="app-shell">
      {/* Mobile Backdrop Overlay */}
      {mobileOpen && (
        <div
          className="app-sidebar-backdrop"
          onClick={closeMobile}
          aria-hidden="true"
        />
      )}

      <Sidebar
        collapsed={collapsed}
        onToggleCollapse={toggleCollapsed}
        mobileOpen={mobileOpen}
        onCloseMobile={closeMobile}
      />
      <div className="app-main">
        <TopBar onOpenMobileSidebar={toggleMobile} />
        <main className="app-content">
          <Outlet />
        </main>
      </div>

      {me?.must_change_password ? (
        <Modal
          isOpen
          onClose={() => {}}
          title={
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem" }}>
              <KeyRound size={18} />
              Set Your New Password
            </span>
          }
          size="sm"
        >
          <form onSubmit={handleForcePasswordChange} style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
            <p style={{ margin: 0, fontSize: "0.875rem", color: "var(--text-secondary)" }}>
              Your administrator issued a temporary password. Please set a personal password before continuing.
            </p>
            {pwError ? (
              <div className="alert alert-error" style={{ margin: 0 }}>
                {pwError}
              </div>
            ) : null}
            <Field label="Current Temporary Password" required>
              <input
                type="password"
                className="input"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                required
              />
            </Field>
            <Field label="New Password" required help="Minimum 8 characters">
              <input
                type="password"
                className="input"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                minLength={8}
                required
              />
            </Field>
            <Field label="Confirm New Password" required>
              <input
                type="password"
                className="input"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                minLength={8}
                required
              />
            </Field>
            <Button type="submit" variant="primary" loading={pwSaving}>
              Update Password
            </Button>
          </form>
        </Modal>
      ) : null}
    </div>
  );
}
