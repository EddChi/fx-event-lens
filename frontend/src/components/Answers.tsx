import type { ReactNode } from "react";
import styles from "./Answers.module.css";

/** A list of questions, each with a short answer. */
export function Answers({ children }: { children: ReactNode }) {
  return <dl className={styles.rows}>{children}</dl>;
}

export function Answer({
  question,
  tag,
  strong = false,
  children,
}: {
  question: string;
  tag?: string; // the answer in a word or two
  strong?: boolean; // a tag that should stand out
  children: ReactNode;
}) {
  return (
    <div className={styles.row}>
      <dt>{question}</dt>
      <dd className={styles.answer}>{children}</dd>
      <dd className={styles.tag}>
        {tag && <span className={strong ? styles.strong : styles.plain}>{tag}</span>}
      </dd>
    </div>
  );
}
