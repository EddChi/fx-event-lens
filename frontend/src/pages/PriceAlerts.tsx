import { useId, useState, type FormEvent } from "react";
import { deletePath, postJson, type PriceAlert } from "../api";
import Band from "../components/Band";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import SegmentedControl from "../components/SegmentedControl";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import { usePageTitle } from "../usePageTitle";
import styles from "./PriceAlerts.module.css";

const MARKETS = ["USDC-GBP", "GBP_USD"] as const;
const KINDS = ["level", "move"] as const;
const LEVEL_WAYS = ["up", "down"] as const;
const MOVE_WAYS = ["either", "up", "down"] as const;
const MINUTES = ["15", "60", "240"] as const;

const MARKET_NAME: Record<string, string> = { "USDC-GBP": "USDC-GBP", GBP_USD: "GBP/USD" };
const MARKET_NOTE: Record<(typeof MARKETS)[number], string> = {
  "USDC-GBP":
    "The price of 1 USDC in pounds on Coinbase. It rises when the pound falls against the dollar.",
  GBP_USD: "The price of 1 pound in dollars, from OANDA. Closed at the weekend.",
};
const NONE = <p>No alerts waiting. Save one and it shows here.</p>;
const WAY = { up: "Up", down: "Down", either: "Either way" };
const TIME: Record<string, string> = { "15": "15 min", "60": "1 hour", "240": "4 hours" };

/** At least 4 decimals, as the prices are quoted. */
function price(value: number): string {
  return value.toLocaleString("en-GB", {
    minimumFractionDigits: 4,
    maximumFractionDigits: 6,
    useGrouping: false,
  });
}

function alertText(a: PriceAlert): string {
  const name = MARKET_NAME[a.market] ?? a.market;
  if (a.price !== null)
    return `${name} ${a.direction === "up" ? "rises" : "falls"} to ${price(a.price)}`;
  const verb = { up: "rises", down: "falls", either: "moves" }[a.direction];
  return `${name} ${verb} ${a.percent}% within ${TIME[String(a.minutes)] ?? `${a.minutes} min`}`;
}

/** Prices to watch for (spec section 38). The checks and the Telegram messages come from the
 * alerts job, like the release alerts. */
export default function PriceAlerts() {
  usePageTitle("Price alerts");
  const result = useApi<PriceAlert[]>("/api/price-alerts");
  const done = result.state === "ready" ? result.data.filter((a) => a.done) : [];
  return (
    <>
      <Band
        kicker="A Telegram message when a price gets there"
        name="Price alerts"
        picture={
          <div className={styles.waiting}>
            <h2>Waiting</h2>
            <DataState result={result} what="price alerts" skeletonRows={4} empty={NONE}>
              {(all) => <AlertList alerts={all.filter((a) => !a.done)} onChange={result.reload} />}
            </DataState>
          </div>
        }
      >
        <NewAlert onSaved={result.reload} />
      </Band>
      <div className={styles.layout}>
        {done.length > 0 && (
          <Panel title="Reached">
            <AlertList alerts={done} onChange={result.reload} />
          </Panel>
        )}
        <Panel title="How the checks work">
          <div className={styles.note}>
            <p>
              Every check reads the highest and lowest price of each minute since you saved the
              alert, so a jump that lasts seconds is caught too. The message comes after it: up to 5
              minutes later from the website, about 1 minute later from a computer that runs{" "}
              <code>fxlens alerts watch</code>. By then the price may have gone back.
            </p>
            <p>
              A price alert is done after one message. A move alert stays on until you delete it,
              and starts again from the prices after its last message.
            </p>
            <p>
              Save alerts where the messages come from: on the website once its alerts are live,
              otherwise on that computer. The website and each computer keep their own list.
            </p>
          </div>
        </Panel>
      </div>
    </>
  );
}

