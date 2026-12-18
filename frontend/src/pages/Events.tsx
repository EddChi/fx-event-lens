import { Link } from "react-router";
import type { EventSummary } from "../api";
import DataState from "../components/DataState";
import ImpactBadge from "../components/ImpactBadge";
import Panel from "../components/Panel";
import PastReleasesButton from "../components/PastReleases";
import ScrollTable from "../components/ScrollTable";
import { pairLabel, usePair } from "../pair";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";

function pips(value: number | null): string {
  return value === null ? "-" : value.toFixed(1);
}

/** Every tracked event for the pair, with how big its move usually is. */
export default function Events() {
  const { pair } = usePair();
  const events = useApi<EventSummary[]>(`/api/events?pair=${pair}`);
  return (
    <Panel
      title="Events"
      level={1}
      description={`Tracked releases for ${pairLabel(pair)}. Typical move: the median size after 60 minutes, ignoring direction, in pips.`}
    >
      <DataState
        result={events}
        what="the events"
        skeletonRows={8}
        isEmpty={(d) => d.length === 0}
        empty={
          <p>
            No events yet. Run <code>fxlens seed</code> and <code>fxlens update</code>.
          </p>
        }
      >
        {(d) => (
          <ScrollTable label="Tracked events">
            <table>
              <thead>
                <tr>
                  <th scope="col">Event</th>
                  <th scope="col">Ccy</th>
                  <th scope="col">Impact</th>
                  <th scope="col" className="num">
                    Releases
                  </th>
                  <th scope="col">Last release (UK time)</th>
                  <th scope="col" className="num">
                    Typical move
                  </th>
                  <th scope="col" className="num">
                    Typical range
                  </th>
                  <th scope="col">
                    <span className="visually-hidden">Backtest</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {d.map((e) => (
                  <tr key={e.code}>
                    <th scope="row">
                      {e.releases > 0 ? <Link to={`/events/${e.code}`}>{e.name}</Link> : e.name}
                      {e.releases > 0 && <PastReleasesButton code={e.code} title={e.name} />}
                    </th>
                    <td>{e.currency}</td>
                    <td>
                      <ImpactBadge impact={e.impact} />
                    </td>
                    <td className="num">{e.releases}</td>
                    <td>
                      {e.last_release_at_utc ? (
                        ukDateTime(e.last_release_at_utc)
                      ) : (
                        <span className="muted">None yet</span>
                      )}
                    </td>
                    <td className="num">{pips(e.median_size_t60)}</td>
                    <td className="num">{pips(e.median_range_60)}</td>
                    <td>
                      {e.reactions > 0 && (
                        <Link
                          to={`/backtest?pair=${pair}&event=${e.code}`}
                          aria-label={`Backtest ${e.name}`}
                        >
                          Backtest
                        </Link>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollTable>
        )}
      </DataState>
    </Panel>
  );
}
