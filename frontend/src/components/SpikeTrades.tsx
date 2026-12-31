import type { SpikeTrade, Spikes } from "../api";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import DataState from "./DataState";
import Panel from "./Panel";
import ScrollTable from "./ScrollTable";
import styles from "./SpikeTrades.module.css";
import summary from "./TradeSummary.module.css";

/** "+£5.01" or "-£7.88" */
export function pounds(value: number): string {
  return `${value < 0 ? "-" : "+"}£${Math.abs(value).toFixed(2)}`;
}

/** "5 min", "3 h 20 min" or "24 h" */
export function held(from: string, to: string): string {
  const minutes = Math.round((Date.parse(to) - Date.parse(from)) / 60_000);
  const [h, m] = [Math.floor(minutes / 60), minutes % 60];
  return [h > 0 && `${h} h`, (m > 0 || h === 0) && `${m} min`].filter(Boolean).join(" ");
}

function Result({ value }: { value: number }) {
  return <span className={value < 0 ? styles.loss : styles.gain}>{pounds(value)}</span>;
}

/** Pretend trades on Coinbase's own USDC-GBP price spikes (spec section 39). */
export default function SpikeTrades() {
  const result = useApi<Spikes>("/api/paper/spikes");
  return (
    <Panel
      title="Coinbase price spikes"
      description="Pretends that £1,000 is always waiting in an order to buy USDC on Coinbase, 0.5% below its normal price. When a large order knocks the price down past it, the USDC is sold back at the normal price. No real order is placed."
    >
      <DataState
        result={result}
        what="price spike trades"
        isEmpty={(s) => s.checked_to === null}
        empty={<p>Not started yet. The first check comes with the next alerts pass or update.</p>}
      >
        {(s) => <Record spikes={s} />}
      </DataState>
      <p className={styles.note}>
        On past prices the same rule made £126 from 34 trades in 2025 and £107 from 28 in 2026, so
        expect two or three trades a month. The worst past trade lost £105, in March 2023, when USDC
        was briefly worth less than a dollar.
      </p>
    </Panel>
  );
}

function Record({ spikes }: { spikes: Spikes }) {
  const { trades, order, checked_to: checked } = spikes;
  const done = trades.flatMap((t) => (t.profit === null ? [] : [t.profit]));
  const total = done.reduce((sum, p) => sum + p, 0);
  return (
    <div className={styles.record}>
      <dl className={summary.summary}>
        <div>
          <dt>Total since {ukDateTime(spikes.since).split(",")[0]}</dt>
          <dd>{done.length === 0 ? "No trades yet" : <Result value={total} />}</dd>
        </div>
        {done.length > 0 && (
          <>
            <div>
              <dt>Made money</dt>
              <dd>
                {done.filter((p) => p > 0).length}{" "}
                <span className="muted">
                  of {done.length} {done.length === 1 ? "trade" : "trades"}
                </span>
              </dd>
            </div>
            <div>
              <dt>Best and worst</dt>
              <dd>
                <Result value={Math.max(...done)} /> <span className="muted">and</span>{" "}
                <Result value={Math.min(...done)} />
              </dd>
            </div>
          </>
        )}
        {order && (
          <>
            <div>
              <dt>Normal price</dt>
              <dd>{order.normal.toFixed(4)}</dd>
            </div>
            <div>
              <dt>Order waiting at</dt>
              <dd>{order.price.toFixed(4)}</dd>
            </div>
          </>
        )}
        <div>
          <dt>Checked up to</dt>
          <dd>{checked && ukDateTime(checked)}</dd>
        </div>
      </dl>
      {trades.length > 0 && <Trades trades={trades} />}
    </div>
  );
}

function Trades({ trades }: { trades: SpikeTrade[] }) {
  return (
    <ScrollTable label="Pretend trades on Coinbase price spikes">
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Bought (UK time)</th>
            <th scope="col" className="num">
              Bought at
            </th>
            <th scope="col" className="num">
              Sold at
            </th>
            <th scope="col">After</th>
            <th scope="col" className="num">
              Result
            </th>
          </tr>
        </thead>
        <tbody>
          {trades.map((t) => (
            <tr key={t.bought_at}>
              <th scope="row" className={styles.when}>
                {ukDateTime(t.bought_at)}
              </th>
              <td className={`num ${styles.buy}`} data-label="Bought at">
                {t.buy_price.toFixed(4)}
              </td>
              <td className={`num ${styles.sell}`} data-label="Sold at">
                {t.sell_price === null ? "-" : t.sell_price.toFixed(4)}
              </td>
              <td className={styles.held}>
                {t.sold_at === null ? "Still open" : held(t.bought_at, t.sold_at)}
                {t.reached === false && ", not back at normal"}
              </td>
              <td className={`num ${styles.result}`}>
                {t.profit === null ? "-" : <Result value={t.profit} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollTable>
  );
}
