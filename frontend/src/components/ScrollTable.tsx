import type { ReactNode } from "react";
import styles from "./ScrollTable.module.css";

/** Lets a wide table scroll sideways on small screens. Focusable, so the keyboard can
 * scroll it too. */
export default function ScrollTable({ label, children }: { label: string; children: ReactNode }) {
  return (
    // A labelled, focusable region is the documented pattern for a scrollable table.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
    <div className={styles.scroll} role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  );
}
