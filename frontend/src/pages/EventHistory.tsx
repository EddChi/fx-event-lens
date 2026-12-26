import { useState } from "react";
import { Link, useParams } from "react-router";
import type { EventHistory as History } from "../api";
import Band from "../components/Band";
import table from "../components/BandTable.module.css";
import BigFigure from "../components/BigFigure";
import DataState from "../components/DataState";
import FollowThroughTable from "../components/FollowThroughTable";
import OutsidePair from "../components/OutsidePair";
import Panel from "../components/Panel";
import Reaction from "../components/Reaction";
import ReleaseTable from "../components/ReleaseTable";
import SegmentedControl from "../components/SegmentedControl";
import SmallChart from "../components/SmallChart";
import SpreadPanel from "../components/SpreadPanel";
import SummaryTable from "../components/SummaryTable";
import { shortName } from "../nextRelease";
import { pairFollows, pipNote, usePair } from "../pair";
import { FIRST_MOVE_MINUTES, type FirstMoveMinutes, summarise, typicalMove } from "../stats";
import { ukDay } from "../time";
import { usePageTitle } from "../usePageTitle";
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
  usePageTitle(`${shortName(h?.name ?? code)} history`);
  const outside = h !== null && !pairFollows(pair, h.currency);

  const ready = h !== null && h.releases.length > 0 && !outside;
  const computed = ready && h.releases.some((r) => r.metrics);
  const latest = ready ? h.releases[0] : null;
  const typical = ready ? typicalMove(h.releases) : null;
  const range = ready ? summarise(h.releases, "range_60").median : null;

  return (
    <>
      <Band
        kicker={h ? `${h.currency}, ${h.impact} impact` : "Event history"}
        name={h?.name ?? code}
        picture={
          ready ? (
            <Reaction code={code} name={h.name} limit={Number(limit)} directionFirst />
          ) : (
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
              {() => <OutsidePair pair={pair} />}
            </DataState>
          )
        }
      >
        {typical !== null && (
          <BigFigure value={typical.toFixed(1)}>
            pips, the typical move after 60 minutes over the releases shown
          </BigFigure>
        )}
        <div className={styles.size}>
          <SegmentedControl
            label="Releases shown"
            options={SIZES}
            value={limit}
            onChange={setLimit}
            format={(n) => `Last ${n}`}
          />
        </div>
        {h && (
          <table className={table.figures}>
            <caption className="visually-hidden">About this event</caption>
            <tbody>
              <tr>
                <th scope="row">Usual time</th>
                <td className="num">
                  {h.release_time_local.slice(0, 5)} in{" "}
                  {h.release_tz.split("/")[1].replace("_", " ")}
                </td>
              </tr>
              {range !== null && (
                <tr>
                  <th scope="row">Typical range in the first hour</th>
                  <td className="num">{range.toFixed(0)} pips</td>
                </tr>
              )}
              {latest && (
                <tr>
                  <th scope="row">Latest release</th>
                  <td className="num">
                    <Link to={`/occurrences/${latest.occurrence_id}`}>
                      {ukDay(latest.release_at_utc)}
                    </Link>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
        {ready && (
          <p className={styles.links}>
            <Link to={`/backtest?pair=${pair}&event=${code}`}>Backtest this event</Link>
          </p>
        )}
      </Band>
      {ready && (
        <div className={styles.layout}>
          <Panel title="Summary" description={pipNote(pair, flipped)}>
            {computed ? (
              <SummaryTable releases={h.releases} />
            ) : (
              <p className="muted">
                No reactions computed yet. Run <code>fxlens update</code>.
              </p>
            )}
          </Panel>
          {computed && (
            <Panel
              title="Did the first move hold?"
              actions={
                <SegmentedControl
                  label="First move measured at"
                  options={FIRST_MOVE_MINUTES}
                  value={firstMove}
                  onChange={setFirstMove}
                  format={(n) => `First move at ${n} min`}
                />
              }
            >
              <FollowThroughTable releases={h.releases} firstMove={firstMove} />
            </Panel>
          )}
          <Panel title="Releases">
            <ReleaseTable releases={h.releases} firstMove={firstMove} />
          </Panel>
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
          <SpreadPanel code={code} pair={pair} limit={limit} />
        </div>
      )}
    </>
  );
}
