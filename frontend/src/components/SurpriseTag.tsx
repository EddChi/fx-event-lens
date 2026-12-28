import type { PastRelease } from "../api";
import { formatFigure, formatSurprise, surpriseWord } from "../figures";
import styles from "./SurpriseTag.module.css";

/** How the figure compares with its forecast, as a word. Never green or red: a figure above forecast
 * is not good news for every currency, and it lifts one side of the pair and not the other. */
export default function SurpriseTag({ release: r }: { release: PastRelease }) {
  if (r.surprise === null) return null;
  return (
    <span
      className={styles.tag}
      title={`${formatFigure(r.actual_published, r.unit)} against a forecast of ${formatFigure(r.forecast, r.unit)} (${formatSurprise(r.surprise, r.unit)})`}
    >
      {surpriseWord(r.surprise, r.unit)}
    </span>
  );
}
