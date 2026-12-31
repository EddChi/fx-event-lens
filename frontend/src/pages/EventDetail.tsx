import { useState } from "react";
import { Link, Navigate, useParams } from "react-router";
import type { EventHistory, EventSummary, PastRelease, Window } from "../api";
import Band from "../components/Band";
import table from "../components/BandTable.module.css";
import BigFigure from "../components/BigFigure";
import CandleChart from "../components/CandleChart";
import DataState from "../components/DataState";
import DebriefPanel from "../components/DebriefPanel";
import MetricsTable from "../components/MetricsTable";
import OutsidePair from "../components/OutsidePair";
import Reaction from "../components/Reaction";
import SegmentedControl from "../components/SegmentedControl";
import { baseline, formatPips, toBars } from "../chartData";
import { formatFigure } from "../figures";
import { shortName } from "../nextRelease";
import { pairFollows, usePair, viewLabel } from "../pair";
import { ukDateTime, ukDay } from "../time";
import { usePageTitle } from "../usePageTitle";
import { useApi } from "../useApi";
import styles from "./EventDetail.module.css";

const GRANULARITIES = ["S5", "M1", "M5"] as const;
type Granularity = (typeof GRANULARITIES)[number];

/** The event whose last release is the newest. If several came out together, the one that
 * usually moves the pair most. */
export function newestEvent(events: EventSummary[]): EventSummary | null {
  const at = (e: EventSummary) => Date.parse(e.last_release_at_utc ?? "") || 0;
  const past = events.filter((e) => e.last_release_at_utc !== null);
  past.sort((a, b) => at(b) - at(a) || (b.median_size_t60 ?? 0) - (a.median_size_t60 ?? 0));
  return past[0] ?? null;
}

/** /debrief sends you to the release that has just passed. */
export function Debrief() {
  const { pair } = usePair();
  const events = useApi<EventSummary[]>(`/api/events?pair=${pair}`);
  return (
    <DataState
      result={events}
      what="the latest release"
      isEmpty={(all) => newestEvent(all) === null}
      empty={<p>No past releases stored yet.</p>}
    >
      {(all) => <Navigate to={`/events/${newestEvent(all)!.code}/latest`} replace />}
    </DataState>
  );
}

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
    code ? `/api/events/${encodeURIComponent(code)}/history?limit=1000&pair=${pair}` : null,
  );
  const outside = history.state === "ready" && !pairFollows(pair, history.data.currency);
  const release =
    history.state === "ready" && win.state === "ready"
      ? history.data.releases.find((r) => r.occurrence_id === win.data.occurrence_id)
      : undefined;
  const title = history.state === "ready" ? history.data.name : (code ?? "Release");
  usePageTitle(
    win.state === "ready"
      ? `${shortName(title)}, ${ukDay(win.data.release_at_utc)} ${win.data.release_at_utc.slice(0, 4)}`
      : "Release",
  );
  // History is newest first, so the older release is the next one in the list.
  const list = history.state === "ready" ? history.data.releases : [];
  const at = release ? list.indexOf(release) : -1;
  const older = at >= 0 ? list[at + 1] : undefined;
  const newer = at > 0 ? list[at - 1] : undefined;

  const t60 = release?.metrics?.pips_t60 ?? null;
  const unit = release?.unit ?? null;

  return (
    <>
      <Band
        kicker={
          win.state === "ready" ? `${ukDateTime(win.data.release_at_utc)} UK time` : "Past release"
        }
        name={title}
        picture={
          outside ? (
            <OutsidePair pair={pair} />
          ) : (
            code && <Reaction code={code} name={title} selected={Number(id)} />
          )
        }
      >
        {t60 !== null && !outside && (
          <BigFigure value={formatPips(flipped && t60 !== 0 ? -t60 : t60)}>
            pips on {viewLabel(pair, flipped)} after 60 minutes
          </BigFigure>
        )}
        {release && (release.actual !== null || release.forecast !== null) && (
          <table className={table.figures}>
            <caption className="visually-hidden">Published figures</caption>
            <thead>
              <tr>
                <th scope="col">
                  <span className="visually-hidden">Unit</span>
                </th>
                {["Actual", "Forecast", "Previous"].map((label) => (
                  <th key={label} scope="col" className="num">
                    {label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">{unit === "change" ? "thousand jobs" : (unit ?? "Figure")}</th>
                <td className="num">{formatFigure(release.actual_published, unit)}</td>
                <td className="num">{formatFigure(release.forecast, unit)}</td>
                <td className="num">{formatFigure(release.previous, unit)}</td>
              </tr>
            </tbody>
          </table>
        )}
        {release && release.shared_with.length > 0 && (
          <p className="small">
            Out in the same minute as {release.shared_with.map(shortName).join(" and ")}, so this
            move belongs to both.
          </p>
        )}
        {code && (
          <nav aria-label="Other releases of this event" className={styles.steps}>
            {older && (
              <Link to={`/occurrences/${older.occurrence_id}`} rel="prev">
                Previous: {ukDay(older.release_at_utc)}
              </Link>
            )}
            {newer && (
              <Link to={`/occurrences/${newer.occurrence_id}`} rel="next">
                Next: {ukDay(newer.release_at_utc)}
              </Link>
            )}
            <Link to={`/events/${code}`}>All releases</Link>
          </nav>
        )}
      </Band>
      {release && history.state === "ready" && !outside && (
        <DebriefPanel release={release} history={history.data} />
      )}
      <div className={styles.layout}>
        <section aria-labelledby="price">
          <div className={styles.head}>
            <div>
              <h2 id="price">Price, minute by minute</h2>
              <p className="muted">
                {viewLabel(pair, flipped)} mid prices from 30 minutes before to 2 hours after, UK
                time.
              </p>
            </div>
            <SegmentedControl
              label="Candle size"
              options={GRANULARITIES}
              value={gran}
              onChange={setGran}
            />
          </div>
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
        </section>
        {win.state !== "error" && (
          <aside aria-labelledby="reaction">
            <h2 id="reaction" className={styles.asideTitle}>
              Reaction in pips
            </h2>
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
          </aside>
        )}
      </div>
    </>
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
    </div>
  );
}
