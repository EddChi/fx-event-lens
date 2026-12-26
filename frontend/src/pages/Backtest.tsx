import { useId, useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { postJson, type Backtest as Result, type BacktestGrid, type PaperSaved } from "../api";
import Band from "../components/Band";
import BigFigure from "../components/BigFigure";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import RuleGrid from "../components/RuleGrid";
import RunningTotal from "../components/RunningTotal";
import SegmentedControl from "../components/SegmentedControl";
import TradeSummary, { Luck } from "../components/TradeSummary";
import TradeTable from "../components/TradeTable";
import { formatPips } from "../chartData";
import { shortName } from "../nextRelease";
import { usePair, viewLabel } from "../pair";
import { isFixed, minuteLabel, ruleSentence } from "../rules";
import { usePageTitle } from "../usePageTitle";
import { useApi } from "../useApi";
import { useKept } from "../useKept";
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
  usePageTitle("Backtest");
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
  // The last result stays on the page, dimmed, while the next one loads.
  const [result, stale] = useKept(useApi<Result>(`/api/backtest?${query}`), pair);
  // The grid does not depend on the chosen entry and exit, so picking a cell does not
  // reload it.
  const gridQuery = new URLSearchParams({ pair, mode, min_move: minMove });
  if (event) gridQuery.set("event", event);
  for (const e of entries) gridQuery.append("entry", e);
  for (const x of EXITS) gridQuery.append("exit", x);
  const [grid, gridStale] = useKept(useApi<BacktestGrid>(`/api/backtest/grid?${gridQuery}`), pair);

  function pickCell(e: number, x: number) {
    const next = new URLSearchParams(params);
    next.set("entry", String(e));
    next.set("exit", String(x));
    next.set("pair", pair);
    setParams(next, { replace: true });
  }

  const data = result.state === "ready" ? result.data : null;
  const events = data?.events ?? [];

  return (
    <>
      <Band
        kicker={`One rule on past ${viewLabel(pair, flipped)} releases, no orders placed`}
        name="Backtest"
        picture={
          <DataState
            result={result}
            what="the backtest"
            skeletonRows={8}
            isEmpty={(d) => d.trades.length === 0}
            empty={
              <p>
                No finished releases with stored prices. Run <code>fxlens update</code>.
              </p>
            }
          >
            {(d) => <Outcome result={d} stale={stale} />}
          </DataState>
        }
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
              {/* The list comes with the result, so it is missing until one loads. */}
              {event && !events.some((e) => e.code === event) && (
                <option value={event}>{event}</option>
              )}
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
        <p className={styles.rule}>
          {ruleSentence(mode, Number(entry), Number(exit), Number(minMove), pair)}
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
      </Band>
      <div className={styles.layout}>
        {data && data.summary.trades > 0 && (
          <Panel
            title="Result"
            description="Pips per trade, after the spread unless stated. Buys pay the ask and sells get the bid, at entry and at exit."
            className={stale ? styles.stale : ""}
          >
            <TradeSummary s={data.summary} />
          </Panel>
        )}
        <Panel
          title="Other entry and exit times"
          description="The same rule and event with each entry and exit time. Pick a cell to test it."
          className={`${styles.grid} ${gridStale ? styles.stale : ""}`}
        >
          <DataState
            result={grid}
            what="the grid"
            skeletonRows={4}
            isEmpty={(g) => g.cells.length === 0}
            empty={<p>No grid for this choice.</p>}
          >
            {(g) => (
              // An old grid may have entry times that the chosen mode does not allow.
              <div inert={gridStale}>
                <RuleGrid grid={g} entry={Number(entry)} exit={Number(exit)} onPick={pickCell} />
              </div>
            )}
          </DataState>
        </Panel>
        {data && data.trades.length > 0 && (
          <Panel
            title="Trades"
            description="Newest first, in pips."
            className={`${styles.wide} ${stale ? styles.stale : ""}`}
          >
            <TradeTable
              label="Backtest trades"
              trades={data.trades}
              pair={data.pair}
              move="Move at entry"
              names={eventNames(data)}
            />
            {data.no_candles > 0 && (
              <p className={`muted small ${styles.missing}`}>
                {data.no_candles} releases have no stored prices and are left out. Run{" "}
                <code>fxlens update</code>.
              </p>
            )}
          </Panel>
        )}
      </div>
    </>
  );
}

function eventNames(result: Result): Map<string, string> {
  return new Map(result.events.map((e) => [e.code, shortName(e.name)]));
}

/** The answer in the band: the average trade, whether it could be luck, and every trade
 * added up. */
function Outcome({ result, stale }: { result: Result; stale: boolean }) {
  const s = result.summary;
  if (s.trades === 0 || s.mean_net === null) {
    return <p>No trades: every release was skipped. Try a smaller minimum move.</p>;
  }
  const names = eventNames(result);
  const points = result.trades
    .flatMap((t) =>
      t.net === null
        ? []
        : [{ at: t.release_at_utc, name: names.get(t.event_code) ?? t.event_code, net: t.net }],
    )
    .reverse();
  return (
    <div className={`${styles.outcome} ${stale ? styles.stale : ""}`} aria-busy={stale}>
      <div className={styles.answer}>
        <BigFigure value={formatPips(s.mean_net)}>
          pips a trade on average, after the spread
        </BigFigure>
        <Luck s={s} />
      </div>
      <RunningTotal trades={points} />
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
      <p role="status">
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
