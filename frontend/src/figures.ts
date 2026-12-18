// Economic figures the way calendars print them: 0.3%, 64K, 2.8%.

/** Format a release figure by its stored unit. Payroll changes are in thousands. */
export function formatFigure(value: number | null, unit: string | null): string {
  if (value === null) return "-";
  if (unit === "change") return `${Math.round(value)}K`;
  if (unit?.startsWith("%")) return `${value.toFixed(1)}%`;
  return `${Number(value.toFixed(2))}`;
}

/** A surprise with its sign, in the figure's unit: +0.1%, -36K. */
export function formatSurprise(value: number | null, unit: string | null): string {
  if (value === null) return "-";
  const text = formatFigure(value, unit);
  return value > 0 ? `+${text}` : text;
}
