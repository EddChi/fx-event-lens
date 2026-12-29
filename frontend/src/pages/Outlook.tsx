import { useState } from "react";
import type { Lean, Outlook as Data, OutlookCheck, OutlookSide } from "../api";
import Band from "../components/Band";
import table from "../components/BandTable.module.css";
import BigFigure from "../components/BigFigure";
import cards from "../components/CardTable.module.css";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import ScrollTable from "../components/ScrollTable";
import { useApi } from "../useApi";
import { usePageTitle } from "../usePageTitle";
import styles from "./Outlook.module.css";

const LEAN: Record<Lean, string> = { dollars: "Dollars", pounds: "Pounds", neither: "Neither" };

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
  year: "numeric",
});
const monthFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  month: "long",
  year: "numeric",
});

const SHOWN = 8; // calls in the live record before "Show all"

const day = (iso: string) => dayFormat.format(new Date(iso));

/** 0.0213 as "+2.1%", with a true minus sign. */
function move(v: number): string {
  const text = `${Math.abs(v * 100).toFixed(1)}%`;
  return text === "0.0%" ? text : `${v < 0 ? "−" : "+"}${text}`;
}

/** The one slow indicator that held up in the ten year study, and how its calls do from now
 * on (spec section 37). */
export default function Outlook() {
  usePageTitle("Outlook");
  const result = useApi<Data>("/api/outlook");
  const data = result.state === "ready" ? result.data : null;
  return (
    <>
      <Band
        kicker="GBP/USD over the coming weeks"
        name="Dollars or pounds"
        picture={
          <DataState
            result={result}
            what="the outlook"
            skeletonRows={6}
            isEmpty={(d) => d.calls.length === 0}
            empty={
              <>
                <h2>No call yet</h2>
                <p>
                  The next data update stores the first one. To do it now, run{" "}
                  <code>fxlens ingest outlook</code>.
                </p>
              </>
            }
          >
            {(d) => <Now data={d} />}
          </DataState>
        }
      >
        <p className={styles.intro}>
          A lean, not a signal. Every Wednesday, US and UK inflation and unemployment show which
          country has more reason to keep interest rates high. Its currency has tended to do a
          little better.
        </p>
        {data && <HitRates rates={data.hit_rates} />}
      </Band>
      {data && (
        <div className={styles.layout}>
          <LiveRecord calls={data.calls} />
          <PastCalls history={data.history} />
          <Panel title="How to use it">
            <ul className={styles.notes}>
              <li>
                <strong>It is a small edge.</strong> Switching on every call made about 2% a year in
                the study, before the interest pounds could have earned.
              </li>
              <li>
                <strong>It can be wrong for a year.</strong> It leaned to dollars from May 2024 to
                June 2025, while the dollar lost 8.1%.
              </li>
              <li>
                <strong>Calls a week apart are nearly the same call.</strong> The view changes once
                or twice a year, so the live record needs a few years to prove much.
              </li>
              <li>
                <strong>The size of the gap says nothing.</strong> Only which side is higher was
                tested.
              </li>
            </ul>
          </Panel>
        </div>
      )}
    </>
  );
}

