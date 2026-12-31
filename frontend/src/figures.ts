// Economic figures the way calendars print them: 0.3%, 64K, 7.74M.

/** Round halves away from zero, as the API does for published figures. toFixed alone turns
 * 0.35 into 0.3, because 0.35 is stored as slightly less. */
function round(value: number, digits: number): string {
  const scale = 10 ** digits;
  const size = Math.round(Math.abs(value) * scale + 1e-9) / scale;
  return (value < 0 && size > 0 ? -size : size).toFixed(digits);
}

/** Format a release figure by its stored unit. Payroll changes, job openings
 * and jobless claims are in thousands. */
export function formatFigure(value: number | null, unit: string | null): string {
  if (value === null) return "-";
  if (unit === "change" || unit === "claims") return `${round(value, 0)}K`;
  if (unit === "openings") return `${round(value / 1000, 2)}M`;
  if (unit?.startsWith("%")) return `${round(value, 1)}%`;
  if (unit === "index") return round(value, 1);
  return `${Number(value.toFixed(2))}`;
}

/** A surprise with its sign, in the figure's unit: +0.1%, -36K. */
export function formatSurprise(value: number | null, unit: string | null): string {
  if (value === null) return "-";
  const text = formatFigure(value, unit);
  return value > 0 ? `+${text}` : text;
}

/** How a figure came in against its forecast. Higher is "beat", as calendars say it, also
 * for inflation, where a higher figure is not a better one. For the UK unemployment rate ("%")
 * and jobless claims a higher figure is a weaker economy, so those say above or below. */
export function surpriseWord(value: number, unit: string | null): string {
  if (value === 0) return "In line";
  if (unit === "%" || unit === "claims") return value > 0 ? "Above" : "Below";
  return value > 0 ? "Beat" : "Missed";
}

/** What a move is worth on an amount of the pair's first currency, in dollars: $4.37. */
export function dollars(pips: number, amount: number): string {
  const value = Math.abs(pips * amount) / 10_000;
  return `$${value.toLocaleString("en-GB", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
