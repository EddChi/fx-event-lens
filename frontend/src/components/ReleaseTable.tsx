import { Link } from "react-router";
import type { PastRelease } from "../api";
import { formatFigure } from "../figures";
import { FOLLOW_THROUGH_LABEL, type FirstMoveMinutes, firstMoveKey, followThrough } from "../stats";
import { ukDateTime } from "../time";
import PipValue from "./PipValue";
import cards from "./CardTable.module.css";
import ScrollTable from "./ScrollTable";
import SurpriseTag from "./SurpriseTag";
import styles from "./ReleaseTable.module.css";

/** One row per past release, newest first, linking to its chart. */
export default function ReleaseTable({
  releases,
  firstMove = "1",
}: {
  releases: PastRelease[];
  firstMove?: FirstMoveMinutes;
}) {
  const forecasts = releases.some((r) => r.surprise !== null);
  return (
    <ScrollTable label="Past releases">
      <table className={`${cards.cards} ${styles.table}`}>
        <thead>
          <tr>
            <th scope="col">Release (UK time)</th>
            <th scope="col" className="num">
              Actual
            </th>
            {forecasts && <th scope="col">Against forecast</th>}
            <th scope="col" className="num">
              Previous
            </th>
            <th scope="col" className="num">
              1 min
            </th>
            <th scope="col" className="num">
              5 min
            </th>
            <th scope="col" className="num">
              15 min
            </th>
            <th scope="col" className="num">
              60 min
            </th>
            <th scope="col" className="num">
              Range
            </th>
            <th scope="col">First move by 60 min</th>
          </tr>
        </thead>
        <tbody>
          {releases.map((r) => {
            const m = r.metrics;
            const outcome = followThrough(
              m ? m[firstMoveKey(firstMove)] : null,
              m?.pips_t60 ?? null,
            );
            return (
              <tr key={r.occurrence_id}>
                <th scope="row" className={styles.release}>
                  <Link to={`/occurrences/${r.occurrence_id}`}>{ukDateTime(r.release_at_utc)}</Link>
                </th>
                <td className="num" data-label="Actual">
                  {formatFigure(r.actual_published, r.unit)}
                </td>
                {forecasts && (
                  <td data-label="Against forecast">
                    {r.surprise === null ? (
                      <span className="muted">-</span>
                    ) : (
                      <SurpriseTag release={r} />
                    )}
                  </td>
                )}
                <td className="num" data-label="Previous">
                  {formatFigure(r.previous, r.unit)}
                </td>
                <td className="num" data-label="1 min">
                  <PipValue value={m?.pips_t1 ?? null} />
                </td>
                <td className="num" data-label="5 min">
                  <PipValue value={m?.pips_t5 ?? null} />
                </td>
                <td className="num" data-label="15 min">
                  <PipValue value={m?.pips_t15 ?? null} />
                </td>
                <td className="num" data-label="60 min">
                  <PipValue value={m?.pips_t60 ?? null} />
                </td>
                <td className="num" data-label="Range">
                  <PipValue value={m?.range_60 ?? null} unsigned />
                </td>
                <td className={styles.outcome} data-label="First move by 60 min">
                  {outcome ? FOLLOW_THROUGH_LABEL[outcome] : <span className="muted">-</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </ScrollTable>
  );
}
