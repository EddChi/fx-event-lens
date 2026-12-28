import type { EventSummary, UpcomingEvent } from "../api";
import type { Fetched } from "../useApi";
import styles from "./ComingUp.module.css";
import DataState from "./DataState";
import EventTable from "./EventTable";

export const COMING_UP_WEEKS = 5;

interface Props {
  events: Fetched<UpcomingEvent[]>;
  tracked: EventSummary[];
  impacts: string; // "high" or "high,medium"
  now: Date;
}

/** What This Week shows when its calendar has nothing left: the tracked events with an
 * official date in the next few weeks (spec section 29). */
export default function ComingUp({ events, tracked, impacts, now }: Props) {
  return (
    <>
      <p className={styles.note}>
        No {impacts === "high" ? "high-impact" : "high or medium impact"} events left this week, so
        these are the official dates of the events this app tracks. Others, such as the flash PMIs,
        are not listed. Next week&apos;s full calendar and forecasts appear once Forex Factory
        publishes them.
      </p>
      <DataState
        result={events}
        what="coming events"
        empty={
          <p>
            No dates stored yet. Fetch them with <code>fxlens update</code>.
          </p>
        }
      >
        {(data) => (
          <EventTable events={data} tracked={tracked} showImpact={impacts !== "high"} now={now} />
        )}
      </DataState>
    </>
  );
}
