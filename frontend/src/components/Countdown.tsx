import { countdown } from "../time";

/** "in 3h 05m" as a <time> element, so the exact moment is in the markup. */
export default function Countdown({ iso, now }: { iso: string; now: Date }) {
  return <time dateTime={iso}>{countdown(iso, now)}</time>;
}
