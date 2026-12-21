import { describe, expect, it } from "vitest";
import { isFixed, minuteLabel, ruleSentence } from "./rules";

describe("rule wording", () => {
  it("labels entry minutes", () => {
    expect(minuteLabel(-5)).toBe("T-5");
    expect(minuteLabel(0)).toBe("T");
    expect(minuteLabel(2)).toBe("T+2");
  });

  it("knows the fixed-direction modes", () => {
    expect(isFixed("buy_usd")).toBe(true);
    expect(isFixed("sell_usd")).toBe(true);
    expect(isFixed("fade")).toBe(false);
  });

  it("says what a rule does", () => {
    expect(ruleSentence("sell_usd", 0, 30, 0, "EUR_USD")).toBe(
      "Sell USD (buy EUR/USD) just before the release, whatever happens, and close 30 min after the release.",
    );
    expect(ruleSentence("follow", 2, 15, 5, "GBP_USD")).toBe(
      "Trade in the direction of the move 2 min after the release, if it is at least 5 pips, and close 15 min after the release.",
    );
  });
});
