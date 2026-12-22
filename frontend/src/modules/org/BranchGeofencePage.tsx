import { FormEvent, KeyboardEvent, useEffect, useState } from "react";
import {
  MapPin,
  Navigation,
  Save,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  ShieldCheck,
  Search,
  Target,
  Crosshair,
  Plus,
  ChevronDown,
  X,
} from "lucide-react";
import { api, Branch, Department, Employee } from "../../api";
import { GeofenceMap } from "./GeofenceMap";
import { useAuth } from "../../context/AuthContext";
import { Button } from "../../components/common/Button";
import { Badge } from "../../components/common/Badge";
import { Field } from "../../components/common/Field";
import { LoadingRow } from "../../components/common/Spinner";

function haversineDistanceM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const R = 6371000; // Earth radius in meters
  const dLat = ((lat2 - lat1) * Math.PI) / 180;
  const dLon = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos((lat1 * Math.PI) / 180) * Math.cos((lat2 * Math.PI) / 180) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  return Math.round(R * c);
}

type EnforcementScope = "whole" | "department" | "employee";

export function BranchGeofencePage() {
  const { can } = useAuth();
  const [branches, setBranches] = useState<Branch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [successMsg, setSuccessMsg] = useState("");

  const [selectedBranchId, setSelectedBranchId] = useState<string>("");
  const [departments, setDepartments] = useState<Department[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [departmentIds, setDepartmentIds] = useState<string[]>([]);
  const [employeeIds, setEmployeeIds] = useState<string[]>([]);
  const [lat, setLat] = useState<string>("");
  const [lon, setLon] = useState<string>("");
  const [radiusM, setRadiusM] = useState<string>("150");
  const [submitting, setFormSubmitting] = useState(false);

  // Browser Geolocation Tester State
  const [testingLoc, setTestingLoc] = useState(false);
  const [browserCoords, setBrowserCoords] = useState<{ latitude: number; longitude: number; accuracy: number } | null>(null);
  const [testError, setTestError] = useState("");
  const [testDistance, setTestDistance] = useState<number | null>(null);

  // Coordinate paste/search bar
  const [coordInput, setCoordInput] = useState("");

  // Enforcement scope UI state
  const [enforcementScope, setEnforcementScope] = useState<EnforcementScope>("whole");
  const [employeeSearch, setEmployeeSearch] = useState("");

  async function loadBranches() {
    setLoading(true);
    try {
      const [data, departmentRows, employeeRows] = await Promise.all([
        api.branches(),
        api.departments().catch(() => [] as Department[]),
        api.employeesList({ is_active: true }).catch(() => [] as Employee[]),
      ]);
      setBranches(data);
      setDepartments(departmentRows.filter((row) => row.is_active));
      setEmployees(employeeRows);
      if (data.length > 0 && !selectedBranchId) {
        selectBranch(data[0]);
      } else if (selectedBranchId) {
        const current = data.find((b) => b.id === selectedBranchId);
        if (current) selectBranch(current);
      }
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load branches");
    } finally {
      setLoading(false);
    }
  }

  function selectBranch(b: Branch) {
    setSelectedBranchId(b.id);
    const nextDepts = b.geofence_department_ids ?? [];
    const nextEmps = b.geofence_employee_ids ?? [];
    setDepartmentIds(nextDepts);
    setEmployeeIds(nextEmps);
    setEnforcementScope(nextDepts.length > 0 ? "department" : nextEmps.length > 0 ? "employee" : "whole");
    setLat(b.geofence_latitude != null ? String(b.geofence_latitude) : "");
    setLon(b.geofence_longitude != null ? String(b.geofence_longitude) : "");
    setRadiusM(b.geofence_radius_m != null ? String(b.geofence_radius_m) : "150");
    setSuccessMsg("");
    setTestDistance(null);
  }

  useEffect(() => {
    void loadBranches();
  }, []);

  const selectedBranch = branches.find((b) => b.id === selectedBranchId);

  async function handleSaveGeofence(e?: FormEvent) {
    if (e) e.preventDefault();
    if (!selectedBranchId) return;

    setFormSubmitting(true);
    setError("");
    setSuccessMsg("");

    const parsedLat = lat.trim() ? parseFloat(lat.trim()) : null;
    const parsedLon = lon.trim() ? parseFloat(lon.trim()) : null;
    const parsedRadius = radiusM.trim() ? parseInt(radiusM.trim(), 10) : 150;

    try {
      await api.updateBranch(selectedBranchId, {
        geofence_latitude: parsedLat,
        geofence_longitude: parsedLon,
        geofence_radius_m: parsedRadius,
        geofence_department_ids: departmentIds,
        geofence_employee_ids: employeeIds,
      });
      setSuccessMsg("Geofence boundary saved.");
      await loadBranches();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save geofence configuration");
    } finally {
      setFormSubmitting(false);
    }
  }

  function testCurrentLocation(applyToForm = false) {
    if (!navigator.geolocation) {
      setTestError("Geolocation is not supported by this browser.");
      return;
    }
    setTestingLoc(true);
    setTestError("");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setTestingLoc(false);
        const coords = {
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracy: Math.round(pos.coords.accuracy),
        };
        setBrowserCoords(coords);

        if (applyToForm) {
          setLat(coords.latitude.toFixed(6));
          setLon(coords.longitude.toFixed(6));
          setError("");
          setTestDistance(0);
          return;
        }

        const targetLat = lat.trim() ? parseFloat(lat.trim()) : selectedBranch?.geofence_latitude;
        const targetLon = lon.trim() ? parseFloat(lon.trim()) : selectedBranch?.geofence_longitude;

        if (targetLat != null && targetLon != null && !isNaN(targetLat) && !isNaN(targetLon)) {
          const d = haversineDistanceM(coords.latitude, coords.longitude, targetLat, targetLon);
          setTestDistance(d);
        } else {
          setTestDistance(null);
        }
      },
      (err) => {
        setTestingLoc(false);
        setTestError(`Location access error: ${err.message}`);
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 },
    );
  }

  const effectiveRadius = parseInt(radiusM, 10) || selectedBranch?.geofence_radius_m || 150;
  const isInside = testDistance !== null && testDistance <= effectiveRadius;
  const parsedLat = lat.trim() !== "" && Number.isFinite(Number(lat)) ? Number(lat) : null;
  const parsedLon = lon.trim() !== "" && Number.isFinite(Number(lon)) ? Number(lon) : null;
  const parsedRadius = Number(radiusM);
  const branchDepartments = departments.filter((row) => row.branch_id === selectedBranchId);
  const branchEmployees = employees.filter((row) => row.branch_id === selectedBranchId);
  const duplicateFence = branches.find((branch) => {
    if (branch.id === selectedBranchId || parsedLat === null || parsedLon === null) return false;
    return (
      branch.geofence_latitude?.toFixed(6) === parsedLat.toFixed(6) &&
      branch.geofence_longitude?.toFixed(6) === parsedLon.toFixed(6) &&
      branch.geofence_radius_m === parsedRadius
    );
  });

  // Always-visible map center: form coords > selected branch > first configured branch > India default
  const firstConfiguredBranch = branches.find((b) => b.geofence_latitude != null && b.geofence_longitude != null);
  const defaultBranch = firstConfiguredBranch || branches[0];
  const mapCenterLat = parsedLat ?? selectedBranch?.geofence_latitude ?? defaultBranch?.geofence_latitude ?? 20.5937;
  const mapCenterLon = parsedLon ?? selectedBranch?.geofence_longitude ?? defaultBranch?.geofence_longitude ?? 78.9629;

  function toggleId(id: string, current: string[], setCurrent: (next: string[]) => void) {
    setCurrent(current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  }

  function handleCoordApply() {
    const parts = coordInput.split(",").map((s) => s.trim()).filter(Boolean);
    if (parts.length !== 2) {
      setError("Use format: lat, lon (e.g. 18.5204, 73.8567)");
      return;
    }
    const la = parseFloat(parts[0]);
    const lo = parseFloat(parts[1]);
    if (!Number.isFinite(la) || !Number.isFinite(lo) || la < -90 || la > 90 || lo < -180 || lo > 180) {
      setError("Invalid latitude or longitude.");
      return;
    }
    setError("");
    setLat(String(la));
    setLon(String(lo));
  }

  function handleCoordKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") handleCoordApply();
  }

  const configuredCount = branches.filter((b) => b.geofence_latitude != null && b.geofence_longitude != null).length;
  const scopeLabel =
    departmentIds.length === 0 && employeeIds.length === 0
      ? "All Departments"
      : [...(departmentIds.length > 0 ? [`${departmentIds.length} Dept`] : []), ...(employeeIds.length > 0 ? [`${employeeIds.length} Emp`] : [])].join(" · ");
  const selectedBranchActive = selectedBranch ? selectedBranch.geofence_latitude != null && selectedBranch.geofence_longitude != null : false;

  const filteredEmployees = branchEmployees.filter((emp) => {
    const q = employeeSearch.toLowerCase();
    return emp.employee_code.toLowerCase().includes(q) || emp.full_name.toLowerCase().includes(q);
  });

  const canUpdate = can("org.branch.update");

  const inputStyle = {
    width: "100%",
    backgroundColor: "var(--bg-surface)",
    border: "1px solid var(--border-strong)",
    borderRadius: "0.375rem",
    padding: "0.55rem 0.75rem",
    fontSize: "0.875rem",
    color: "var(--text-primary)",
  };

  const cardStyle = {
    backgroundColor: "var(--bg-surface)",
    border: "1px solid var(--border-default)",
    borderRadius: "0.5rem",
    padding: "1.25rem",
    boxShadow: "var(--shadow-sm)",
  };

  const chipStyle = (selected: boolean) => ({
    display: "inline-flex",
    alignItems: "center",
    gap: "0.3rem",
    padding: "0.2rem 0.6rem",
    borderRadius: "0.5rem",
    border: `1px solid ${selected ? "var(--color-primary)" : "var(--border-default)"}`,
    backgroundColor: selected ? "var(--color-primary-bg)" : "var(--bg-surface)",
    color: selected ? "var(--color-primary-fg)" : "var(--text-secondary)",
    fontSize: "0.75rem",
    fontWeight: 600,
    cursor: "pointer",
    whiteSpace: "nowrap",
  } as React.CSSProperties);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem", padding: "1.5rem", minHeight: "0" }}>
      {/* Page Header */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "1rem",
        }}
      >
        <div>
          <h1
            style={{
              fontSize: "1.25rem",
              fontWeight: 650,
              color: "var(--text-primary)",
              margin: "0 0 0.25rem 0",
              display: "flex",
              alignItems: "center",
              gap: "0.5rem",
            }}
          >
            <MapPin size={22} style={{ color: "var(--color-primary)" }} />
            Branch Geofence Configuration
          </h1>
          <p style={{ margin: 0, color: "var(--text-secondary)", fontSize: "0.875rem" }}>
            Define GPS boundaries, radius, and enforcement scope for mobile punches.
          </p>
        </div>
        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center", flexWrap: "wrap" }}>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => testCurrentLocation(true)}
            disabled={testingLoc || !canUpdate}
          >
            <Crosshair size={14} className={testingLoc ? "animate-spin" : ""} style={{ marginRight: "0.35rem" }} />
            {testingLoc ? "Acquiring GPS..." : "Use Current GPS"}
          </Button>
          <Button
            type="submit"
            form="geofence-form"
            variant="primary"
            size="sm"
            disabled={!canUpdate || submitting}
          >
            <Plus size={14} style={{ marginRight: "0.35rem" }} />
            {submitting ? "Saving Boundary..." : "Save Boundary"}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void loadBranches()}
            disabled={loading}
            style={{ padding: "0.375rem 0.5rem", fontSize: "0.75rem" }}
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          </Button>
        </div>
      </div>

      {error && (
        <div
          style={{
            borderLeft: "4px solid var(--color-danger)",
            background: "var(--bg-subtle)",
            padding: "0.75rem 1rem",
            color: "var(--color-danger)",
            display: "flex",
            alignItems: "center",
            gap: "0.5rem",
            borderRadius: "0 0.375rem 0.375rem 0",
          }}
        >
          <AlertTriangle size={18} />
          <span>{error}</span>
        </div>
      )}

      {successMsg && (
        <div
          style={{
            borderLeft: "4px solid var(--color-success)",
            background: "var(--bg-subtle)",
            padding: "0.75rem 1rem",
            color: "var(--color-success)",
            display: "flex",
            alignItems: "center",
            gap: "0.5rem",
            borderRadius: "0 0.375rem 0.375rem 0",
          }}
        >
          <CheckCircle2 size={18} />
          <span>{successMsg}</span>
        </div>
      )}

      {/* 4-column responsive KPI strip */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: "1rem" }}>
        <div
          style={{
            ...cardStyle,
            padding: "0.875rem 1rem",
            display: "flex",
            flexDirection: "column",
            gap: "0.45rem",
          }}
        >
          <div style={{ fontSize: "0.72rem", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.06em", color: "var(--text-muted)" }}>
            Configured Branches
          </div>
          <div style={{ fontSize: "1.75rem", fontWeight: 800, color: "var(--text-primary)", lineHeight: 1.1 }}>
            {configuredCount} / {branches.length}
          </div>
        </div>
        <div
          style={{
            ...cardStyle,
            padding: "0.875rem 1rem",
            display: "flex",
            flexDirection: "column",
            gap: "0.45rem",
          }}
        >
          <div style={{ fontSize: "0.72rem", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.06em", color: "var(--text-muted)" }}>
            Selected Branch
          </div>
          <div style={{ fontSize: "0.9rem", fontWeight: 700, color: "var(--text-primary)" }}>
            {selectedBranch ? selectedBranch.name : "—"}
          </div>
          <div style={{ fontSize: "0.78rem", color: "var(--text-secondary)" }}>
            {selectedBranch ? selectedBranch.code : "—"}
          </div>
          <Badge
            variant={selectedBranchActive ? "success" : "warning"}
            size="sm"
            style={{
              marginTop: "0.25rem",
              width: "fit-content",
              borderColor: selectedBranchActive ? "var(--color-success-border)" : "var(--color-warning-border)",
            }}
          >
            {selectedBranchActive ? "Active" : "Pending"}
          </Badge>
        </div>
        <div
          style={{
            ...cardStyle,
            padding: "0.875rem 1rem",
            display: "flex",
            flexDirection: "column",
            gap: "0.45rem",
          }}
        >
          <div style={{ fontSize: "0.72rem", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.06em", color: "var(--text-muted)" }}>
            Geofence Radius
          </div>
          <div style={{ fontSize: "1.75rem", fontWeight: 800, color: "var(--text-primary)", lineHeight: 1.1 }}>
            {effectiveRadius} m
          </div>
        </div>
        <div
          style={{
            ...cardStyle,
            padding: "0.875rem 1rem",
            display: "flex",
            flexDirection: "column",
            gap: "0.45rem",
          }}
        >
          <div style={{ fontSize: "0.72rem", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.06em", color: "var(--text-muted)" }}>
            Scope
          </div>
          <div style={{ fontSize: "0.9rem", fontWeight: 700, color: "var(--text-primary)" }}>{scopeLabel}</div>
        </div>
      </div>

      {/* 2-column split workspace */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(0, 1.45fr) minmax(340px, 1fr)",
          gap: "1.25rem",
          alignItems: "start",
        }}
      >
        {/* Left card: Geofence Map View */}
        <div style={{ ...cardStyle, display: "flex", flexDirection: "column", gap: "1rem" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap" }}>
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <Target size={18} style={{ color: "var(--color-primary)" }} />
              <h2 style={{ fontSize: "1.1rem", fontWeight: 600, margin: 0, color: "var(--text-primary)" }}>Geofence Map View</h2>
            </div>
            <Button variant="secondary" size="sm" onClick={() => testCurrentLocation(false)} disabled={testingLoc}>
              <Navigation size={13} className={testingLoc ? "animate-spin" : ""} style={{ marginRight: "0.35rem" }} />
              {testingLoc ? "Testing..." : "Test My Location"}
            </Button>
          </div>
          {/* Quick coordinate paste/search bar */}
          <div
            style={{
              display: "flex",
              gap: "0.5rem",
              border: "1px solid var(--border-default)",
              borderRadius: "0.375rem",
              backgroundColor: "var(--bg-surface)",
            }}
          >
            <input
              type="text"
              placeholder="Paste lat, lon (e.g. 18.5204, 73.8567)..."
              value={coordInput}
              onChange={(e) => setCoordInput(e.target.value)}
              onKeyDown={handleCoordKeyDown}
              style={{
                flex: 1,
                border: "none",
                outline: "none",
                padding: "0.55rem 0.75rem",
                fontSize: "0.875rem",
                color: "var(--text-primary)",
                backgroundColor: "transparent",
              }}
            />
            <Button variant="secondary" size="sm" onClick={handleCoordApply} disabled={loading}>
              Apply
            </Button>
          </div>

          {/* Always-visible GeofenceMap */}
          <div style={{ position: "relative", width: "100%", minHeight: "300px" }}>
            <GeofenceMap
              latitude={mapCenterLat}
              longitude={mapCenterLon}
              radiusM={Number.isFinite(parsedRadius) ? parsedRadius : 150}
              onPick={(nextLat, nextLon) => {
                setLat(nextLat.toFixed(6));
                setLon(nextLon.toFixed(6));
                setError("");
              }}
            />
            {parsedLat === null || parsedLon === null ? (
              <div
                style={{
                  position: "absolute",
                  top: "1rem",
                  left: "1rem",
                  zIndex: 10,
                  backgroundColor: "var(--bg-surface)",
                  border: "1px solid var(--border-default)",
                  borderRadius: "0.375rem",
                  padding: "0.5rem 0.75rem",
                  boxShadow: "var(--shadow-sm)",
                }}
              >
                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)", fontWeight: 600, marginRight: "0.35rem" }}>
                  Default view
                </span>
                <span style={{ fontSize: "0.75rem", color: "var(--text-secondary)" }}>{mapCenterLat.toFixed(4)}, {mapCenterLon.toFixed(4)}</span>
              </div>
            ) : null}
          </div>

          {/* Compact Live Boundary Tester strip directly below the map */}
          <div
            style={{
              backgroundColor: "var(--bg-subtle)",
              border: "1px solid var(--border-default)",
              borderRadius: "0.5rem",
              padding: "0.75rem",
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))",
              gap: "0.75rem",
            }}
          >
            <div style={{ display: "flex", flexDirection: "column", gap: "0.2rem" }}>
              <div style={{ fontSize: "0.7rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600 }}>Branch Center</div>
              <div style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                {lat && lon ? `${parseFloat(lat).toFixed(5)}, ${parseFloat(lon).toFixed(5)}` : "Not set"}
              </div>
              <div style={{ fontSize: "0.7rem", color: "var(--text-secondary)", marginTop: "0.15rem" }}>
                Radius: <strong>{effectiveRadius} m</strong>
              </div>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.2rem" }}>
              <div style={{ fontSize: "0.7rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600 }}>Device GPS</div>
              <div style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                {browserCoords ? `${browserCoords.latitude.toFixed(5)}, ${browserCoords.longitude.toFixed(5)}` : "Not sampled"}
              </div>
              {browserCoords && (
                <div style={{ fontSize: "0.7rem", color: "var(--text-secondary)", marginTop: "0.15rem" }}>Accuracy: ±{browserCoords.accuracy}m</div>
              )}
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: "0.2rem" }}>
              <div style={{ fontSize: "0.7rem", textTransform: "uppercase", color: "var(--text-muted)", fontWeight: 600 }}>Distance</div>
              <div style={{ fontSize: "0.85rem", fontWeight: 600 }}>
                {testDistance !== null ? `${testDistance} m` : "—"}
              </div>
            </div>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: "0.4rem" }}>
              <Badge
                variant={testDistance !== null ? (isInside ? "success" : "danger") : "neutral"}
                size="sm"
              >
                {testDistance !== null ? (isInside ? "WITHIN GEOFENCE" : "OUTSIDE ZONE") : "Awaiting GPS"}
              </Badge>
            </div>
          </div>
        </div>

        {/* Right card: Configuration Settings */}
        <div style={{ ...cardStyle, display: "flex", flexDirection: "column", gap: "1rem" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
            <Navigation size={18} style={{ color: "var(--color-primary)" }} />
            <h2 style={{ fontSize: "1.1rem", fontWeight: 600, margin: 0, color: "var(--text-primary)" }}>Configuration Settings</h2>
          </div>

          <form id="geofence-form" onSubmit={handleSaveGeofence} style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            {/* Branch dropdown */}
            <Field label="Target Branch *">
              <select
                className="input"
                value={selectedBranchId}
                onChange={(e) => {
                  const b = branches.find((item) => item.id === e.target.value);
                  if (b) selectBranch(b);
                }}
                style={{ ...inputStyle, maxWidth: "400px" }}
              >
                {branches.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name} ({b.code}) {b.geofence_latitude ? "✓ Configured" : "— Not Configured"}
                  </option>
                ))}
              </select>
            </Field>

            {/* Latitude & Longitude side by side */}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: "1rem" }}>
              <Field label="Latitude *" help="e.g. 18.520430 (Decimal degrees, -90 to +90)">
                <input
                  type="number"
                  step="0.000001"
                  className="input"
                  placeholder="18.520430"
                  value={lat}
                  onChange={(e) => setLat(e.target.value)}
                  required
                  style={inputStyle}
                />
              </Field>
              <Field label="Longitude *" help="e.g. 73.856744 (Decimal degrees, -180 to +180)">
                <input
                  type="number"
                  step="0.000001"
                  className="input"
                  placeholder="73.856744"
                  value={lon}
                  onChange={(e) => setLon(e.target.value)}
                  required
                  style={inputStyle}
                />
              </Field>
            </div>

            {/* Radius input + range slider + quick preset pills */}
            <Field label="Radius (meters) *" help="Allowed distance threshold (10 m - 50,000 m)">
              <div style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
                <input
                  type="number"
                  min="10"
                  max="50000"
                  value={radiusM}
                  onChange={(e) => setRadiusM(e.target.value)}
                  required
                  style={{ ...inputStyle, width: "90px" }}
                />
                <input
                  type="range"
                  min="50"
                  max="1000"
                  value={Math.min(Math.max(parseInt(radiusM, 10) || 150, 50), 1000)}
                  onChange={(e) => setRadiusM(e.target.value)}
                  style={{ flex: 1, height: "0.5rem", accentColor: "var(--color-primary)" }}
                />
                <span style={{ fontSize: "0.75rem", color: "var(--text-muted)", minWidth: "42px", textAlign: "right" }}>
                  {effectiveRadius} m
                </span>
              </div>
              <div style={{ display: "flex", gap: "0.3rem", flexWrap: "wrap", marginTop: "0.5rem" }}>
                {[50, 100, 150, 300, 500].map((r) => (
                  <button
                    key={r}
                    type="button"
                    onClick={() => setRadiusM(String(r))}
                    style={{
                      ...chipStyle(parseInt(radiusM, 10) === r),
                      padding: "0.2rem 0.55rem",
                    }}
                  >
                    {r}m
                  </button>
                ))}
              </div>
            </Field>

            {/* Enforcement Scope: Whole Branch | Department | Employee */}
            <div>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem", marginBottom: "0.6rem", flexWrap: "wrap" }}>
                <div style={{ fontSize: "0.8rem", fontWeight: 600, color: "var(--text-secondary)" }}>Enforcement Scope</div>
                <div
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 0,
                    border: "1px solid var(--border-default)",
                    borderRadius: "0.5rem",
                    backgroundColor: "var(--bg-surface)",
                    padding: "0.125rem",
                  }}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setEnforcementScope("whole");
                      setDepartmentIds([]);
                      setEmployeeIds([]);
                    }}
                    style={{
                      fontSize: "0.78rem",
                      fontWeight: 600,
                      padding: "0.32rem 0.65rem",
                      border: "none",
                      backgroundColor: enforcementScope === "whole" ? "var(--color-primary)" : "transparent",
                      color: enforcementScope === "whole" ? "#ffffff" : "var(--text-secondary)",
                      borderRadius: "0.375rem",
                      cursor: "pointer",
                    }}
                  >
                    Whole Branch
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setEnforcementScope("department");
                      setEmployeeIds([]);
                    }}
                    style={{
                      fontSize: "0.78rem",
                      fontWeight: 600,
                      padding: "0.32rem 0.65rem",
                      border: "none",
                      backgroundColor: enforcementScope === "department" ? "var(--color-primary)" : "transparent",
                      color: enforcementScope === "department" ? "#ffffff" : "var(--text-secondary)",
                      borderRadius: "0.375rem",
                      cursor: "pointer",
                    }}
                  >
                    Department{departmentIds.length > 0 ? ` (${departmentIds.length})` : ""}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setEnforcementScope("employee");
                      setDepartmentIds([]);
                    }}
                    style={{
                      fontSize: "0.78rem",
                      fontWeight: 600,
                      padding: "0.32rem 0.65rem",
                      border: "none",
                      backgroundColor: enforcementScope === "employee" ? "var(--color-primary)" : "transparent",
                      color: enforcementScope === "employee" ? "#ffffff" : "var(--text-secondary)",
                      borderRadius: "0.375rem",
                      cursor: "pointer",
                    }}
                  >
                    Employee{employeeIds.length > 0 ? ` (${employeeIds.length})` : ""}
                  </button>
                </div>
              </div>

              <div style={{ marginBottom: "0.6rem" }}>
                {enforcementScope === "whole" ? (
                  <div
                    style={{
                      padding: "0.75rem 0.9rem",
                      borderRadius: "0.5rem",
                      border: "1px solid var(--border-default)",
                      backgroundColor: "var(--bg-subtle)",
                      fontSize: "0.82rem",
                      color: "var(--text-secondary)",
                    }}
                  >
                    Applies to <strong>all active employees</strong> in this branch. Switch to Department or Employee to restrict.
                  </div>
                ) : enforcementScope === "department" ? (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                    {departmentIds.length > 0 && (
                      <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap", alignItems: "center" }}>
                        {branchDepartments
                          .filter((d) => departmentIds.includes(d.id))
                          .map((d) => (
                            <button
                              key={d.id}
                              type="button"
                              onClick={() => toggleId(d.id, departmentIds, setDepartmentIds)}
                              style={{ ...chipStyle(true), padding: "0.18rem 0.5rem" }}
                            >
                              {d.name}
                              <X size={12} />
                            </button>
                          ))}
                        <button
                          type="button"
                          onClick={() => setDepartmentIds([])}
                          style={{
                            border: "none",
                            background: "transparent",
                            color: "var(--text-muted)",
                            fontSize: "0.75rem",
                            cursor: "pointer",
                            textDecoration: "underline",
                          }}
                        >
                          Clear all
                        </button>
                      </div>
                    )}
                    <div
                      style={{
                        maxHeight: "190px",
                        overflowY: "auto",
                        border: "1px solid var(--border-default)",
                        borderRadius: "0.5rem",
                        backgroundColor: "var(--bg-surface)",
                      }}
                    >
                      {branchDepartments.length === 0 ? (
                        <div style={{ padding: "0.75rem", fontSize: "0.8rem", color: "var(--text-muted)" }}>
                          No departments in this branch.
                        </div>
                      ) : (
                        branchDepartments.map((department) => {
                          const checked = departmentIds.includes(department.id);
                          return (
                            <label
                              key={department.id}
                              style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "0.55rem",
                                padding: "0.5rem 0.75rem",
                                fontSize: "0.84rem",
                                cursor: "pointer",
                                borderBottom: "1px solid var(--border-subtle)",
                                backgroundColor: checked ? "var(--color-primary-bg)" : "transparent",
                              }}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggleId(department.id, departmentIds, setDepartmentIds)}
                              />
                              <span>{department.name}</span>
                            </label>
                          );
                        })
                      )}
                    </div>
                  </div>
                ) : (
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
                    {employeeIds.length > 0 && (
                      <div style={{ display: "flex", gap: "0.35rem", flexWrap: "wrap", alignItems: "center" }}>
                        {branchEmployees
                          .filter((e) => employeeIds.includes(e.id))
                          .map((e) => (
                            <button
                              key={e.id}
                              type="button"
                              onClick={() => toggleId(e.id, employeeIds, setEmployeeIds)}
                              style={{ ...chipStyle(true), padding: "0.18rem 0.5rem" }}
                            >
                              {e.employee_code} · {e.full_name}
                              <X size={12} />
                            </button>
                          ))}
                        <button
                          type="button"
                          onClick={() => setEmployeeIds([])}
                          style={{
                            border: "none",
                            background: "transparent",
                            color: "var(--text-muted)",
                            fontSize: "0.75rem",
                            cursor: "pointer",
                            textDecoration: "underline",
                          }}
                        >
                          Clear all
                        </button>
                      </div>
                    )}
                    <div
                      style={{
                        position: "relative",
                        display: "flex",
                        alignItems: "center",
                      }}
                    >
                      <Search size={16} style={{ position: "absolute", left: "0.6rem", color: "var(--text-muted)" }} />
                      <input
                        type="text"
                        placeholder="Search employees..."
                        value={employeeSearch}
                        onChange={(e) => setEmployeeSearch(e.target.value)}
                        style={{
                          ...inputStyle,
                          padding: "0.45rem 0.75rem 0.45rem 2.15rem",
                          fontSize: "0.85rem",
                        }}
                      />
                    </div>
                    <div
                      style={{
                        maxHeight: "190px",
                        overflowY: "auto",
                        border: "1px solid var(--border-default)",
                        borderRadius: "0.5rem",
                        backgroundColor: "var(--bg-surface)",
                      }}
                    >
                      {filteredEmployees.length === 0 ? (
                        <div style={{ padding: "0.75rem", fontSize: "0.8rem", color: "var(--text-muted)" }}>
                          No matching employees.
                        </div>
                      ) : (
                        filteredEmployees.map((employee) => {
                          const checked = employeeIds.includes(employee.id);
                          return (
                            <label
                              key={employee.id}
                              style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "0.55rem",
                                padding: "0.45rem 0.75rem",
                                fontSize: "0.82rem",
                                cursor: "pointer",
                                borderBottom: "1px solid var(--border-subtle)",
                                backgroundColor: checked ? "var(--color-primary-bg)" : "transparent",
                              }}
                            >
                              <input
                                type="checkbox"
                                checked={checked}
                                onChange={() => toggleId(employee.id, employeeIds, setEmployeeIds)}
                              />
                              <span style={{ fontFamily: "var(--font-mono)", fontSize: "0.76rem", color: "var(--text-muted)" }}>
                                {employee.employee_code}
                              </span>
                              <span>{employee.full_name}</span>
                            </label>
                          );
                        })
                      )}
                    </div>
                  </div>
                )}
              </div>
              <p style={{ margin: 0, fontSize: "0.75rem", color: "var(--text-muted)" }}>
                Leave both lists clear to apply this circle to the whole branch. A selection limits it to those departments and employees.
              </p>
            </div>

            {duplicateFence ? (
              <div style={{ fontSize: "0.85rem", color: "var(--color-warning-fg, var(--color-danger))", marginTop: "0.25rem" }}>
                {duplicateFence.name} already uses this center and radius.
              </div>
            ) : null}

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.75rem", marginTop: "0.5rem" }}>
              <Button type="submit" variant="primary" disabled={!canUpdate || submitting}>
                <Save size={16} style={{ marginRight: "0.35rem" }} />
                {submitting ? "Saving Boundary..." : "Save Boundary"}
              </Button>
            </div>
          </form>
        </div>
      </div>

      {/* All Branch Geofence Registries table */}
      <div style={{ ...cardStyle }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "1rem" }}>
          <MapPin size={18} style={{ color: "var(--color-primary)" }} />
          <h2 style={{ fontSize: "1.1rem", fontWeight: 600, margin: 0, color: "var(--text-primary)" }}>All Branch Geofence Registries</h2>
        </div>

        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: "160px" }}>Branch</th>
                <th style={{ width: "90px" }}>Code</th>
                <th>Coordinates (Lat, Lon)</th>
                <th style={{ width: "110px" }}>Radius</th>
                <th style={{ width: "130px" }}>Geofence Status</th>
                <th style={{ width: "100px", textAlign: "right" }}>Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <LoadingRow cols={6} />
              ) : branches.length === 0 ? (
                <tr>
                  <td colSpan={6} style={{ textAlign: "center", padding: "2rem", color: "var(--text-muted)" }}>
                    No branches found for this tenant.
                  </td>
                </tr>
              ) : (
                branches.map((b) => {
                  const hasGeo = b.geofence_latitude != null && b.geofence_longitude != null;
                  const isCurrent = b.id === selectedBranchId;
                  return (
                    <tr key={b.id} style={{ background: isCurrent ? "var(--bg-active)" : undefined }}>
                      <td style={{ fontWeight: 600 }}>{b.name}</td>
                      <td><code>{b.code}</code></td>
                      <td>
                        {hasGeo ? (
                          <span>{b.geofence_latitude?.toFixed(5)}, {b.geofence_longitude?.toFixed(5)}</span>
                        ) : (
                          <span style={{ color: "var(--text-muted)" }}>— Not set —</span>
                        )}
                      </td>
                      <td>{b.geofence_radius_m ? `${b.geofence_radius_m}m` : "—"}</td>
                      <td>
                        <Badge variant={hasGeo ? "success" : "neutral"}>
                          {hasGeo ? "CONFIGURED" : "PENDING"}
                        </Badge>
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <Button
                          variant={isCurrent ? "primary" : "secondary"}
                          size="sm"
                          onClick={() => selectBranch(b)}
                        >
                          {isCurrent ? "Editing" : "Configure"}
                        </Button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
