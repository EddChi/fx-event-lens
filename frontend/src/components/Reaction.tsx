import type { EventPaths } from "../api";
import { rank, shortName, summarisePaths } from "../nextRelease";
import { usePair, viewLabel } from "../pair";
import { useApi } from "../useApi";
import DataState from "./DataState";
import PathsChart from "./PathsChart";
import styles from "./Reaction.module.css";

const COMPARED = 12;

/** The first hour after an event's past releases, one line each. With `selected`, that
 * release is drawn in white and compared with the latest ones. */
export default function Reaction({
  code,
  name,
  limit = COMPARED,
  selected,
  directionFirst = false,
  named = false,
}: {
  code: string;
  name: string;
  limit?: number;
  selected?: number; // occurrence id
  directionFirst?: boolean; // for a page that already shows the typical move as its figure
  named?: boolean; // for a page whose title is another event
}) {
  const { pair, flipped } = usePair();
  const paths = useApi<EventPaths>(
    `/api/events/${encodeURIComponent(code)}/paths?limit=${selected === undefined ? limit : `24&include=${selected}`}&pair=${pair}`,
  );
  return (
    <DataState
      result={paths}
      what="past moves"
      skeletonRows={6}
      isEmpty={(d) => d.releases.length === 0}
      empty={<p>No prices stored for past releases of this event yet.</p>}
    >
      {(d) => {
        const data =
          selected === undefined
            ? d
            : {
                ...d,
                releases: d.releases.filter((r, i) => i < COMPARED || r.occurrence_id === selected),
              };
        const count = data.releases.length;
        const { end, up, down } = summarisePaths(data.releases);
        const [rose, fell] = flipped ? [down, up] : [up, down];
        const shown = viewLabel(pair, flipped);
        const place = selected === undefined ? null : rank(data.releases, selected);
        return (
          <>
            <h2 className={styles.finding}>
              {place !== null
                ? `A bigger move than ${place.smaller} of the ${place.others} other releases shown`
                : directionFirst
                  ? `${shown} rose after ${rose} and fell after ${fell}`
                  : end === null
                    ? `${shown} in the first hour`
                    : `${named ? `${shortName(name)}, typical move` : "Typical move"} in the first hour: ${end.toFixed(0)} pips`}
            </h2>
            <p className={styles.support}>
              {place !== null && end !== null
                ? `Sizes after 60 minutes, ignoring direction. The typical one is ${end.toFixed(0)} pips. Half of the moves were smaller than the shaded area.`
                : directionFirst
                  ? `The last ${count} releases with prices, one line each. Half of the moves were smaller than the shaded area.`
                  : `Over the last ${count} releases, ${shown} rose after ${rose} and fell after ${fell}. Half of the moves were smaller than the shaded area.`}
            </p>
            <PathsChart
              data={data}
              flipped={flipped}
              selected={selected}
              label={`${shown} in the hour after ${count} releases of ${name}, one line each`}
            />
          </>
        );
      }}
    </DataState>
  );
}
