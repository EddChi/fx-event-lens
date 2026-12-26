import {
  CandlestickSeries,
  createChart,
  createSeriesMarkers,
  LineStyle,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef } from "react";
import type { Bar } from "../chartData";
import { ukClockFromUnix } from "../time";
import styles from "./CandleChart.module.css";

/** A colour from tokens.css, so the chart follows the same palette as the page. */
function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

interface Props {
  bars: Bar[];
  releaseTime: number; // Unix seconds
  baseline: number | null;
  showSeconds: boolean;
  height?: number;
  label: string; // what the chart shows, for screen readers
}

/** Candlestick chart in UK time with a release marker and a baseline line.
 * TradingView attribution is shown on the chart by the attributionLogo option. */
export default function CandleChart({
  bars,
  releaseTime,
  baseline,
  showSeconds,
  height = 420,
  label,
}: Props) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const up = token("--chart-up", "#3fb950");
    const down = token("--chart-down", "#f85149");
    const grid = token("--chart-grid", "#21262d");
    const chart = createChart(el, {
      height,
      autoSize: true,
      layout: {
        attributionLogo: true,
        background: { color: token("--color-bg", "#0f1013") },
        textColor: token("--color-text-muted", "#9ba3ad"),
        fontFamily: token("--font-sans", "system-ui"),
      },
      grid: { vertLines: { color: grid }, horzLines: { color: grid } },
      rightPriceScale: { borderColor: token("--color-border", "#30363d") },
      localization: {
        timeFormatter: (t: number) => ukClockFromUnix(t, showSeconds),
        priceFormatter: (p: number) => p.toFixed(5),
      },
      timeScale: {
        borderColor: token("--color-border", "#30363d"),
        // Keep the whole window in view, also after the page is resized.
        fixLeftEdge: true,
        fixRightEdge: true,
        lockVisibleTimeRangeOnResize: true,
        timeVisible: true,
        secondsVisible: showSeconds,
        tickMarkFormatter: (t: number) => ukClockFromUnix(t, showSeconds),
      },
    });
    const series = chart.addSeries(CandlestickSeries, {
      upColor: up,
      downColor: down,
      wickUpColor: up,
      wickDownColor: down,
      borderVisible: false,
      // The last price means little in a small chart, and its label hides the scale.
      lastValueVisible: height >= 300,
      priceLineVisible: height >= 300,
      priceFormat: { type: "price", precision: 5, minMove: 0.00001 },
    });
    series.setData(bars.map((b) => ({ ...b, time: b.time as UTCTimestamp })));
    const releaseBar = bars.find((b) => b.time >= releaseTime);
    if (releaseBar) {
      createSeriesMarkers(series, [
        {
          time: releaseBar.time as UTCTimestamp,
          position: "aboveBar",
          shape: "arrowDown",
          color: token("--chart-marker", "#58a6ff"),
          text: height >= 300 ? "Release" : "",
        },
      ]);
    }
    if (baseline !== null) {
      series.createPriceLine({
        price: baseline,
        color: token("--chart-baseline", "#9ba3ad"),
        lineStyle: LineStyle.Dotted,
        lineWidth: 1,
        title: "B",
      });
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [bars, releaseTime, baseline, showSeconds, height]);

  return (
    <div
      ref={container}
      className={styles.chart}
      role="img"
      aria-label={label}
      style={{ height }}
    />
  );
}
