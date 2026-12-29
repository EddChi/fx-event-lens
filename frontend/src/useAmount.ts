import { useState } from "react";

const KEY = "fxlens.amount";

function stored(): string {
  try {
    return window.localStorage.getItem(KEY) ?? "1000";
  } catch {
    return "1000"; // storage can be blocked
  }
}

/** The amount of the pair's first currency to work out a move on, as typed. Kept in this
 * browser only. */
export function useAmount(): [string, (value: string) => void] {
  const [amount, setAmount] = useState(stored);
  const change = (value: string) => {
    setAmount(value);
    try {
      window.localStorage.setItem(KEY, value);
    } catch {
      // not saved, but the sums still change
    }
  };
  return [amount, change];
}
