// All times come from the API in UTC and are shown in UK time.

const UK = "Europe/London";

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: UK,
  weekday: "short",
  day: "numeric",
  month: "short",
});

const clockFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: UK,
  hour: "2-digit",
  minute: "2-digit",
});

export function ukDay(iso: string): string {
  return dayFormat.format(new Date(iso));
}

export function ukTime(iso: string): string {
  return clockFormat.format(new Date(iso));
}

/** "in 2d 4h", "in 3h 05m", "in 12m", "now" or "12m ago". */
export function countdown(iso: string, now: Date): string {
  const minutes = Math.round((new Date(iso).getTime() - now.getTime()) / 60000);
  if (minutes === 0) return "now";
  if (minutes < 0) return `${formatSpan(-minutes)} ago`;
  return `in ${formatSpan(minutes)}`;
}

function formatSpan(minutes: number): string {
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor((minutes % 1440) / 60);
  const mins = minutes % 60;
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${String(mins).padStart(2, "0")}m`;
  return `${mins}m`;
}
