import { formatPips } from "../chartData";
import { usePair } from "../pair";

/** A pip move with its sign (+19.3, -44.7). The sign carries the meaning; the colour
 * repeats it. A range has no direction, so it is shown unsigned and uncoloured.
 *
 * A price move changes sign when the pair is shown from the USD side, so green always
 * means the shown pair went up. A trade result (kind "result") is profit or loss
 * whichever way the pair is shown, so it never changes sign. */
export default function PipValue({
  value,
  unsigned = false,
  kind = "move",
}: {
  value: number | null;
  unsigned?: boolean;
  kind?: "move" | "result";
}) {
  const { flipped } = usePair();
  if (value === null) return <span className="muted">-</span>;
  if (unsigned) return <span>{value.toFixed(1)}</span>;
  const shown = flipped && kind === "move" && value !== 0 ? -value : value;
  const cls = shown > 0 ? "up" : shown < 0 ? "down" : "";
  return <span className={cls}>{formatPips(shown)}</span>;
}
