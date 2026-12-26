import type { NewsItem } from "../api";
import { useApi } from "../useApi";
import DataState from "./DataState";
import styles from "./Headlines.module.css";
import NewsList from "./NewsList";

/** The latest headlines that mention either currency. On a quiet weekend or holiday the
 * last day can have none, so then it looks back 3 days and says so. */
export default function Headlines({ currencies }: { currencies: [string, string] }) {
  const path = `/api/news?ccy=${currencies.join(",")}`;
  const [first, second] = currencies;
  const today = useApi<NewsItem[]>(`${path}&hours=24&limit=50`);
  const quiet = today.state === "ready" && today.data.length === 0;
  const older = useApi<NewsItem[]>(quiet ? `${path}&hours=72&limit=20` : null);
  return (
    <>
      <p className={`muted ${styles.about}`}>
        Last {quiet ? "3 days" : "24 hours"}, mentioning {first} or {second}.
        {quiet && " None in the last 24 hours."}
      </p>
      <DataState
        result={quiet ? older : today}
        what="headlines"
        skeletonRows={8}
        empty={
          <p>
            No headlines mention {first} or {second} in the last 3 days. New ones arrive with each
            update.
          </p>
        }
      >
        {(data) => <NewsList items={data} withDay={quiet} />}
      </DataState>
    </>
  );
}
