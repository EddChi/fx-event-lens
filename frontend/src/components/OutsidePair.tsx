import { pairLabel, type Pair } from "../pair";

/** Shown instead of empty tables when an event is outside the chosen pair. */
export default function OutsidePair({ pair }: { pair: Pair }) {
  return (
    <p>
      {pairLabel(pair)} only follows {pair.split("_").join(" and ")} events. Switch to GBP/USD at
      the top to see this one.
    </p>
  );
}
