import { useState } from "react";
import { Link, useParams } from "react-router";
import type { EventHistory as History, PastRelease, Window } from "../api";
import CandleChart from "../components/CandleChart";
import { baseline, formatPips, toBars } from "../chartData";
import { STAT_ROWS, summarise } from "../stats";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import { pairFollows, pairLabel, usePair, type Pair } from "../pair";

const SIZES = [8, 16, 24];

export default function EventHistory() {
  const { code = "" } = useParams();
  const [limit, setLimit] = useState(8);
  const { pair } = usePair();
  const history = useApi<History>(
    `/api/events/${encodeURIComponent(code)}/history?limit=${limit}&pair=${pair}`,
  );

  if (history.state === "loading") return <p>Loading...</p>;
  if (history.state === "error") return <p className="error">{history.message}</p>;
  const h = history.data;
  const withMetrics = h.releases.filter((r) => r.metrics);
  const outside = !pairFollows(pair, h.currency);

  return (
    <div className="history">
      <section className="panel">
        <h1>{h.name}</h1>
        <p className="muted">
          {h.currency}, usually {h.release_time_local.slice(0, 5)} {h.release_tz}. Moves in pips for{" "}
          {pairLabel(pair)}.
        </p>
        <label className="muted small">
          Releases shown{" "}
          <select value={limit} onChange={(e) => setLimit(Number(e.target.value))}>
            {SIZES.map((n) => (
              <option key={n} value={n}>
                last {n}
              </option>
            ))}
          </select>
        </label>
        {h.releases.length === 0 ? (
          <p>No past releases stored yet.</p>
        ) : (
          <>
            <h2>Summary</h2>
            {outside ? (
              <p>
                {pairLabel(pair)} only follows {pair.split("_").join(" and ")} events. Switch to
                GBP/USD at the top to see this one.
              </p>
            ) : withMetrics.length === 0 ? (
              <p>
                No reactions computed yet. Run <code>fxlens update</code>.
              </p>
            ) : (
              <SummaryTable releases={h.releases} />
            )}
            <h2>Releases</h2>
            <ReleaseTable releases={h.releases} />
          </>
        )}
      </section>
      {h.releases.length > 0 && !outside && (
        <section className="panel">
          <h2>Price around each release</h2>
          <p className="muted small">
            M1 candles from 10 minutes before to 60 minutes after. Click a chart for the full view.
          </p>
          <div className="multiples">
            {h.releases.map((r) => (
              <SmallChart key={r.occurrence_id} release={r} pair={pair} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

function SummaryTable({ releases }: { releases: PastRelease[] }) {
  return (
    <table className="events">
      <thead>
        <tr>
          <th>Horizon</th>
          <th className="num">Releases</th>
          <th className="num">Average</th>
          <th className="num">Median</th>
          <th className="num">Average size</th>
          <th className="num">Up / down</th>
        </tr>
      </thead>
      <tbody>
        {STAT_ROWS.map(([key, label]) => {
          const s = summarise(releases, key);
          const fmt =
            key === "range_60"
              ? (v: number | null) => (v === null ? "-" : v.toFixed(1))
              : formatPips;
          return (
            <tr key={key}>
              <td>{label}</td>
              <td className="num">{s.count}</td>
              <td className="num">{fmt(s.mean)}</td>
              <td className="num">{fmt(s.median)}</td>
              <td className="num">
                {key === "range_60" || s.meanAbs === null ? "-" : s.meanAbs.toFixed(1)}
              </td>
              <td className="num">{key === "range_60" ? "-" : `${s.up} / ${s.down}`}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function ReleaseTable({ releases }: { releases: PastRelease[] }) {
  return (
    <table className="events">
      <thead>
        <tr>
          <th>Release (UK time)</th>
          <th className="num">Actual</th>
          <th className="num">Previous</th>
          <th className="num">1 min</th>
          <th className="num">5 min</th>
          <th className="num">15 min</th>
          <th className="num">60 min</th>
          <th className="num">Range</th>
        </tr>
      </thead>
      <tbody>
        {releases.map((r) => {
          const m = r.metrics;
          return (
            <tr key={r.occurrence_id}>
              <td>
                <Link to={`/occurrences/${r.occurrence_id}`}>{ukDateTime(r.release_at_utc)}</Link>
              </td>
              <td className="num">{r.actual ?? "-"}</td>
              <td className="num">{r.previous ?? "-"}</td>
              <td className="num">{formatPips(m?.pips_t1 ?? null)}</td>
              <td className="num">{formatPips(m?.pips_t5 ?? null)}</td>
              <td className="num">{formatPips(m?.pips_t15 ?? null)}</td>
              <td className="num">{formatPips(m?.pips_t60 ?? null)}</td>
              <td className="num">{m?.range_60 == null ? "-" : m.range_60.toFixed(1)}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function SmallChart({ release, pair }: { release: PastRelease; pair: Pair }) {
  const win = useApi<Window>(
    `/api/occurrences/${release.occurrence_id}/window?before=10&after=60&gran=M1&pair=${pair}`,
  );
  const title = ukDateTime(release.release_at_utc);
  const t60 = formatPips(release.metrics?.pips_t60 ?? null);
  return (
    <Link to={`/occurrences/${release.occurrence_id}`} className="multiple">
      <div className="multiple-title">
        <span>{title}</span>
        <span className="muted">60 min {t60}</span>
      </div>
      {win.state === "ready" && win.data.candles.length > 0 ? (
        <CandleChart
          bars={toBars(win.data.candles)}
          releaseTime={Date.parse(win.data.release_at_utc) / 1000}
          baseline={baseline(win.data.candles, win.data.release_at_utc, "M1")}
          showSeconds={false}
          height={180}
        />
      ) : (
        <p className="muted small">
          {win.state === "loading"
            ? "Loading..."
            : win.state === "error"
              ? win.message
              : "No candles stored."}
        </p>
      )}
    </Link>
  );
}
