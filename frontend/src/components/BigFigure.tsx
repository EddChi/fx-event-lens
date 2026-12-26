import type { ReactNode } from "react";
import styles from "./BigFigure.module.css";

/** The one figure a page is about, large in the midnight band, with what it means below. */
export default function BigFigure({ value, children }: { value: string; children: ReactNode }) {
  return (
    <p className={styles.figure}>
      <strong>{value}</strong>
      <span>{children}</span>
    </p>
  );
}
