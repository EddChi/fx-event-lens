import { Link } from "react-router";
import type { UpcomingEvent } from "../api";
import { ukDay, ukTime } from "../time";
import Countdown from "./Countdown";
import ImpactBadge from "./ImpactBadge";
import PastReleasesButton from "./PastReleases";
import styles from "./EventTable.module.css";

interface Props {
  events: UpcomingEvent[];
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

/** Upcoming events grouped by day. Below 640px each row becomes a small card. */
export default function EventTable({ events, now }: Props) {
  const next = events.find((e) => Date.parse(e.release_at_utc) >= now.getTime());
  return (
    <table className={styles.table}>
      <caption className="visually-hidden">Upcoming events, times in UK time</caption>
      <thead>
        <tr>
          <th scope="col">Time</th>
          <th scope="col">Starts</th>
          <th scope="col">Ccy</th>
          <th scope="col">Impact</th>
          <th scope="col">Event</th>
          <th scope="col" className="num">
            Forecast
          </th>
          <th scope="col" className="num">
            Previous
          </th>
        </tr>
      </thead>
      {groupByDay(events).map(([day, rows]) => (
        <tbody key={day}>
          <tr className={styles.day}>
            <th scope="rowgroup" colSpan={7}>
              {day}
            </th>
          </tr>
          {rows.map((e) => {
            const isNext = e === next;
            const past = Date.parse(e.release_at_utc) < now.getTime();
            return (
              <tr
                key={`${e.release_at_utc}-${e.currency}-${e.title}`}
                className={`${styles.row} ${isNext ? styles.next : ""} ${past ? styles.past : ""}`}
              >
                <td data-label="Time" className={styles.time}>
                  {ukTime(e.release_at_utc)}
                </td>
                <td data-label="Starts" className={styles.starts}>
                  {isNext && <span className={styles.nextTag}>Next</span>}
                  <Countdown iso={e.release_at_utc} now={now} />
                </td>
                <td data-label="Ccy" className={styles.ccy}>
                  {e.currency}
                </td>
                <td data-label="Impact" className={styles.impact}>
                  <ImpactBadge impact={e.impact} />
                </td>
                <td data-label="Event" className={styles.title}>
                  <span>{e.title}</span>
                  {e.event_code && (
                    <Link
                      to={`/events/${e.event_code}`}
                      className={styles.history}
                      aria-label={`History of ${e.title}`}
                    >
                      History
                    </Link>
                  )}
                  {e.event_code && <PastReleasesButton code={e.event_code} title={e.title} />}
                </td>
                <td data-label="Forecast" className="num">
                  {e.forecast ?? "-"}
                </td>
                <td data-label="Previous" className="num">
                  {e.previous ?? "-"}
                </td>
              </tr>
            );
          })}
        </tbody>
      ))}
    </table>
  );
}
