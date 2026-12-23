import { useState } from "react";
import { Search, ChevronLeft, ChevronRight, Calendar, CalendarRange, X } from "lucide-react";
import { Branch, Department, Designation, ShiftTemplate } from "../../api";
import { Button } from "../../components/common/Button";
import { DEFAULT_FILTER_STATE, FilterState, getMonthBounds, istToday } from "./rollupUtils";

export interface RollupFiltersProps {
  filter: FilterState;
  onFilterChange: (next: FilterState) => void;
  onClearAll: () => void;
  departments: Department[];
  branches: Branch[];
  designations: Designation[];
  shifts: ShiftTemplate[];
  activeFilterCount: number;
  mode?: "single" | "range";
  onModeChange?: (mode: "single" | "range") => void;
}

type RollupMode = "single" | "range";

const STATUS_OPTIONS = [
  { value: "ALL", label: "All Statuses" },
  { value: "PRESENT", label: "PRESENT" },
  { value: "HALF_DAY", label: "HALF_DAY" },
  { value: "ABSENT", label: "ABSENT" },
  { value: "REST_DAY", label: "REST_DAY" },
  { value: "UNPAID_WEEKLY_OFF", label: "UNPAID_WEEKLY_OFF" },
  { value: "UNPAID_HOLIDAY", label: "UNPAID_HOLIDAY" },
  { value: "NEEDS_REVIEW", label: "NEEDS_REVIEW" },
] as const;

function addDays(dateStr: string, days: number): string {
  const [y, m, d] = dateStr.split("-").map(Number);
  const date = new Date(y, m - 1, d + days);
  const yy = date.getFullYear();
  const mm = String(date.getMonth() + 1).padStart(2, "0");
  const dd = String(date.getDate()).padStart(2, "0");
  return `${yy}-${mm}-${dd}`;
}

