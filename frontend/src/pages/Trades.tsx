import { Fragment, useState } from "react";
import { deletePath, postJson, type TradeGroup, type Trades, type TradesImported } from "../api";
import { formatHeld, formatPercent, formatPounds, formatResult, trimExport } from "../coinbase";
import Band from "../components/Band";
import table from "../components/BandTable.module.css";
import BigFigure from "../components/BigFigure";
import ConfirmButton from "../components/ConfirmButton";
import DataState from "../components/DataState";
import Panel from "../components/Panel";
import RunningTotal from "../components/RunningTotal";
import ScrollTable from "../components/ScrollTable";
import { ukDateTime, ukDay } from "../time";
import { useApi } from "../useApi";
import { usePageTitle } from "../usePageTitle";
import styles from "./Trades.module.css";

const SHOWN = 25;
const LARGEST = 4_000_000; // characters in one file, just under what the host accepts

function day(iso: string): string {
  return `${ukDay(iso)} ${iso.slice(0, 4)}`;
}

function usdc(value: number): string {
  return value.toLocaleString("en-GB", { maximumFractionDigits: 2 });
}

/** The user's own Coinbase trades: pounds into USDC and back (spec section 40). */
export default function TradesPage() {
  usePageTitle("My trades");
  const result = useApi<Trades>("/api/trades");
  const data = result.state === "ready" ? result.data : null;
  const total = data?.total;
  return (
    <>
      <Band
        kicker={
          data?.first && data.last
            ? `Coinbase, ${day(data.first)} to ${day(data.last)}`
            : "Pounds to USDC and back, from your Coinbase export"
        }
        name="My trades"
        picture={
          <DataState
            result={result}
            what="your trades"
            skeletonRows={6}
            isEmpty={(d) => d.total === null}
            empty={
              <>
                <h2>No round trips yet</h2>
                <p>Add your Coinbase export below. It is stored in your own database only.</p>
              </>
            }
          >
            {(d) => (
              <div className={styles.outcome}>
                <BigFigure value={formatResult(d.total!.profit)}>
                  from {d.total!.trips} {d.total!.trips === 1 ? "sale" : "sales"} back to pounds,
                  after {formatPounds(d.fees)} in fees
                </BigFigure>
                <RunningTotal
                  trades={d.trips
                    .map((t) => ({ at: t.closed, name: `${usdc(t.usdc)} USDC`, net: t.profit }))
                    .reverse()}
                  format={formatResult}
                  unit=""
                  costs="after costs"
                />
              </div>
            )}
          </DataState>
        }
      >
        {data && total && (
          <table className={table.figures}>
            <caption className="visually-hidden">All round trips together</caption>
            <tbody>
              <tr>
                <th scope="row">Sold at a profit</th>
                <td className="num">
                  {total.won} of {total.trips} ({Math.round((100 * total.won) / total.trips)}%)
                </td>
              </tr>
              <tr>
                <th scope="row">Typical result</th>
                <td className="num">{formatPercent(total.percent)}</td>
              </tr>
              <tr>
                <th scope="row">Typical time held</th>
                <td className="num">{formatHeld(total.held_hours)}</td>
              </tr>
              <tr>
                <th scope="row">Worst result</th>
                <td className="num">
                  {formatResult(data.trips.reduce((low, t) => Math.min(low, t.profit), Infinity))}
                </td>
              </tr>
              {data.holding && (
                <tr>
                  <th scope="row">Not sold yet</th>
                  <td className="num">{usdc(data.holding.usdc)} USDC</td>
                </tr>
              )}
            </tbody>
          </table>
        )}
        {data?.holding && <Holding holding={data.holding} />}
      </Band>
      <div className={styles.layout}>
        {data && data.groups.length > 0 && <Groups data={data} />}
        {data && data.trips.length > 0 && <Trips data={data} />}
        <ImportPanel data={data} onChange={result.reload} />
        <Panel title="How this is worked out">
          <div className={styles.note}>
            <p>
              Each sale is matched with the oldest USDC you still held. Sales within 10 minutes of
              each other count as one. The result is the pounds received minus the pounds paid, with
              Coinbase&apos;s fees in both.
            </p>
            <p>
              The part from the pound is what the same USDC would have made at the market&apos;s
              GBP/USD rate at both moments. The rest comes from Coinbase&apos;s price being better
              or worse than the market&apos;s, less fees. A sale counts as better than the market
              when that rest is 0.25% of the amount or more. The market is closed at weekends, so
              those trades have no split. One USDC is taken as one dollar.
            </p>
            <p>This is not a tax calculation: HMRC matches purchases and sales by other rules.</p>
          </div>
        </Panel>
      </div>
    </>
  );
}

