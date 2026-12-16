import { useId, type ReactNode } from "react";
import styles from "./Panel.module.css";

interface Props {
  title: ReactNode;
  level?: 1 | 2;
  description?: ReactNode;
  actions?: ReactNode; // controls shown next to the title
  children: ReactNode;
  as?: "section" | "aside";
  className?: string;
}

/** A titled block of the page. The heading labels the region for screen readers. */
export default function Panel({
  title,
  level = 2,
  description,
  actions,
  children,
  as: Tag = "section",
  className = "",
}: Props) {
  const id = useId();
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <Tag className={`${styles.panel} ${className}`} aria-labelledby={id}>
      <div className={styles.head}>
        <div className={styles.titles}>
          <Heading id={id} className={styles.title}>
            {title}
          </Heading>
          {description && <p className={styles.description}>{description}</p>}
        </div>
        {actions && <div className={styles.actions}>{actions}</div>}
      </div>
      {children}
    </Tag>
  );
}
