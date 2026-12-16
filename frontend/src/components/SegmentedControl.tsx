import styles from "./SegmentedControl.module.css";

interface Props<T extends string> {
  label: string; // read by screen readers, e.g. "Currency pair"
  options: readonly T[];
  value: T;
  onChange: (value: T) => void;
  format?: (value: T) => string;
  tone?: "default" | "header";
}

/** A row of toggle buttons where exactly one is selected. */
export default function SegmentedControl<T extends string>({
  label,
  options,
  value,
  onChange,
  format = (v) => v,
  tone = "default",
}: Props<T>) {
  return (
    <div
      className={tone === "header" ? `${styles.group} ${styles.header}` : styles.group}
      role="group"
      aria-label={label}
    >
      {options.map((option) => (
        <button
          key={option}
          type="button"
          className={styles.option}
          aria-pressed={option === value}
          onClick={() => onChange(option)}
        >
          {format(option)}
        </button>
      ))}
    </div>
  );
}
