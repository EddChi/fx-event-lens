import { useId, type ReactNode } from "react";
import { shortName } from "../nextRelease";
import styles from "./Band.module.css";

/** The full-width midnight band that opens a page: what it is about on the left, the picture
 * on the right (spec section 31). Holds the page's h1. */
export default function Band({
  kicker,
  name,
  picture,
  children,
}: {
  kicker: ReactNode;
  name: string; // "CPI (headline and core)": the brackets are shown smaller
  picture: ReactNode;
  children?: ReactNode;
}) {
  const id = useId();
  const short = shortName(name);
  const detail = name.slice(short.length).trim();
  return (
    <section className={styles.band} aria-labelledby={id}>
      <div>
        <p className={styles.kicker}>{kicker}</p>
        <h1 id={id} className={styles.title}>
          {short}
          {detail && " "}
          {detail && <small>{detail}</small>}
        </h1>
        {children}
      </div>
      <div>{picture}</div>
    </section>
  );
}
