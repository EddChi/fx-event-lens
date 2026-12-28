import { describe, expect, it } from "vitest";
import type { PastRelease } from "./api";
import { followThrough, summarise, summariseFollowThrough } from "./stats";

function release(t60: number | null, metrics = true): PastRelease {
  return {
    occurrence_id: 1,
    release_at_utc: "2026-12-10T13:30:00Z",
    actual: null,
    actual_published: null,
    surprise: null,
    forecast: null,
    previous: null,
    unit: null,
    shared_with: [],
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

describe("followThrough", () => {
  it("matches the 10 Dec 2026 CPI check from M1", () => {
    expect(followThrough(-9.1, -43.7)).toBe("kept");
  });

  it("classifies each outcome", () => {
    expect(followThrough(8, 8)).toBe("kept");
    expect(followThrough(8, 3)).toBe("gave-back");
    expect(followThrough(-8, -2)).toBe("gave-back");
    expect(followThrough(8, -1)).toBe("reversed");
    expect(followThrough(-8, 0)).toBe("reversed");
  });

  it("treats a first move under 5 pips as unclear", () => {
    expect(followThrough(4.9, 30)).toBe("unclear");
    expect(followThrough(-5, -6)).toBe("kept");
  });

  it("returns null when a value is missing", () => {
    expect(followThrough(null, 10)).toBeNull();
    expect(followThrough(10, null)).toBeNull();
  });
});

describe("summariseFollowThrough", () => {
  function moves(t1: number | null, t60: number | null): PastRelease {
    const r = release(t60);
    return { ...r, metrics: { ...r.metrics!, pips_t1: t1 } };
  }

  it("counts outcomes and leaves out missing values", () => {
    const releases = [
      moves(-9.1, -43.7),
      moves(10, 4),
      moves(-6, 12),
      moves(2, 20),
      moves(null, 5),
      release(0, false),
    ];
    expect(summariseFollowThrough(releases, "1", "pips_t60")).toEqual({
      clear: 3,
      kept: 1,
      gaveBack: 1,
      reversed: 1,
      unclear: 1,
    });
  });

  it("can measure the first move at 5 minutes", () => {
    const r = release(-20);
    const quietFirstMinute = { ...r, metrics: { ...r.metrics!, pips_t1: 1, pips_t5: -8 } };
    expect(summariseFollowThrough([quietFirstMinute], "1", "pips_t60").unclear).toBe(1);
    expect(summariseFollowThrough([quietFirstMinute], "5", "pips_t60").kept).toBe(1);
  });
});
