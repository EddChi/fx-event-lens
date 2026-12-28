import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router";
import type { EventHistory } from "../api";
import { formatFigure, formatSurprise } from "../figures";
import { pipNote, usePair } from "../pair";
import { ukDateTime } from "../time";
import { useApi } from "../useApi";
import DataState from "./DataState";
import PastReleasesChart from "./PastReleasesChart";
import PipValue from "./PipValue";
import ScrollTable from "./ScrollTable";
import SurpriseTag from "./SurpriseTag";
import styles from "./PastReleases.module.css";

const SHOWN = 24;

/** The dialog: past releases of one event, figure against forecast and the move after.
 * It goes in body, so it does not inherit the styles of a table cell it is opened from. */
export function PastReleasesDialog({
  code,
  title,
  onClose,
}: {
  code: string;
  title: string;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const { pair, flipped } = usePair();
  const history = useApi<EventHistory>(
    `/api/events/${encodeURIComponent(code)}/history?limit=${SHOWN}&pair=${pair}`,
  );

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    // showModal traps focus and closes on Escape. Test browsers may lack it.
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }, []);

  return createPortal(
    <dialog
      ref={ref}
      className={styles.dialog}
      aria-labelledby="past-releases-title"
      onClose={onClose} // Escape closes a modal dialog and fires this
    >
      <div className={styles.head}>
        <div>
          <h2 id="past-releases-title" className={styles.title}>
            {title}
          </h2>
          <p className="muted small">
            Past releases, newest last on the charts. {pipNote(pair, flipped)}
          </p>
        </div>
        <button type="button" className={styles.close} onClick={onClose} aria-label="Close">
          Close
        </button>
      </div>
      <DataState
        result={history}
        what="past releases"
        skeletonRows={6}
        isEmpty={(d) => d.releases.length === 0}
        empty={<p>No past releases stored for this event yet.</p>}
      >
        {(d) => {
          const unit = d.releases.find((r) => r.unit)?.unit ?? null;
          const hasActuals = d.releases.some((r) => r.actual_published !== null);
          const hasForecasts = d.releases.some((r) => r.forecast !== null);
          return (
            <div className={styles.body}>
              <PastReleasesChart releases={d.releases} pair={pair} flipped={flipped} />
              <ul className={`${styles.notes} muted small`}>
                {!hasActuals && (
                  <li>
                    No actual figures stored for this event. They come from FRED for US data and the
                    ONS for UK data; rate decisions have none yet.
                  </li>
                )}
                <li>
                  {hasForecasts
                    ? "A dash means that no forecast is stored for that release."
                    : "No forecasts yet. They are saved from the weekly calendar from mid-December 2026, so they appear as new releases happen."}
                </li>
                <li>
                  Surprise is actual minus forecast: "Beat" is a higher figure and "Missed" a lower
                  one. Whether higher is good for the currency depends on the event.
                </li>
              </ul>
              <ScrollTable label={`Past releases of ${title}`}>
                <table>
                  <thead>
                    <tr>
                      <th scope="col">Release (UK time)</th>
                      <th scope="col" className="num">
                        Actual
                      </th>
                      <th scope="col" className="num">
                        Forecast
                      </th>
                      <th scope="col" className="num">
                        Surprise
                      </th>
                      <th scope="col" className="num">
                        After 1 min
                      </th>
                      <th scope="col" className="num">
                        After 60 min
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.releases.map((r) => (
                      <tr key={r.occurrence_id}>
                        <th scope="row">
                          <Link to={`/occurrences/${r.occurrence_id}`} onClick={onClose}>
                            {ukDateTime(r.release_at_utc)}
                          </Link>
                        </th>
                        <td className="num">{formatFigure(r.actual_published, unit)}</td>
                        <td className="num">{formatFigure(r.forecast, unit)}</td>
                        <td className="num">
                          <SurpriseTag release={r} /> {formatSurprise(r.surprise, unit)}
                        </td>
                        <td className="num">
                          <PipValue value={r.metrics?.pips_t1 ?? null} />
                        </td>
                        <td className="num">
                          <PipValue value={r.metrics?.pips_t60 ?? null} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </ScrollTable>
              <p className={`${styles.links} small`}>
                <Link to={`/events/${code}`} onClick={onClose}>
                  Full history
                </Link>
                <Link to={`/backtest?pair=${pair}&event=${code}`} onClick={onClose}>
                  Backtest this event
                </Link>
              </p>
            </div>
          );
        }}
      </DataState>
    </dialog>,
    document.body,
  );
}

/** A small "Past releases" button that opens the dialog for one event. */
export default function PastReleasesButton({ code, title }: { code: string; title: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        className={styles.open}
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-label={`Past releases of ${title}`}
      >
        Past releases
      </button>
      {open && <PastReleasesDialog code={code} title={title} onClose={() => setOpen(false)} />}
    </>
  );
}
