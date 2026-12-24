import type { UpcomingEvent } from "../api";
import { useApi } from "../useApi";
import styles from "./ComingUp.module.css";
import DataState from "./DataState";
import EventTable from "./EventTable";

const WEEKS = 5;

interface Props {
  ccy: string; // "USD,GBP"
  impacts: string; // "high" or "high,medium"
  now: Date;
}

/** What This Week shows when its calendar has nothing left: the tracked events with an
 * official date in the next few weeks (spec section 29). */
export default function ComingUp({ ccy, impacts, now }: Props) {
  const events = useApi<UpcomingEvent[]>(
    `/api/events/scheduled?days=${WEEKS * 7}&ccy=${ccy}&impact=${impacts}`,
  );
  return (
    <>
      <p className={styles.note}>
        No {impacts === "high" ? "high-impact" : "high or medium impact"} events left this week. The
        free calendar only covers the current week, so next week&apos;s events and forecasts appear
        once Forex Factory publishes them.
      </p>
      <h2 className={styles.heading}>Coming up in the next {WEEKS} weeks</h2>
      <p className={`muted small ${styles.note}`}>
        Official dates for the events this app tracks. Other events, such as ISM, are not listed.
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
        {(data) => <EventTable events={data} now={now} />}
      </DataState>
    </>
  );
}
