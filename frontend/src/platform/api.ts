export const SIGNED_OUT_EVENT = "apms-platform-signed-out";

export type PlatformMe = {
  id: string;
  email: string;
  full_name: string;
};

export type PlatformLoginOut = {
  ticket: string;
  dev_code: string | null;
};

export type PlatformTenant = {
  id: string;
  name: string;
  subdomain: string;
  display_name: string;
  logo_url: string | null;
  is_active: boolean;
  is_suspended: boolean;
  suspended_reason: string | null;
  suspended_at: string | null;
  android_face_terminal_enabled: boolean;
  created_at: string;
  owner_name: string | null;
  owner_email: string | null;
};

export type PlatformTenantPage = {
  items: PlatformTenant[];
  total: number;
};

export type TenantSetup = {
  branches: number;
  departments: number;
  designations: number;
  users: number;
  employees: number;
  devices: number;
  shift_templates: number;
  policies: number;
};

export type PlatformEvent = {
  id: number;
  at: string;
  admin_name: string;
  action: string;
  tenant_id: string | null;
  tenant_name: string | null;
  note: string | null;
};

export type PlatformEventPage = {
  items: PlatformEvent[];
  total: number;
};

export type PlatformBranch = {
  id: string;
  name: string;
  code: string;
};

export type DeviceProvider = "ETIME_OFFICE" | "EDGE" | "ANDROID_FACE_TERMINAL" | "BIOMETRIC";

export type PlatformDevice = {
  id: string;
  tenant_id: string;
  branch_id: string | null;
  branch_name: string | null;
  device_identifier: string;
  display_name: string;
  provider: string;
  config_json: Record<string, unknown>;
  has_credentials: boolean;
  is_active: boolean;
  last_sync_at: string | null;
  last_sync_status: string | null;
  last_seen_at: string | null;
  created_at: string;
  updated_at: string;
};

export type PlatformTenantDetail = {
  tenant: PlatformTenant;
  setup: TenantSetup;
  branches: PlatformBranch[];
  devices: PlatformDevice[];
  history: PlatformEvent[];
};

export type PlatformTenantCreateIn = {
  name: string;
  subdomain: string;
  display_name?: string;
  owner_name: string;
  owner_email: string;
  branch_name?: string;
  branch_code?: string;
  android_face_terminal_enabled?: boolean;
};

export type PlatformTenantCreateOut = {
  id: string;
  subdomain: string;
  invite_sent: boolean;
  setup_url?: string | null;
};

export type PlatformResendInviteOut = {
  invite_sent: boolean;
  setup_url?: string | null;
};

export type PlatformDeviceCreateIn = {
  branch_id?: string | null;
  device_identifier: string;
  display_name: string;
  provider: DeviceProvider;
  config_json?: Record<string, unknown>;
  credentials?: Record<string, string>;
};

export type PlatformDeviceUpdateIn = {
  branch_id?: string | null;
  display_name?: string;
  config_json?: Record<string, unknown>;
  credentials?: Record<string, string>;
  clear_credentials?: boolean;
  is_active?: boolean;
};

export class PlatformApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "PlatformApiError";
    this.status = status;
  }
}

function extractErrorMessage(body: unknown, fallback: string): string {
  if (!body || typeof body !== "object") return fallback;
  const record = body as { detail?: unknown; title?: unknown };
  if (typeof record.detail === "string" && record.detail.trim()) {
    return record.detail;
  }
  if (Array.isArray(record.detail) && record.detail.length > 0) {
    const messages = record.detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object") {
          const err = item as { loc?: unknown[]; msg?: unknown };
          const field = Array.isArray(err.loc)
            ? String(err.loc[err.loc.length - 1] ?? "")
            : "";
          const msg = typeof err.msg === "string" ? err.msg : "";
          return field && msg ? `${field}: ${msg}` : msg;
        }
        return "";
      })
      .filter(Boolean);
    if (messages.length > 0) return messages.join(" · ");
  }
  if (typeof record.title === "string" && record.title.trim()) {
    return record.title;
  }
  return fallback;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("X-Portal", "1");
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`/api/v1/platform${path}`, {
    ...init,
    headers,
    credentials: "include",
  });

  if (res.status === 401 && path !== "/login" && path !== "/login/verify") {
    window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  }

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body: unknown = await res.json();
      message = extractErrorMessage(body, message);
    } catch {
      // ignore json parse errors
    }
    throw new PlatformApiError(res.status, message);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const platformApi = {
  login: (email: string, password: string) =>
    request<PlatformLoginOut>("/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  verifyLogin: (ticket: string, code: string) =>
    request<void>("/login/verify", {
      method: "POST",
      body: JSON.stringify({ ticket, code }),
    }),
  logout: () => request<void>("/logout", { method: "POST" }),
  me: () => request<PlatformMe>("/me"),
  listTenants: (params: { search?: string; status?: string; limit?: number; offset?: number } = {}) => {
    const qs = new URLSearchParams();
    if (params.search) qs.set("search", params.search);
    if (params.status) qs.set("status", params.status);
    if (params.limit != null) qs.set("limit", String(params.limit));
    if (params.offset != null) qs.set("offset", String(params.offset));
    const q = qs.toString();
    return request<PlatformTenantPage>(`/tenants${q ? `?${q}` : ""}`);
  },
  createTenant: (payload: PlatformTenantCreateIn) =>
    request<PlatformTenantCreateOut>("/tenants", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getTenant: (id: string) => request<PlatformTenantDetail>(`/tenants/${id}`),
  updateTenant: (
    id: string,
    payload: {
      display_name?: string;
      logo_url?: string | null;
      android_face_terminal_enabled?: boolean;
      note?: string;
    },
  ) =>
    request<void>(`/tenants/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  suspendTenant: (id: string, reason: string) =>
    request<void>(`/tenants/${id}/suspend`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  resumeTenant: (id: string) => request<void>(`/tenants/${id}/resume`, { method: "POST" }),
  resendInvite: (id: string) =>
    request<PlatformResendInviteOut>(`/tenants/${id}/resend-invite`, { method: "POST" }),
  createDevice: (tenantId: string, payload: PlatformDeviceCreateIn) =>
    request<PlatformDevice>(`/tenants/${tenantId}/devices`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateDevice: (tenantId: string, deviceId: string, payload: PlatformDeviceUpdateIn) =>
    request<PlatformDevice>(`/tenants/${tenantId}/devices/${deviceId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  deleteDevice: (tenantId: string, deviceId: string) =>
    request<void>(`/tenants/${tenantId}/devices/${deviceId}`, { method: "DELETE" }),
  getHistory: (params: { limit?: number; offset?: number } = {}) => {
    const qs = new URLSearchParams();
    if (params.limit != null) qs.set("limit", String(params.limit));
    if (params.offset != null) qs.set("offset", String(params.offset));
    const q = qs.toString();
    return request<PlatformEventPage>(`/history${q ? `?${q}` : ""}`);
  },
};

