import { useState } from "react";
import type { EventSummary, UpcomingEvent } from "../api";
import Converting from "../components/Converting";
import ComingUp, { COMING_UP_WEEKS } from "../components/ComingUp";
import DataState from "../components/DataState";
import Expect from "../components/Expect";
import EventTable from "../components/EventTable";
import Freshness from "../components/Freshness";
import Headlines from "../components/Headlines";
import NextRelease from "../components/NextRelease";
import SegmentedControl from "../components/SegmentedControl";
import { nextRelease, nextWithMoves } from "../nextRelease";
import { usePair } from "../pair";
import { usePageTitle } from "../usePageTitle";
import { useApi, useNow } from "../useApi";
import styles from "./ThisWeek.module.css";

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
  const week = useApi<UpcomingEvent[]>(`/api/events/upcoming?days=7&ccy=${ccy}&impact=${impacts}`);
  const summaries = useApi<EventSummary[]>(`/api/events?pair=${pair}`);
  const now = useNow();

  // The list works without the typical moves, so it does not wait for them. The band does,
  // or it would first call a tracked event untracked.
  const tracked = summaries.state === "ready" ? summaries.data : [];
  const quiet = week.state === "ready" && week.data.length === 0;
  const drawnThisWeek = week.state === "ready" ? nextWithMoves(week.data, tracked, now) : null;
  // The official dates of the next weeks (spec section 29). Only asked for when the weekly
  // calendar has nothing left, or nothing left that the band could draw.
  const askLater =
    quiet || (week.state === "ready" && tracked.length > 0 && drawnThisWeek === null);
  const later = useApi<UpcomingEvent[]>(
    askLater
      ? `/api/events/scheduled?days=${COMING_UP_WEEKS * 7}&ccy=${ccy}&impact=${impacts}`
      : null,
  );
  const events = quiet ? later : week;
  const next =
    events.state === "ready" && summaries.state !== "loading"
      ? nextRelease(events.data, tracked, now)
      : null;
  const drawn =
    drawnThisWeek ?? (later.state === "ready" ? nextWithMoves(later.data, tracked, now) : null);
  const anyTracked =
    events.state === "ready" &&
    events.data.some((e) => tracked.some((t) => t.code === e.event_code));
  // What the picture in the band shows, so the two go together.
  const expected = next?.event?.reactions ? next.event : drawn?.event;
  const waiting = events.state === "loading" || summaries.state === "loading";

  return (
    <>
      {next ? (
        <NextRelease next={next} drawn={drawn} />
      ) : (
        <h1 className={waiting ? styles.waiting : styles.plainTitle}>This week</h1>
      )}
      {summaries.state !== "loading" && <Converting tracked={tracked} now={now} />}
      {expected && <Expect code={expected.code} name={expected.name} />}
      <div className={styles.layout}>
        <section aria-labelledby="calendar">
          <div className={styles.head}>
            <div>
              <h2 id="calendar">
                {quiet ? `Coming up in the next ${COMING_UP_WEEKS} weeks` : "The next 7 days"}
              </h2>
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
          {quiet ? (
            <ComingUp events={later} tracked={tracked} impacts={impacts} now={now} />
          ) : (
            <DataState result={week} what="events" skeletonRows={6} empty={null}>
              {(data) => (
                <EventTable
                  events={data}
                  tracked={tracked}
                  showImpact={impacts !== "high"}
                  now={now}
                />
              )}
            </DataState>
          )}
          <div className={styles.footnote}>
            {anyTracked && (
              <p className="muted small">
                Typical move: the median size after 60 minutes, ignoring direction, over the
                releases since 2025. Select a row for its past releases.
              </p>
            )}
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
