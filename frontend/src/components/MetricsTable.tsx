import type { Metrics } from "../api";
import PipValue from "./PipValue";
import styles from "./MetricsTable.module.css";

const ROWS: [keyof Metrics, string][] = [
  ["pips_t1", "After 1 min"],
  ["pips_t5", "After 5 min"],
  ["pips_t15", "After 15 min"],
  ["pips_t60", "After 60 min"],
  ["max_up_60", "Highest in 60 min"],
  ["max_down_60", "Lowest in 60 min"],
  ["range_60", "Range in 60 min"],
];

/** One release's reaction in pips. */
export default function MetricsTable({ metrics }: { metrics: Metrics }) {
  return (
    <>
      <table className={styles.table}>
        <caption className="visually-hidden">Reaction in pips</caption>
        <tbody>
          {ROWS.map(([key, label]) => (
            <tr key={key}>
              <th scope="row">{label}</th>
              <td className="num">
                <PipValue value={metrics[key] as number | null} unsigned={key === "range_60"} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {metrics.null_reason && <p className="muted small">Missing: {metrics.null_reason}</p>}
    </>
  );
}
