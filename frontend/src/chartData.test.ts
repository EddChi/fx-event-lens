import { describe, expect, it } from "vitest";
import type { Candle } from "./api";
import { baseline, formatPips, toBars } from "./chartData";

function candle(ts: string, c: number): Candle {
  return { ts_utc: ts, o: c, h: c, l: c, c, bid_c: null, ask_c: null, volume: 1, complete: true };
}

const candles = [
  candle("2026-12-10T13:28:00Z", 1.3025),
  candle("2026-12-10T13:29:00Z", 1.30239),
  candle("2026-12-10T13:30:00Z", 1.30148),
];

describe("chart data", () => {
  it("converts candles to Unix-second bars", () => {
    expect(toBars(candles)[1]).toEqual({
      time: 1796909340,
      open: 1.30239,
      high: 1.30239,
      low: 1.30239,
      close: 1.30239,
    });
  });

  it("takes the baseline from the minute before the release, M1 only", () => {
    expect(baseline(candles, "2026-12-10T13:30:00Z", "M1")).toBe(1.30239);
    expect(baseline(candles, "2026-12-10T13:30:00Z", "S5")).toBeNull();
    expect(baseline(candles.slice(2), "2026-12-10T13:30:00Z", "M1")).toBeNull();
  });

  it("formats pips with a sign", () => {
    expect(formatPips(19.3)).toBe("+19.3");
    expect(formatPips(-44.7)).toBe("-44.7");
    expect(formatPips(0)).toBe("0.0");
    expect(formatPips(null)).toBe("-");
  });
});

describe("chart data from the USD side", () => {
  const c: Candle = { ts_utc: "2026-12-10T13:30:00Z", o: 1.25, h: 1.28, l: 1.24, c: 1.26, bid_c: null, ask_c: null, volume: 1, complete: true }; // prettier-ignore

  it("shows 1 / price, so the old low becomes the high", () => {
    const [bar] = toBars([c], true);
    expect(bar.open).toBeCloseTo(0.8, 10);
    expect(bar.high).toBeCloseTo(1 / 1.24, 10);
    expect(bar.low).toBeCloseTo(1 / 1.28, 10);
    expect(bar.close).toBeCloseTo(1 / 1.26, 10);
    expect(bar.high).toBeGreaterThan(bar.low);
  });

  it("flips the baseline too", () => {
    expect(baseline(candles, "2026-12-10T13:30:00Z", "M1", true)).toBeCloseTo(1 / 1.30239, 10);
  });
});
