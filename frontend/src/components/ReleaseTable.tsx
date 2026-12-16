import { Link } from "react-router";
import type { PastRelease } from "../api";
import { ukDateTime } from "../time";
import PipValue from "./PipValue";
import ScrollTable from "./ScrollTable";

/** One row per past release, newest first, linking to its chart. */
export default function ReleaseTable({ releases }: { releases: PastRelease[] }) {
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
          </tr>
        </thead>
        <tbody>
          {releases.map((r) => {
            const m = r.metrics;
            return (
              <tr key={r.occurrence_id}>
                <th scope="row">
                  <Link to={`/occurrences/${r.occurrence_id}`}>{ukDateTime(r.release_at_utc)}</Link>
                </th>
                <td className="num">{r.actual ?? "-"}</td>
                <td className="num">{r.previous ?? "-"}</td>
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
              </tr>
            );
          })}
        </tbody>
      </table>
    </ScrollTable>
  );
}
