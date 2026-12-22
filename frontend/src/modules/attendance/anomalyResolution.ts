import { ShiftTemplate } from "../../api";

export interface RankedShiftTemplate {
  template: ShiftTemplate;
  matchedCount: number;
  totalPunches: number;
  distanceMinutes: number;
  isBestMatch: boolean;
}

/** Shift an ISO YYYY-MM-DD calendar date by deltaDays without local-TZ drift. */
export function shiftIsoDate(dateStr: string, deltaDays: number): string {
  const dt = new Date(`${dateStr}T00:00:00Z`);
  dt.setUTCDate(dt.getUTCDate() + deltaDays);
  return dt.toISOString().slice(0, 10);
}

/** Build an IST (+05:30) ISO timestamp string for a calendar date and HH:MM time. */
export function buildIstTimestamp(dateStr: string, hhmm: string): string {
  const clean = hhmm.length === 5 ? `${hhmm}:00` : hhmm;
  return `${dateStr}T${clean}+05:30`;
}

/** Extract HH:MM in Asia/Kolkata from an ISO timestamp. */
export function formatIstHHMM(iso: string): string {
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return "09:00";
  return dt.toLocaleTimeString("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function parseTimeParts(timeStr: string): [number, number] {
  const [h, m] = timeStr.split(":");
  return [Number(h) || 0, Number(m) || 0];
}

function istTimeToMs(dateStr: string, timeStr: string, nextDay = false): number {
  const targetDate = nextDay ? shiftIsoDate(dateStr, 1) : dateStr;
  const [hh, mm] = parseTimeParts(timeStr);
  const hhStr = String(hh).padStart(2, "0");
  const mmStr = String(mm).padStart(2, "0");
  return new Date(`${targetDate}T${hhStr}:${mmStr}:00+05:30`).getTime();
}

/**
 * Rank active shift templates by how well their session windows fit the
 * employee's actual punch timestamps on `anchorDate` (IST).
 */
export function rankShiftTemplatesForPunches(
  templates: ShiftTemplate[],
  punchTimesIso: string[],
  anchorDate: string,
): RankedShiftTemplate[] {
  const punchMs = punchTimesIso
    .map((iso) => new Date(iso).getTime())
    .filter((ms) => !Number.isNaN(ms));

  const activeTemplates = templates.filter((t) => t.is_active && t.sessions.length > 0);
  const totalPunches = punchMs.length;

  const scored = activeTemplates.map((template) => {
    const sessions = [...template.sessions].sort((a, b) => a.session_order - b.session_order);
    const windows = sessions.map((s) => {
      const startMs = istTimeToMs(anchorDate, s.start_time, false);
      let endMs: number;
      if (
        template.shift_type === "CONTINUOUS" &&
        template.continuous_duty_hours &&
        sessions.length === 1
      ) {
        endMs = startMs + template.continuous_duty_hours * 3600_000;
      } else {
        const isOvernight = Boolean(s.is_overnight) || s.end_time < s.start_time;
        endMs = istTimeToMs(anchorDate, s.end_time, isOvernight);
      }
      const winStartMs = startMs - (s.pre_window_minutes ?? 60) * 60_000;
      const winEndMs = endMs + (s.post_window_minutes ?? 120) * 60_000;
      return { startMs, endMs, winStartMs, winEndMs };
    });

    let matchedCount = 0;
    let totalDistMs = 0;

    for (const p of punchMs) {
      let matched = false;
      let bestDist = Number.POSITIVE_INFINITY;
      for (const w of windows) {
        if (p >= w.winStartMs && p <= w.winEndMs) {
          matched = true;
        }
        const dStart = Math.abs(p - w.startMs);
        const dEnd = Math.abs(p - w.endMs);
        bestDist = Math.min(bestDist, dStart, dEnd);
      }
      if (matched) matchedCount += 1;
      if (Number.isFinite(bestDist)) totalDistMs += bestDist;
    }

    return {
      template,
      matchedCount,
      totalPunches,
      distanceMinutes: Math.round(totalDistMs / 60_000),
      isBestMatch: false,
    };
  });

  scored.sort((a, b) => {
    if (b.matchedCount !== a.matchedCount) return b.matchedCount - a.matchedCount;
    if (a.distanceMinutes !== b.distanceMinutes) return a.distanceMinutes - b.distanceMinutes;
    return a.template.code.localeCompare(b.template.code);
  });

  if (scored.length > 0 && scored[0].matchedCount > 0) {
    scored[0].isBestMatch = true;
  }

  return scored;
}

