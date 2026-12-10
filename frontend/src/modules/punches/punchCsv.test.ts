import { describe, expect, it } from "vitest";

import { ingestOutcome, isIstPunchTime, parseCsvPreview } from "./punchCsv";

describe("punch CSV preview", () => {
  it("accepts the same naive IST timestamps as the server adapter", () => {
    expect(isIstPunchTime("2026-11-20 09:00:00")).toBe(true);
    expect(isIstPunchTime("20/11/2026 09:00:00")).toBe(true);
    expect(isIstPunchTime("not-a-time")).toBe(false);
  });

  it("keeps a quoted comma inside the employee code and skips a bad time", () => {
    const rows = parseCsvPreview(
      'employee_code,punch_time,direction\n"EMP,1",2026-11-20 09:00:00,IN\nEMP2,yesterday,OUT\n',
    );
    expect(rows).toEqual([
      {
        line: 2,
        employee_code: "EMP,1",
        punch_time: "2026-11-20 09:00:00",
        direction: "IN",
        valid: true,
      },
      {
        line: 3,
        employee_code: "EMP2",
        punch_time: "yesterday",
        direction: "OUT",
        valid: false,
      },
    ]);
  });

  it("warns when the envelope was already stored", () => {
    expect(
      ingestOutcome({
        raw_envelope_id: "1",
        source: "CSV_BULK",
        total_received: 1,
        active_punches: 0,
        duplicates_ignored: 0,
        unmatched_employees: [],
        is_duplicate: true,
      }).title,
    ).toBe("This exact payload was already stored");
  });
});
