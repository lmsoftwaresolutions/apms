export type PlatformRoute =
  | { page: "tenants" }
  | { page: "tenant"; id: string }
  | { page: "history" };

export function routeOf(pathname: string): PlatformRoute {
  const clean = pathname.replace(/\/+$/, "") || "/platform";
  if (clean === "/platform/history") {
    return { page: "history" };
  }
  const match = clean.match(/^\/platform\/tenants\/([0-9a-f-]{36})$/i);
  if (match) {
    return { page: "tenant", id: match[1] };
  }
  return { page: "tenants" };
}

export function pathOf(route: PlatformRoute): string {
  if (route.page === "history") return "/platform/history";
  if (route.page === "tenant") return `/platform/tenants/${route.id}`;
  return "/platform";
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function tenantStatusLabel(tenant: { is_active: boolean; is_suspended: boolean }): string {
  if (tenant.is_suspended) return "Suspended";
  if (!tenant.is_active) return "Inactive";
  return "Active";
}

export function providerLabel(provider: string): string {
  switch (provider.toUpperCase()) {
    case "ETIME_OFFICE":
      return "eTimeOffice";
    case "EDGE":
      return "Edge Agent";
    case "ANDROID_FACE_TERMINAL":
      return "Android Face Terminal";
    case "BIOMETRIC":
      return "Biometric";
    default:
      return provider;
  }
}

export function actionLabel(action: string): string {
  switch (action) {
    case "TENANT_ADDED":
      return "Added tenant";
    case "TENANT_UPDATED":
      return "Updated tenant";
    case "TENANT_SUSPENDED":
      return "Suspended tenant";
    case "TENANT_RESUMED":
      return "Resumed tenant";
    case "INVITE_SENT":
      return "Sent setup link";
    case "DEVICE_ADDED":
      return "Added device";
    case "DEVICE_UPDATED":
      return "Updated device";
    case "DEVICE_DELETED":
      return "Deleted device";
    default:
      return action;
  }
}

