// The currency pair shown on every page. The choice is kept in localStorage so it
// survives a reload. Pairs match backend/src/fxlens/pairs.py.
import { createContext, useContext, useState, type ReactNode } from "react";

export const PAIRS = ["GBP_USD", "EUR_USD"] as const;
export type Pair = (typeof PAIRS)[number];
export const DEFAULT_PAIR: Pair = "GBP_USD";
const STORAGE_KEY = "fxlens.pair";

/** GBP_USD -> GBP/USD */
export function pairLabel(pair: string): string {
  return pair.replace("_", "/");
}

/** True if the pair follows events in this currency (EUR/USD has no GBP events). */
export function pairFollows(pair: Pair, currency: string): boolean {
  return pair.split("_").includes(currency);
}

function isPair(value: string | null): value is Pair {
  return value !== null && (PAIRS as readonly string[]).includes(value);
}

function storedPair(): Pair {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return isPair(value) ? value : DEFAULT_PAIR;
  } catch {
    return DEFAULT_PAIR; // storage can be blocked; fall back to the default
  }
}

interface PairState {
  pair: Pair;
  setPair: (pair: Pair) => void;
}

const PairContext = createContext<PairState>({ pair: DEFAULT_PAIR, setPair: () => {} });

export function PairProvider({ children }: { children: ReactNode }) {
  const [pair, setState] = useState<Pair>(storedPair);
  const setPair = (next: Pair) => {
    setState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch {
      // not saved, but the page still switches
    }
  };
  return <PairContext.Provider value={{ pair, setPair }}>{children}</PairContext.Provider>;
}

export function usePair(): PairState {
  return useContext(PairContext);
}

/** The header switch. */
export function PairSwitch() {
  const { pair, setPair } = usePair();
  return (
    <div className="toggle pair-switch" role="group" aria-label="Currency pair">
      {PAIRS.map((p) => (
        <button
          key={p}
          type="button"
          className={p === pair ? "active" : ""}
          aria-pressed={p === pair}
          onClick={() => setPair(p)}
        >
          {pairLabel(p)}
        </button>
      ))}
    </div>
  );
}
