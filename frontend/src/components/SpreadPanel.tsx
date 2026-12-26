import { Link } from "react-router";
import type { EventSpread, SpreadMinute } from "../api";
import { pairLabel } from "../pair";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import { useWidth } from "../useWidth";
import DataState from "./DataState";
import Panel from "./Panel";
import ScrollTable from "./ScrollTable";
import cards from "./CardTable.module.css";
import styles from "./SpreadPanel.module.css";

const H = 160;
const PAD_LEFT = 40;
const PAD_RIGHT = 8;
const PAD_TOP = 8;
const PAD_BOTTOM = 22;

function pips(v: number | null): string {
  return v === null ? "-" : v.toFixed(1);
}

function minuteLabel(m: number): string {
  return m === 0 ? "T" : m > 0 ? `T+${m}` : `T${m}`;
}

/** Median and widest spread by minute from the release, with the usual level dashed. */
function SpreadChart({ minutes, normal }: { minutes: SpreadMinute[]; normal: number | null }) {
  const [box, W] = useWidth<HTMLElement>();
  const values = minutes.flatMap((m) => [m.median, m.widest]).filter((v) => v !== null);
  const top = Math.max(1, ...values, normal ?? 0);
  const first = minutes[0]?.minute ?? -10;
  const last = minutes[minutes.length - 1]?.minute ?? 30;
  const x = (m: number) =>
    PAD_LEFT + ((m - first) / (last - first || 1)) * (W - PAD_LEFT - PAD_RIGHT);
  const y = (v: number) => PAD_TOP + (1 - v / top) * (H - PAD_TOP - PAD_BOTTOM);
  const line = (key: "median" | "widest") =>
    minutes
      .filter((m) => m[key] !== null)
      .map((m, i) => `${i === 0 ? "M" : "L"}${x(m.minute).toFixed(1)},${y(m[key]!).toFixed(1)}`)
      .join(" ");
  const ticks = [first, 0, 10, 20, last].filter((t, i, all) => all.indexOf(t) === i);
  return (
    <figure className={styles.figure} ref={box}>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className={styles.svg}
        role="img"
        aria-label="Spread in pips by minute from the release: median and widest"
      >
        <line x1={PAD_LEFT} x2={W - PAD_RIGHT} y1={y(0)} y2={y(0)} className={styles.axisLine} />
        <line x1={x(0)} x2={x(0)} y1={PAD_TOP} y2={y(0)} className={styles.release} />
        {normal !== null && (
          <line
            x1={PAD_LEFT}
            x2={W - PAD_RIGHT}
            y1={y(normal)}
            y2={y(normal)}
            className={styles.normal}
          />
        )}
        <text x={PAD_LEFT - 6} y={y(top) + 4} className={styles.yLabel}>
          {top.toFixed(1)}
        </text>
        <text x={PAD_LEFT - 6} y={y(0)} className={styles.yLabel}>
          0
        </text>
        {ticks.map((t) => (
          <text
            key={t}
            x={x(t)}
            y={H - 6}
            className={styles.xLabel}
            textAnchor={t === last ? "end" : "middle"}
          >
            {minuteLabel(t)}
          </text>
        ))}
        <path d={line("widest")} className={styles.widest} />
        <path d={line("median")} className={styles.median} />
        {minutes.map((m) => (
          <g key={m.minute}>
            <title>
              {`${minuteLabel(m.minute)}: median ${pips(m.median)}, widest ${pips(m.widest)} pips (${m.releases} releases)`}
            </title>
            <rect
              x={x(m.minute) - (W - PAD_LEFT) / minutes.length / 2}
              y={PAD_TOP}
              width={(W - PAD_LEFT) / minutes.length}
              height={H - PAD_TOP - PAD_BOTTOM}
              fill="transparent"
            />
          </g>
        ))}
      </svg>
      <figcaption className={styles.legend}>
        <span className={styles.keyMedian} aria-hidden="true" /> Median
        <span className={styles.keyWidest} aria-hidden="true" /> Widest
        {normal !== null && (
          <>
            <span className={styles.keyNormal} aria-hidden="true" /> Usual ({pips(normal)})
          </>
        )}
      </figcaption>
    </figure>
  );
}

/** The bid/ask spread around this event's releases (spec section 22). */
export default function SpreadPanel({
  code,
  pair,
  limit,
}: {
  code: string;
  pair: string;
  limit: string;
}) {
  const spread = useApi<EventSpread>(
    `/api/events/${encodeURIComponent(code)}/spread?limit=${limit}&pair=${pair}`,
  );
  return (
    <Panel
      title="Spread around the release"
      description={`What it costs to get in: ${pairLabel(pair)} ask minus bid in pips, at the close of each minute (OANDA practice prices). Inside the first minute it can be much wider than shown.`}
    >
      <DataState
        result={spread}
        what="the spread"
        skeletonRows={4}
        isEmpty={(d) => d.releases === 0}
        empty={<p className="muted">No bid and ask prices stored for these releases yet.</p>}
      >
        {(d) => (
          <div className={styles.body}>
            <p>
              Usually <strong>{pips(d.normal)}</strong> pips. In the first 15 minutes it typically
              peaks at <strong>{pips(d.peak)}</strong> pips
              {d.back_to_normal !== null && (
                <>
                  {" "}
                  and is back to usual after <strong>{d.back_to_normal.toFixed(0)} min</strong>
                </>
              )}
              .{" "}
              {d.not_back > 0 &&
                `${d.not_back} of ${d.releases} releases were still wide an hour later.`}
            </p>
            <SpreadChart minutes={d.minutes} normal={d.normal} />
            <ScrollTable label="Spread by release">
              <table className={`${cards.cards} ${styles.table}`}>
                <thead>
                  <tr>
                    <th scope="col">Release (UK time)</th>
                    <th scope="col" className="num">
                      Usual
                    </th>
                    <th scope="col" className="num">
                      Just before
                    </th>
                    <th scope="col" className="num">
                      At T+1
                    </th>
                    <th scope="col" className="num">
                      At T+5
                    </th>
                    <th scope="col" className="num">
                      At T+15
                    </th>
                    <th scope="col" className="num">
                      Widest (minute)
                    </th>
                    <th scope="col" className="num">
                      Back to usual
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {d.by_release.map((r) => (
                    <tr key={r.occurrence_id}>
                      <th scope="row">
                        <Link to={`/occurrences/${r.occurrence_id}`}>
                          {ukDateTime(r.release_at_utc)}
                        </Link>
                      </th>
                      <td className="num" data-label="Usual">
                        {pips(r.normal)}
                      </td>
                      <td className="num" data-label="Just before">
                        {pips(r.at_release)}
                      </td>
                      <td className="num" data-label="At T+1">
                        {pips(r.at_1)}
                      </td>
                      <td className="num" data-label="At T+5">
                        {pips(r.at_5)}
                      </td>
                      <td className="num" data-label="At T+15">
                        {pips(r.at_15)}
                      </td>
                      <td className="num" data-label="Widest (minute)">
                        {r.peak === null ? "-" : `${pips(r.peak)} (T+${r.peak_minute})`}
                      </td>
                      <td className="num" data-label="Back to usual">
                        {r.back_to_normal !== null ? (
                          `${r.back_to_normal} min`
                        ) : r.normal === null ? (
                          "-"
                        ) : (
                          <span className="muted">not by T+60</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollTable>
            <p className="muted small">
              Back to usual: the first minute the spread is at most 1.25 times its usual level, the
              median from 29 to 5 minutes before the release.
            </p>
          </div>
        )}
      </DataState>
    </Panel>
  );
}
