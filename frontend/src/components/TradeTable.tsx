import { useState } from "react";
import { Link } from "react-router";
import type { BacktestTrade, PaperTrade } from "../api";
import { usePair, viewLabel } from "../pair";
import { ukDateTime } from "../time";
import PipValue from "./PipValue";
import ScrollTable from "./ScrollTable";
import styles from "./TradeTable.module.css";

interface Props {
  label: string;
  trades: (PaperTrade | BacktestTrade)[]; // newest first
  pair: string;
  move?: string; // heading of the move at entry; left out for rules that do not use it
  shown?: number; // how many to list before "Show all"; a rule on every event has hundreds
  names?: Map<string, string>; // event names by code, to show which event each trade is on
}

/** What a rule did at each release: the backtest's trades or a paper record. */
export default function TradeTable({ label, trades, pair, move, names, shown = 25 }: Props) {
  // A buy of GBP/USD is a sell of USD/GBP, so the side follows the way the pair is shown.
  const { flipped } = usePair();
  const [all, setAll] = useState(false);
  const rows = all ? trades : trades.slice(0, shown);
  return (
    <>
      <ScrollTable label={label}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">Release (UK time)</th>
              {names && <th scope="col">Event</th>}
              <th scope="col">Side ({viewLabel(pair, flipped)})</th>
              {move && (
                <th scope="col" className="num">
                  {move}
                </th>
              )}
              <th scope="col" className="num">
                Before costs
              </th>
              <th scope="col" className="num">
                After costs
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => {
              const code = "event_code" in t ? t.event_code : "";
              return (
                <tr key={`${t.release_at_utc}-${code}`}>
                  <th scope="row" className={styles.release}>
                    {ukDateTime(t.release_at_utc)}
                  </th>
                  {names && (
                    <td className={styles.event}>
                      <Link to={`/events/${code}`}>{names.get(code) ?? code}</Link>
                    </td>
                  )}
                  <td className={t.side === null ? `muted ${styles.side}` : styles.side}>
                    {t.side === null
                      ? "No trade"
                      : (t.side === "long") !== flipped
                        ? "Buy"
                        : "Sell"}
                  </td>
                  {move && (
                    <td className={`num ${styles.move}`}>
                      <PipValue value={t.signal} />
                    </td>
                  )}
                  {t.side === null ? (
                    <td colSpan={2} className={`muted ${styles.before}`}>
                      {t.skipped}
                    </td>
                  ) : (
                    <>
                      <td className={`num ${styles.before}`} data-label="Before costs">
                        <PipValue value={t.gross} kind="result" />
                      </td>
                      <td className={`num ${styles.after}`}>
                        <PipValue value={t.net} kind="result" />
                      </td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollTable>
      {rows.length < trades.length && (
        <button type="button" className={styles.more} onClick={() => setAll(true)}>
          Show all {trades.length}
        </button>
      )}
    </>
  );
}
