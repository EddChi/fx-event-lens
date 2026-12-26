import type { EventSummary } from "../api";
import { shortName } from "../nextRelease";
import styles from "./TypicalMoves.module.css";

/** Every event with a typical move, biggest first: the move as a white bar on top of the
 * typical range. For the eye only: the table below has the same figures. */
export default function TypicalMoves({ events }: { events: EventSummary[] }) {
  const most = Math.max(...events.map((e) => e.median_range_60 ?? e.median_size_t60 ?? 0));
  const width = (pips: number | null) => ({ width: `${(100 * (pips ?? 0)) / most}%` });
  return (
    <div aria-hidden="true">
      <p className={styles.legend}>
        <span>
          <span className={`${styles.key} ${styles.move}`} /> Typical move after 60 minutes
        </span>
        <span>
          <span className={`${styles.key} ${styles.range}`} /> Typical range in the hour
        </span>
      </p>
      <ul className={styles.list}>
        {events.map((e) => (
          <li key={e.code}>
            <span className={styles.name}>
              {shortName(e.name)} <small>{e.currency}</small>
            </span>
            <span className={styles.track}>
              <span className={styles.range} style={width(e.median_range_60)} />
              <span className={styles.move} style={width(e.median_size_t60)} />
            </span>
            <span className={styles.pips}>{e.median_size_t60?.toFixed(0)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
