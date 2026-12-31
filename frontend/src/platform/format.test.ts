import { describe, expect, it } from "vitest";
import { actionLabel, pathOf, providerLabel, routeOf, tenantStatusLabel } from "./format";

describe("platform format helpers", () => {
  it("parses and builds routes", () => {
    expect(routeOf("/platform")).toEqual({ page: "tenants" });
    expect(routeOf("/platform/")).toEqual({ page: "tenants" });
    expect(routeOf("/platform/history")).toEqual({ page: "history" });
    const id = "11111111-2222-3333-4444-555555555555";
    expect(routeOf(`/platform/tenants/${id}`)).toEqual({ page: "tenant", id });
    expect(pathOf({ page: "tenants" })).toBe("/platform");
    expect(pathOf({ page: "history" })).toBe("/platform/history");
    expect(pathOf({ page: "tenant", id })).toBe(`/platform/tenants/${id}`);
  });

  it("formats status, provider, and action labels", () => {
    expect(tenantStatusLabel({ is_active: true, is_suspended: false })).toBe("Active");
    expect(tenantStatusLabel({ is_active: true, is_suspended: true })).toBe("Suspended");
    expect(tenantStatusLabel({ is_active: false, is_suspended: false })).toBe("Inactive");
    expect(providerLabel("ETIME_OFFICE")).toBe("eTimeOffice");
    expect(actionLabel("DEVICE_ADDED")).toBe("Added device");
  });
});

