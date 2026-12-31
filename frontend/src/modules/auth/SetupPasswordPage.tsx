import { FormEvent, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { Button } from "../../components/common/Button";
import { Field } from "../../components/common/Field";

export function SetupPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!token) {
      setError("Missing setup token. Open the full link from your invitation email.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const res = await fetch("/api/v1/auth/setup-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token, new_password: password }),
      });
      if (!res.ok) {
        let msg = "Could not set password. The link may have expired.";
        try {
          const body = (await res.json()) as { detail?: unknown; title?: unknown };
          if (typeof body.detail === "string" && body.detail.trim()) {
            msg = body.detail;
          } else if (Array.isArray(body.detail) && body.detail.length > 0) {
            const first = body.detail[0] as { msg?: unknown };
            if (typeof first?.msg === "string") msg = first.msg;
          } else if (typeof body.title === "string" && body.title.trim()) {
            msg = body.title;
          }
        } catch {
          // ignore
        }
        throw new Error(msg);
      }
      setDone(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not set password.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: "1.5rem",
        backgroundColor: "var(--bg-canvas)",
      }}
    >
      <div
        className="card-panel"
        style={{
          width: "100%",
          maxWidth: "420px",
          padding: "2.25rem 2rem",
          boxShadow: "var(--shadow-lg)",
        }}
      >
        <div style={{ textAlign: "center", marginBottom: "1.5rem" }}>
          <div
            style={{
              width: 48,
              height: 48,
              borderRadius: 10,
              backgroundColor: "var(--color-primary-bg)",
              color: "var(--color-primary)",
              border: "1px solid var(--color-primary-border)",
              display: "inline-grid",
              placeItems: "center",
              marginBottom: "0.75rem",
            }}
          >
            <ShieldCheck size={26} />
          </div>
          <h1 style={{ margin: 0, fontSize: "1.5rem", fontWeight: 700 }}>Set up your password</h1>
          <p style={{ margin: "0.4rem 0 0", fontSize: "0.875rem", color: "var(--text-muted)" }}>
            Choose a password to activate your APMS account.
          </p>
        </div>

        {done ? (
          <div style={{ textAlign: "center", display: "flex", flexDirection: "column", gap: "1rem" }}>
            <div style={{ color: "#166534", background: "#f0fdf4", border: "1px solid #bbf7d0", padding: "0.75rem", borderRadius: 8, fontSize: "0.875rem" }}>
              Your password has been set. You can now sign in.
            </div>
            <Link to="/login" style={{ color: "var(--color-primary)", fontWeight: 600 }}>
              Go to sign in
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            {error && (
              <div style={{ color: "#991b1b", background: "#fef2f2", border: "1px solid #fecaca", padding: "0.75rem", borderRadius: 8, fontSize: "0.875rem" }}>
                {error}
              </div>
            )}
            <Field label="New password">
              <input
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
            <Field label="Confirm password">
              <input
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
              />
            </Field>
            <Button type="submit" variant="primary" disabled={loading}>
              {loading ? "Saving…" : "Save password"}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}

