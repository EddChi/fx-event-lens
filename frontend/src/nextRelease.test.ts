import { describe, expect, it } from "vitest";
import type { EventSummary, UpcomingEvent } from "./api";
import { nextRelease, shortName, summarisePaths } from "./nextRelease";

const line = (at: string, title: string, code: string | null) =>
  ({ release_at_utc: at, title, event_code: code }) as UpcomingEvent;
const tracked = (code: string, size: number | null) =>
  ({ code, median_size_t60: size }) as EventSummary;

describe("nextRelease", () => {
  const now = new Date("2026-12-15T13:00:00Z");
  const events = [
    line("2026-12-15T07:00:00Z", "Unemployment Rate", "UK_LABOUR"),
    line("2026-12-15T13:30:00Z", "Retail Sales m/m", "US_RETAIL"),
    line("2026-12-15T13:30:00Z", "CPI m/m", "US_CPI"),
    line("2026-12-15T14:45:00Z", "Flash Services PMI", null),
  ];

  it("skips what is already out and leads with the biggest mover", () => {
    const next = nextRelease(events, [tracked("US_RETAIL", 10), tracked("US_CPI", 24)], now);
    expect(next?.at).toBe("2026-12-15T13:30:00Z");
    expect(next?.lines.map((e) => e.title)).toEqual(["Retail Sales m/m", "CPI m/m"]);
    expect(next?.event?.code).toBe("US_CPI");
  });

  it("has no event when none of the lines is tracked, and is null at the end", () => {
    expect(nextRelease(events.slice(3), [tracked("US_CPI", 24)], now)?.event).toBeNull();
    expect(nextRelease(events.slice(0, 1), [], now)).toBeNull();
  });
});

describe("summarisePaths", () => {
  it("takes the median size at each minute and leaves missing prices out", () => {
    const release = (moves: (number | null)[]) => ({ occurrence_id: 1, release_at_utc: "", moves });
    const s = summarisePaths([release([0, -10]), release([null, 20]), release([4, null])]);
    expect(s).toEqual({ typical: [2, 15], end: 15, up: 1, down: 1 });
  });
});

it("shortName drops the detail in brackets", () => {
  expect(shortName("CPI (headline and core)")).toBe("CPI");
  expect(shortName("Non-Farm Payrolls")).toBe("Non-Farm Payrolls");
});
