import { Link } from "react-router";
import type { EventSummary } from "../api";
import Band from "../components/Band";
import BigFigure from "../components/BigFigure";
import DataState from "../components/DataState";
import ImpactBadge from "../components/ImpactBadge";
import Panel from "../components/Panel";
import PastReleasesButton from "../components/PastReleases";
import ScrollTable from "../components/ScrollTable";
import TypicalMoves from "../components/TypicalMoves";
import { pairLabel, usePair } from "../pair";
import { ukDateTime } from "../time";
import { usePageTitle } from "../usePageTitle";
import { useApi } from "../useApi";
import styles from "./Events.module.css";

function pips(value: number | null): string {
  return value === null ? "-" : value.toFixed(1);
}

/** Every tracked event for the pair, with how big its move usually is, biggest first. */
export default function Events() {
  const { pair } = usePair();
  usePageTitle("Events");
  const result = useApi<EventSummary[]>(`/api/events?pair=${pair}`);
  const events =
    result.state === "ready"
      ? [...result.data].sort((a, b) => (b.median_size_t60 ?? -1) - (a.median_size_t60 ?? -1))
      : [];
  const measured = events.filter((e) => e.median_size_t60 !== null);
  return (
    <>
      <Band
        kicker={`Tracked releases for ${pairLabel(pair)}`}
        name="Events"
        picture={
          <DataState
            result={result}
            what="the events"
            skeletonRows={8}
            empty={
              <p>
                No events yet. Run <code>fxlens seed</code> and <code>fxlens update</code>.
              </p>
            }
          >
            {() =>
              measured.length > 0 ? (
                <TypicalMoves events={measured} />
              ) : (
                <p>
                  No moves worked out yet. Run <code>fxlens update</code>.
                </p>
              )
            }
          </DataState>
        }
      >
        {measured.length > 0 && (
          <BigFigure value={pips(measured[0].median_size_t60)}>
            pips, the typical move after {measured[0].name}. No other event here moves it more.
          </BigFigure>
        )}
      </Band>
      {events.length > 0 && (
        <div className={styles.layout}>
          <Panel
            title="All events"
            description="Typical move: the median size after 60 minutes, ignoring direction. Typical range: the median distance from low to high in that hour. Both in pips, over the releases since 2025."
          >
            <ScrollTable label="Tracked events">
              <table className={styles.table}>
                <thead>
                  <tr>
                    <th scope="col">Event</th>
                    <th scope="col">Impact</th>
                    <th scope="col" className="num">
                      Typical move
                    </th>
                    <th scope="col" className="num">
                      Typical range
                    </th>
                    <th scope="col" className="num">
                      Releases
                    </th>
                    <th scope="col">Last release (UK time)</th>
                    <th scope="col">
                      <span className="visually-hidden">More</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((e) => (
                    <EventRow key={e.code} event={e} pair={pair} />
                  ))}
                </tbody>
              </table>
            </ScrollTable>
          </Panel>
        </div>
      )}
    </>
  );
}

function EventRow({ event: e, pair }: { event: EventSummary; pair: string }) {
  return (
    <tr>
      <th scope="row" className={styles.name}>
        <span className={styles.ccy}>{e.currency}</span>{" "}
        {e.releases > 0 ? <Link to={`/events/${e.code}`}>{e.name}</Link> : e.name}
      </th>
      <td className={styles.impact}>
        <ImpactBadge impact={e.impact} />
      </td>
      <td className={`num ${styles.figure}`} data-label="Typical move">
        {pips(e.median_size_t60)}
      </td>
      <td className={`num ${styles.figure}`} data-label="Range">
        {pips(e.median_range_60)}
      </td>
      <td className={`num ${styles.figure}`} data-label="Releases">
        {e.releases}
      </td>
      <td className={styles.last}>
        {e.last_release_at_utc ? (
          ukDateTime(e.last_release_at_utc)
        ) : (
          <span className="muted">None yet</span>
        )}
      </td>
      <td className={styles.more}>
        {e.releases > 0 && <PastReleasesButton code={e.code} title={e.name} />}
        {e.reactions > 0 && (
          <Link to={`/backtest?pair=${pair}&event=${e.code}`} aria-label={`Backtest ${e.name}`}>
            Backtest
          </Link>
        )}
      </td>
    </tr>
  );
}
