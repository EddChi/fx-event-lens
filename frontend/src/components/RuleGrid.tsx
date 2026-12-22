import type { BacktestGrid } from "../api";
import { formatPips } from "../chartData";
import { FEW_TRADES, minuteLabel } from "../rules";
import ScrollTable from "./ScrollTable";
import styles from "./RuleGrid.module.css";

interface Props {
  grid: BacktestGrid;
  entry: number;
  exit: number;
  onPick: (entry: number, exit: number) => void;
}

/** The same rule with every entry and exit time on the page, one cell each (spec
 * section 26). A cell shows the average result per trade after the spread. Only cells
 * with enough trades are tinted, so a lucky handful does not stand out. Clicking a cell
 * picks those times above. */
export default function RuleGrid({ grid, entry, exit, onPick }: Props) {
  const cell = new Map(grid.cells.map((c) => [`${c.entry}:${c.exit}`, c.summary]));
  const filled = grid.cells.filter((c) => c.summary !== null).length;
  return (
    <>
      <ScrollTable label="Average result for each entry and exit time">
        <table className={styles.grid}>
          <thead>
            <tr>
              <td className={styles.corner}>
                <span className="visually-hidden">Entry by exit time</span>
              </td>
              <th scope="colgroup" colSpan={grid.exits.length} className={styles.exitHead}>
                Exit
              </th>
            </tr>
            <tr>
              <th scope="col">Enter</th>
              {grid.exits.map((x) => (
                <th key={x} scope="col" className="num">
                  {minuteLabel(x)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {grid.entries.map((e) => (
              <tr key={e}>
                <th scope="row">{minuteLabel(e)}</th>
                {grid.exits.map((x) => {
                  const s = cell.get(`${e}:${x}`) ?? null;
                  if (s === null) {
                    return (
                      <td key={x} className={`num muted ${styles.cell}`}>
                        -
                      </td>
                    );
                  }
                  const few = s.trades < FEW_TRADES;
                  const mean = s.mean_net;
                  const tint =
                    few || mean === null || mean === 0 ? "" : mean > 0 ? styles.up : styles.down;
                  const picked = e === entry && x === exit;
                  const detail =
                    s.trades === 0
                      ? "no trades"
                      : `${s.trades} trades${s.t_score === null ? "" : `, t ${s.t_score.toFixed(1)}`}`;
                  return (
                    <td key={x} className={`${styles.cell} ${tint}`}>
                      <button
                        type="button"
                        className={picked ? `${styles.pick} ${styles.picked}` : styles.pick}
                        aria-pressed={picked}
                        aria-label={`Enter ${minuteLabel(e)}, exit T+${x}: ${
                          mean === null ? "no trades" : `average ${formatPips(mean)} pips`
                        }, ${detail}${few && s.trades > 0 ? ", too few to judge" : ""}`}
                        onClick={() => onPick(e, x)}
                      >
                        <span className={few ? `${styles.mean} muted` : styles.mean}>
                          {mean === null ? "-" : formatPips(mean)}
                        </span>
                        <span className={styles.detail}>
                          <span>{s.trades === 0 ? "no trades" : `${s.trades} trades`}</span>
                          {s.t_score !== null && (
                            <span className={styles.t}>t {s.t_score.toFixed(1)}</span>
                          )}
                        </span>
                      </button>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollTable>
      <p className={`muted small ${styles.note}`}>
        Average pips per trade after the spread. Green and red cells have at least {FEW_TRADES}{" "}
        trades; grey ones have fewer and say little. With {filled} cells to choose from, one or two
        can look good by luck alone, so the best cell overstates what to expect. A block of
        neighbouring cells that agree is a better sign than one bright cell.
      </p>
    </>
  );
}
