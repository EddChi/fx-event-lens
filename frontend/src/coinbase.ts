// Coinbase exports in the browser, and pounds as text (spec section 37).

const HISTORY = "Quantity Transacted";
const PRO = "amount/balance unit";
const FILLS = "size unit";

/** The part of an export that the site needs. In a transaction history that is the headings
 * and the rows about USDC, so the account holder's name and the other coins never leave the
 * browser. A Coinbase Pro report keeps its rows, since a trade there is spread over several.
 * Null when it is not a Coinbase export. */
export function trimExport(text: string): string | null {
  const lines = text.split(/\r?\n/);
  const top = lines.findIndex((l) => [HISTORY, PRO, FILLS].some((name) => l.includes(name)));
  if (top < 0) return null;
  const rows = lines.slice(top + 1).filter((l) => l.trim() !== "");
  const kept = lines[top].includes(HISTORY) ? rows.filter((l) => l.includes("USDC")) : rows;
  return [lines[top], ...kept].join("\n");
}

const pounds = new Intl.NumberFormat("en-GB", { style: "currency", currency: "GBP" });

export function formatPounds(value: number): string {
  return pounds.format(value);
}

/** "+£12.34" or "-£5.00". */
export function formatResult(value: number): string {
  const text = pounds.format(value);
  return value >= 0.005 ? `+${text}` : text.replace("-£0.00", "£0.00");
}

export function formatPercent(value: number): string {
  return `${value >= 0.005 ? "+" : ""}${value.toFixed(2).replace("-0.00", "0.00")}%`;
}

/** "40 min", "5 hours", "12 days". */
export function formatHeld(hours: number): string {
  if (hours < 1) return `${Math.round(hours * 60)} min`;
  const [n, unit] = hours < 48 ? [Math.round(hours), "hour"] : [Math.round(hours / 24), "day"];
  return `${n} ${unit}${n === 1 ? "" : "s"}`;
}
