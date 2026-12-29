import { useState, type PointerEvent } from "react";
import { formatPips } from "../chartData";
import { ukDay } from "../time";
import { useWidth } from "../useWidth";
import styles from "./RunningTotal.module.css";

const EDGE = { top: 16, bottom: 26, left: 4 };
const MOST_DOTS = 40; // with more trades than this the dots run together

export interface ResultPoint {
  at: string; // release time, or when a trade was closed
  name: string; // what it was on
  net: number; // after costs
}

function day(iso: string): string {
  return `${ukDay(iso)} ${iso.slice(0, 4)}`;
}

/** The trades added up one after the other, in pips after the spread
 * unless told otherwise, oldest first. The
 * shaded area is the distance from zero. Pointing at the line names the trade. The same
 * results are in the page's trade table, so screen readers get a summary here. */
export default function RunningTotal({
  trades,
  format = formatPips,
  unit = " pips",
  costs = "after the spread",
}: {
  trades: ResultPoint[];
  format?: (value: number) => string;
  unit?: string;
  costs?: string;
}) {
  const [box, W] = useWidth<HTMLDivElement>();
  const H = W < 480 ? 200 : 260;
  const [picked, setPicked] = useState<number | null>(null);

  const totals = [0]; // totals[n]: after n trades
  for (const t of trades) totals.push(totals[totals.length - 1] + t.net);
  // A loop, since a trade record can be longer than a call takes arguments.
  const top = totals.reduce((a, b) => Math.max(a, b), 5);
  const bottom = totals.reduce((a, b) => Math.min(a, b), -5);
  const end = format(totals[trades.length]);
  const PAD = { ...EDGE, right: Math.max(66, end.length * 9 + 14) }; // room for the last total
  const x = (n: number) => PAD.left + (n / trades.length) * (W - PAD.left - PAD.right);
  const y = (pips: number) =>
    PAD.top + ((top - pips) / (top - bottom)) * (H - PAD.top - PAD.bottom);
  const line = totals.map((v, n) => `${n ? "L" : "M"}${x(n).toFixed(1)},${y(v).toFixed(1)}`);
  const area = `${line.join("")}L${x(trades.length).toFixed(1)},${y(0).toFixed(1)}L${x(0).toFixed(1)},${y(0).toFixed(1)}Z`;

  const last = trades.length;
  // The list can get shorter while a trade is pointed at.
  const shown = picked !== null && picked <= last ? picked : null;
  const at = shown ?? last;

  function pick(event: PointerEvent<SVGSVGElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const share = (event.clientX - rect.left - PAD.left) / (W - PAD.left - PAD.right);
    setPicked(Math.min(last, Math.max(1, Math.round(share * last))));
  }

  const count = `${last} ${last === 1 ? "trade" : "trades"}`;
  return (
    <div>
      <p className={styles.readout} aria-hidden="true">
        {shown === null ? (
          <>
            {count} added up, oldest first, in{unit || " pounds"} {costs}
          </>
        ) : (
          <>
            {day(trades[at - 1].at)}, {trades[at - 1].name}:{" "}
            <strong>{format(trades[at - 1].net)}</strong>
            {unit}, total <strong>{format(totals[at])}</strong>
          </>
        )}
      </p>
      <div ref={box}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className={styles.svg}
          role="img"
          aria-label={`Running total of ${count} ${costs}, ending at ${end}${unit}`}
          onPointerMove={pick}
          onPointerDown={pick}
          onPointerLeave={() => setPicked(null)}
        >
          <path d={area} className={styles.area} />
          <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} className={styles.zero} />
          <path d={line.join("")} className={styles.line} />
          {last <= MOST_DOTS &&
            totals
              .slice(1)
              .map((v, i) => (
                <circle key={i} cx={x(i + 1)} cy={y(v)} r={2.5} className={styles.trade} />
              ))}
          <circle cx={x(at)} cy={y(totals[at])} r={5} className={styles.dot} />
          <text x={W - PAD.right + 10} y={y(totals[last]) + 5} className={styles.label}>
            {end}
          </text>
          {Math.abs(y(totals[last]) - y(0)) > 18 && (
            <text x={W - PAD.right + 10} y={y(0) + 4} className={styles.tick}>
              0
            </text>
          )}
          <text x={PAD.left} y={H - 6} className={styles.tick}>
            {day(trades[0].at)}
          </text>
          {last > 1 && (
            <text x={W - PAD.right} y={H - 6} textAnchor="end" className={styles.tick}>
              {day(trades[last - 1].at)}
            </text>
          )}
        </svg>
      </div>
    </div>
  );
}
