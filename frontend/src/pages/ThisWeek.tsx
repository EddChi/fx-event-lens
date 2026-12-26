import { useState } from "react";
import type { EventSummary, NewsItem, UpcomingEvent } from "../api";
import ComingUp, { COMING_UP_WEEKS } from "../components/ComingUp";
import DataState from "../components/DataState";
import EventTable from "../components/EventTable";
import Freshness from "../components/Freshness";
import NewsList from "../components/NewsList";
import NextRelease from "../components/NextRelease";
import SegmentedControl from "../components/SegmentedControl";
import { nextRelease } from "../nextRelease";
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
  // Only asked for when the weekly calendar has nothing left (spec section 29).
  const quiet = week.state === "ready" && week.data.length === 0;
  const later = useApi<UpcomingEvent[]>(
    quiet ? `/api/events/scheduled?days=${COMING_UP_WEEKS * 7}&ccy=${ccy}&impact=${impacts}` : null,
  );
  const summaries = useApi<EventSummary[]>(`/api/events?pair=${pair}`);
  const news = useApi<NewsItem[]>(`/api/news?ccy=${ccy}&hours=24&limit=50`);
  const now = useNow();

  // The list works without the typical moves, so it does not wait for them. The band does,
  // or it would first call a tracked event untracked.
  const tracked = summaries.state === "ready" ? summaries.data : [];
  const events = quiet ? later : week;
  const next =
    events.state === "ready" && summaries.state !== "loading"
      ? nextRelease(events.data, tracked, now)
      : null;
  const waiting = events.state === "loading" || summaries.state === "loading";

  return (
    <>
      {next ? (
        <NextRelease next={next} />
      ) : (
        <h1 className={waiting ? styles.waiting : styles.plainTitle}>This week</h1>
      )}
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
            <p className="muted small">
              Typical move: the median size after 60 minutes, ignoring direction, over every stored
              release. Select a row for its past releases.
            </p>
            <Freshness command="ingest calendar" label="Calendar fetched" />
          </div>
        </section>
        <aside aria-labelledby="headlines">
          <div className={styles.head}>
            <div>
              <h2 id="headlines">Headlines</h2>
              <p className="muted">
                Last 24 hours, mentioning {usd} or {other}.
              </p>
            </div>
          </div>
          <DataState
            result={news}
            what="headlines"
            skeletonRows={8}
            empty={
              <p>
                No headlines in the last 24 hours. Fetch them with <code>fxlens update</code>.
              </p>
            }
          >
            {(data) => <NewsList items={data} />}
          </DataState>
        </aside>
      </div>
    </>
  );
}
