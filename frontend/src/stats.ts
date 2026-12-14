import type { Metrics, PastRelease } from "./api";

export type MetricKey = "pips_t1" | "pips_t5" | "pips_t15" | "pips_t60" | "range_60";

export const STAT_ROWS: [MetricKey, string][] = [
  ["pips_t1", "After 1 min"],
  ["pips_t5", "After 5 min"],
  ["pips_t15", "After 15 min"],
  ["pips_t60", "After 60 min"],
  ["range_60", "Range in 60 min"],
];

export interface Summary {
  count: number; // releases with a value
  mean: number | null;
  meanAbs: number | null; // typical size of the move, ignoring direction
  median: number | null;
  up: number;
  down: number;
}

function round1(x: number): number {
  return Math.round(x * 10) / 10;
}

/** Summary of one metric across releases. Releases without a value are left out. */
export function summarise(releases: PastRelease[], key: MetricKey): Summary {
  const values = releases
    .map((r) => (r.metrics ? (r.metrics[key as keyof Metrics] as number | null) : null))
    .filter((v): v is number => v !== null);
  if (values.length === 0) {
    return { count: 0, mean: null, meanAbs: null, median: null, up: 0, down: 0 };
  }
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const median = sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  const sum = values.reduce((a, b) => a + b, 0);
  const sumAbs = values.reduce((a, b) => a + Math.abs(b), 0);
  return {
    count: values.length,
    mean: round1(sum / values.length),
    meanAbs: round1(sumAbs / values.length),
    median: round1(median),
    up: values.filter((v) => v > 0).length,
    down: values.filter((v) => v < 0).length,
  };
}
