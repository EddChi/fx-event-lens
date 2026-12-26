import type { NewsItem as Item } from "../api";
import { ukDay, ukTime } from "../time";
import SentimentTag from "./SentimentTag";
import styles from "./NewsItem.module.css";

export default function NewsItem({
  item,
  withDay = false,
}: {
  item: Item;
  withDay?: boolean; // for a list longer than a day, where the time alone is not enough
}) {
  return (
    <li className={styles.item}>
      <div className={styles.meta}>
        <time dateTime={item.published_at_utc} className="num">
          {withDay && `${ukDay(item.published_at_utc)}, `}
          {ukTime(item.published_at_utc)}
        </time>
        <span>{item.source}</span>
        <SentimentTag item={item} />
      </div>
      {item.url ? (
        <a href={item.url} target="_blank" rel="noreferrer" className={styles.headline}>
          {item.headline}
          <span className="visually-hidden"> (opens in a new tab)</span>
        </a>
      ) : (
        <span className={styles.headline}>{item.headline}</span>
      )}
    </li>
  );
}
