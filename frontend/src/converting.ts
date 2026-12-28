// When the next releases can move the price, for "Converting today?" (spec section 36).
import type { EventSummary, UpcomingEvent } from "./api";
import { shortName } from "./nextRelease";
import { relativeDay, ukTime } from "./time";

const MINUTE = 60_000;
const BEFORE = 10 * MINUTE; // keep clear of the wait before a release as well
const AFTER = 60 * MINUTE; // the hour every typical move on the site is measured over

export interface BusyTime {
  start: number;
  end: number;
  releases: { at: string; names: string[] }[];
  /** The largest typical move among its releases, in pips. Null when none is tracked. */
  pips: number | null;
}

/** The releases as busy times, joined where they overlap. */
export function busyTimes(events: UpcomingEvent[], tracked: EventSummary[]): BusyTime[] {
  const out: BusyTime[] = [];
  const sorted = [...events].sort(
    (a, b) => Date.parse(a.release_at_utc) - Date.parse(b.release_at_utc),
  );
  for (const e of sorted) {
    const at = Date.parse(e.release_at_utc);
    const event = tracked.find((t) => t.code === e.event_code);
    const name = event ? shortName(event.name) : e.title;
    const pips = event?.median_size_t60 ?? null;

    let busy = out.at(-1);
    if (!busy || at - BEFORE > busy.end) {
      busy = { start: at - BEFORE, end: at, releases: [], pips: null };
      out.push(busy);
    }
    busy.end = at + AFTER;
    if (pips !== null) busy.pips = Math.max(busy.pips ?? 0, pips);

    const same = busy.releases.find((r) => Date.parse(r.at) === at);
    if (!same) busy.releases.push({ at: e.release_at_utc, names: [name] });
    else if (!same.names.includes(name)) same.names.push(name);
  }
  return out;
}

/** The busy time that `now` falls in, and the first one still to start. */
export function around(busy: BusyTime[], now: Date) {
  const t = now.getTime();
  return {
    current: busy.find((b) => b.start <= t && t < b.end) ?? null,
    next: busy.find((b) => b.start > t) ?? null,
  };
}

/** What a move is worth on an amount of the pair's first currency, in dollars. */
export function dollars(pips: number, amount: number): string {
  const value = (pips * amount) / 10_000;
  return `$${value.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/** "13:20", or "13:20 tomorrow" for another day. */
export function clock(ms: number, now: Date): string {
  const iso = new Date(ms).toISOString();
  const day = relativeDay(iso, now);
  return day === "Today" ? ukTime(iso) : `${ukTime(iso)} ${day.toLowerCase()}`;
}

/** "11:50 to 13:00", or "Tomorrow, 06:50 to 08:00". */
export function span({ start, end }: BusyTime, now: Date): string {
  const [from, to] = [start, end].map((ms) => new Date(ms).toISOString());
  const day = relativeDay(from, now);
  return `${day === "Tomorrow" ? "Tomorrow, " : ""}${ukTime(from)} to ${ukTime(to)}`;
}
