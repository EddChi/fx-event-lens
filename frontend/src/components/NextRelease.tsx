import { Link } from "react-router";
import type { EventPaths } from "../api";
import { type NextRelease as Next, shortName, summarisePaths } from "../nextRelease";
import { usePair, viewLabel } from "../pair";
import { timeLeft, ukDay, ukTime } from "../time";
import { useApi, useNow } from "../useApi";
import DataState from "./DataState";
import PastReleasesButton from "./PastReleases";
import PathsChart from "./PathsChart";
import styles from "./NextRelease.module.css";

/** The time left, ticking every second. Its own component, so only it redraws. */
function Clock({ iso }: { iso: string }) {
  const now = useNow(1000);
  return (
    <time dateTime={iso} className={styles.clock}>
      {timeLeft(iso, now).map(([value, unit], i) => (
        <span key={unit}>
          {i === 0 ? value : String(value).padStart(2, "0")}
          <small>{unit}</small>
        </span>
      ))}
    </time>
  );
}

/** The typical first hour after this event, from its latest releases. */
function Reaction({ code, name }: { code: string; name: string }) {
  const { pair, flipped } = usePair();
  const paths = useApi<EventPaths>(
    `/api/events/${encodeURIComponent(code)}/paths?limit=12&pair=${pair}`,
  );
  return (
    <DataState
      result={paths}
      what="past moves"
      skeletonRows={6}
      isEmpty={(d) => d.releases.length === 0}
      empty={<p>No prices stored for past releases of this event yet.</p>}
    >
      {(d) => {
        const { end, up, down } = summarisePaths(d.releases);
        const [rose, fell] = flipped ? [down, up] : [up, down];
        const shown = viewLabel(pair, flipped);
        return (
          <>
            <h2 className={styles.finding}>
              {end === null
                ? `${shown} in the first hour`
                : `Typical move in the first hour: ${end.toFixed(0)} pips`}
            </h2>
            <p className={styles.support}>
              Over the last {d.releases.length} releases, {shown} rose after {rose} and fell after{" "}
              {fell}. Half of the moves were smaller than the shaded area.
            </p>
            <PathsChart
              data={d}
              flipped={flipped}
              label={`${shown} in the hour after the last ${d.releases.length} releases of ${name}, one line each`}
            />
          </>
        );
      }}
    </DataState>
  );
}

/** The band at the top of This Week: what is out next, when, and how the pair usually
 * takes it (spec section 31). */
export default function NextRelease({ next }: { next: Next }) {
  const { event, lines, at } = next;
  const title = event ? shortName(event.name) : lines[0].title;
  const { currency, impact } = event ?? lines[0];
  const figures = lines.some((e) => e.forecast || e.previous);
  return (
    <section className={styles.band} aria-labelledby="next-release">
      <div className={styles.what}>
        <p className={styles.kicker}>
          Next release: {currency}, {impact} impact
        </p>
        <h1 id="next-release" className={styles.title}>
          {title}
        </h1>
        <Clock iso={at} />
        <p className={styles.when}>
          {ukDay(at)}, {ukTime(at)} UK time
        </p>
        {figures && (
          <table className={styles.figures}>
            <caption className="visually-hidden">Figures out at this time</caption>
            <thead>
              <tr>
                <th scope="col">
                  <span className="visually-hidden">Figure</span>
                </th>
                <th scope="col" className="num">
                  Forecast
                </th>
                <th scope="col" className="num">
                  Previous
                </th>
              </tr>
            </thead>
            <tbody>
              {lines.map((e) => (
                <tr key={`${e.currency}-${e.title}`}>
                  <th scope="row">{e.title}</th>
                  <td className="num">{e.forecast ?? "-"}</td>
                  <td className="num">{e.previous ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {event && (
          <p className={styles.links}>
            <Link to={`/events/${event.code}`}>Full history</Link>
            <PastReleasesButton code={event.code} title={event.name} />
          </p>
        )}
      </div>
      <div className={styles.reaction}>
        {event ? (
          <Reaction code={event.code} name={event.name} />
        ) : (
          <p className={styles.support}>
            This app does not track {title}, so there are no past moves to show.
          </p>
        )}
      </div>
    </section>
  );
}
