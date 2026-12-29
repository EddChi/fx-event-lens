import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventExpect } from "../api";
import { PairProvider } from "../pair";
import Expect from "./Expect";

const payrolls: EventExpect = {
  code: "US_NFP",
  pair: "GBP_USD",
  name: "US non-farm payrolls (NFP)",
  currency: "USD",
  releases: 119,
  since: "2017-01-06T13:30:00Z",
  recent: { releases: 23, typical: 32.4, most: 71.8 },
  all_years: { releases: 119, typical: 28.1, most: 66 },
  shared: 3,
  stands_out: { hits: 104, of: 119, verdict: "holds" },
  up_t60: { hits: 61, of: 119, verdict: "luck" },
  surprises: {
    beats: 60,
    beats_up: 47,
    misses: 52,
    misses_down: 40,
    right_t1: { hits: 87, of: 112, verdict: "holds" },
    right_t60: { hits: 62, of: 112, verdict: "luck" },
    bigger: { larger_from: 1.1, after_smaller: 25.2, after_larger: 39.6, verdict: "holds" },
  },
};

function show(answer: unknown, status = 200) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(answer), { status })),
  );
  render(
    <PairProvider>
      <Expect code="US_NFP" name="US non-farm payrolls (NFP)" />
    </PairProvider>,
  );
}

/** The text of a question's whole row, its verdict included. */
async function row(question: string): Promise<string> {
  return (await screen.findByText(question)).parentElement?.textContent ?? "";
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

describe("Expect", () => {
  it("answers each question with its counts and how far to trust it", async () => {
    show(payrolls);
    const size = await row("How far does it move?");
    expect(screen.getByText(/3 of them came out in the same minute as another event/)).toBeTruthy();
    expect(size).toContain("less than 32 pips");
    expect(size).toContain("no more than 72");
    expect(size).toContain("On £1,000 that is $3.24 and $7.18, for or against you.");
    expect(size).toContain("These are the 23 since 2025. Over all 119 it was 28 pips.");
    expect(await row("Is it the release?")).toMatch(/in 104 of 119 releases\.Holds up$/);
    const first = await row("Which way at first?");
    expect(first).toContain("the dollar rose after 47 of 60 figures above forecast");
    expect(first).toContain("fell after 40 of 52 below it");
    expect(first).toMatch(/Holds up$/);
    const lasts = await row("Does that last?");
    expect(lasts).toContain("55% of the time (62 of 112)");
    expect(lasts).toMatch(/Could be luck$/);
    expect(await row("Bigger surprise, bigger move?")).toContain("40 pips");
    expect(screen.queryByText("Which way?")).toBeNull();
    expect(screen.getByText(/not a signal to trade/)).toBeTruthy();
  });

  it("works out the move on the amount typed, and remembers it", async () => {
    show(payrolls);
    await row("How far does it move?");
    const type = (value: string) =>
      fireEvent.change(screen.getByLabelText("Your amount in £"), { target: { value } });
    type("100000");
    expect(await row("How far does it move?")).toContain("On £100,000 that is $324.00 and $718.00");
    type("");
    expect(await row("How far does it move?")).not.toContain("that is");
    type("2500");
    cleanup();
    show(payrolls);
    expect(await row("How far does it move?")).toContain("On £2,500 that is $8.10");
  });

  it("asks only which way for an event without past forecasts, and says when there are too few", async () => {
    const few = { hits: 9, of: 16, verdict: "few" };
    show({ ...payrolls, releases: 16, surprises: null, up_t60: few, recent: null });
    const way = await row("Which way?");
    expect(way).toContain("The dollar was higher an hour later after 9 of 16 releases.");
    expect(way).toContain("no past forecasts");
    expect(way).toMatch(/Too few releases$/);
    expect(screen.queryByText("Which way at first?")).toBeNull();
    expect(screen.queryByText(/since 2025/)).toBeNull();
  });
});
