import type { ReactNode } from "react";
import type { BacktestSummary } from "../api";
import PipValue from "./PipValue";
import { FEW_TRADES } from "../rules";
import styles from "./TradeSummary.module.css";

function luck(t: number | null, trades: number): string {
  if (t === null) return "Too few trades to tell.";
  if (trades < FEW_TRADES) {
    return `Only ${trades} trades, too few to judge whatever the t-score. A few lucky releases can make it look good.`;
  }
  return Math.abs(t) < 2
    ? "Could well be luck (a rough rule needs about 2)."
    : "Less likely to be luck alone. Check nearby settings and newer releases.";
}

/** Trades, wins, totals and the t-score of a set of trades: a backtest or a paper record. */
export default function TradeSummary({ s, empty }: { s: BacktestSummary; empty: ReactNode }) {
  if (s.trades === 0) return <p>{empty}</p>;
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
          <span className={s.trades < FEW_TRADES ? undefined : "muted"}>
            {luck(s.t_score, s.trades)}
          </span>
        </dd>
      </div>
    </dl>
  );
}
