import { useState } from "react";
import type { EventSummary, UpcomingEvent } from "../api";
import DataState from "../components/DataState";
import EventTable from "../components/EventTable";
import Freshness from "../components/Freshness";
import Headlines from "../components/Headlines";
import NextRelease from "../components/NextRelease";
import SegmentedControl from "../components/SegmentedControl";
import { nextRelease, nextWithMoves } from "../nextRelease";
import { usePair } from "../pair";
import { weeksAhead } from "../time";
import { usePageTitle } from "../usePageTitle";
import { useApi, useNow } from "../useApi";
import styles from "./ThisWeek.module.css";

const WEEKS = 5; // this week, the next and three more
const IMPACTS = ["high", "high,medium"] as const;
type Impacts = (typeof IMPACTS)[number];
const IMPACT_LABELS: Record<Impacts, string> = { high: "High", "high,medium": "High + medium" };

export default function ThisWeek() {
  // The pair's two currencies, USD first: USD and GBP, or USD and EUR.
  const { pair } = usePair();
  const [other, usd] = pair.split("_");
  usePageTitle("This week");
  const ccy = `${usd},${other}`;
  const [impacts, setImpacts] = useState<Impacts>("high");
  const events = useApi<UpcomingEvent[]>(
    `/api/events/upcoming?days=${WEEKS * 7}&ccy=${ccy}&impact=${impacts}`,
  );
  const summaries = useApi<EventSummary[]>(`/api/events?pair=${pair}`);
  const now = useNow();

  // The list works without the typical moves, so it does not wait for them. The band does,
  // or it would first call a tracked event untracked.
  const tracked = summaries.state === "ready" ? summaries.data : [];
  const next =
    events.state === "ready" && summaries.state !== "loading"
      ? nextRelease(events.data, tracked, now)
      : null;
  const drawn = events.state === "ready" ? nextWithMoves(events.data, tracked, now) : null;
  const anyTracked =
    events.state === "ready" &&
    events.data.some((e) => tracked.some((t) => t.code === e.event_code));
  const waiting = events.state === "loading" || summaries.state === "loading";

  return (
    <>
      {next ? (
        <NextRelease next={next} drawn={drawn} />
      ) : (
        <h1 className={waiting ? styles.waiting : styles.plainTitle}>This week</h1>
      )}
      <div className={styles.layout}>
        <section aria-labelledby="calendar">
          <div className={styles.head}>
            <div>
              <h2 id="calendar">Coming up</h2>
              <p className="muted">
                {impacts === "high" && "High-impact "}
                {usd} and {other} events, in UK time.
              </p>
            </div>
            <SegmentedControl
              label="Impact"
              options={IMPACTS}
              value={impacts}
              onChange={setImpacts}
              format={(v) => IMPACT_LABELS[v]}
            />
          </div>
          <DataState
            result={events}
            what="events"
            skeletonRows={6}
            empty={
              <p>
                No dates stored yet. Fetch them with <code>fxlens update</code>.
              </p>
            }
          >
            {(data) => (
              <EventTable
                // The last of the days asked for can start a week of its own, cut short.
                events={data.filter((e) => weeksAhead(e.release_at_utc, now) < WEEKS)}
                tracked={tracked}
                showImpact={impacts !== "high"}
                now={now}
              />
            )}
          </DataState>
          <div className={styles.footnote}>
            {anyTracked && (
              <p className="muted small">
                Typical move: the median size after 60 minutes, ignoring direction, over the
                releases since 2025. Select a row for its past releases.
              </p>
            )}
            <p className="muted small">
              Forecasts and events this app does not track, such as speeches, appear once Forex
              Factory publishes that week. Until then these are the official dates.
            </p>
            <Freshness command="ingest calendar" label="Calendar fetched" />
          </div>
        </section>
        <aside aria-labelledby="headlines">
          <h2 id="headlines">Headlines</h2>
          <Headlines key={ccy} currencies={[usd, other]} />
        </aside>
      </div>
    </>
  );
}
