import type { Metrics, PastRelease } from "./api";
import { median as medianOf } from "./nextRelease";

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

/** The median size of the move after 60 minutes, ignoring direction: what the site calls
 * the typical move. Null when no release has one. */
export function typicalMove(releases: PastRelease[]): number | null {
  const sizes = releases.flatMap((r) =>
    typeof r.metrics?.pips_t60 === "number" ? [Math.abs(r.metrics.pips_t60)] : [],
  );
  const size = medianOf(sizes);
  return size === null ? null : round1(size);
}

/** Releases from this moment on count towards the usual figures, as in the backend's
 * fxlens/recent.py. */
const RECENT_FROM = Date.parse("2025-01-01T00:00:00Z");
/** With fewer other releases than this, "usual" means nothing. */
const FEWEST = 5;

export type Size = "smaller" | "usual" | "bigger";

export interface Compared {
  times: number; // the size of this move as a multiple of the typical one
  typical: number; // pips
  others: number; // the releases it is compared with
  size: Size;
}

/** This release's move after 60 minutes against the typical one of the event's other releases
 * since 2025. Within a quarter of the typical size either way counts as usual. */
export function compareSize(release: PastRelease, all: PastRelease[]): Compared | null {
  const move = release.metrics?.pips_t60 ?? null;
  const others = all.filter(
    (r) =>
      r.occurrence_id !== release.occurrence_id &&
      typeof r.metrics?.pips_t60 === "number" &&
      Date.parse(r.release_at_utc) >= RECENT_FROM,
  );
  const typical = typicalMove(others);
  if (move === null || !typical || others.length < FEWEST) return null;
  const times = Math.abs(move) / typical;
  const size = times >= 1.25 ? "bigger" : times <= 0.8 ? "smaller" : "usual";
  return { times, typical, others: others.length, size };
}

/** Same rules as backend/src/fxlens/domain/follow_through.py (Telegram summaries).
 * A first move smaller than this, in pips, counts as no clear first move. It is about the
 * spread at release time (4.6 pips on 10 Dec 2026 CPI), so smaller moves are noise. */
export const CLEAR_MOVE_PIPS = 5;

export type FollowThrough = "kept" | "gave-back" | "reversed" | "unclear";

export const FOLLOW_THROUGH_LABEL: Record<FollowThrough, string> = {
  kept: "Kept going",
  "gave-back": "Gave some back",
  reversed: "Reversed",
  unclear: "No clear first move",
};

/** What happened to the first move by a later horizon. The first move is a close after the
 * release (pips_t1 or pips_t5), not the wick: M1 candles do not say whether the high
 * or the low came first inside the release minute. Null when a value is missing.
 *
 * - kept: same direction as the first move and at least as far
 * - gave-back: same direction but smaller
 * - reversed: back to or past the price before the release */
export function followThrough(first: number | null, later: number | null): FollowThrough | null {
  if (first === null || later === null) return null;
  if (Math.abs(first) < CLEAR_MOVE_PIPS) return "unclear";
  if (Math.sign(later) !== Math.sign(first)) return "reversed";
  return Math.abs(later) >= Math.abs(first) ? "kept" : "gave-back";
}

/** Where the first move is measured: 1 minute after the release by default, or 5 minutes
 * for events whose first minute is often quiet. */
export const FIRST_MOVE_MINUTES = ["1", "5"] as const;
export type FirstMoveMinutes = (typeof FIRST_MOVE_MINUTES)[number];

export function firstMoveKey(minutes: FirstMoveMinutes): "pips_t1" | "pips_t5" {
  return minutes === "1" ? "pips_t1" : "pips_t5";
}

export type LaterKey = "pips_t15" | "pips_t60";

export const FOLLOW_THROUGH_ROWS: [LaterKey, string][] = [
  ["pips_t15", "By 15 min"],
  ["pips_t60", "By 60 min"],
];

export interface FollowThroughSummary {
  clear: number; // releases with a clear first move and a value at the horizon
  kept: number;
  gaveBack: number;
  reversed: number;
  unclear: number;
}

/** Counts of each outcome across releases. Releases with a missing value are left out. */
export function summariseFollowThrough(
  releases: PastRelease[],
  first: FirstMoveMinutes,
  key: LaterKey,
): FollowThroughSummary {
  const s: FollowThroughSummary = { clear: 0, kept: 0, gaveBack: 0, reversed: 0, unclear: 0 };
  for (const r of releases) {
    const outcome = r.metrics
      ? followThrough(r.metrics[firstMoveKey(first)], r.metrics[key])
      : null;
    if (outcome === null) continue;
    if (outcome === "unclear") {
      s.unclear += 1;
      continue;
    }
    s.clear += 1;
    if (outcome === "kept") s.kept += 1;
    else if (outcome === "gave-back") s.gaveBack += 1;
    else s.reversed += 1;
  }
  return s;
}
