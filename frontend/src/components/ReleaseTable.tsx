import { Link } from "react-router";
import type { PastRelease } from "../api";
import { formatFigure } from "../figures";
import { FOLLOW_THROUGH_LABEL, type FirstMoveMinutes, firstMoveKey, followThrough } from "../stats";
import { ukDateTime } from "../time";
import PipValue from "./PipValue";
import ScrollTable from "./ScrollTable";

/** One row per past release, newest first, linking to its chart. */
export default function ReleaseTable({
  releases,
  firstMove = "1",
}: {
  releases: PastRelease[];
  firstMove?: FirstMoveMinutes;
}) {
  return (
    <ScrollTable label="Past releases">
      <table>
        <thead>
          <tr>
            <th scope="col">Release (UK time)</th>
            <th scope="col" className="num">
              Actual
            </th>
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
                <th scope="row">
                  <Link to={`/occurrences/${r.occurrence_id}`}>{ukDateTime(r.release_at_utc)}</Link>
                </th>
                <td className="num">{formatFigure(r.actual_published, r.unit)}</td>
                <td className="num">{formatFigure(r.previous, r.unit)}</td>
                <td className="num">
                  <PipValue value={m?.pips_t1 ?? null} />
                </td>
                <td className="num">
                  <PipValue value={m?.pips_t5 ?? null} />
                </td>
                <td className="num">
                  <PipValue value={m?.pips_t15 ?? null} />
                </td>
                <td className="num">
                  <PipValue value={m?.pips_t60 ?? null} />
                </td>
                <td className="num">
                  <PipValue value={m?.range_60 ?? null} unsigned />
                </td>
                <td>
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
