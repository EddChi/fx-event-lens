import type { PastRelease } from "../api";
import {
  CLEAR_MOVE_PIPS,
  FOLLOW_THROUGH_ROWS,
  type FirstMoveMinutes,
  summariseFollowThrough,
} from "../stats";
import cards from "./CardTable.module.css";
import styles from "./FollowThroughTable.module.css";
import ScrollTable from "./ScrollTable";

function share(n: number, of: number): string {
  if (of === 0) return "-";
  return `${n} (${Math.round((n / of) * 100)}%)`;
}

/** How often the first move kept going, gave some back or reversed, per horizon.
 * Percentages are of the releases with a clear first move. */
export default function FollowThroughTable({
  releases,
  firstMove,
}: {
  releases: PastRelease[];
  firstMove: FirstMoveMinutes;
}) {
  return (
    <>
      <ScrollTable label="Did the first move hold">
        <table className={`${cards.cards} ${styles.table}`}>
          <thead>
            <tr>
              <th scope="col">Horizon</th>
              <th scope="col" aria-hidden="true" />
              <th scope="col" className="num">
                Clear first move
              </th>
              <th scope="col" className="num">
                <span className={`${styles.key} ${styles.kept}`} aria-hidden="true" />
                Kept going
              </th>
              <th scope="col" className="num">
                <span className={`${styles.key} ${styles.gaveBack}`} aria-hidden="true" />
                Gave some back
              </th>
              <th scope="col" className="num">
                <span className={`${styles.key} ${styles.reversed}`} aria-hidden="true" />
                Reversed
              </th>
              <th scope="col" className="num">
                No clear first move
              </th>
            </tr>
          </thead>
          <tbody>
            {FOLLOW_THROUGH_ROWS.map(([key, label]) => {
              const s = summariseFollowThrough(releases, firstMove, key);
              return (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  <td className={styles.shares} aria-hidden="true">
                    <span className={styles.bar}>
                      <span className={styles.kept} style={{ flexGrow: s.kept }} />
                      <span className={styles.gaveBack} style={{ flexGrow: s.gaveBack }} />
                      <span className={styles.reversed} style={{ flexGrow: s.reversed }} />
                    </span>
                  </td>
                  <td className="num" data-label="Clear first move">
                    {s.clear}
                  </td>
                  <td className={`num ${styles.isKept}`} data-label="Kept going">
                    {share(s.kept, s.clear)}
                  </td>
                  <td className={`num ${styles.isGaveBack}`} data-label="Gave some back">
                    {share(s.gaveBack, s.clear)}
                  </td>
                  <td className={`num ${styles.isReversed}`} data-label="Reversed">
                    {share(s.reversed, s.clear)}
                  </td>
                  <td className="num" data-label="No clear first move">
                    {s.unclear}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </ScrollTable>
      <p className={`muted small ${styles.note}`}>
        First move: the close {firstMove} {firstMove === "1" ? "minute" : "minutes"} after the
        release, against the price just before. Under {CLEAR_MOVE_PIPS} pips counts as no clear
        first move. Kept going: same direction and at least as far. Gave some back: same direction
        but smaller. Reversed: back to or past the price before the release. With few releases, one
        more or less changes the percentages a lot.
      </p>
    </>
  );
}
