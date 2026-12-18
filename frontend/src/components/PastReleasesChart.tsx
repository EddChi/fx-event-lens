import { useEffect, useRef, useState } from "react";
import type { PastRelease } from "../api";
import { formatPips } from "../chartData";
import { viewLabel } from "../pair";
import { formatFigure } from "../figures";
import styles from "./PastReleasesChart.module.css";

// Two small charts on the same release axis (oldest on the left): the figure against its
// forecast, then the pair's move after 60 minutes. Two charts, not one with two scales,
// because a percentage and a pip count do not share an axis.
// The drawing is as wide as its box in pixels, so text stays 12px at every screen width.
const DEFAULT_WIDTH = 600;
const H = 120;
const PAD_LEFT = 52; // room for the axis values
const PAD_Y = 10;

const shortDate = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/London",
  day: "numeric",
  month: "short",
  year: "2-digit",
});

interface Bar {
  release: PastRelease;
  value: number | null;
  tick?: number | null;
  label: string;
}

function scale(values: number[]): (v: number) => number {
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  const span = hi - lo || 1;
  return (v) => PAD_Y + ((hi - v) / span) * (H - 2 * PAD_Y);
}

function BarChart({
  title,
  bars,
  colour,
  format,
}: {
  title: string;
  bars: Bar[];
  colour: (v: number) => string;
  format: (v: number) => string;
}) {
  const box = useRef<HTMLElement>(null);
  const [W, setWidth] = useState(DEFAULT_WIDTH);
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return; // not in test browsers
    const watch = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(Math.round(entry.contentRect.width));
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const values = bars.flatMap((b) => [b.value, b.tick ?? null]).filter((v) => v !== null);
  const y = scale(values);
  const slot = (W - PAD_LEFT) / Math.max(bars.length, 1);
  const width = Math.max(Math.min(slot * 0.6, 24), 2);
  const lo = Math.min(0, ...values);
  const hi = Math.max(0, ...values);
  return (
    <figure className={styles.figure} ref={box}>
      <figcaption className={styles.caption}>{title}</figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className={styles.svg} role="img" aria-label={title}>
        <line x1={PAD_LEFT} x2={W} y1={y(0)} y2={y(0)} className={styles.zero} />
        <text x={PAD_LEFT - 6} y={y(hi) + 4} className={styles.axis}>
          {format(hi)}
        </text>
        {lo < 0 && (
          <text x={PAD_LEFT - 6} y={y(lo)} className={styles.axis}>
            {format(lo)}
          </text>
        )}
        {bars.map((b, i) => {
          const x = PAD_LEFT + i * slot + (slot - width) / 2;
          const top = b.value === null ? 0 : Math.min(y(b.value), y(0));
          const height = b.value === null ? 0 : Math.max(Math.abs(y(b.value) - y(0)), 1);
          return (
            <g key={b.release.occurrence_id}>
              <title>{b.label}</title>
              {/* a hit area the full height of the slot, so hovering is easy */}
              <rect x={PAD_LEFT + i * slot} y={0} width={slot} height={H} fill="transparent" />
              {b.value !== null && (
                <rect x={x} y={top} width={width} height={height} rx={2} fill={colour(b.value)} />
              )}
              {b.tick != null && (
                <line
                  x1={x - 3}
                  x2={x + width + 3}
                  y1={y(b.tick)}
                  y2={y(b.tick)}
                  className={styles.tick}
                />
              )}
            </g>
          );
        })}
      </svg>
    </figure>
  );
}

/** Past releases as two bar charts. The table beside it in the dialog has every number. */
export default function PastReleasesChart({
  releases,
  pair,
  flipped,
}: {
  releases: PastRelease[];
  pair: string;
  flipped: boolean;
}) {
  const oldestFirst = [...releases].reverse();
  const unit = releases.find((r) => r.unit)?.unit ?? null;
  const hasActuals = releases.some((r) => r.actual_published !== null);
  const hasForecasts = releases.some((r) => r.forecast !== null);
  const fig = (v: number | null) => formatFigure(v, unit);
  const figureBars: Bar[] = oldestFirst.map((r) => ({
    release: r,
    value: r.actual_published,
    tick: r.forecast,
    label: `${shortDate.format(new Date(r.release_at_utc))}: actual ${fig(r.actual_published)}, forecast ${fig(r.forecast)}`,
  }));
  const moveBars: Bar[] = oldestFirst.map((r) => {
    const raw = r.metrics?.pips_t60 ?? null;
    const shown = raw !== null && flipped && raw !== 0 ? -raw : raw;
    return {
      release: r,
      value: shown,
      label: `${shortDate.format(new Date(r.release_at_utc))}: ${formatPips(shown)} pips after 60 min`,
    };
  });
  const first = oldestFirst[0];
  const last = oldestFirst[oldestFirst.length - 1];
  return (
    <div className={styles.charts}>
      {(hasActuals || hasForecasts) && (
        <>
          <BarChart
            title={`Actual${hasForecasts ? " against forecast" : ""}${unit ? ` (${unit})` : ""}`}
            bars={figureBars}
            colour={() => "var(--chart-baseline)"}
            format={(v) => fig(v)}
          />
          <p className={styles.legend}>
            <span className={styles.swatchBar} aria-hidden="true" /> Actual
            {hasForecasts && (
              <>
                <span className={styles.swatchTick} aria-hidden="true" /> Forecast
              </>
            )}
          </p>
        </>
      )}
      <BarChart
        title={`${viewLabel(pair, flipped)} move after 60 min (pips)`}
        bars={moveBars}
        colour={(v) => (v >= 0 ? "var(--chart-up)" : "var(--chart-down)")}
        format={(v) => formatPips(Math.round(v))}
      />
      {first && last && (
        <p className={styles.range}>
          <span>{shortDate.format(new Date(first.release_at_utc))}</span>
          <span>{shortDate.format(new Date(last.release_at_utc))}</span>
        </p>
      )}
    </div>
  );
}
