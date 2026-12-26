import { useState, type PointerEvent } from "react";
import type { EventPaths } from "../api";
import { formatPips } from "../chartData";
import { summarisePaths } from "../nextRelease";
import { ukDay } from "../time";
import { useWidth } from "../useWidth";
import styles from "./PathsChart.module.css";

const PAD = { top: 12, right: 66, bottom: 26, left: 4 };
const TICKS = [0, 15, 30, 45, 60];

type Point = [x: number, y: number];

/** An SVG path that breaks where a value is missing, so gaps are not drawn over. */
function linePath(points: (Point | null)[]): string {
  let pen = "M";
  let d = "";
  for (const p of points) {
    if (p) d += `${pen}${p[0].toFixed(1)},${p[1].toFixed(1)}`;
    pen = p ? "L" : "M";
  }
  return d;
}

/** One line per past release, in pips from the price just before it. The shaded area is
 * the typical size of the move; one release, the newest by default, is drawn in white. Pointing at a line
 * names it. The same figures are in a table for screen readers. */
export default function PathsChart({
  data,
  label,
  flipped,
  selected,
}: {
  data: EventPaths;
  label: string;
  flipped: boolean;
  selected?: number; // occurrence id of the release to draw in white; the newest if not set
}) {
  const [box, W] = useWidth<HTMLDivElement>();
  const H = W < 480 ? 240 : 320;
  const [picked, setPicked] = useState<{ release: number; index: number } | null>(null);

  const sign = flipped ? -1 : 1;
  const releases = data.releases.map((r) => ({
    ...r,
    moves: r.moves.map((m) => (m === null ? null : m * sign)),
  }));
  const { typical, end } = summarisePaths(releases);
  const last = data.first_minute + typical.length - 1;
  const top = Math.max(5, ...releases.flatMap((r) => r.moves.map((m) => Math.abs(m ?? 0))));
  const x = (minute: number) =>
    PAD.left +
    ((minute - data.first_minute) / (last - data.first_minute)) * (W - PAD.left - PAD.right);
  const y = (pips: number) => PAD.top + (1 - (pips / top + 1) / 2) * (H - PAD.top - PAD.bottom);
  const line = (moves: (number | null)[]) =>
    linePath(moves.map((m, i) => (m === null ? null : [x(data.first_minute + i), y(m)])));

  // The typical range as one closed shape: along the top, then back along the bottom.
  const edge = typical.flatMap((v, i): Point[] => (v === null ? [] : [[data.first_minute + i, v]]));
  const range =
    linePath([
      ...edge.map(([m, v]): Point => [x(m), y(v)]),
      ...[...edge].reverse().map(([m, v]): Point => [x(m), y(-v)]),
    ]) + "Z";

  const main = Math.max(
    0,
    releases.findIndex((r) => r.occurrence_id === selected),
  );
  const isMain = picked === null || picked.release === main;
  const shown = releases[picked?.release ?? main];
  const index = picked?.index ?? typical.length - 1;
  const value = shown.moves[index];

  function pick(event: PointerEvent<SVGSVGElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    const share = (event.clientX - rect.left - PAD.left) / (W - PAD.left - PAD.right);
    const at = Math.min(typical.length - 1, Math.max(0, Math.round(share * (typical.length - 1))));
    const pointer = event.clientY - rect.top;
    let best = -1;
    let distance = Infinity;
    releases.forEach((r, i) => {
      const move = r.moves[at];
      if (move === null) return;
      const away = Math.abs(y(move) - pointer);
      if (away < distance) [best, distance] = [i, away];
    });
    setPicked(best < 0 ? null : { release: best, index: at });
  }

  return (
    <div>
      <p className={styles.readout} aria-hidden="true">
        <span className={styles.key} />
        {!isMain
          ? ""
          : releases[main].occurrence_id === selected
            ? "This release, "
            : "Last release, "}
        {ukDay(shown.release_at_utc)} {shown.release_at_utc.slice(0, 4)}:{" "}
        <strong>{formatPips(value)}</strong> pips{" "}
        {data.first_minute + index < 0
          ? `${-(data.first_minute + index)} min before`
          : `after ${data.first_minute + index} min`}
      </p>
      <div ref={box}>
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className={styles.svg}
          role="img"
          aria-label={label}
          onPointerMove={pick}
          onPointerDown={pick}
          onPointerLeave={() => setPicked(null)}
        >
          <path d={range} className={styles.range} />
          <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} className={styles.zero} />
          <line x1={x(0)} x2={x(0)} y1={PAD.top} y2={H - PAD.bottom} className={styles.release} />
          {releases.map((r) => (
            <path key={r.occurrence_id} d={line(r.moves)} className={styles.trace} />
          ))}
          <path d={line(shown.moves)} className={styles.shown} />
          {value !== null && (
            <circle cx={x(data.first_minute + index)} cy={y(value)} r={4} className={styles.dot} />
          )}
          {end !== null && (
            <>
              <text x={W - PAD.right + 10} y={y(end) + 4} className={styles.label}>
                +{end.toFixed(0)} pips
              </text>
              <text x={W - PAD.right + 10} y={y(-end) + 4} className={styles.label}>
                -{end.toFixed(0)} pips
              </text>
            </>
          )}
          {TICKS.map((t) => (
            <text key={t} x={x(t)} y={H - 6} className={styles.tick}>
              {t === 0 ? "Release" : `${t} min`}
            </text>
          ))}
        </svg>
      </div>
      <table className="visually-hidden">
        <caption>Move {last} minutes after each past release, in pips</caption>
        <tbody>
          {releases.map((r) => (
            <tr key={r.occurrence_id}>
              <th scope="row">{ukDay(r.release_at_utc)}</th>
              <td>{formatPips(r.moves[r.moves.length - 1])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