function Holding({ holding }: { holding: NonNullable<Trades["holding"]> }) {
  const { paid, worth, priced_at } = holding;
  return (
    <p className={styles.holding}>
      You paid {formatPounds(paid)} for the USDC not sold yet.
      {worth !== null && priced_at && (
        <>
          {" "}
          It was worth about {formatPounds(worth)} at the last stored GBP/USD price,{" "}
          {ukDateTime(priced_at)}. That is {formatResult(worth - paid)}, not counted in the total.
        </>
      )}
    </p>
  );
}

function Result({ value, text }: { value: number; text: string }) {
  return <span className={value > 0 ? "up" : value < 0 ? "down" : ""}>{text}</span>;
}

function Groups({ data }: { data: Trades }) {
  const headings = [...new Set(data.groups.map((g) => g.heading))];
  return (
    <Panel
      title="Where the results came from"
      description="Typical is the middle sale of the group. With only a few sales, a difference between groups can easily be luck."
    >
      {data.waiting > 0 && (
        <p className={styles.waiting}>
          The market rate is still missing for {data.waiting} trades. The next data update looks it
          up.
        </p>
      )}
      <ScrollTable label="Results by group">
        <table className={styles.groups}>
          <thead>
            <tr>
              <th scope="col">Sales</th>
              <th scope="col" className="num">
                Count
              </th>
              <th scope="col" className="num">
                Won
              </th>
              <th scope="col" className="num">
                Typical
              </th>
              <th scope="col" className="num">
                Total
              </th>
            </tr>
          </thead>
          <tbody>
            {headings.map((heading) => (
              <Fragment key={heading}>
                <tr className={styles.heading}>
                  <th scope="colgroup" colSpan={5}>
                    {heading}
                  </th>
                </tr>
                {data.groups
                  .filter((g) => g.heading === heading)
                  .map((g) => (
                    <GroupRow key={g.name} group={g} />
                  ))}
              </Fragment>
            ))}
          </tbody>
        </table>
      </ScrollTable>
    </Panel>
  );
}

function GroupRow({ group: g }: { group: TradeGroup }) {
  return (
    <tr>
      <th scope="row">{g.name}</th>
      <td className="num">{g.trips}</td>
      <td className="num">{Math.round((100 * g.won) / g.trips)}%</td>
      <td className="num">
        <Result value={g.percent} text={formatPercent(g.percent)} />
      </td>
      <td className="num">
        <Result value={g.profit} text={formatResult(g.profit)} />
      </td>
    </tr>
  );
}

