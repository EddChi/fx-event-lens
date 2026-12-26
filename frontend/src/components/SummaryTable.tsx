import type { PastRelease } from "../api";
import { STAT_ROWS, summarise } from "../stats";
import { usePair } from "../pair";
import PipValue from "./PipValue";
import ScrollTable from "./ScrollTable";
import styles from "./SummaryTable.module.css";

/** Average, median and direction counts across releases, per horizon. */
export default function SummaryTable({ releases }: { releases: PastRelease[] }) {
  const { flipped } = usePair();
  return (
    <ScrollTable label="Summary of past reactions">
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Horizon</th>
            <th scope="col" className={`num ${styles.count}`}>
              Releases
            </th>
            <th scope="col" className="num">
              Average
            </th>
            <th scope="col" className="num">
              Median
            </th>
            <th scope="col" className="num">
              Average size
            </th>
            <th scope="col" className="num">
              Up / down
            </th>
          </tr>
        </thead>
        <tbody>
          {STAT_ROWS.map(([key, label]) => {
            const s = summarise(releases, key);
            const range = key === "range_60";
            return (
              <tr key={key}>
                <th scope="row">{label}</th>
                <td className={`num ${styles.count}`}>{s.count}</td>
                <td className="num">
                  <PipValue value={s.mean} unsigned={range} />
                </td>
                <td className="num">
                  <PipValue value={s.median} unsigned={range} />
                </td>
                <td className="num">{range || s.meanAbs === null ? "-" : s.meanAbs.toFixed(1)}</td>
                <td className="num">
                  {range ? "-" : flipped ? `${s.down} / ${s.up}` : `${s.up} / ${s.down}`}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </ScrollTable>
  );
}
