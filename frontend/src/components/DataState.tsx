import type { ReactNode } from "react";
import type { Fetched } from "../useApi";
import styles from "./DataState.module.css";

interface Props<T> {
  result: Fetched<T>;
  what: string; // "events", "headlines": used in the loading and error text
  isEmpty?: (data: T) => boolean;
  empty: ReactNode; // what to say, and what to run, when there is no data
  skeletonRows?: number;
  children: (data: T) => ReactNode;
}

/** The loading, error and empty states of one data view, so every view handles all
 * three the same way. */
export default function DataState<T>({
  result,
  what,
  isEmpty = (d) => Array.isArray(d) && d.length === 0,
  empty,
  skeletonRows = 4,
  children,
}: Props<T>) {
  if (result.state === "loading") {
    return (
      <div className={styles.skeleton} role="status" aria-busy="true">
        <span className="visually-hidden">Loading {what}...</span>
        {Array.from({ length: skeletonRows }, (_, i) => (
          <span key={i} className={styles.bar} aria-hidden="true" />
        ))}
      </div>
    );
  }
  if (result.state === "error") {
    return (
      <div className={styles.error} role="alert">
        <p>
          <strong>Could not load {what}.</strong> {result.message}
        </p>
        <button type="button" className={styles.retry} onClick={result.reload}>
          Try again
        </button>
      </div>
    );
  }
  if (isEmpty(result.data)) {
    return <div className={styles.empty}>{empty}</div>;
  }
  return <>{children(result.data)}</>;
}
