import type { NewsItem as Item } from "../api";
import NewsItem from "./NewsItem";
import styles from "./NewsList.module.css";

export default function NewsList({ items, withDay = false }: { items: Item[]; withDay?: boolean }) {
  return (
    <ul className={styles.list}>
      {items.map((n) => (
        <NewsItem key={n.id} item={n} withDay={withDay} />
      ))}
    </ul>
  );
}
