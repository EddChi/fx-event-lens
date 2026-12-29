import { Fragment, useState, type MouseEvent } from "react";
import { Link } from "react-router";
import type { EventSummary, UpcomingEvent } from "../api";
import { relativeDay, ukDay, ukTime, weekLabel, weeksAhead } from "../time";
import ImpactBadge from "./ImpactBadge";
import { PastReleasesDialog } from "./PastReleases";
import styles from "./EventTable.module.css";

interface Props {
  events: UpcomingEvent[];
  tracked: EventSummary[]; // for the typical move; empty while it loads
  showImpact: boolean; // false when the list only holds one impact, which would repeat a word
  now: Date;
}

function groupByDay(events: UpcomingEvent[]): [string, UpcomingEvent[]][] {
  const days = new Map<string, UpcomingEvent[]>();
  for (const e of events) {
    const day = ukDay(e.release_at_utc);
    days.set(day, [...(days.get(day) ?? []), e]);
  }
  return [...days.entries()];
}

/** This week and the next, also when nothing is listed, then each week that has events. */
function groupByWeek(events: UpcomingEvent[], now: Date): [number, UpcomingEvent[]][] {
  const weeks = new Map<number, UpcomingEvent[]>([
    [0, []],
    [1, []],
  ]);
  for (const e of events) {
    const week = weeksAhead(e.release_at_utc, now);
    weeks.set(week, [...(weeks.get(week) ?? []), e]);
  }
  return [...weeks.entries()].sort(([a], [b]) => a - b);
}

/** The median move after 60 minutes, as a figure and a bar against the biggest listed. */
function TypicalMove({ pips, most }: { pips: number; most: number }) {
  return (
    <span className={styles.move}>
      <span className={styles.pips}>{pips.toFixed(0)} pips</span>
      <span className={styles.bar} aria-hidden="true">
        <span style={{ width: `${(pips / most) * 100}%` }} />
      </span>
    </span>
  );
}

/** Upcoming events grouped by week and day. Below 860px each row becomes a small card. Clicking a
 * row anywhere but its link opens the event's past releases; the arrow at the end is the
 * same thing as a button, for the keyboard and screen readers. */
export default function EventTable({ events, tracked, showImpact, now }: Props) {
  const [open, setOpen] = useState<{ code: string; title: string } | null>(null);
  const next = events.find((e) => Date.parse(e.release_at_utc) >= now.getTime());
  const byCode = new Map(tracked.map((t) => [t.code, t]));
  const most = Math.max(
    1,
    ...events.map((e) => byCode.get(e.event_code ?? "")?.median_size_t60 ?? 0),
  );
  const figures = events.some((e) => e.forecast || e.previous);
  const moves = events.some((e) => byCode.get(e.event_code ?? "")?.median_size_t60);
  const columns = 4 + Number(showImpact) + Number(moves) + (figures ? 2 : 0);
  return (
    <>
      <table className={styles.table}>
        <caption className="visually-hidden">Upcoming events, times in UK time</caption>
        <thead>
          <tr>
            <th scope="col">Day</th>
            <th scope="col">Time</th>
            <th scope="col">Event</th>
            {showImpact && <th scope="col">Impact</th>}
            {moves && <th scope="col">Typical move</th>}
            {figures && (
              <>
                <th scope="col" className="num">
                  Forecast
                </th>
                <th scope="col" className="num">
                  Previous
                </th>
              </>
            )}
            <th scope="col">
              <span className="visually-hidden">Past releases</span>
            </th>
          </tr>
        </thead>
        {groupByWeek(events, now).map(([week, listed]) => (
          <Fragment key={week}>
            <tbody className={styles.week}>
              <tr>
                <th scope="rowgroup" colSpan={columns}>
                  {weekLabel(week, now)}
                </th>
              </tr>
              {listed.length === 0 && (
                <tr>
                  <td colSpan={columns} className={styles.none}>
                    {week === 0 ? "Nothing left this week." : "Nothing listed yet."}
                  </td>
                </tr>
              )}
            </tbody>
            {groupByDay(listed).map(([day, rows]) => (
              <tbody key={day}>
                {rows.map((e, i) => {
                  const noFigures = !e.forecast && !e.previous;
                  const past = Date.parse(e.release_at_utc) < now.getTime();
                  const sameTime = rows[i - 1]?.release_at_utc === e.release_at_utc;
                  // Several lines can belong to one release: its move and button go on the first.
                  const repeat = rows
                    .slice(0, i)
                    .some(
                      (r) => r.event_code === e.event_code && r.release_at_utc === e.release_at_utc,
                    );
                  const event = byCode.get(e.event_code ?? "");
                  const show = () =>
                    e.event_code && setOpen({ code: e.event_code, title: event?.name ?? e.title });
                  const pips = repeat ? null : event?.median_size_t60;
                  return (
                    <tr
                      key={`${e.release_at_utc}-${e.currency}-${e.title}`}
                      className={`${styles.row} ${sameTime ? styles.sameTime : ""} ${past ? styles.past : ""} ${noFigures ? styles.noFigures : ""} ${e.event_code ? styles.opens : ""}`}
                      onClick={(click: MouseEvent) => {
                        if (!(click.target as Element).closest("a, button")) show();
                      }}
                    >
                      {i === 0 && (
                        <th scope="rowgroup" rowSpan={rows.length} className={styles.day}>
                          {day} <span>{relativeDay(e.release_at_utc, now)}</span>
                        </th>
                      )}
                      <td className={styles.time}>
                        {sameTime ? (
                          <span className="visually-hidden">{ukTime(e.release_at_utc)}</span>
                        ) : (
                          ukTime(e.release_at_utc)
                        )}
                      </td>
                      <td className={styles.title}>
                        <span className={styles.ccy}>{e.currency}</span>{" "}
                        {e.event_code ? (
                          <Link to={`/events/${e.event_code}`} aria-label={`History of ${e.title}`}>
                            {e.title}
                          </Link>
                        ) : (
                          <span>{e.title}</span>
                        )}
                        {e === next && <span className={styles.nextTag}>Next</span>}
                      </td>
                      {showImpact && (
                        <td className={styles.impact}>
                          <ImpactBadge impact={e.impact} />
                        </td>
                      )}
                      {moves && (
                        <td className={styles.typical}>
                          {pips ? <TypicalMove pips={pips} most={most} /> : null}
                        </td>
                      )}
                      {figures && (
                        <>
                          <td data-label="Forecast" className={`num ${styles.forecast}`}>
                            {e.forecast ?? (noFigures ? null : <span className="muted">-</span>)}
                          </td>
                          <td data-label="Previous" className={`num ${styles.previous}`}>
                            {e.previous ?? (noFigures ? null : <span className="muted">-</span>)}
                          </td>
                        </>
                      )}
                      <td className={styles.more}>
                        {e.event_code && !repeat && (
                          <button
                            type="button"
                            className={styles.open}
                            onClick={show}
                            aria-haspopup="dialog"
                            aria-label={`Past releases of ${event?.name ?? e.title}`}
                          >
                            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
                              <path d="M6 3l5 5-5 5" />
                            </svg>
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            ))}
          </Fragment>
        ))}
      </table>
      {open && <PastReleasesDialog {...open} onClose={() => setOpen(null)} />}
    </>
  );
}
