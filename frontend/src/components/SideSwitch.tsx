import { usePair } from "../pair";
import SegmentedControl from "./SegmentedControl";

const SIDES = ["base", "quote"] as const;

/** Which side of the pair the moves are shown from. "USD side" shows USD/GBP: a fall in
 * GBP/USD shows as a rise, in green, which suits holding dollars (or USDC) against pounds. */
export default function SideSwitch() {
  const { pair, flipped, setFlipped } = usePair();
  const [base, quote] = pair.split("_");
  return (
    <SegmentedControl
      label="Show moves from the side of"
      options={SIDES}
      value={flipped ? "quote" : "base"}
      onChange={(side) => setFlipped(side === "quote")}
      format={(side) => `${side === "base" ? base : quote} side`}
      tone="header"
    />
  );
}
