import type { NewsItem } from "../api";
import styles from "./SentimentTag.module.css";

/** "UK, negative": the region and FinBERT's label, as words. Colour only repeats it. */
export default function SentimentTag({ item }: { item: NewsItem }) {
  if (!item.sentiment) return null;
  const text = item.region ? `${item.region}, ${item.sentiment}` : item.sentiment;
  const pct = item.sentiment_score === null ? "" : ` (${Math.round(item.sentiment_score * 100)}%)`;
  return (
    <span
      className={`${styles.tag} ${styles[item.sentiment]}`}
      title={`FinBERT: ${item.sentiment}${pct}. The tone of the headline, not a trade signal.`}
    >
      {text}
    </span>
  );
}