function HitRates({ rates }: { rates: Data["hit_rates"] }) {
  return (
    <table className={table.figures}>
      <caption className="visually-hidden">How often the calls were right</caption>
      <thead>
        <tr>
          <th scope="col">Right after</th>
          <th scope="col" className="num">
            Since 2017
          </th>
          <th scope="col" className="num">
            By luck
          </th>
          <th scope="col" className="num">
            Live
          </th>
        </tr>
      </thead>
      <tbody>
        {rates.map((r) => (
          <tr key={r.weeks}>
            <th scope="row">{r.weeks} weeks</th>
            <td className="num">{Math.round(r.right * 100)}%</td>
            <td className="num">{Math.round(r.usual * 100)}%</td>
            <td className="num">
              {r.live_of === 0 ? "None yet" : `${r.live_right} of ${r.live_of}`}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Now({ data }: { data: Data }) {
  const [call] = data.calls;
  const why =
    call.view === "neither"
      ? "US and UK figures call for the same interest rates"
      : call.view === "dollars"
        ? "US figures call for higher interest rates than the UK's"
        : "UK figures call for higher interest rates than the US's";
  const top = Math.max(call.us.pull, call.uk.pull, 0.1);
  return (
    <div className={styles.now}>
      <BigFigure value={LEAN[call.view]}>
        {why}. {data.since && <>It has leaned this way since {day(data.since)}.</>}
      </BigFigure>
      <table className={styles.pulls}>
        <caption>Reason for high interest rates, from inflation and unemployment</caption>
        <thead className="visually-hidden">
          <tr>
            <th scope="col">Country</th>
            <th scope="col">Score</th>
          </tr>
        </thead>
        <tbody>
          <Pull name="US" side={call.us} top={top} />
          <Pull name="UK" side={call.uk} top={top} />
        </tbody>
      </table>
      <p className={styles.week}>Call for the week of {day(call.week)}.</p>
    </div>
  );
}

/** One country's score as a bar from zero. A score below zero has no bar, only its number. */
function Pull({ name, side, top }: { name: string; side: OutlookSide; top: number }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      <td>
        <span className={styles.track}>
          <span
            className={styles.bar}
            style={{ width: `${Math.max(0, side.pull / top) * 100}%` }}
            aria-hidden="true"
          />
          <strong className="num">{side.pull.toFixed(1).replace("-", "−")}</strong>
        </span>
        <span className={styles.parts}>
          Inflation {side.inflation.toFixed(1)}%, unemployment {side.jobless.toFixed(1)}% in{" "}
          {monthFormat.format(new Date(side.month))}
        </span>
      </td>
    </tr>
  );
}

function Outcome({ right, dollar }: { right: boolean; dollar: number }) {
  return (
    <>
      <strong className={right ? styles.right : styles.wrong}>{right ? "Right" : "Wrong"}</strong>{" "}
      <span className="muted">dollar {move(dollar)}</span>
    </>
  );
}

function Check({ check }: { check: OutlookCheck }) {
  if (check.dollar === null) return <span className="muted">Due {day(check.due)}</span>;
  if (check.right === null) return <span className="muted">Dollar {move(check.dollar)}</span>;
  return <Outcome right={check.right} dollar={check.dollar} />;
}

function LiveRecord({ calls }: { calls: Data["calls"] }) {
  const [all, setAll] = useState(false);
  return (
    <Panel
      title="Live record"
      description="Each call is stored in the week it is made and never changed. A missed week stays missing."
    >
      {calls.length === 0 ? (
        <p className="muted">Nothing stored yet.</p>
      ) : (
        <ScrollTable label="Calls stored so far">
          <table className={`${cards.cards} ${styles.record}`}>
            <thead>
              <tr>
                <th scope="col">Week of</th>
                <th scope="col">Leaned to</th>
                <th scope="col">4 weeks later</th>
                <th scope="col">13 weeks later</th>
              </tr>
            </thead>
            <tbody>
              {(all ? calls : calls.slice(0, SHOWN)).map((c) => (
                <tr key={c.week}>
                  <th scope="row">{day(c.week)}</th>
                  <td data-label="Leaned to">{LEAN[c.view]}</td>
                  {c.checks.map((k) => (
                    <td key={k.weeks} data-label={`${k.weeks} weeks later`}>
                      <Check check={k} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollTable>
      )}
      {calls.length > SHOWN && !all && (
        <button type="button" className={styles.more} onClick={() => setAll(true)}>
          Show all {calls.length} calls
        </button>
      )}
    </Panel>
  );
}

function PastCalls({ history }: { history: Data["history"] }) {
  return (
    <Panel
      title="Every change of mind since 2017"
      description="Worked out afterwards in the study, from figures as they stand today. Most ended right, but on the way there were many wrong weeks, so the 55% and 60% above are the fairer measure."
    >
      <ScrollTable label="Past changes">
        <table className={`${cards.cards} ${styles.changes}`}>
          <thead>
            <tr>
              <th scope="col">From</th>
              <th scope="col">Leaned to</th>
              <th scope="col">Until the next change</th>
            </tr>
          </thead>
          <tbody>
            {history.map((h) => (
              <tr key={h.start}>
                <th scope="row">{day(h.start)}</th>
                <td data-label="Leaned to">{LEAN[h.view]}</td>
                <td data-label="Until the next change">
                  {h.dollar === null ? (
                    <span className="muted">Still running</span>
                  ) : (
                    <Outcome right={h.dollar > 0 === (h.view === "dollars")} dollar={h.dollar} />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollTable>
    </Panel>
  );
}
