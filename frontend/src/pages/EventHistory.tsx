import { useState } from "react";
import { useParams } from "react-router";
import type { EventHistory as History } from "../api";
import DataState from "../components/DataState";
import FollowThroughTable from "../components/FollowThroughTable";
import OutsidePair from "../components/OutsidePair";
import Panel from "../components/Panel";
import ReleaseTable from "../components/ReleaseTable";
import SegmentedControl from "../components/SegmentedControl";
import SmallChart from "../components/SmallChart";
import SpreadPanel from "../components/SpreadPanel";
import SummaryTable from "../components/SummaryTable";
import { pairFollows, pipNote, usePair } from "../pair";
import { FIRST_MOVE_MINUTES, type FirstMoveMinutes } from "../stats";
import { useApi } from "../useApi";
import styles from "./EventHistory.module.css";

const SIZES = ["8", "16", "24"] as const;
type Size = (typeof SIZES)[number];

export default function EventHistory() {
  const { code = "" } = useParams();
  const [limit, setLimit] = useState<Size>("8");
  const [firstMove, setFirstMove] = useState<FirstMoveMinutes>("1");
  const { pair, flipped } = usePair();
  const history = useApi<History>(
    `/api/events/${encodeURIComponent(code)}/history?limit=${limit}&pair=${pair}`,
  );
  const h = history.state === "ready" ? history.data : null;
  const outside = h !== null && !pairFollows(pair, h.currency);

  return (
    <div className={styles.layout}>
      <Panel
        title={h?.name ?? code}
        level={1}
        description={
          h &&
          `${h.currency}, usually ${h.release_time_local.slice(0, 5)} ${h.release_tz}. ${pipNote(pair, flipped)}`
        }
        actions={
          <SegmentedControl
            label="Releases shown"
            options={SIZES}
            value={limit}
            onChange={setLimit}
            format={(n) => `Last ${n}`}
          />
        }
      >
        <DataState
          result={history}
          what="the event history"
          skeletonRows={8}
          isEmpty={(d) => d.releases.length === 0}
          empty={
            <p>
              No past releases stored yet. Run <code>fxlens update</code>.
            </p>
          }
        >
          {(d) =>
            outside ? (
              <OutsidePair pair={pair} />
            ) : (
              <div className={styles.sections}>
                <section aria-labelledby="summary">
                  <h2 id="summary" className={styles.h2}>
                    Summary
                  </h2>
                  {d.releases.some((r) => r.metrics) ? (
                    <SummaryTable releases={d.releases} />
                  ) : (
                    <p className="muted">
                      No reactions computed yet. Run <code>fxlens update</code>.
                    </p>
                  )}
                </section>
                {d.releases.some((r) => r.metrics) && (
                  <section aria-labelledby="follow-through">
                    <div className={styles.sectionHead}>
                      <h2 id="follow-through" className={styles.h2}>
                        Did the first move hold?
                      </h2>
                      <SegmentedControl
                        label="First move measured at"
                        options={FIRST_MOVE_MINUTES}
                        value={firstMove}
                        onChange={setFirstMove}
                        format={(n) => `First move at ${n} min`}
                      />
                    </div>
                    <FollowThroughTable releases={d.releases} firstMove={firstMove} />
                  </section>
                )}
                <section aria-labelledby="releases">
                  <h2 id="releases" className={styles.h2}>
                    Releases
                  </h2>
                  <ReleaseTable releases={d.releases} firstMove={firstMove} />
                </section>
              </div>
            )
          }
        </DataState>
      </Panel>
      {h && h.releases.length > 0 && !outside && (
        <SpreadPanel code={code} pair={pair} limit={limit} />
      )}
      {h && h.releases.length > 0 && !outside && (
        <Panel
          title="Price around each release"
          description="M1 candles from 10 minutes before to 60 minutes after. Open one for the full chart."
        >
          <ul className={styles.multiples}>
            {h.releases.map((r) => (
              <SmallChart key={r.occurrence_id} release={r} pair={pair} />
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}
