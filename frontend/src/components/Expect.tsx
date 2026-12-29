import type { ReactNode } from "react";
import type { EventExpect, Tally, Verdict } from "../api";
import { shortName } from "../nextRelease";
import { usePair } from "../pair";
import { useAmount } from "../useAmount";
import { useApi } from "../useApi";
import DataState from "./DataState";
import styles from "./Expect.module.css";

const VERDICTS: Record<Verdict, string> = {
  holds: "Holds up",
  luck: "Could be luck",
  few: "Too few releases",
};
const CURRENCIES: Record<string, string> = { USD: "The dollar", GBP: "The pound" };

/** What a move is worth on an amount of the pair's first currency, in dollars. */
function worth(pips: number, amount: number): string {
  const value = (pips * amount) / 10_000;
  return `$${value.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function percent({ hits, of }: Tally): string {
  return `${Math.round((hits / of) * 100)}%`;
}

function Row({
  question,
  verdict,
  children,
}: {
  question: string;
  verdict?: Verdict;
  children: ReactNode;
}) {
  return (
    <div className={styles.row}>
      <dt>{question}</dt>
      <dd className={styles.answer}>{children}</dd>
      <dd className={styles.verdict}>
        {verdict && <span className={styles[verdict]}>{VERDICTS[verdict]}</span>}
      </dd>
    </div>
  );
}

function Rows({ e, symbol, amount }: { e: EventExpect; symbol: string; amount: number }) {
  const money = CURRENCIES[e.currency] ?? e.currency;
  const size = e.recent ?? e.all_years;
  const longer = e.recent && e.all_years && e.all_years.releases > e.recent.releases;
  const s = e.surprises;
  const bigger = s?.bigger;
  return (
    <dl className={styles.rows}>
      {size && (
        <Row question="How far does it move?">
          Half the time less than <strong>{size.typical.toFixed(0)} pips</strong> after an hour, and
          8 times in 10 no more than {size.most.toFixed(0)}.
          {amount > 0 &&
            ` On ${symbol}${amount.toLocaleString("en-GB")} that is ${worth(size.typical, amount)} and ${worth(size.most, amount)}, for or against you.`}
          {longer && (
            <span className="muted">
              {" "}
              These are the {size.releases} since 2025. Over all {e.all_years?.releases} it was{" "}
              {e.all_years?.typical.toFixed(0)} pips.
            </span>
          )}
        </Row>
      )}
      {e.stands_out.of > 0 && (
        <Row question="Is it the release?" verdict={e.stands_out.verdict}>
          The half hour after moved more than the half hour before in{" "}
          <strong>
            {e.stands_out.hits} of {e.stands_out.of}
          </strong>{" "}
          releases.
        </Row>
      )}
      {s && s.right_t1.of > 0 && (
        <Row question="Which way at first?" verdict={s.right_t1.verdict}>
          In the first minute {money.toLowerCase()} rose after{" "}
          <strong>
            {s.beats_up} of {s.beats}
          </strong>{" "}
          figures above forecast, and fell after{" "}
          <strong>
            {s.misses_down} of {s.misses}
          </strong>{" "}
          below it.
        </Row>
      )}
      {s && s.right_t60.of > 0 && (
        <Row question="Does that last?" verdict={s.right_t60.verdict}>
          An hour later it was on the side the surprise pointed to{" "}
          <strong>{percent(s.right_t60)}</strong> of the time ({s.right_t60.hits} of{" "}
          {s.right_t60.of}).
        </Row>
      )}
      {bigger && bigger.after_larger !== null && bigger.after_smaller !== null && (
        <Row question="Bigger surprise, bigger move?" verdict={bigger.verdict}>
          Typically <strong>{bigger.after_larger.toFixed(0)} pips</strong> an hour after the larger
          surprises, and {bigger.after_smaller.toFixed(0)} after the rest.
        </Row>
      )}
      {!s && e.up_t60.of > 0 && (
        <Row question="Which way?" verdict={e.up_t60.verdict}>
          {money} was higher an hour later after{" "}
          <strong>
            {e.up_t60.hits} of {e.up_t60.of}
          </strong>{" "}
          releases. There are no past forecasts to compare this event with.
        </Row>
      )}
    </dl>
  );
}

/** What past releases say to expect from the next one, each answer with how far it can be
 * trusted (spec section 35). Worded in the event's own currency, so it reads the same from
 * either side of the pair. */
export default function Expect({ code, name }: { code: string; name: string }) {
  const { pair } = usePair();
  const [amount, setAmount] = useAmount();
  const symbol = pair.startsWith("GBP") ? "£" : "€";
  const result = useApi<EventExpect>(`/api/events/${encodeURIComponent(code)}/expect?pair=${pair}`);
  return (
    <section className={styles.expect} aria-labelledby="expect">
      <div className={styles.head}>
        <h2 id="expect">What to expect from {shortName(name)}</h2>
        <label className={styles.amount}>
          Your amount in {symbol}
          <input
            type="number"
            inputMode="decimal"
            min="0"
            step="any"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
        </label>
      </div>
      <DataState result={result} what="what to expect" empty={null}>
        {(e) => (
          <>
            <p className="muted">
              From {e.releases} past releases, the first in {e.since?.slice(0, 4)}.
              {e.shared > 0 &&
                ` ${e.shared} of them came out in the same minute as another event here, so those moves belong to both.`}
            </p>
            <Rows e={e} symbol={symbol} amount={Number(amount)} />
            <p className={`muted small ${styles.note}`}>
              &quot;Holds up&quot; needs at least 30 releases, a pattern that luck alone would give
              less than 1 time in 100, and the same in the older and the newer half. This is a
              record of the past, not a signal to trade: the 10-year study of US figures found no
              trade after the first minute that reliably made money.
            </p>
          </>
        )}
      </DataState>
    </section>
  );
}
