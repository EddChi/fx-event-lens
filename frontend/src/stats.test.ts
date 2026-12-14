import { describe, expect, it } from "vitest";
import type { PastRelease } from "./api";
import { summarise } from "./stats";

function release(t60: number | null, metrics = true): PastRelease {
  return {
    occurrence_id: 1,
    release_at_utc: "2026-12-10T13:30:00Z",
    actual: null,
    forecast: null,
    previous: null,
    unit: null,
    metrics: metrics
      ? {
          instrument: "GBP_USD",
          pips_t1: null,
          pips_t5: null,
          pips_t15: null,
          pips_t60: t60,
          max_up_60: null,
          max_down_60: null,
          range_60: null,
          null_reason: null,
          computed_at: "2026-12-14T00:00:00Z",
        }
      : null,
  };
}

describe("summarise", () => {
  it("works out mean, size, median and direction", () => {
    const s = summarise([release(-43.7), release(10), release(20.5), release(-5)], "pips_t60");
    expect(s).toEqual({ count: 4, mean: -4.6, meanAbs: 19.8, median: 2.5, up: 2, down: 2 });
  });

  it("leaves out releases without a value", () => {
    const s = summarise([release(null), release(3), release(0, false)], "pips_t60");
    expect(s).toEqual({ count: 1, mean: 3, meanAbs: 3, median: 3, up: 1, down: 0 });
  });

  it("handles no values", () => {
    expect(summarise([], "pips_t60").mean).toBeNull();
  });
});
