import { PAIRS, pairLabel, usePair } from "../pair";
import SegmentedControl from "./SegmentedControl";

/** GBP/USD or EUR/USD, for every page. */
export default function PairSwitch() {
  const { pair, setPair } = usePair();
  return (
    <SegmentedControl
      label="Currency pair"
      options={PAIRS}
      value={pair}
      onChange={setPair}
      format={pairLabel}
      tone="header"
    />
  );
}
