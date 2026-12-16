import { useEffect, useState } from "react";
import { Users } from "lucide-react";
import { api, LiveBoard, LiveBoardCard } from "../../api";
import { Badge } from "../../components/common/Badge";
import { EmptyState } from "../../components/common/EmptyState";
import { LoadingRow } from "../../components/common/Spinner";

const BUCKETS = [
  { id: "MISSING", label: "Missing", count: "missing_count" },
  { id: "ABSENT_3_DAY", label: "Absent 3 days", count: "absent_3_day_count" },
  { id: "LATE", label: "Late", count: "late_count" },
  { id: "IN", label: "In", count: "in_count" },
] as const;

const TONE: Record<string, "danger" | "warning" | "info" | "success"> = {
  MISSING: "danger",
  ABSENT_3_DAY: "danger",
  LATE: "warning",
  IN: "success",
};

export function LiveBoardPage() {
  const [board, setBoard] = useState<LiveBoard | null>(null);
  const [bucket, setBucket] = useState<string>("MISSING");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    api
      .liveBoard()
      .then((next) => {
        if (!cancelled) setBoard(next);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message || "The live board could not be loaded.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const cards = (board?.cards ?? []).filter((card) => card.bucket === bucket);

  return (
    <div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
          gap: "0.75rem",
          marginBottom: "1rem",
        }}
      >
        {BUCKETS.map((item) => (
          <button
            key={item.id}
            type="button"
            className="card-panel"
            onClick={() => setBucket(item.id)}
            style={{
              padding: "0.875rem 1rem",
              marginBottom: 0,
              textAlign: "left",
              borderColor: bucket === item.id ? "var(--color-primary)" : undefined,
              cursor: "pointer",
            }}
          >
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", textTransform: "uppercase" }}>
              {item.label}
            </div>
            <div style={{ fontSize: "1.4rem", fontWeight: 700 }}>{board ? board[item.count] : "–"}</div>
          </button>
        ))}
      </div>

      {error ? (
        <p style={{ color: "var(--color-danger-fg)" }}>{error}</p>
      ) : loading ? (
        <div className="table-container">
          <table className="data-table">
            <tbody>
              <LoadingRow cols={4} />
            </tbody>
          </table>
        </div>
      ) : cards.length === 0 ? (
        <EmptyState
          icon={<Users size={28} />}
          title="Nobody in this list"
          description="The board reads today's punches and stored attendance. It does not recalculate the day."
        />
      ) : (
        <div className="table-container">
          <table className="data-table">
            <thead>
              <tr>
                <th>Employee</th>
                <th>Branch</th>
                <th>Department</th>
                <th>Why</th>
              </tr>
            </thead>
            <tbody>
              {cards.map((card) => (
                <BoardRow key={`${card.bucket}-${card.employee_id}`} card={card} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function BoardRow({ card }: { card: LiveBoardCard }) {
  return (
    <tr>
      <td>
        <div style={{ fontWeight: 600 }}>{card.full_name}</div>
        <div style={{ color: "var(--text-muted)", fontSize: "0.8rem" }}>{card.employee_code}</div>
      </td>
      <td>{card.branch_name || "–"}</td>
      <td>{card.department_name || "–"}</td>
      <td>
        <Badge variant={TONE[card.bucket] ?? "info"} size="sm">
          {card.detail}
        </Badge>
      </td>
    </tr>
  );
}
