import { useId, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import type { Backtest as Result, BacktestSummary, BacktestTrade, EventChoice } from "../api";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import PipValue from "../components/PipValue";
import ScrollTable from "../components/ScrollTable";
import SegmentedControl from "../components/SegmentedControl";
import { usePair, viewLabel } from "../pair";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import styles from "./Backtest.module.css";

const MODES = ["follow", "fade"] as const;
const ENTRIES = ["1", "2", "5", "10"] as const;
const EXITS = ["15", "30", "60", "120"] as const;
const MIN_MOVES = ["3", "5", "10"] as const;
type Mode = (typeof MODES)[number];

function pick<T extends string>(value: string | null, options: readonly T[], fallback: T): T {
  return options.includes(value as T) ? (value as T) : fallback;
}

/** Test one rule over past releases, after the real spread (spec section 18). The
 * choices live in the address, so a result can be bookmarked or shared. */
export default function Backtest() {
  const { pair, flipped } = usePair();
  const [params, setParams] = useSearchParams();
  const mode = pick(params.get("mode"), MODES, "follow");
  const entry = pick(params.get("entry"), ENTRIES, "1");
  const exit = pick(params.get("exit"), EXITS, "60");
  const minMove = pick(params.get("min_move"), MIN_MOVES, "5");
  // An event only applies to the pair it was chosen for, so switching pair resets it.
  const event = params.get("pair") === pair ? (params.get("event") ?? "") : "";
  const selectId = useId();

  function set(key: string, value: string) {
    const next = new URLSearchParams(params);
    next.set(key, value);
    next.set("pair", pair);
    if (key !== "event" && params.get("pair") !== pair) next.delete("event");
    setParams(next, { replace: true });
  }

  const query = new URLSearchParams({ pair, mode, entry, exit, min_move: minMove });
  if (event) query.set("event", event);
  const result = useApi<Result>(`/api/backtest?${query}`);
  // Keep the event list while the next result loads, so the dropdown never empties.
  const [known, setKnown] = useState<{ pair: string; events: EventChoice[] }>({
    pair,
    events: [],
  });
  if (result.state === "ready" && known.events !== result.data.events) {
    setKnown({ pair: result.data.pair, events: result.data.events });
  }
  const events = known.pair === pair ? known.events : [];

  return (
    <div className={styles.layout}>
      <Panel
        title="Backtest"
        level={1}
        description={`Test a simple rule on past releases for ${viewLabel(pair, flipped)}, paying the real bid/ask spread. Past data only: no orders are placed.`}
      >
        <div className={styles.controls}>
          <div className={styles.control}>
            <label htmlFor={selectId}>Event</label>
            <select
              id={selectId}
              className={styles.select}
              value={event}
              onChange={(e) => set("event", e.target.value)}
            >
              <option value="">All events</option>
              {events.map((e) => (
                <option key={e.code} value={e.code}>
                  {e.name} ({e.currency})
                </option>
              ))}
            </select>
          </div>
          <Control label="Trade">
            <SegmentedControl
              label="Trade with or against the first move"
              options={MODES}
              value={mode}
              onChange={(v: Mode) => set("mode", v)}
              format={(v) => (v === "follow" ? "Follow the move" : "Fade the move")}
            />
          </Control>
          <Control label="Enter after">
            <SegmentedControl
              label="Minutes after the release to enter"
              options={ENTRIES}
              value={entry}
              onChange={(v) => set("entry", v)}
              format={(v) => `${v} min`}
            />
          </Control>
          <Control label="Exit after">
            <SegmentedControl
              label="Minutes after the release to exit"
              options={EXITS}
              value={exit}
              onChange={(v) => set("exit", v)}
              format={(v) => `${v} min`}
            />
          </Control>
          <Control label="Only if the move is at least">
            <SegmentedControl
              label="Smallest move at entry to trade, in pips"
              options={MIN_MOVES}
              value={minMove}
              onChange={(v) => set("min_move", v)}
              format={(v) => `${v} pips`}
            />
          </Control>
        </div>
        <p className={`muted small ${styles.rule}`}>
          {mode === "follow" ? "Trade in the direction" : "Trade against the direction"} of the move{" "}
          {entry} min after the release, if it is at least {minMove} pips, and close {exit} min
          after the release. Buys pay the ask and sells get the bid, so every trade pays the spread
          at entry and at exit.
        </p>
      </Panel>

      <DataState
        result={result}
        what="the backtest"
        skeletonRows={8}
        isEmpty={(d) => d.trades.length === 0}
        empty={
          <Panel title="No releases">
            <p>
              No finished releases with stored prices. Run <code>fxlens update</code>.
            </p>
          </Panel>
        }
      >
        {(d) => (
          <>
            <Panel title="Result" description="Pips per trade, after the spread unless stated.">
              <SummaryList s={d.summary} />
              {d.no_candles > 0 && (
                <p className="muted small">
                  {d.no_candles} releases have no stored prices and are left out. Run{" "}
                  <code>fxlens update</code>.
                </p>
              )}
            </Panel>
            <Panel title="Trades" description="Newest first, UK time.">
              <TradeTable trades={d.trades} />
            </Panel>
          </>
        )}
      </DataState>
    </div>
  );
}

function Control({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className={styles.control}>
      <span aria-hidden="true">{label}</span>
      {children}
    </div>
  );
}

function luck(t: number | null): string {
  if (t === null) return "Too few trades to tell.";
  return Math.abs(t) < 2
    ? "Could well be luck (a rough rule needs about 2)."
    : "Less likely to be luck alone. Check nearby settings and newer releases.";
}

function SummaryList({ s }: { s: BacktestSummary }) {
  if (s.trades === 0) {
    return <p>No trades: every release was skipped. Try a smaller minimum move.</p>;
  }
  const pct = Math.round((100 * s.wins) / s.trades);
  return (
    <dl className={styles.summary}>
      <div>
        <dt>Trades</dt>
        <dd>
          {s.trades} <span className="muted">of {s.releases} releases</span>
        </dd>
      </div>
      <div>
        <dt>Won</dt>
        <dd>
          {s.wins} <span className="muted">({pct}%)</span>
        </dd>
      </div>
      <div>
        <dt>Net total</dt>
        <dd>
          <PipValue value={s.total_net} kind="result" />
        </dd>
      </div>
      <div>
        <dt>Average</dt>
        <dd>
          <PipValue value={s.mean_net} kind="result" />
        </dd>
      </div>
      <div>
        <dt>Median</dt>
        <dd>
          <PipValue value={s.median_net} kind="result" />
        </dd>
      </div>
      <div>
        <dt>Best / worst</dt>
        <dd>
          <PipValue value={s.best} kind="result" /> / <PipValue value={s.worst} kind="result" />
        </dd>
      </div>
      <div>
        <dt>Average before costs</dt>
        <dd>
          <PipValue value={s.mean_gross} kind="result" />
        </dd>
      </div>
      <div>
        <dt>Spread paid per trade</dt>
        <dd>{s.mean_cost === null ? "-" : s.mean_cost.toFixed(1)}</dd>
      </div>
      <div className={styles.wide}>
        <dt>Could it be luck?</dt>
        <dd>
          {s.t_score === null ? "" : `t-score ${s.t_score.toFixed(2)}. `}
          <span className="muted">{luck(s.t_score)}</span>
        </dd>
      </div>
    </dl>
  );
}

function TradeTable({ trades }: { trades: BacktestTrade[] }) {
  // A buy of GBP/USD is a sell of USD/GBP, so the side follows the way the pair is shown.
  const { pair, flipped } = usePair();
  return (
    <ScrollTable label="Backtest trades">
      <table>
        <thead>
          <tr>
            <th scope="col">Release</th>
            <th scope="col">Event</th>
            <th scope="col">Side ({viewLabel(pair, flipped)})</th>
            <th scope="col" className="num">
              Move at entry
            </th>
            <th scope="col" className="num">
              Before costs
            </th>
            <th scope="col" className="num">
              After costs
            </th>
          </tr>
        </thead>
        <tbody>
          {trades.map((t) => (
            <tr key={`${t.release_at_utc}-${t.event_code}`}>
              <th scope="row">{ukDateTime(t.release_at_utc)}</th>
              <td>
                <Link to={`/events/${t.event_code}`}>{t.event_code}</Link>
              </td>
              {t.side === null ? (
                <>
                  <td className="muted">No trade</td>
                  <td className="num">
                    <PipValue value={t.signal} />
                  </td>
                  <td colSpan={2} className="muted">
                    {t.skipped}
                  </td>
                </>
              ) : (
                <>
                  <td>{(t.side === "long") !== flipped ? "Buy" : "Sell"}</td>
                  <td className="num">
                    <PipValue value={t.signal} />
                  </td>
                  <td className="num">
                    <PipValue value={t.gross} kind="result" />
                  </td>
                  <td className="num">
                    <PipValue value={t.net} kind="result" />
                  </td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollTable>
  );
}
