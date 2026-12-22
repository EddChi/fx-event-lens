import { useId, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import {
  postJson,
  type Backtest as Result,
  type BacktestGrid,
  type BacktestTrade,
  type EventChoice,
  type PaperSaved,
} from "../api";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import PipValue from "../components/PipValue";
import RuleGrid from "../components/RuleGrid";
import ScrollTable from "../components/ScrollTable";
import SegmentedControl from "../components/SegmentedControl";
import TradeSummary from "../components/TradeSummary";
import { usePair, viewLabel } from "../pair";
import { isFixed, minuteLabel, ruleSentence } from "../rules";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import styles from "./Backtest.module.css";

const MODES = ["follow", "fade", "buy_usd", "sell_usd"] as const;
const MOVE_ENTRIES = ["1", "2", "5", "10"] as const;
// Fixed-direction modes need no first move, so they can enter before the release.
const FIXED_ENTRIES = ["-10", "-5", "-1", "0", "1", "5"] as const;
const EXITS = ["15", "30", "60", "120"] as const;
const MIN_MOVES = ["3", "5", "10"] as const;
type Mode = (typeof MODES)[number];

const MODE_LABEL: Record<Mode, string> = {
  // Short, so the four fit on a phone; the sentence under the controls spells it out.
  follow: "Follow",
  fade: "Fade",
  buy_usd: "Buy USD",
  sell_usd: "Sell USD",
};

function pick<T extends string>(value: string | null, options: readonly T[], fallback: T): T {
  return options.includes(value as T) ? (value as T) : fallback;
}

/** Test one rule over past releases, after the real spread (spec section 18). The
 * choices live in the address, so a result can be bookmarked or shared. */
export default function Backtest() {
  const { pair, flipped } = usePair();
  const [params, setParams] = useSearchParams();
  const mode = pick(params.get("mode"), MODES, "follow");
  const fixed = isFixed(mode);
  const entries = fixed ? FIXED_ENTRIES : MOVE_ENTRIES;
  const entry = pick<string>(params.get("entry"), entries, fixed ? "-1" : "1");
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
  // The grid does not depend on the chosen entry and exit, so picking a cell does not
  // reload it.
  const gridQuery = new URLSearchParams({ pair, mode, min_move: minMove });
  if (event) gridQuery.set("event", event);
  for (const e of entries) gridQuery.append("entry", e);
  for (const x of EXITS) gridQuery.append("exit", x);
  const grid = useApi<BacktestGrid>(`/api/backtest/grid?${gridQuery}`);

  function pickCell(e: number, x: number) {
    const next = new URLSearchParams(params);
    next.set("entry", String(e));
    next.set("exit", String(x));
    next.set("pair", pair);
    setParams(next, { replace: true });
  }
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
              label="Which way to trade"
              options={MODES}
              value={mode}
              onChange={(v: Mode) => set("mode", v)}
              format={(v) => MODE_LABEL[v]}
            />
          </Control>
          <Control label={fixed ? "Enter at (minutes from the release)" : "Enter after"}>
            <SegmentedControl
              label="When to enter"
              options={entries}
              value={entry}
              onChange={(v) => set("entry", v)}
              format={(v) => (fixed ? minuteLabel(Number(v)) : `${v} min`)}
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
          {!fixed && (
            <Control label="Only if the move is at least">
              <SegmentedControl
                label="Smallest move at entry to trade, in pips"
                options={MIN_MOVES}
                value={minMove}
                onChange={(v) => set("min_move", v)}
                format={(v) => `${v} pips`}
              />
            </Control>
          )}
        </div>
        <p className={`muted small ${styles.rule}`}>
          {ruleSentence(mode, Number(entry), Number(exit), Number(minMove), pair)} Buys pay the ask
          and sells get the bid, so every trade pays the spread at entry and at exit.
        </p>
        <WatchRule
          key={query.toString()}
          event={event}
          pair={pair}
          mode={mode}
          entry={Number(entry)}
          exit={Number(exit)}
          minMove={Number(minMove)}
        />
      </Panel>

      <Panel
        title="Other entry and exit times"
        description="The same rule and event with each entry and exit time. Pick a cell to see its result and trades below."
      >
        <DataState
          result={grid}
          what="the grid"
          skeletonRows={4}
          isEmpty={(g) => g.cells.length === 0}
          empty={<p>No grid for this choice.</p>}
        >
          {(g) => <RuleGrid grid={g} entry={Number(entry)} exit={Number(exit)} onPick={pickCell} />}
        </DataState>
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
              <TradeSummary
                s={d.summary}
                empty="No trades: every release was skipped. Try a smaller minimum move."
              />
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

interface WatchProps {
  event: string;
  pair: string;
  mode: Mode;
  entry: number;
  exit: number;
  minMove: number;
}

/** Save the chosen rule for paper trading (spec section 23). Keyed by the choices, so
 * changing any of them clears the message. */
function WatchRule({ event, pair, mode, entry, exit, minMove }: WatchProps) {
  const [status, setStatus] = useState<
    | { state: "idle" }
    | { state: "saving" }
    | { state: "done"; created: boolean }
    | { state: "error"; message: string }
  >({ state: "idle" });

  async function save() {
    setStatus({ state: "saving" });
    try {
      const saved = await postJson<PaperSaved>("/api/paper/rules", {
        event,
        pair,
        mode,
        entry,
        exit,
        min_move: minMove,
      });
      setStatus({ state: "done", created: saved.created });
    } catch (err) {
      setStatus({ state: "error", message: err instanceof Error ? err.message : String(err) });
    }
  }

  return (
    <div className={styles.watch}>
      <button
        type="button"
        className={styles.watchButton}
        onClick={save}
        disabled={!event || status.state === "saving" || status.state === "done"}
      >
        {status.state === "saving" ? "Saving..." : "Paper trade this rule"}
      </button>
      <p className="muted small" role="status">
        {!event && "Pick one event to paper trade this rule on its next releases."}
        {event &&
          status.state === "idle" &&
          "Track it on new releases, with the result sent to Telegram."}
        {status.state === "done" && (
          <>
            {status.created
              ? "Saved. It counts from the next release."
              : "Already paper trading this rule."}{" "}
            <Link to="/paper">See paper trading</Link>
          </>
        )}
        {status.state === "error" && status.message}
      </p>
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
