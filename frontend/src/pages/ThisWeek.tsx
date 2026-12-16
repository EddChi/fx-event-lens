import { useState } from "react";
import type { NewsItem, UpcomingEvent } from "../api";
import DataState from "../components/DataState";
import EventTable from "../components/EventTable";
import Freshness from "../components/Freshness";
import NewsList from "../components/NewsList";
import Panel from "../components/Panel";
import SegmentedControl from "../components/SegmentedControl";
import { usePair } from "../pair";
import { useApi, useNow } from "../useApi";
import styles from "./ThisWeek.module.css";

const IMPACTS = ["high", "high,medium"] as const;
type Impacts = (typeof IMPACTS)[number];
const IMPACT_LABELS: Record<Impacts, string> = { high: "High", "high,medium": "High + medium" };

export default function ThisWeek() {
  // The pair's two currencies, USD first: USD and GBP, or USD and EUR.
  const { pair } = usePair();
  const [other, usd] = pair.split("_");
  const ccy = `${usd},${other}`;
  const [impacts, setImpacts] = useState<Impacts>("high");
  const events = useApi<UpcomingEvent[]>(
    `/api/events/upcoming?days=7&ccy=${ccy}&impact=${impacts}`,
  );
  const news = useApi<NewsItem[]>(`/api/news?ccy=${ccy}&hours=24&limit=50`);
  const now = useNow();

  return (
    <div className={styles.layout}>
      <Panel
        title="This week"
        level={1}
        description={`${usd} and ${other} events for the next 7 days, in UK time.`}
        actions={
          <SegmentedControl
            label="Impact"
            options={IMPACTS}
            value={impacts}
            onChange={setImpacts}
            format={(v) => IMPACT_LABELS[v]}
          />
        }
      >
        <DataState
          result={events}
          what="events"
          skeletonRows={6}
          empty={
            <p>
              No events in the next 7 days. If that looks wrong, fetch the calendar with{" "}
              <code>fxlens update</code>.
            </p>
          }
        >
          {(data) => <EventTable events={data} now={now} />}
        </DataState>
        <div className={styles.footnote}>
          <Freshness command="ingest calendar" label="Calendar fetched" />
        </div>
      </Panel>
      <Panel
        as="aside"
        title="Headlines"
        description={`Last 24 hours, mentioning ${usd} or ${other}.`}
      >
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
      </Panel>
    </div>
  );
}
