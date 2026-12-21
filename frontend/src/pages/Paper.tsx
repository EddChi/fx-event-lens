import { useState } from "react";
import { Link } from "react-router";
import { deletePath, postJson, type PaperRule, type PaperTrade } from "../api";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import PipValue from "../components/PipValue";
import ScrollTable from "../components/ScrollTable";
import TradeSummary from "../components/TradeSummary";
import { usePair, viewLabel } from "../pair";
import { ukDateTime } from "../time";
import { isFixed, ruleSentence } from "../rules";
import { useApi } from "../useApi";
import styles from "./Paper.module.css";

/** Saved rules tracked on new releases (spec section 23). The results are worked out and
 * stored by `fxlens alerts watch`; this page only shows them. */
export default function Paper() {
  const rules = useApi<PaperRule[]>("/api/paper");
  return (
    <div className={styles.layout}>
      <Panel
        title="Paper trading"
        level={1}
        description="Rules saved from the Backtest page, tested on new releases only. No orders are placed."
      >
        <p className={`muted small ${styles.note}`}>
          About 2 minutes after each exit, <code>fxlens alerts watch</code> works out the trade the
          rule would have taken at the real bid and ask, stores it here and sends it to Telegram.
          Save rules on the computer that runs the alerts. Each computer has its own database: to
          copy the rules to the other one, run <code>fxlens paper export</code> here and{" "}
          <code>fxlens paper import</code> there. Its <code>fxlens update</code> then fills in the
          same trades, without Telegram, once a release is 6 hours old.
        </p>
      </Panel>
      <DataState
        result={rules}
        what="paper trading rules"
        skeletonRows={4}
        isEmpty={(d) => d.length === 0}
        empty={
          <Panel title="No rules yet">
            <p>
              Pick a rule on the <Link to="/backtest">Backtest</Link> page and press{" "}
              <strong>Paper trade this rule</strong>.
            </p>
          </Panel>
        }
      >
        {(d) => (
          <>
            {d.map((r) => (
              <RulePanel key={r.id} rule={r} onChange={rules.reload} />
            ))}
          </>
        )}
      </DataState>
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
      <TradeSummary
        s={rule.summary}
        empty={
          rule.summary.releases === 0
            ? "No releases yet. The first result comes about 2 minutes after the exit of the next release."
            : "No trades yet: every release so far was skipped."
        }
      />
      {rule.trades.length > 0 && (
        <div className={styles.trades}>
          <PaperTable rule={rule} trades={rule.trades} />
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

function PaperTable({ rule, trades }: { rule: PaperRule; trades: PaperTrade[] }) {
  // A buy of GBP/USD is a sell of USD/GBP, so the side follows the way the pair is shown.
  const { flipped } = usePair();
  const showMove = !isFixed(rule.rule.mode);
  return (
    <ScrollTable label={`Paper trades, ${rule.event_name}`}>
      <table>
        <thead>
          <tr>
            <th scope="col">Release (UK time)</th>
            <th scope="col">Side ({viewLabel(rule.pair, flipped)})</th>
            {showMove && (
              <th scope="col" className="num">
                Move at T+{rule.rule.entry}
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
          {trades.map((t) => (
            <tr key={t.release_at_utc}>
              <th scope="row">{ukDateTime(t.release_at_utc)}</th>
              {t.side === null ? (
                <>
                  <td className="muted">No trade</td>
                  {showMove && (
                    <td className="num">
                      <PipValue value={t.signal} />
                    </td>
                  )}
                  <td colSpan={2} className="muted">
                    {t.skipped}
                  </td>
                </>
              ) : (
                <>
                  <td>{(t.side === "long") !== flipped ? "Buy" : "Sell"}</td>
                  {showMove && (
                    <td className="num">
                      <PipValue value={t.signal} />
                    </td>
                  )}
                  <td className="num">
                    <PipValue value={t.gross} kind="result" />
                  </td>
                  <td className="num">
                    <PipValue value={t.net} kind="result" />
                  </td>
                </>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollTable>
  );
}
