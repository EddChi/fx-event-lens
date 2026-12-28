import { useState } from "react";
import type { ConvertingNow, EventSummary } from "../api";
import { around, type BusyTime, busyTimes, clock, dollars, span } from "../converting";
import { usePair } from "../pair";
import { ukTime } from "../time";
import { useApi } from "../useApi";
import styles from "./Converting.module.css";
import DataState from "./DataState";

const DAY = 24 * 60 * 60_000;
const AMOUNT_KEY = "fxlens.amount";

function storedAmount(): string {
  try {
    return window.localStorage.getItem(AMOUNT_KEY) ?? "1000";
  } catch {
    return "1000"; // storage can be blocked
  }
}

function names(busy: BusyTime): string {
  return busy.releases.map((r) => `${r.names.join(", ")} at ${ukTime(r.at)}`).join("; ");
}

/** The answer in one line, and why. `known` is how far the list can be trusted. */
function Answer({ busy, known, now }: { busy: BusyTime[]; known: number; now: Date }) {
  const { current, next } = around(busy, now);
  if (current) {
    return (
      <>
        <p className={styles.answer}>Wait until {clock(current.end, now)} if you can</p>
        <p>{names(current)}. The price can jump until about an hour after a release.</p>
      </>
    );
  }
  if (known <= now.getTime()) {
    return (
      <>
        <p className={styles.answer}>Not known right now</p>
        <p>This week&apos;s calendar has not been fetched yet, so a release could be missing.</p>
      </>
    );
  }
  const first = next && next.start < known ? next : null;
  return (
    <>
      <p className={styles.answer}>Clear until {clock(first ? first.start : known, now)}</p>
      <p>
        {first ? `Then ${names(first)}.` : "No high or medium-impact release is due before then."}{" "}
        The price still moves for other reasons.
      </p>
    </>
  );
}

/** The next 24 hours as a line, with the busy times filled in. For the eye only: the list
 * below it says the same. */
function Timeline({ busy, now }: { busy: BusyTime[]; now: Date }) {
  const from = now.getTime();
  const share = (ms: number) => Math.min(100, Math.max(0, ((ms - from) / DAY) * 100));
  return (
    <div className={styles.timeline} aria-hidden="true">
      <div className={styles.line}>
        {busy.map((b) => (
          <span
            key={b.start}
            style={{ left: `${share(b.start)}%`, width: `${share(b.end) - share(b.start)}%` }}
          />
        ))}
      </div>
      <div className={styles.ticks}>
        {[0, 6, 12, 18, 24].map((h) => (
          <span key={h}>
            {h === 0 ? "Now" : ukTime(new Date(from + (h * DAY) / 24).toISOString())}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Is this a clear moment to change money, or is a release about to move the price
 * (spec section 36)? It never says which way. */
export default function Converting({ tracked, now }: { tracked: EventSummary[]; now: Date }) {
  const { pair } = usePair();
  const [text, setText] = useState(storedAmount);
  const result = useApi<ConvertingNow>(`/api/converting?pair=${pair}`);
  const amount = Number(text);
  const symbol = pair.startsWith("GBP") ? "£" : "€";

  const change = (value: string) => {
    setText(value);
    try {
      window.localStorage.setItem(AMOUNT_KEY, value);
    } catch {
      // not saved, but the sums still change
    }
  };

  return (
    <section className={styles.converting} aria-labelledby="converting">
      <div className={styles.head}>
        <h2 id="converting">Converting today?</h2>
        <label className={styles.amount}>
          Amount in {symbol}
          <input
            type="number"
            inputMode="decimal"
            min="0"
            step="any"
            value={text}
            onChange={(e) => change(e.target.value)}
          />
        </label>
      </div>
      <DataState result={result} what="the next 24 hours" empty={null} skeletonRows={3}>
        {(data) => {
          // The list covers 24 hours from when it was fetched, so an old one cannot say "clear".
          if (Date.parse(data.until) - now.getTime() < DAY / 2) {
            return <p>This page has been open for a while. Reload it for the next 24 hours.</p>;
          }
          const ends = data.calendar_until ? Date.parse(data.calendar_until) : 0;
          const busy = busyTimes(data.events, tracked).filter((b) => b.end > now.getTime());
          return (
            <>
              <Answer busy={busy} known={Math.min(ends, Date.parse(data.until))} now={now} />
              <Timeline busy={busy} now={now} />
              {busy.length > 0 && (
                <ul className={styles.times}>
                  {busy.map((b) => (
                    <li key={b.start}>
                      <span className={styles.when}>{span(b, now)}</span>
                      <span>{names(b)}</span>
                      <span className={styles.swing}>
                        {b.pips === null
                          ? "Size not known"
                          : amount > 0
                            ? `About ${dollars(b.pips, amount)} either way`
                            : `About ${b.pips.toFixed(0)} pips either way`}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {ends > now.getTime() && ends < Date.parse(data.until) && (
                <p className={styles.gap}>
                  The weekly calendar ends at {clock(ends, now)}. After that only the events tracked
                  here are listed.
                </p>
              )}
              <p className={`muted small ${styles.note}`}>
                A busy time runs from 10 minutes before a release to an hour after it. The amount is
                the typical move in that hour since 2025: half were smaller, and it can go for or
                against you. It leaves out Coinbase&apos;s fee and the gap between its buying and
                selling price.
              </p>
            </>
          );
        }}
      </DataState>
    </section>
  );
}
