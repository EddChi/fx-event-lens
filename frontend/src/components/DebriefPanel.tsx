import type { EventHistory, Metrics, PastRelease } from "../api";
import { formatPips } from "../chartData";
import { dollars, formatFigure, surpriseWord } from "../figures";
import { type Pair, usePair, viewLabel } from "../pair";
import { CLEAR_MOVE_PIPS, compareSize, FOLLOW_THROUGH_LABEL, followThrough } from "../stats";
import { useAmount } from "../useAmount";
import { useNow } from "../useApi";
import { Answer, Answers } from "./Answers";
import styles from "./DebriefPanel.module.css";
import Panel from "./Panel";

const DAY = 86_400_000;
const SIZE_LABEL = {
  bigger: "Bigger than usual",
  usual: "About as usual",
  smaller: "Smaller than usual",
};

/** The published figure against its forecast. Nothing for an event without figures. */
function Result({ r, hasSource, age }: { r: PastRelease; hasSource: boolean; age: number }) {
  const figure = (value: number | null) => formatFigure(value, r.unit);
  const question = "What came out?";
  if (r.actual_published !== null) {
    if (r.surprise === null || r.forecast === null) {
      return (
        <Answer question={question}>
          <strong>{figure(r.actual_published)}</strong>
          {r.previous !== null && `, after ${figure(r.previous)} the time before`}. No forecast was
          stored for it.
        </Answer>
      );
    }
    const word = surpriseWord(r.surprise, r.unit);
    return (
      <Answer question={question} tag={word}>
        <strong>
          {r.surprise === 0
            ? "Exactly as forecast."
            : `${word} the forecast by ${figure(Math.abs(r.surprise))}.`}
        </strong>{" "}
        {r.surprise === 0
          ? `It came in at ${figure(r.actual_published)}.`
          : `It came in at ${figure(r.actual_published)}, against ${figure(r.forecast)}.`}
      </Answer>
    );
  }
  if (r.forecast === null) return null;
  return (
    <Answer question={question} tag={hasSource && age < 7 * DAY ? "Not in yet" : "No figure"}>
      The forecast was <strong>{figure(r.forecast)}</strong>.{" "}
      {!hasSource
        ? "This site has no source for the result of this event."
        : age < 7 * DAY
          ? "The published figure comes with one of the next data updates."
          : "No published figure is stored for this release."}
    </Answer>
  );
}

function Moves({
  r,
  metrics: m,
  all,
  pair,
  flipped,
}: {
  r: PastRelease;
  metrics: Metrics;
  all: PastRelease[];
  pair: Pair;
  flipped: boolean;
}) {
  const [amount] = useAmount();
  const compared = compareSize(r, all);
  const held = followThrough(m.pips_t1, m.pips_t60);
  const pips = (value: number | null) =>
    value === null ? "-" : formatPips(flipped && value !== 0 ? -value : value);
  const pounds = Number(amount);
  const end = m.pips_t60;
  return (
    <>
      {end !== null && (
        <Answer question="How big was the move?" tag={compared ? SIZE_LABEL[compared.size] : ""}>
          <strong>{Math.abs(end).toFixed(0)} pips</strong> after 60 minutes
          {compared
            ? `, ${compared.times.toFixed(1)} times the typical ${compared.typical.toFixed(0)} of the ${compared.others} other releases since 2025.`
            : ". There are too few other releases since 2025 to say what is usual."}
        </Answer>
      )}
      {held !== null && (
        <Answer question="Did the first move hold?" tag={FOLLOW_THROUGH_LABEL[held]}>
          {viewLabel(pair, flipped)} was at <strong>{pips(m.pips_t1)} pips</strong> after 1 minute,{" "}
          {pips(m.pips_t5)} after 5, {pips(m.pips_t15)} after 15 and{" "}
          <strong>{pips(m.pips_t60)}</strong> after 60.
          {held === "unclear" &&
            ` Under ${CLEAR_MOVE_PIPS} in the first minute is too little to call.`}
        </Answer>
      )}
      {pair === "GBP_USD" && end !== null && pounds > 0 && (
        <Answer
          question="And for GBP to USDC?"
          tag={end === 0 ? "No difference" : end > 0 ? "Better after" : "Better before"}
        >
          £{pounds.toLocaleString("en-GB")} converted an hour after the release got{" "}
          <strong>
            {end === 0 ? "the same" : `${dollars(end, pounds)} ${end > 0 ? "more" : "less"}`}
          </strong>{" "}
          {end === 0 ? "as" : "than"} just before it.{" "}
          <span className="muted">
            Going by GBP/USD, before fees. Coinbase&apos;s own price can differ a little.
          </span>
        </Answer>
      )}
    </>
  );
}

/** What one release did, in a few answers (spec section 40). */
export default function DebriefPanel({
  release: r,
  history,
}: {
  release: PastRelease;
  history: EventHistory;
}) {
  const { pair, flipped } = usePair();
  const age = useNow().getTime() - Date.parse(r.release_at_utc);
  return (
    <div className={styles.debrief}>
      <Panel title="Debrief">
        {r.metrics === null && age < DAY && (
          <p>
            The move is not in yet. For a high-impact release it is ready about an hour afterwards,
            for the others with the next data update.
          </p>
        )}
        <Answers>
          <Result r={r} hasSource={history.has_source} age={age} />
          {r.metrics && (
            <Moves r={r} metrics={r.metrics} all={history.releases} pair={pair} flipped={flipped} />
          )}
        </Answers>
      </Panel>
    </div>
  );
}
