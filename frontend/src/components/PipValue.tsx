import { formatPips } from "../chartData";

/** A pip move with its sign (+19.3, -44.7). The sign carries the meaning; the colour
 * repeats it. A range has no direction, so it is shown unsigned and uncoloured. */
export default function PipValue({
  value,
  unsigned = false,
}: {
  value: number | null;
  unsigned?: boolean;
}) {
  if (value === null) return <span className="muted">-</span>;
  if (unsigned) return <span>{value.toFixed(1)}</span>;
  const cls = value > 0 ? "up" : value < 0 ? "down" : "";
  return <span className={cls}>{formatPips(value)}</span>;
}
