// Wording for backtest and paper trading rules (spec sections 18, 23 and 24).

/** Under this many trades a result says little, whatever its t-score. */
export const FEW_TRADES = 10;

export function isFixed(mode: string): boolean {
  return mode === "buy_usd" || mode === "sell_usd";
}

/** "T-5", "T", "T+1": minutes from the release, as in the rest of the app. */
export function minuteLabel(minutes: number): string {
  if (minutes === 0) return "T";
  return minutes < 0 ? `T${minutes}` : `T+${minutes}`;
}

/** The rule in one sentence, for the Backtest and Paper trading pages. */
export function ruleSentence(
  mode: string,
  entry: number,
  exit: number,
  minMove: number,
  pair: string,
): string {
  const [base] = pair.split("_");
  if (isFixed(mode)) {
    const buy = mode === "buy_usd";
    const when =
      entry === 0
        ? "just before the release"
        : entry < 0
          ? `${-entry} min before the release`
          : `${entry} min after the release`;
    return `${buy ? "Buy" : "Sell"} USD (${buy ? "sell" : "buy"} ${base}/USD) ${when}, whatever happens, and close ${exit} min after the release.`;
  }
  return `${mode === "follow" ? "Trade in the direction" : "Trade against the direction"} of the move ${entry} min after the release, if it is at least ${minMove} pips, and close ${exit} min after the release.`;
}
