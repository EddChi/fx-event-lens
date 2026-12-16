import styles from "./ImpactBadge.module.css";

const LEVELS: Record<string, number> = { high: 3, medium: 2, low: 1 };

/** Impact as a word plus 3, 2 or 1 filled bars, so the colour is never the only cue. */
export default function ImpactBadge({ impact }: { impact: string }) {
  const level = impact.toLowerCase();
  const filled = LEVELS[level] ?? 0;
  return (
    <span className={`${styles.badge} ${styles[level] ?? styles.other}`}>
      <span className={styles.bars} aria-hidden="true">
        {[1, 2, 3].map((n) => (
          <span key={n} className={n <= filled ? styles.on : styles.off} />
        ))}
      </span>
      <span className={styles.word}>{impact}</span>
    </span>
  );
}