function Trips({ data }: { data: Trades }) {
  const [all, setAll] = useState(false);
  const rows = all ? data.trips : data.trips.slice(0, SHOWN);
  return (
    <Panel
      title="Every sale"
      description="Newest first, in UK time. Events are the tracked releases within an hour of the purchase or the sale."
    >
      <ScrollTable label="Every sale">
        <table className={styles.trips}>
          <thead>
            <tr>
              <th scope="col">Sold</th>
              <th scope="col">Held</th>
              <th scope="col" className="num">
                Paid
              </th>
              <th scope="col" className="num">
                Received
              </th>
              <th scope="col" className="num">
                From the pound
              </th>
              <th scope="col" className="num">
                From Coinbase
              </th>
              <th scope="col" className="num">
                Result
              </th>
              <th scope="col">Events</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <tr key={`${t.closed}-${t.usdc}`}>
                <th scope="row" className={styles.sold}>
                  {ukDateTime(t.closed)}
                </th>
                <td className={styles.held}>{formatHeld(t.held_hours)}</td>
                <td className={`num ${styles.paid}`} data-label="Paid">
                  {formatPounds(t.paid)}
                </td>
                <td className={`num ${styles.received}`} data-label="Received">
                  {formatPounds(t.received)}
                </td>
                <td className={`num ${styles.pound}`} data-label="From the pound">
                  {t.from_pound === null ? "-" : formatResult(t.from_pound)}
                </td>
                <td className={`num ${styles.coinbase}`} data-label="From Coinbase">
                  {t.from_coinbase === null ? "-" : formatResult(t.from_coinbase)}
                </td>
                <td className={`num ${styles.result}`}>
                  <Result value={t.profit} text={formatResult(t.profit)} />{" "}
                  <span className="muted small">{formatPercent(t.percent)}</span>
                </td>
                <td className={styles.events}>
                  {t.bought_near.length > 0 && <>Bought near {t.bought_near.join(", ")}. </>}
                  {t.sold_near.length > 0 && <>Sold near {t.sold_near.join(", ")}.</>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollTable>
      {rows.length < data.trips.length && (
        <button type="button" className={styles.button} onClick={() => setAll(true)}>
          Show all {data.trips.length}
        </button>
      )}
    </Panel>
  );
}

function ImportPanel({ data, onChange }: { data: Trades | null; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<string[]>([]);

  async function add(input: HTMLInputElement) {
    const files = [...(input.files ?? [])];
    if (files.length === 0) return;
    setBusy(true);
    const said: string[] = [];
    for (const file of files) {
      said.push(`${file.name}: ${await addFile(file)}`);
      setMessages([...said]);
    }
    input.value = ""; // so that the same file can be chosen again
    setBusy(false);
    onChange();
  }

  return (
    <Panel
      title="Add your Coinbase export"
      description="A transaction history or a Coinbase Pro report, as CSV. Adding a file again, or one with overlapping dates, does not count anything twice."
      actions={
        data?.imported_at && (
          <ConfirmButton
            label="Delete my trades"
            question="Delete every imported trade from this database?"
            yes="Yes, delete"
            act={() => deletePath("/api/trades")}
            onDone={() => {
              setMessages([]);
              onChange();
            }}
          />
        )
      }
    >
      <div className={styles.import}>
        <label className={styles.file}>
          <span>Choose one or more CSV files</span>
          <input
            type="file"
            accept=".csv,text/csv"
            multiple
            disabled={busy}
            onChange={(e) => void add(e.target)}
          />
        </label>
        <div role="status">
          {busy && <p>Adding...</p>}
          {messages.map((m) => (
            <p key={m}>{m}</p>
          ))}
        </div>
        <ul className={styles.facts}>
          <li>
            Only the rows about USDC are stored: when, how much, the pounds and the fee. From a
            transaction history, your name and other coins never leave this browser.
          </li>
          {data?.imported_at && <li>Last added {ukDateTime(data.imported_at)}.</li>}
          {data && data.unmatched_usdc >= 0.01 && (
            <li>
              {usdc(data.unmatched_usdc)} USDC was sold for pounds without a purchase in pounds in
              these files, so it is left out of the results. An older file may have it.
            </li>
          )}
          {data && data.moved_out_usdc >= 0.01 && (
            <li>
              {usdc(data.moved_out_usdc)} USDC bought with pounds was sent away or swapped for
              another coin, so it has no result here.
            </li>
          )}
        </ul>
      </div>
    </Panel>
  );
}

async function addFile(file: File): Promise<string> {
  try {
    const text = trimExport(await file.text());
    if (text === null) return "not a Coinbase transaction history or Coinbase Pro report.";
    if (text.length > LARGEST) return "too large. Export a shorter period, such as one year.";
    const done = await postJson<TradesImported>("/api/trades/import", { text });
    const unread = Object.entries(done.unread).map(([type, n]) => `${n} ${type}`);
    return (
      `${done.added} rows added, ${done.known} already there.` +
      (unread.length > 0 ? ` Not understood and left out: ${unread.join(", ")}.` : "")
    );
  } catch (err) {
    return err instanceof Error ? err.message : String(err);
  }
}
