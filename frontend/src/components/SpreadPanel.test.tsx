import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventSpread } from "../api";
import SpreadPanel from "./SpreadPanel";

const spread: EventSpread = {
  code: "US_CPI",
  pair: "GBP_USD",
  releases: 2,
  normal: 1.2,
  peak: 6.5,
  back_to_normal: 4,
  not_back: 1,
  minutes: [
    { minute: -10, median: 1.2, widest: 1.3, releases: 2 },
    { minute: 0, median: 2, widest: 2.4, releases: 2 },
    { minute: 1, median: 6.5, widest: 9, releases: 2 },
    { minute: 30, median: 1.3, widest: 3, releases: 2 },
  ],
  by_release: [
    { occurrence_id: 7, release_at_utc: "2026-12-10T13:30:00Z", normal: 1.2, at_release: 2, at_1: 9, at_5: 2.1, at_15: 1.3, peak: 9, peak_minute: 1, back_to_normal: 4 },
    { occurrence_id: 6, release_at_utc: "2026-11-13T13:30:00Z", normal: 1.1, at_release: 1.5, at_1: 4, at_5: 3, at_15: 3, peak: 4, peak_minute: 1, back_to_normal: null },
  ],
}; // prettier-ignore

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("SpreadPanel", () => {
  it("summarises the spread and lists each release", async () => {
    const fetchMock = vi.fn<(path: string) => Promise<Response>>(
      async () => new Response(JSON.stringify(spread), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(
      <MemoryRouter>
        <SpreadPanel code="US_CPI" pair="GBP_USD" limit="8" />
      </MemoryRouter>,
    );
    const summary = await screen.findByText(/In the first 15 minutes it typically/);
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      "/api/events/US_CPI/spread?limit=8&pair=GBP_USD",
    );
    expect(summary.textContent).toContain("Usually 1.2 pips");
    expect(summary.textContent).toContain("peaks at 6.5 pips");
    expect(summary.textContent).toContain("back to usual after 4 min");
    expect(summary.textContent).toContain("1 of 2 releases were still wide an hour later.");
    expect(screen.getByRole("img", { name: /Spread in pips by minute/ })).toBeTruthy();

    const dec = screen.getByText(/10 Dec 2026/).closest("tr")!;
    expect(within(dec).getByText("9.0 (T+1)")).toBeTruthy();
    expect(within(dec).getByText("4 min")).toBeTruthy();
    const nov = screen.getByText(/13 Nov 2026/).closest("tr")!;
    expect(within(nov).getByText("not by T+60")).toBeTruthy();
  });

  it("says when no bid and ask prices are stored", async () => {
    const empty = { ...spread, releases: 0, minutes: [], by_release: [] };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(empty), { status: 200 })),
    );
    render(
      <MemoryRouter>
        <SpreadPanel code="US_CPI" pair="GBP_USD" limit="8" />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/No bid and ask prices stored/)).toBeTruthy();
  });
});
