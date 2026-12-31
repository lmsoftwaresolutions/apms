import { useCallback, useEffect, useState } from "react";
import { platformApi, PlatformApiError, PlatformMe, SIGNED_OUT_EVENT } from "./api";
import { pathOf, PlatformRoute, routeOf } from "./format";
import { HistoryPage } from "./HistoryPage";
import { SignInPage } from "./SignInPage";
import { TenantDetailPage } from "./TenantDetailPage";
import { TenantsPage } from "./TenantsPage";
import "./platform.css";

export function PlatformApp() {
  const [me, setMe] = useState<PlatformMe | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [route, setRoute] = useState<PlatformRoute>(() => routeOf(window.location.pathname));
  const [notice, setNotice] = useState<string | undefined>(undefined);
  const [setupUrl, setSetupUrl] = useState<string | undefined>(undefined);

  const loadMe = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setMe(await platformApi.me());
    } catch (err) {
      setMe(null);
      if (!(err instanceof PlatformApiError && err.status === 401)) {
        setError(err instanceof Error ? err.message : "Could not open the platform portal.");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "APMS Platform Portal";
    void loadMe();
    const onSignedOut = () => setMe(null);
    const onPopState = () => {
      setNotice(undefined);
      setSetupUrl(undefined);
      setRoute(routeOf(window.location.pathname));
    };
    window.addEventListener(SIGNED_OUT_EVENT, onSignedOut);
    window.addEventListener("popstate", onPopState);
    return () => {
      window.removeEventListener(SIGNED_OUT_EVENT, onSignedOut);
      window.removeEventListener("popstate", onPopState);
    };
  }, [loadMe]);

  const go = (next: PlatformRoute, msg?: string, initialSetupUrl?: string) => {
    const target = pathOf(next);
    if (target !== window.location.pathname) {
      window.history.pushState(null, "", target);
    }
    setNotice(msg);
    setSetupUrl(initialSetupUrl);
    setRoute(next);
    window.scrollTo(0, 0);
  };

  const openTenant = (id: string, msg?: string, initialSetupUrl?: string) =>
    go({ page: "tenant", id }, msg, initialSetupUrl);

  async function signOut() {
    try {
      await platformApi.logout();
      setMe(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign out.");
    }
  }

  if (loading) {
    return <div className="portal-signin">Loading…</div>;
  }

  if (!me) {
    if (!error) {
      return <SignInPage onSignedIn={() => void loadMe()} />;
    }
    return (
      <div className="portal-signin">
        <div className="portal-card" style={{ maxWidth: 420 }}>
          <div className="portal-notice portal-notice-error" style={{ marginBottom: "1rem" }}>
            {error}
          </div>
          <button className="portal-btn portal-btn-primary" type="button" onClick={() => void loadMe()}>
            Try again
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="portal">
      <header className="portal-header">
        <strong>APMS Platform</strong>
        <nav aria-label="Platform portal">
          <button type="button" aria-current={route.page !== "history"} onClick={() => go({ page: "tenants" })}>
            Tenants
          </button>
          <button type="button" aria-current={route.page === "history"} onClick={() => go({ page: "history" })}>
            History
          </button>
        </nav>
        <span className="portal-me">{me.full_name}</span>
        <button className="portal-signout" type="button" onClick={() => void signOut()}>
          Sign out
        </button>
      </header>
      <main className="portal-main">
        {error && (
          <div className="portal-notice portal-notice-error">
            <span>{error}</span>
            <button className="portal-link" type="button" onClick={() => setError("")}>
              Dismiss
            </button>
          </div>
        )}
        {route.page === "tenants" && <TenantsPage onOpenTenant={openTenant} />}
        {route.page === "tenant" && (
          <TenantDetailPage
            key={route.id}
            id={route.id}
            initialNotice={notice}
            initialSetupUrl={setupUrl}
            onBack={() => go({ page: "tenants" })}
          />
        )}
        {route.page === "history" && <HistoryPage onOpenTenant={openTenant} />}
      </main>
    </div>
  );
}