function NewAlert({ onSaved }: { onSaved: () => void }) {
  const [market, setMarket] = useState<(typeof MARKETS)[number]>("USDC-GBP");
  const [kind, setKind] = useState<(typeof KINDS)[number]>("level");
  const [levelWay, setLevelWay] = useState<(typeof LEVEL_WAYS)[number]>("up");
  const [moveWay, setMoveWay] = useState<(typeof MOVE_WAYS)[number]>("either");
  const [level, setLevel] = useState("");
  const [percent, setPercent] = useState("0.5");
  const [minutes, setMinutes] = useState<(typeof MINUTES)[number]>("60");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fieldId = useId();

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await postJson<PriceAlert>(
        "/api/price-alerts",
        kind === "level"
          ? { market, direction: levelWay, price: Number(level) }
          : { market, direction: moveWay, percent: Number(percent), minutes: Number(minutes) },
      );
      setLevel("");
      onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className={styles.form} onSubmit={save}>
      <div className={styles.control}>
        <span className="small">Price of</span>
        <SegmentedControl
          label="Price of"
          options={MARKETS}
          value={market}
          onChange={(m) => {
            setMarket(m);
            setLevel(""); // 0.78 pounds means nothing as dollars per pound
          }}
          format={(m) => MARKET_NAME[m]}
        />
        <p className="small">{MARKET_NOTE[market]}</p>
      </div>
      <div className={styles.control}>
        <span className="small">Tell me when it</span>
        <SegmentedControl
          label="Tell me when it"
          options={KINDS}
          value={kind}
          onChange={setKind}
          format={(k) => (k === "level" ? "Reaches a price" : "Moves fast")}
        />
      </div>
      {kind === "level" ? (
        <div className={styles.row}>
          <div className={styles.control}>
            <span className="small">Direction</span>
            <SegmentedControl
              label="Direction"
              options={LEVEL_WAYS}
              value={levelWay}
              onChange={setLevelWay}
              format={(w) => (w === "up" ? "Rises to" : "Falls to")}
            />
          </div>
          <div className={styles.control}>
            <label className="small" htmlFor={fieldId}>
              Price
            </label>
            <input
              key="price"
              id={fieldId}
              className={styles.input}
              type="number"
              inputMode="decimal"
              min="0.0001"
              max="999"
              step="any"
              required
              placeholder={market === "USDC-GBP" ? "0.7850" : "1.2750"}
              value={level}
              onChange={(e) => setLevel(e.target.value)}
            />
          </div>
        </div>
      ) : (
        <>
          <div className={styles.row}>
            <div className={styles.control}>
              <span className="small">Direction</span>
              <SegmentedControl
                label="Direction"
                options={MOVE_WAYS}
                value={moveWay}
                onChange={setMoveWay}
                format={(w) => WAY[w]}
              />
            </div>
            <div className={styles.control}>
              <label className="small" htmlFor={fieldId}>
                By at least, %
              </label>
              <input
                key="percent"
                id={fieldId}
                className={styles.input}
                type="number"
                inputMode="decimal"
                min="0.1"
                max="20"
                step="0.01"
                required
                value={percent}
                onChange={(e) => setPercent(e.target.value)}
              />
            </div>
          </div>
          <div className={styles.control}>
            <span className="small">Within</span>
            <SegmentedControl
              label="Within"
              options={MINUTES}
              value={minutes}
              onChange={setMinutes}
              format={(m) => TIME[m]}
            />
          </div>
        </>
      )}
      <div>
        <button type="submit" className={styles.save} disabled={saving}>
          {saving ? "Saving" : "Save alert"}
        </button>
      </div>
      {error && <p role="alert">Not saved: {error}</p>}
    </form>
  );
}

function AlertList({ alerts, onChange }: { alerts: PriceAlert[]; onChange: () => void }) {
  const [error, setError] = useState<string | null>(null);

  async function remove(id: number) {
    try {
      await deletePath(`/api/price-alerts/${id}`);
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  if (alerts.length === 0) return NONE;
  return (
    <>
      <ul className={styles.list}>
        {alerts.map((a) => (
          <li key={a.id}>
            <div>
              <p className={styles.what}>{alertText(a)}</p>
              <p className="small muted">{status(a)}</p>
            </div>
            <button
              type="button"
              className={styles.remove}
              aria-label={`Delete: ${alertText(a)}`}
              onClick={() => remove(a.id)}
            >
              Delete
            </button>
          </li>
        ))}
      </ul>
      {error && <p role="alert">Not deleted: {error}</p>}
    </>
  );
}

function status(a: PriceAlert): string {
  if (a.last_hit_at === null || a.last_price === null) return `Since ${ukDateTime(a.created_at)}`;
  const when = ukDateTime(a.last_hit_at);
  return a.done ? `Reached ${when}` : `Last went off ${when}, at ${price(a.last_price)}`;
}
