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

const yearFormat = new Intl.DateTimeFormat("en-GB", { timeZone: UK, year: "numeric" });

const secondsFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: UK,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

/** "Thu 10 Dec 2026, 13:30" in UK time. */
export function ukDateTime(iso: string): string {
  // Built from parts, because Intl puts a comma after the weekday when a year is added.
  return `${ukDay(iso)} ${yearFormat.format(new Date(iso))}, ${ukTime(iso)}`;
}

/** Chart axis labels from Unix seconds, in UK time. */
export function ukClockFromUnix(seconds: number, withSeconds = false): string {
  return (withSeconds ? secondsFormat : clockFormat).format(new Date(seconds * 1000));
}

const dateFormat = new Intl.DateTimeFormat("en-CA", { timeZone: UK }); // 2026-12-17

/** "Today", "Tomorrow" or "In 3 days", counting UK calendar days. */
export function relativeDay(iso: string, now: Date): string {
  const day = (d: Date) => Date.parse(dateFormat.format(d));
  const days = Math.round((day(new Date(iso)) - day(now)) / 86_400_000);
  if (days === 0) return "Today";
  if (days === 1) return "Tomorrow";
  return days > 0 ? `In ${days} days` : "Earlier";
}

/** The time left as parts to show large: days, hours and minutes, or hours, minutes and
 * seconds on the last day. All zero once the moment has passed. */
export function timeLeft(iso: string, now: Date): [number, string][] {
  const seconds = Math.max(0, Math.ceil((Date.parse(iso) - now.getTime()) / 1000));
  const days = Math.floor(seconds / 86_400);
  const hours = Math.floor((seconds % 86_400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days > 0) {
    return [
      [days, "d"],
      [hours, "h"],
      [minutes, "m"],
    ];
  }
  return [
    [hours, "h"],
    [minutes, "m"],
    [seconds % 60, "s"],
  ];
}
