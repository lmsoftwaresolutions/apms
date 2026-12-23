import { describe, expect, it } from "vitest";
import { ShiftTemplate } from "../../api";
import {
  buildIstTimestamp,
  rankShiftTemplatesForPunches,
  shiftIsoDate,
} from "./anomalyResolution";

function makeTemplate(
  id: string,
  code: string,
  startTime: string,
  endTime: string,
  isOvernight = false,
): ShiftTemplate {
  return {
    id,
    tenant_id: "t1",
    code,
    name: code,
    shift_type: isOvernight ? "OVERNIGHT" : "FIXED",
    continuous_duty_hours: null,
    half_day_minutes: 240,
    color_code: "#2563eb",
    is_active: true,
    is_overnight: isOvernight,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
    sessions: [
      {
        id: "s1",
        session_order: 1,
        name: "Main",
        start_time: startTime,
        end_time: endTime,
        pre_window_minutes: 60,
        post_window_minutes: 120,
        min_presence_ratio: "0.5",
        break_duration_minutes: 0,
        is_overnight: isOvernight,
      },
    ],
  };
}

describe("anomalyResolution", () => {
  it("shifts ISO calendar dates without timezone drift", () => {
    expect(shiftIsoDate("2026-12-01", -1)).toBe("2026-11-30");
    expect(shiftIsoDate("2026-12-31", 1)).toBe("2027-01-01");
  });

  it("ranks evening shift as best match when punches are 14:02 and 23:05 IST", () => {
    const morning = makeTemplate("1", "MORNING", "09:00:00", "18:00:00");
    const evening = makeTemplate("2", "EVENING", "14:00:00", "23:00:00");
    const night = makeTemplate("3", "NIGHT", "22:00:00", "06:00:00", true);

    const punches = [
      buildIstTimestamp("2026-12-20", "14:02"),
      buildIstTimestamp("2026-12-20", "23:05"),
    ];

    const ranked = rankShiftTemplatesForPunches([morning, evening, night], punches, "2026-12-20");
    expect(ranked[0].template.code).toBe("EVENING");
    expect(ranked[0].matchedCount).toBe(2);
    expect(ranked[0].isBestMatch).toBe(true);
  });

  it("ranks overnight shift as best match for cross-midnight punches", () => {
    const morning = makeTemplate("1", "MORNING", "09:00:00", "18:00:00");
    const night = makeTemplate("2", "NIGHT", "22:00:00", "06:00:00", true);

    const punches = [
      buildIstTimestamp("2026-12-20", "22:05"),
      buildIstTimestamp("2026-12-21", "06:10"),
    ];

    const ranked = rankShiftTemplatesForPunches([morning, night], punches, "2026-12-20");
    expect(ranked[0].template.code).toBe("NIGHT");
    expect(ranked[0].matchedCount).toBe(2);
    expect(ranked[0].isBestMatch).toBe(true);
  });
});
