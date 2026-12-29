import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Outlook as Data } from "../api";
import { PairProvider } from "../pair";
import Outlook from "./Outlook";

const side = { month: "2026-10-01", inflation: 3.7, jobless: 4.2, pull: 5.4 };
const data: Data = {
  since: "2026-05-06",
  calls: [
    {
      week: "2027-01-27",
      decided_at: "2027-01-27T09:37:00Z",
      view: "dollars",
      us: side,
      uk: { ...side, pull: -0.5 },
      checks: [
        { weeks: 4, due: "2027-02-24", dollar: null, right: null },
        { weeks: 13, due: "2027-04-28", dollar: null, right: null },
      ],
    },
    {
      week: "2026-12-30",
      decided_at: "2026-12-30T09:37:00Z",
      view: "dollars",
      us: side,
      uk: side,
      checks: [
        { weeks: 4, due: "2027-01-27", dollar: -0.0123, right: false },
        { weeks: 13, due: "2027-03-31", dollar: null, right: null },
      ],
    },
  ],
  hit_rates: [
    { weeks: 4, right: 0.55, usual: 0.5, chance: 0.03, live_right: 0, live_of: 1 },
    { weeks: 13, right: 0.6, usual: 0.5, chance: 0.035, live_right: 0, live_of: 0 },
  ],
  history: [
    { start: "2026-05-06", view: "dollars", dollar: null },
    { start: "2022-09-07", view: "pounds", dollar: -0.082 },
  ],
};

function show(body: Data) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(body))),
  );
  render(
    <PairProvider>
      <MemoryRouter>
        <Outlook />
      </MemoryRouter>
    </PairProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Outlook", () => {
  it("shows the newest call, since when and why", async () => {
    show(data);
    expect(await screen.findByText(/US figures call for higher interest rates/)).toBeTruthy();
    expect(screen.getByText(/since 6 May 2026/)).toBeTruthy();
    expect(screen.getByText("−0.5")).toBeTruthy(); // below zero: a number without a bar
  });

  it("keeps the live score apart from the study's", async () => {
    show(data);
    const rates = await screen.findByRole("table", { name: "How often the calls were right" });
    const rows = within(rates).getAllByRole("row");
    expect(rows[1].textContent).toBe("4 weeks55%50%0 of 1");
    expect(rows[2].textContent).toBe("13 weeks60%50%None yet");
  });

  it("marks each call right or wrong once its day has come", async () => {
    show(data);
    const record = await screen.findByRole("region", { name: "Calls stored so far" });
    const rows = within(within(record).getByRole("table")).getAllByRole("row");
    expect(rows[1].textContent).toContain("Due 24 Feb 2027");
    expect(rows[2].textContent).toContain("Wrong dollar −1.2%");
    // Pounds were right when the dollar lost.
    expect(screen.getByText("dollar −8.2%").parentElement?.textContent).toContain("Right");
  });

  it("shows the newest calls and the rest on demand", async () => {
    const calls = Array.from({ length: 10 }, (_, i) => ({
      ...data.calls[0],
      week: `2027-03-${10 + i}`,
    }));
    show({ ...data, calls });
    const record = await screen.findByRole("region", { name: "Calls stored so far" });
    expect(within(record).getAllByRole("row")).toHaveLength(9);
    fireEvent.click(screen.getByRole("button", { name: "Show all 10 calls" }));
    expect(within(record).getAllByRole("row")).toHaveLength(11);
  });

  it("says what to run before the first call", async () => {
    show({ ...data, since: null, calls: [] });
    expect(await screen.findByText("No call yet")).toBeTruthy();
    expect(screen.getByText("fxlens ingest outlook")).toBeTruthy();
    expect(screen.getByText("Every change of mind since 2017")).toBeTruthy();
  });
});
