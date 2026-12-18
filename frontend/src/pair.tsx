// The currency pair shown on every page, and which way round it is shown. Both choices
// are kept in localStorage so they survive a reload. Pairs match backend/src/fxlens/pairs.py.
import { createContext, useContext, useState, type ReactNode } from "react";

export const PAIRS = ["GBP_USD", "EUR_USD"] as const;
export type Pair = (typeof PAIRS)[number];
export const DEFAULT_PAIR: Pair = "GBP_USD";
const STORAGE_KEY = "fxlens.pair";
const FLIP_KEY = "fxlens.flipped";

/** GBP_USD -> GBP/USD */
export function pairLabel(pair: string): string {
  return pair.replace("_", "/");
}

/** The pair the way it is shown: GBP/USD, or USD/GBP when flipped to the USD side. */
export function viewLabel(pair: string, flipped: boolean): string {
  const [base, quote] = pair.split("_");
  return flipped ? `${quote}/${base}` : `${base}/${quote}`;
}

/**
 * What the pip numbers mean. Flipping changes the sign only: sizes stay in pips of the
 * pair as quoted (one GBP/USD pip is not one USD/GBP pip), so the note says so.
 */
export function pipNote(pair: string, flipped: boolean): string {
  const quoted = pairLabel(pair);
  return flipped
    ? `Moves in ${quoted} pips, signs flipped for the ${pair.split("_")[1]} side.`
    : `Moves in pips for ${quoted}.`;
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

function storedFlip(): boolean {
  try {
    return window.localStorage.getItem(FLIP_KEY) === "1";
  } catch {
    return false;
  }
}

function save(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // not saved, but the page still switches
  }
}

interface PairState {
  pair: Pair;
  setPair: (pair: Pair) => void;
  /** Shown from the USD side (USD/GBP): moves change sign and charts show 1 / price. */
  flipped: boolean;
  setFlipped: (flipped: boolean) => void;
}

const PairContext = createContext<PairState>({
  pair: DEFAULT_PAIR,
  setPair: () => {},
  flipped: false,
  setFlipped: () => {},
});

export function PairProvider({ children }: { children: ReactNode }) {
  const [pair, setPairState] = useState<Pair>(storedPair);
  const [flipped, setFlipState] = useState<boolean>(storedFlip);
  const setPair = (next: Pair) => {
    setPairState(next);
    save(STORAGE_KEY, next);
  };
  const setFlipped = (next: boolean) => {
    setFlipState(next);
    save(FLIP_KEY, next ? "1" : "0");
  };
  return (
    <PairContext.Provider value={{ pair, setPair, flipped, setFlipped }}>
      {children}
    </PairContext.Provider>
  );
}

export function usePair(): PairState {
  return useContext(PairContext);
}
