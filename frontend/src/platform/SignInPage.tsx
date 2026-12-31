import { FormEvent, useState } from "react";
import { platformApi } from "./api";

export function SignInPage({ onSignedIn }: { onSignedIn: () => void }) {
  const [step, setStep] = useState<"credentials" | "code">("credentials");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [ticket, setTicket] = useState("");
  const [code, setCode] = useState("");
  const [devCodeNote, setDevCodeNote] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function handleCredentials(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      const res = await platformApi.login(email, password);
      setTicket(res.ticket);
      if (res.dev_code) {
        setCode(res.dev_code);
        setDevCodeNote(true);
      } else {
        setCode("");
        setDevCodeNote(false);
      }
      setStep("code");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in.");
    } finally {
      setLoading(false);
    }
  }

  async function handleVerify(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      await platformApi.verifyLogin(ticket, code);
      onSignedIn();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid code.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="portal-signin">
      <div className="portal-card" style={{ width: "100%", maxWidth: 400, padding: "2rem" }}>
        <h1 style={{ margin: "0 0 0.25rem", fontSize: "1.4rem" }}>APMS Platform</h1>
        <p className="portal-muted" style={{ margin: "0 0 1.25rem" }}>
          Internal admin sign-in. Tenant accounts do not work here.
        </p>

        {error && (
          <div className="portal-notice portal-notice-error" style={{ marginBottom: "1rem" }}>
            {error}
          </div>
        )}

        {step === "credentials" ? (
          <form onSubmit={handleCredentials} style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
            <label className="portal-field">
              <span>Email</span>
              <input
                className="portal-input"
                type="email"
                required
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
            <label className="portal-field">
              <span>Password</span>
              <input
                className="portal-input"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <button className="portal-btn portal-btn-primary" type="submit" disabled={loading}>
              {loading ? "Checking…" : "Send sign-in code"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleVerify} style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
            <p className="portal-muted" style={{ margin: 0 }}>
              {devCodeNote
                ? "Development mode (no SMTP): code pre-filled below."
                : `Enter the 6-digit code sent to ${email}.`}
            </p>
            <label className="portal-field">
              <span>6-digit code</span>
              <input
                className="portal-input"
                type="text"
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button className="portal-btn portal-btn-primary" type="submit" disabled={loading} style={{ flex: 1 }}>
                {loading ? "Verifying…" : "Sign in"}
              </button>
              <button
                className="portal-btn"
                type="button"
                onClick={() => {
                  setStep("credentials");
                  setCode("");
                  setError("");
                }}
              >
                Back
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

