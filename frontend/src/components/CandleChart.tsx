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

interface Props {
  bars: Bar[];
  releaseTime: number; // Unix seconds
  baseline: number | null;
  showSeconds: boolean;
  height?: number;
}

/** Candlestick chart in UK time with a release marker and a baseline line.
 * TradingView attribution is shown on the chart by the attributionLogo option. */
export default function CandleChart({
  bars,
  releaseTime,
  baseline,
  showSeconds,
  height = 420,
}: Props) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = container.current;
    if (!el) return;
    const chart = createChart(el, {
      height,
      autoSize: true,
      layout: { attributionLogo: true },
      localization: {
        timeFormatter: (t: number) => ukClockFromUnix(t, showSeconds),
        priceFormatter: (p: number) => p.toFixed(5),
      },
      timeScale: {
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
      upColor: "#1a7f37",
      downColor: "#cf222e",
      wickUpColor: "#1a7f37",
      wickDownColor: "#cf222e",
      borderVisible: false,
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
          color: "#0969da",
          text: height >= 300 ? "Release" : "",
        },
      ]);
    }
    if (baseline !== null) {
      series.createPriceLine({
        price: baseline,
        color: "#59636e",
        lineStyle: LineStyle.Dotted,
        lineWidth: 1,
        title: "B",
      });
    }
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [bars, releaseTime, baseline, showSeconds, height]);

  return <div ref={container} className="chart" />;
}