export function RollupFilters({
  filter,
  onFilterChange,
  onClearAll,
  departments,
  branches,
  designations,
  shifts,
  activeFilterCount,
  mode: controlledMode,
  onModeChange,
}: RollupFiltersProps) {
  const [additionalOpen, setAdditionalOpen] = useState(false);
  const [internalMode, setInternalMode] = useState<RollupMode>(() =>
    filter.startDate !== filter.endDate ? "range" : "single",
  );
  const mode = controlledMode ?? internalMode;
  const setMode = (next: RollupMode) => {
    setInternalMode(next);
    onModeChange?.(next);
  };

  const today = istToday();

  const isDefaultDate = (value: string) => value === today;

  const hasAnyFilter =
    filter.search.trim() !== "" ||
    !isDefaultDate(filter.startDate) ||
    !isDefaultDate(filter.endDate) ||
    filter.status !== "ALL" ||
    filter.department !== "ALL" ||
    filter.branch !== "ALL" ||
    filter.shift !== "ALL" ||
    filter.exceptionOnly;

  const handleChange = (next: Partial<FilterState>) => {
    onFilterChange({ ...filter, ...next });
  };

  const setSingleDay = (date: string) => {
    handleChange({ startDate: date, endDate: date });
  };

  const handleToday = () => setSingleDay(today);
  const handleYesterday = () => setSingleDay(addDays(today, -1));
  const handlePrevDay = () => setSingleDay(addDays(filter.startDate, -1));
  const handleNextDay = () => setSingleDay(addDays(filter.startDate, 1));

  const handleThisMonth = () => {
    const bounds = getMonthBounds();
    handleChange({ startDate: bounds.start, endDate: bounds.end });
    setMode("range");
  };

  const isActiveMode = (m: RollupMode) => mode === m;

  return (
    <section className="filters-card" aria-label="Attendance rollup filters">
      <div className="filters-header">
        <div className="filters-icon">
          <Search size={16} color="var(--text-secondary)" />
        </div>
        <h3 className="filters-title">Filters</h3>

        <div className="rollup-mode-toggle">
          <button
            type="button"
            className={`rollup-mode-btn ${isActiveMode("single") ? "active" : ""}`}
            onClick={() => {
              setMode("single");
              if (filter.startDate !== filter.endDate) {
                setSingleDay(filter.startDate);
              }
            }}
            aria-pressed={isActiveMode("single")}
          >
            <Calendar size={14} style={{ marginRight: "0.3rem" }} />
            Single Day
          </button>
          <button
            type="button"
            className={`rollup-mode-btn ${isActiveMode("range") ? "active" : ""}`}
            onClick={() => setMode("range")}
            aria-pressed={isActiveMode("range")}
          >
            <CalendarRange size={14} style={{ marginRight: "0.3rem" }} />
            Date Range
          </button>
        </div>

        {activeFilterCount > 0 ? (
          <span className="filters-count">{activeFilterCount} active</span>
        ) : null}

        <div className="header-actions" style={{ marginLeft: "auto", display: "flex", alignItems: "center", gap: "0.5rem" }}>
          {hasAnyFilter ? (
            <button
              type="button"
              className="clear-all-btn"
              onClick={() => {
                setMode("single");
                onFilterChange(DEFAULT_FILTER_STATE);
                onClearAll();
              }}
            >
              <X size={14} style={{ marginRight: "0.35rem" }} /> Clear All
            </button>
          ) : null}
          <button
            type="button"
            className="collapsible-trigger"
            aria-expanded={additionalOpen}
            onClick={() => setAdditionalOpen((o) => !o)}
          >
            {additionalOpen ? "▲" : "▼"} Additional filters
          </button>
        </div>
      </div>

      {/* Primary filters: Search, Date, Status, Department — one horizontal row */}
      <div className="filters-row">
        {/* Search */}
        <div className="field-group field-search" style={{ flex: 1, minWidth: "150px" }}>
          <label className="field-label">Search</label>
          <div style={{ position: "relative", width: "100%" }}>
            <Search
              size={14}
              color="var(--text-muted)"
              style={{ position: "absolute", left: "0.6rem", top: "50%", transform: "translateY(-50%)" }}
            />
            <input
              className="input"
              placeholder="Employee, code, department…"
              value={filter.search}
              onChange={(e) => handleChange({ search: e.target.value })}
              style={{ paddingLeft: "2.15rem" }}
            />
          </div>
        </div>

        {/* Date */}
        <div className="field-group field-date" style={{ minWidth: "170px" }}>
          <label className="field-label">Date</label>
          {mode === "single" ? (
            <>
              <div className="day-nav" style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginTop: 0, marginBottom: 0 }}>
                <button
                  type="button"
                  className="day-btn"
                  onClick={handlePrevDay}
                  aria-label="Previous day"
                >
                  <ChevronLeft size={14} />
                </button>
                <input
                  type="date"
                  className="input"
                  value={filter.startDate}
                  onChange={(e) => setSingleDay(e.target.value)}
                  aria-label="Date"
                  style={{ flex: 1, display: "block" }}
                />
                <button
                  type="button"
                  className="day-btn"
                  onClick={handleNextDay}
                  aria-label="Next day"
                >
                  <ChevronRight size={14} />
                </button>
              </div>
            </>
          ) : (
            <>
              <div className="date-range" style={{ display: "flex", gap: "0.35rem", alignItems: "center" }}>
                <input
                  type="date"
                  className="input"
                  value={filter.startDate}
                  onChange={(e) => handleChange({ startDate: e.target.value })}
                  aria-label="Start date"
                />
                <span className="range-sep" style={{ fontSize: "0.7rem", color: "var(--text-muted)" }}>to</span>
                <input
                  type="date"
                  className="input"
                  value={filter.endDate}
                  onChange={(e) => handleChange({ endDate: e.target.value })}
                  aria-label="End date"
                />
              </div>
            </>
          )}
        </div>

        {/* Status */}
        <div className="field-group" style={{ minWidth: "130px" }}>
          <label className="field-label">Status</label>
          <select
            className="select"
            value={filter.status}
            onChange={(e) => handleChange({ status: e.target.value, exceptionOnly: false })}
          >
            {STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>
        </div>

        {/* Department */}
        <div className="field-group" style={{ minWidth: "160px" }}>
          <label className="field-label">Department</label>
          <select
            className="select"
            value={filter.department}
            onChange={(e) => handleChange({ department: e.target.value })}
          >
            <option value="ALL">All Departments</option>
            {departments.filter((d) => d.is_active).map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {/* Additional filters — collapsed by default */}
      {additionalOpen && (
        <div className="collapsible-section">
          <div className="collapsible-content">
            <div className="field-group" style={{ minWidth: "140px" }}>
              <label className="field-label">Branch</label>
              <select className="select" value={filter.branch} onChange={(e) => handleChange({ branch: e.target.value })}>
                <option value="ALL">All Branches</option>
                {branches.filter((b) => b.is_active).map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </div>
            <div className="field-group" style={{ minWidth: "140px" }}>
              <label className="field-label">Shift</label>
              <select className="select" value={filter.shift} onChange={(e) => handleChange({ shift: e.target.value })}>
                <option value="ALL">All Shifts</option>
                {shifts
                  .filter((s) => s.is_active)
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {`${s.code} - ${s.name}`}
                    </option>
                  ))}
              </select>
            </div>
            <div className="field-group" style={{ minWidth: "160px" }}>
              <label className="field-label">Designation</label>
              <select className="select" value={filter.designation ?? "ALL"} onChange={(e) => handleChange({ designation: e.target.value })}>
                <option value="ALL">All Designations</option>
                {designations.filter((d) => d.is_active).map((d) => (
                  <option key={d.id} value={d.id}>{d.name}</option>
                ))}
              </select>
            </div>
            <div className="field-group" style={{ minWidth: "140px" }}>
              <label className="field-label">Exceptions</label>
              <select
                className="select"
                value={filter.exceptionOnly ? "ONLY" : "ALL"}
                onChange={(e) => handleChange({ exceptionOnly: e.target.value === "ONLY" })}
              >
                <option value="ALL">All Records</option>
                <option value="ONLY">Exceptions Only</option>
              </select>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
