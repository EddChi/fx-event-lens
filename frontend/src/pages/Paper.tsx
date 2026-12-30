import { useState } from "react";
import { Link } from "react-router";
import { deletePath, postJson, type PaperRule } from "../api";
import Band from "../components/Band";
import table from "../components/BandTable.module.css";
import BigFigure from "../components/BigFigure";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import RunningTotal from "../components/RunningTotal";
import SpikeTrades from "../components/SpikeTrades";
import TradeSummary, { Luck } from "../components/TradeSummary";
import TradeTable from "../components/TradeTable";
import { formatPips } from "../chartData";
import { shortName } from "../nextRelease";
import { viewLabel } from "../pair";
import { ukDateTime } from "../time";
import { isFixed, ruleSentence } from "../rules";
import { usePageTitle } from "../usePageTitle";
import { useApi } from "../useApi";
import styles from "./Paper.module.css";

/** Saved rules tracked on new releases (spec section 23). The results are worked out and
 * stored by the alerts job (section 28 online, `fxlens alerts watch` on a computer). */
export default function Paper() {
  usePageTitle("Paper trading");
  const result = useApi<PaperRule[]>("/api/paper");
  const rules = result.state === "ready" ? result.data : [];
  const running = rules.filter((r) => !r.stopped_at).length;
  return (
    <>
      <Band
        kicker="Saved rules on new releases, no orders placed"
        name="Paper trading"
        picture={
          <DataState
            result={result}
            what="paper trading rules"
            skeletonRows={6}
            empty={
              <>
                <h2>No rules yet</h2>
                <p>
                  Pick a rule on the <Link to="/backtest">Backtest</Link> page and press{" "}
                  <strong>Paper trade this rule</strong>.
                </p>
              </>
            }
          >
            {(d) => <Outcome rules={d} />}
          </DataState>
        }
      >
        <p className={styles.intro}>
          A backtest can look good by luck. Each rule here is fixed before the releases it is tested
          on, at the real bid and ask.
        </p>
        {rules.length > 0 && (
          <table className={table.figures}>
            <caption className="visually-hidden">All rules together</caption>
            <tbody>
              <tr>
                <th scope="row">Rules running</th>
                <td className="num">
                  {running} of {rules.length}
                </td>
              </tr>
              <tr>
                <th scope="row">Trades taken</th>
                <td className="num">{sum(rules, (r) => r.summary.trades)}</td>
              </tr>
              <tr>
                <th scope="row">Trades won</th>
                <td className="num">{sum(rules, (r) => r.summary.wins)}</td>
              </tr>
            </tbody>
          </table>
        )}
      </Band>
      <div className={styles.layout}>
        {rules.map((r) => (
          <RulePanel key={r.id} rule={r} onChange={result.reload} />
        ))}
        <SpikeTrades />
        <Panel title="How the rules' results are worked out">
          <p className={styles.note}>
            A few minutes after each exit, the alerts job works out the trade the rule would have
            taken, stores it here and sends it to Telegram. Save rules where the alerts run: on the
            website once its alerts are live, otherwise on the computer that runs{" "}
            <code>fxlens alerts watch</code>. The website and each computer keep their own rules.
          </p>
        </Panel>
      </div>
    </>
  );
}

function sum(rules: PaperRule[], of: (r: PaperRule) => number): number {
  return rules.reduce((total, r) => total + of(r), 0);
}

/** Every trade of every rule in time order, added up. */
function Outcome({ rules }: { rules: PaperRule[] }) {
  const points = rules
    .flatMap((r) =>
      r.trades.flatMap((t) =>
        t.net === null ? [] : [{ at: t.release_at_utc, name: shortName(r.event_name), net: t.net }],
      ),
    )
    .sort((a, b) => a.at.localeCompare(b.at));
  if (points.length === 0) {
    return <p>No trades yet. The first result comes a few minutes after the next exit.</p>;
  }
  return (
    <div className={styles.outcome}>
      <BigFigure value={formatPips(points.reduce((total, p) => total + p.net, 0))}>
        pips from every rule together, stopped ones too, after the spread
      </BigFigure>
      <RunningTotal trades={points} />
    </div>
  );
}

function ruleText(r: PaperRule): string {
  const { mode, entry, exit, min_move } = r.rule;
  return `${ruleSentence(mode, entry, exit, min_move, r.pair)} ${viewLabel(r.pair, false)}.`;
}

function backtestLink(r: PaperRule): string {
  const { mode, entry, exit, min_move } = r.rule;
  const q = new URLSearchParams({
    event: r.event_code,
    pair: r.pair,
    mode,
    entry: String(entry),
    exit: String(exit),
    min_move: String(min_move),
  });
  return `/backtest?${q}`;
}

function RulePanel({ rule, onChange }: { rule: PaperRule; onChange: () => void }) {
  const since = `since ${ukDateTime(rule.created_at)}`;
  const status = rule.stopped_at
    ? `Stopped ${ukDateTime(rule.stopped_at)}, was running ${since}.`
    : `Running ${since}.`;
  return (
    <Panel
      title={
        <>
          <Link to={`/events/${rule.event_code}`}>{rule.event_name}</Link>
          {rule.stopped_at && <span className={styles.stopped}>Stopped</span>}
        </>
      }
      description={`${ruleText(rule)} ${status}`}
      actions={
        <div className={styles.actions}>
          <Link to={backtestLink(rule)}>Backtest</Link>
          {rule.stopped_at ? (
            <ConfirmButton
              label="Delete"
              question="Delete this rule and its trades for good?"
              yes="Yes, delete"
              act={() => deletePath(`/api/paper/rules/${rule.id}`)}
              onDone={onChange}
            />
          ) : (
            <ConfirmButton
              label="Stop"
              question="Stop for good? Past trades are kept."
              yes="Yes, stop"
              act={() => postJson(`/api/paper/rules/${rule.id}/stop`)}
              onDone={onChange}
            />
          )}
        </div>
      }
    >
      {rule.summary.releases === 0 ? (
        <p className="muted">
          No releases yet. The first result comes a few minutes after the exit of the next release.
        </p>
      ) : (
        <div className={styles.record}>
          {rule.summary.trades === 0 ? (
            <p className="muted">No trades yet: every release so far was skipped.</p>
          ) : (
            <div className={styles.summary}>
              <TradeSummary s={rule.summary} />
              <Luck s={rule.summary} />
            </div>
          )}
          {rule.trades.length > 0 && (
            <TradeTable
              label={`Paper trades, ${rule.event_name}`}
              trades={rule.trades}
              shown={5}
              pair={rule.pair}
              move={isFixed(rule.rule.mode) ? undefined : `Move at T+${rule.rule.entry}`}
            />
          )}
        </div>
      )}
    </Panel>
  );
}

interface ConfirmProps {
  label: string;
  question: string;
  yes: string;
  act: () => Promise<unknown>;
  onDone: () => void;
}

/** A button that asks once before it acts. */
function ConfirmButton({ label, question, yes, act, onDone }: ConfirmProps) {
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirm() {
    try {
      await act();
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  if (!asking) {
    return (
      <button type="button" className={styles.button} onClick={() => setAsking(true)}>
        {label}
      </button>
    );
  }
  return (
    <span className={styles.confirm}>
      <span className="small">{question}</span>
      <button type="button" className={styles.button} onClick={confirm}>
        {yes}
      </button>
      <button type="button" className={styles.button} onClick={() => setAsking(false)}>
        Cancel
      </button>
      {error && (
        <span role="alert" className="small">
          {error}
        </span>
      )}
    </span>
  );
}
