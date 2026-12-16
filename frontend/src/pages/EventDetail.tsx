import { useState } from "react";
import { Link, Navigate, useParams } from "react-router";
import type { EventHistory, Metrics, PastRelease, Window } from "../api";
import CandleChart from "../components/CandleChart";
import { baseline, formatPips, toBars } from "../chartData";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import { pairFollows, pairLabel, usePair } from "../pair";

const GRANULARITIES = ["S5", "M1", "M5"] as const;

/** /events/:code/latest sends you to the newest past release of an event. */
export function LatestRelease() {
  const { code = "" } = useParams();
  const { pair } = usePair();
  const history = useApi<EventHistory>(
    `/api/events/${encodeURIComponent(code)}/history?limit=1&pair=${pair}`,
  );
  if (history.state === "loading") return <p>Loading...</p>;
  if (history.state === "error") return <p className="error">{history.message}</p>;
  const latest = history.data.releases[0];
  if (!latest) return <p>No past releases of {code} yet.</p>;
  return <Navigate to={`/occurrences/${latest.occurrence_id}`} replace />;
}

export default function EventDetail() {
  const { id = "" } = useParams();
  const [gran, setGran] = useState<string>("M1");
  const { pair } = usePair();
  const win = useApi<Window>(
    `/api/occurrences/${encodeURIComponent(id)}/window?gran=${gran}&pair=${pair}`,
  );
  const code = win.state === "ready" ? win.data.event_code : null;
  const history = useApi<EventHistory>(
    code ? `/api/events/${encodeURIComponent(code)}/history?limit=100&pair=${pair}` : null,
  );

  if (win.state === "loading") return <p>Loading...</p>;
  if (win.state === "error") return <p className="error">{win.message}</p>;

  const w = win.data;
  const release =
    history.state === "ready"
      ? history.data.releases.find((r) => r.occurrence_id === w.occurrence_id)
      : undefined;
  const bars = toBars(w.candles);
  const outside = history.state === "ready" && !pairFollows(pair, history.data.currency);
  const b = baseline(w.candles, w.release_at_utc, w.granularity);

  return (
    <div className="detail">
      <section className="panel">
        <h1>{history.state === "ready" ? history.data.name : w.event_code}</h1>
        <p className="small">
          <Link to={`/events/${w.event_code}`}>All releases of this event</Link>
        </p>
        <p className="muted">
          {ukDateTime(w.release_at_utc)} UK time, {pairLabel(w.instrument)} mid prices
        </p>
        <div className="toggle" role="group" aria-label="Candle size">
          {GRANULARITIES.map((g) => (
            <button
              key={g}
              type="button"
              className={g === gran ? "active" : ""}
              aria-pressed={g === gran}
              onClick={() => setGran(g)}
            >
              {g}
            </button>
          ))}
        </div>
        {bars.length === 0 && outside ? (
          <p>
            {pairLabel(pair)} only follows {pair.split("_").join(" and ")} events. Switch to GBP/USD
            at the top to see this one.
          </p>
        ) : bars.length === 0 ? (
          <p>
            No {gran} candles stored for this release. Run{" "}
            <code>
              fxlens ingest prices --event {w.event_code}
              {pair === "GBP_USD" ? "" : ` --instrument ${pair}`}
              {gran === "M1" ? "" : ` --granularity ${gran}`}
            </code>
            .
          </p>
        ) : (
          <CandleChart
            bars={bars}
            releaseTime={Date.parse(w.release_at_utc) / 1000}
            baseline={b}
            showSeconds={gran === "S5"}
          />
        )}
        <p className="muted small">
          Candles are stamped with their start time. B is the close of the minute before the
          release.
        </p>
      </section>
      <aside className="panel">
        <h2>Reaction (pips)</h2>
        {outside ? (
          <p className="muted">Not computed for {pairLabel(pair)}.</p>
        ) : release ? (
          <ReleasePanel release={release} />
        ) : (
          <p className="muted">Loading...</p>
        )}
      </aside>
    </div>
  );
}

function ReleasePanel({ release }: { release: PastRelease }) {
  return (
    <>
      {release.metrics ? (
        <MetricsTable metrics={release.metrics} />
      ) : (
        <p>
          Not computed yet. Run <code>fxlens compute reactions</code> for this event.
        </p>
      )}
      {(release.actual !== null || release.previous !== null) && (
        <dl className="values">
          <dt>Actual</dt>
          <dd>{release.actual ?? "-"}</dd>
          <dt>Previous</dt>
          <dd>{release.previous ?? "-"}</dd>
          <dt>Unit</dt>
          <dd>{release.unit ?? "-"}</dd>
        </dl>
      )}
    </>
  );
}

const ROWS: [keyof Metrics, string][] = [
  ["pips_t1", "After 1 min"],
  ["pips_t5", "After 5 min"],
  ["pips_t15", "After 15 min"],
  ["pips_t60", "After 60 min"],
  ["max_up_60", "Highest in 60 min"],
  ["max_down_60", "Lowest in 60 min"],
  ["range_60", "Range in 60 min"],
];

function MetricsTable({ metrics }: { metrics: Metrics }) {
  return (
    <>
      <table className="metrics">
        <tbody>
          {ROWS.map(([key, label]) => {
            const value = metrics[key] as number | null;
            const text =
              key === "range_60" && value !== null ? value.toFixed(1) : formatPips(value);
            return (
              <tr key={key}>
                <th scope="row">{label}</th>
                <td className="num">{text}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {metrics.null_reason && <p className="muted small">Missing: {metrics.null_reason}</p>}
      <p className="muted small">
        Highs and lows are quoted extremes, often one wick in the release minute, not prices you
        could have traded at.
      </p>
    </>
  );
}
