import type { SurpriseGroup, SurpriseStudy } from "../api";
import { formatPips } from "../chartData";
import { pairLabel } from "../pair";
import { useApi } from "../useApi";
import cards from "./CardTable.module.css";
import DataState from "./DataState";
import Panel from "./Panel";
import ScrollTable from "./ScrollTable";
import styles from "./SurprisePanel.module.css";

const CLEAR = 2; // a t-score under this could well be luck

function share(right: number, of: number): string {
  return of === 0 ? "-" : `${right} of ${of} (${Math.round((right / of) * 100)}%)`;
}

/** Pips and what they are worth: 40 figures are on show across the events, so even a clear
 * one is no proof. */
function Net({ trade }: { trade: SurpriseGroup["trades"][number] | undefined }) {
  if (!trade || trade.mean_net === null) return "-";
  const clear = trade.t_score !== null && Math.abs(trade.t_score) >= CLEAR;
  return (
    <>
      {formatPips(trade.mean_net)}{" "}
      <span className="muted small">
        {clear ? (trade.mean_net < 0 ? "steady loss" : "unproven") : "could be luck"}
      </span>
    </>
  );
}

/** Does a surprise move the pair, and could you have traded it? (spec section 32) */
export default function SurprisePanel({ code, pair }: { code: string; pair: string }) {
  const study = useApi<SurpriseStudy>(
    `/api/events/${encodeURIComponent(code)}/surprises?pair=${pair}`,
  );
  // Nothing for an event outside the study, so nothing while that is not known either.
  if (study.state === "loading") return null;
  if (study.state === "ready" && study.data.groups.length === 0) return null;
  return (
    <Panel
      title="When the figure beat or missed its forecast"
      description={`A higher figure should help the dollar, so ${pairLabel(pair)} should fall after a beat and rise after a miss.`}
    >
      <DataState result={study} what="the surprise study" empty={null}>
        {(s) => {
          const [every] = s.groups;
          // The larger half says nothing new when most surprises are the same size.
          const groups = s.groups.filter((g) => g === every || g.releases < every.releases);
          return (
            <>
              <p className={styles.finding}>
                {pairLabel(pair)} went the expected way in the first minute after{" "}
                <strong>
                  {every.right_t1} of {every.moved_t1}
                </strong>{" "}
                surprises.
              </p>
              <ScrollTable label="Moves and trades after a surprise">
                <table className={cards.cards}>
                  <thead>
                    <tr>
                      <th scope="col">Releases</th>
                      <th scope="col" className="num">
                        Expected way at 1 min
                      </th>
                      <th scope="col" className="num">
                        At 60 min
                      </th>
                      <th scope="col" className="num">
                        Trade to 15 min
                      </th>
                      <th scope="col" className="num">
                        Trade to 60 min
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {groups.map((g) => (
                      <tr key={g.name}>
                        <th scope="row">{g.name}</th>
                        <td className="num" data-label="Expected way at 1 min">
                          {share(g.right_t1, g.moved_t1)}
                        </td>
                        <td className="num" data-label="At 60 min">
                          {share(g.right_t60, g.moved_t60)}
                        </td>
                        <td className="num" data-label="Trade to 15 min">
                          <Net trade={g.trades.find((t) => t.exit === 15)} />
                        </td>
                        <td className="num" data-label="Trade to 60 min">
                          <Net trade={g.trades.find((t) => t.exit === 60)} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ScrollTable>
              <p className={`muted small ${styles.note}`}>
                Over {s.releases} releases with a forecast, {s.no_surprise} of them exactly as
                forecast. Trades: average pips after the spread, taking the dollar&apos;s side of
                the surprise 1 minute after the release. This is a record of the past, not a signal:
                the 10-year study found no reliable edge for any event.
              </p>
            </>
          );
        }}
      </DataState>
    </Panel>
  );
}
