// What the band at the top of This Week shows (spec section 31).
import type { EventPaths, EventSummary, UpcomingEvent } from "./api";

export interface NextRelease {
  at: string;
  lines: UpcomingEvent[]; // everything out at that moment
  event: EventSummary | null; // the tracked event among them, the biggest mover if several
}

/** The next moment something is released, or null if nothing is left in the list. */
export function nextRelease(
  events: UpcomingEvent[],
  tracked: EventSummary[],
  now: Date,
): NextRelease | null {
  const first = events.find((e) => Date.parse(e.release_at_utc) >= now.getTime());
  if (!first) return null;
  const lines = events.filter((e) => e.release_at_utc === first.release_at_utc);
  const candidates = tracked
    .filter((t) => lines.some((e) => e.event_code === t.code))
    .sort((a, b) => (b.median_size_t60 ?? 0) - (a.median_size_t60 ?? 0));
  return { at: first.release_at_utc, lines, event: candidates[0] ?? null };
}

/** The next release of a tracked event that has past moves to draw, or null. */
export function nextWithMoves(
  events: UpcomingEvent[],
  tracked: EventSummary[],
  now: Date,
): NextRelease | null {
  const drawn = tracked.filter((t) => t.reactions > 0);
  return nextRelease(
    events.filter((e) => drawn.some((t) => t.code === e.event_code)),
    drawn,
    now,
  );
}

/** "CPI (headline and core)" -> "CPI": the detail in brackets is left for smaller text. */
export function shortName(name: string): string {
  return name.replace(/\s*\(.*\)$/, "");
}

export function median(values: number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

export interface PathSummary {
  /** Median size of the move at each minute, ignoring direction: half were smaller. */
  typical: (number | null)[];
  end: number | null; // the last value of `typical`
  up: number; // releases higher at the last minute than before the release
  down: number;
}

export function summarisePaths(releases: EventPaths["releases"]): PathSummary {
  const minutes = releases[0]?.moves.length ?? 0;
  const typical = Array.from({ length: minutes }, (_, i) =>
    median(releases.flatMap((r) => (r.moves[i] === null ? [] : [Math.abs(r.moves[i])]))),
  );
  const ends = releases.map((r) => r.moves[minutes - 1] ?? 0);
  return {
    typical,
    end: typical[minutes - 1] ?? null,
    up: ends.filter((v) => v > 0).length,
    down: ends.filter((v) => v < 0).length,
  };
}

/** How this release's move by the last minute ranks by size, ignoring direction: bigger
 * than `smaller` of the `others` that have a price there. Null when it has none itself. */
export function rank(
  releases: EventPaths["releases"],
  id: number,
): { smaller: number; others: number } | null {
  const sizes = new Map<number, number>();
  for (const r of releases) {
    const move = r.moves[r.moves.length - 1];
    if (typeof move === "number") sizes.set(r.occurrence_id, Math.abs(move));
  }
  const own = sizes.get(id);
  if (own === undefined || sizes.size < 2) return null;
  const smaller = [...sizes.values()].filter((size) => size < own).length;
  return { smaller, others: sizes.size - 1 };
}
