import { Link } from "react-router";
import type { PastRelease, Window } from "../api";
import { baseline, toBars } from "../chartData";
import { usePair, viewLabel, type Pair } from "../pair";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import CandleChart from "./CandleChart";
import DataState from "./DataState";
import PipValue from "./PipValue";
import SurpriseTag from "./SurpriseTag";
import styles from "./SmallChart.module.css";

/** A small chart of one release, 10 minutes before to 60 after, linking to the full view. */
export default function SmallChart({ release, pair }: { release: PastRelease; pair: Pair }) {
  const win = useApi<Window>(
    `/api/occurrences/${release.occurrence_id}/window?before=10&after=60&gran=M1&pair=${pair}`,
  );
  const when = ukDateTime(release.release_at_utc);
  const { flipped } = usePair();
  return (
    <li className={styles.card}>
      <div className={styles.head}>
        <Link to={`/occurrences/${release.occurrence_id}`} className={styles.link}>
          {when}
        </Link>
        <SurpriseTag release={release} />
        <span className={`small ${styles.move}`}>
          60 min <PipValue value={release.metrics?.pips_t60 ?? null} />
        </span>
      </div>
      <DataState
        result={win}
        what="prices"
        skeletonRows={3}
        isEmpty={(w) => w.candles.length === 0}
        empty={<p className="small">No candles stored.</p>}
      >
        {(w) => (
          <CandleChart
            bars={toBars(w.candles, flipped)}
            releaseTime={Date.parse(w.release_at_utc) / 1000}
            baseline={baseline(w.candles, w.release_at_utc, "M1", flipped)}
            showSeconds={false}
            height={180}
            label={`${viewLabel(pair, flipped)} around the release at ${when} UK time`}
          />
        )}
      </DataState>
    </li>
  );
}
