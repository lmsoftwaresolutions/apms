import { KpiCardDef, KpiCounts, kpiPct, KPI_CARDS } from "./rollupUtils";

export interface RollupKpiCardsProps {
  counts: KpiCounts;
  onStatusSelect: (key: "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY" | "ALL") => void;
  selectedKey: "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY" | "ALL";
  onRefresh: () => void;
  refreshing: boolean;
}

const CARD_CSS_CLASS: Record<string, string> = {
  PRESENT: "present",
  HALF_DAY: "halfday",
  ABSENT: "absent",
  ANOMALY: "anomaly",
  ALL: "all",
};

export function RollupKpiCards({
  counts,
  onStatusSelect,
  selectedKey,
}: RollupKpiCardsProps) {
  const activeKey = selectedKey;

  const handleCard = (key: "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY") => {
    if (activeKey === key) {
      // Re-clicking an already-selected card toggles back to ALL.
      onStatusSelect("ALL");
      return;
    }
    onStatusSelect(key);
  };

  const handleAll = () => {
    onStatusSelect("ALL");
  };

  const getCount = (key: "PRESENT" | "HALF_DAY" | "ABSENT" | "ANOMALY"): number => {
    switch (key) {
      case "PRESENT": return counts.present;
      case "HALF_DAY": return counts.halfDay;
      case "ABSENT": return counts.absent;
      case "ANOMALY": return counts.anomaly;
    }
  };

  return (
    <div className="kpi-strip" role="region" aria-label="Attendance KPI summary">
      {KPI_CARDS.map((card) => {
        const count = getCount(card.key);
        const pct = kpiPct(count, counts.total);
        const isActive = activeKey === card.key;
        const cssClass = CARD_CSS_CLASS[card.key];
        const className = `kpi-card clickable ${cssClass} ${isActive ? "active" : ""}`;
        return (
          <button
            key={card.key}
            type="button"
            className={className}
            onClick={() => handleCard(card.key)}
            aria-pressed={isActive}
          >
            <div className="kpi-label"><span>{card.label}</span></div>
            <div className="kpi-value">{count}</div>
            <div className="kpi-subtext">{pct}% of total</div>
            <div className="kpi-bar-track">
              <div className="kpi-bar-fill" style={{ width: `${pct}%` }} />
            </div>
          </button>
        );
      })}
      {/* All card */}
      <button
        type="button"
        className={`kpi-card clickable all ${activeKey === "ALL" ? "active" : ""}`}
        onClick={handleAll}
        aria-pressed={activeKey === "ALL"}
      >
        <div className="kpi-label"><span>All Records</span></div>
        <div className="kpi-value">{counts.total}</div>
        <div className="kpi-subtext">100% of total</div>
        <div className="kpi-bar-track">
          <div className="kpi-bar-fill" style={{ width: "100%" }} />
        </div>
      </button>
    </div>
  );
}
