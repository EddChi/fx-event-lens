import { Link } from "react-router";
import { type NextRelease as Next, shortName } from "../nextRelease";
import { timeLeft, ukDay, ukTime } from "../time";
import { useNow } from "../useApi";
import Band from "./Band";
import table from "./BandTable.module.css";
import PastReleasesButton from "./PastReleases";
import Reaction from "./Reaction";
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

/** The band at the top of This Week: what is out next, when, and how the pair usually
 * takes it (spec section 31). For an event without past moves, the picture is of `drawn`,
 * the next release that has them, and says so. */
export default function NextRelease({ next, drawn }: { next: Next; drawn: Next | null }) {
  const { event, lines, at } = next;
  const title = event ? shortName(event.name) : lines[0].title;
  const { currency, impact } = event ?? lines[0];
  const figures = lines.some((e) => e.forecast || e.previous);
  return (
    <Band
      kicker={`Next release: ${currency}, ${impact} impact`}
      name={title}
      picture={
        event ? (
          <Reaction code={event.code} name={event.name} />
        ) : (
          <>
            <p className={styles.untracked}>
              This app does not track {title}, so it has no past moves.
              {drawn?.event && (
                <>
                  {" "}
                  Below is the next release that has them:{" "}
                  <Link to={`/events/${drawn.event.code}`}>
                    {shortName(drawn.event.name)}
                  </Link>, {ukDay(drawn.at)}, {ukTime(drawn.at)}.
                </>
              )}
            </p>
            {drawn?.event && <Reaction code={drawn.event.code} name={drawn.event.name} named />}
          </>
        )
      }
    >
      <Clock iso={at} />
      <p className={styles.when}>
        {ukDay(at)}, {ukTime(at)} UK time
      </p>
      {figures && (
        <table className={table.figures}>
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
          <Link to={`/events/${event.code}`}>What to expect and history</Link>
          <PastReleasesButton code={event.code} title={event.name} />
        </p>
      )}
    </Band>
  );
}
