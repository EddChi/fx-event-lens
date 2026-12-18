import { useState } from "react";
import { Link, Navigate, useParams } from "react-router";
import type { EventHistory, PastRelease, Window } from "../api";
import CandleChart from "../components/CandleChart";
import DataState from "../components/DataState";
import MetricsTable from "../components/MetricsTable";
import OutsidePair from "../components/OutsidePair";
import Panel from "../components/Panel";
import SegmentedControl from "../components/SegmentedControl";
import { baseline, toBars } from "../chartData";
import { pairFollows, usePair, viewLabel } from "../pair";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import styles from "./EventDetail.module.css";

const GRANULARITIES = ["S5", "M1", "M5"] as const;
type Granularity = (typeof GRANULARITIES)[number];

/** /events/:code/latest sends you to the newest past release of an event. */
export function LatestRelease() {
  const { code = "" } = useParams();
  const { pair } = usePair();
  const history = useApi<EventHistory>(
    `/api/events/${encodeURIComponent(code)}/history?limit=1&pair=${pair}`,
  );
  return (
    <DataState
      result={history}
      what="the latest release"
      isEmpty={(h) => h.releases.length === 0}
      empty={<p>No past releases of {code} yet.</p>}
    >
      {(h) => <Navigate to={`/occurrences/${h.releases[0].occurrence_id}`} replace />}
    </DataState>
  );
}

export default function EventDetail() {
  const { id = "" } = useParams();
  const [gran, setGran] = useState<Granularity>("M1");
  const { pair, flipped } = usePair();
  const win = useApi<Window>(
    `/api/occurrences/${encodeURIComponent(id)}/window?gran=${gran}&pair=${pair}`,
  );
  const code = win.state === "ready" ? win.data.event_code : null;
  const history = useApi<EventHistory>(
    code ? `/api/events/${encodeURIComponent(code)}/history?limit=100&pair=${pair}` : null,
  );
  const outside = history.state === "ready" && !pairFollows(pair, history.data.currency);
  const release =
    history.state === "ready" && win.state === "ready"
      ? history.data.releases.find((r) => r.occurrence_id === win.data.occurrence_id)
      : undefined;
  const title = history.state === "ready" ? history.data.name : (code ?? "Release");
  // History is newest first, so the older release is the next one in the list.
  const list = history.state === "ready" ? history.data.releases : [];
  const at = release ? list.indexOf(release) : -1;
  const older = at >= 0 ? list[at + 1] : undefined;
  const newer = at > 0 ? list[at - 1] : undefined;

  return (
    <div className={styles.layout}>
      <Panel
        title={title}
        level={1}
        description={
          win.state === "ready" ? (
            <>
              {ukDateTime(win.data.release_at_utc)} UK time, {viewLabel(pair, flipped)} mid prices.{" "}
              <Link to={`/events/${win.data.event_code}`}>All releases of this event</Link>
            </>
          ) : null
        }
        actions={
          <SegmentedControl
            label="Candle size"
            options={GRANULARITIES}
            value={gran}
            onChange={setGran}
          />
        }
      >
        <DataState
          result={win}
          what="prices"
          skeletonRows={10}
          isEmpty={(w) => w.candles.length === 0}
          empty={
            outside ? (
              <OutsidePair pair={pair} />
            ) : (
              <p>
                No {gran} candles stored for this release. Run{" "}
                <code>
                  fxlens ingest prices --event {code}
                  {pair === "GBP_USD" ? "" : ` --instrument ${pair}`}
                  {gran === "M1" ? "" : ` --granularity ${gran}`}
                </code>
                .
              </p>
            )
          }
        >
          {(w) => (
            <CandleChart
              bars={toBars(w.candles, flipped)}
              releaseTime={Date.parse(w.release_at_utc) / 1000}
              baseline={baseline(w.candles, w.release_at_utc, w.granularity, flipped)}
              showSeconds={gran === "S5"}
              label={`${viewLabel(pair, flipped)} ${gran} candles around the release at ${ukDateTime(w.release_at_utc)} UK time`}
            />
          )}
        </DataState>
        <p className="muted small">
          Candles are stamped with their start time. B is the close of the minute before the
          release.
        </p>
        {(older || newer) && (
          <nav aria-label="Other releases of this event" className={styles.steps}>
            {older ? (
              <Link to={`/occurrences/${older.occurrence_id}`} rel="prev">
                Previous: {ukDateTime(older.release_at_utc)}
              </Link>
            ) : (
              <span />
            )}
            {newer && (
              <Link to={`/occurrences/${newer.occurrence_id}`} rel="next">
                Next: {ukDateTime(newer.release_at_utc)}
              </Link>
            )}
          </nav>
        )}
      </Panel>
      <Panel as="aside" title="Reaction (pips)">
        {outside ? (
          <OutsidePair pair={pair} />
        ) : (
          <DataState
            result={history}
            what="the reaction"
            isEmpty={() => release === undefined}
            empty={<p>This release is not in the event's history.</p>}
          >
            {() => <ReleasePanel release={release!} />}
          </DataState>
        )}
      </Panel>
    </div>
  );
}

function ReleasePanel({ release }: { release: PastRelease }) {
  return (
    <div className={styles.release}>
      {release.metrics ? (
        <MetricsTable metrics={release.metrics} />
      ) : (
        <p>
          Not computed yet. Run <code>fxlens update</code>.
        </p>
      )}
      <p className="muted small">
        Highs and lows are quoted extremes, often one wick in the release minute, not prices you
        could have traded at.
      </p>
      {(release.actual !== null || release.previous !== null) && (
        <dl className={styles.values}>
          <dt>Actual</dt>
          <dd className="num">{release.actual ?? "-"}</dd>
          <dt>Previous</dt>
          <dd className="num">{release.previous ?? "-"}</dd>
          <dt>Unit</dt>
          <dd>{release.unit ?? "-"}</dd>
        </dl>
      )}
    </div>
  );
}
