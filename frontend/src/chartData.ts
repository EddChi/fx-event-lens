import type { Candle } from "./api";

export const PIP = 0.0001; // GBP/USD and EUR/USD

export interface Bar {
  time: number; // Unix seconds, candle start
  open: number;
  high: number;
  low: number;
  close: number;
}

export function toBars(candles: Candle[]): Bar[] {
  return candles.map((c) => ({
    time: Date.parse(c.ts_utc) / 1000,
    open: c.o,
    high: c.h,
    low: c.l,
    close: c.c,
  }));
}

/** Baseline B: close of the M1 candle stamped one minute before the release (spec 6.2).
 * Only defined for M1 data. */
export function baseline(
  candles: Candle[],
  releaseIso: string,
  granularity: string,
): number | null {
  if (granularity !== "M1") return null;
  const target = Date.parse(releaseIso) - 60_000;
  const candle = candles.find((c) => Date.parse(c.ts_utc) === target);
  return candle ? candle.c : null;
}

/** "+19.3", "-44.7" or "-" for a missing value. */
export function formatPips(value: number | null): string {
  if (value === null) return "-";
  return `${value > 0 ? "+" : ""}${value.toFixed(1)}`;
}
