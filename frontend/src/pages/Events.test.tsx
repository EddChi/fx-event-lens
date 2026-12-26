import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventSummary } from "../api";
import { PairProvider } from "../pair";
import Events from "./Events";

const events: EventSummary[] = [
  { code: "US_CPI", name: "CPI (headline and core)", currency: "USD", impact: "high", releases: 23, last_release_at_utc: "2026-12-10T13:30:00Z", reactions: 23, median_size_t60: 22.4, median_range_60: 46.3 },
  { code: "US_PCE", name: "PCE price index", currency: "USD", impact: "high", releases: 0, last_release_at_utc: null, reactions: 0, median_size_t60: null, median_range_60: null },
]; // prettier-ignore

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Events", () => {
  it("lists events with typical moves and links to history and backtest", async () => {
    const fetchMock = vi.fn<(path: string) => Promise<Response>>(
      async () => new Response(JSON.stringify(events), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    render(
      <PairProvider>
        <MemoryRouter>
          <Events />
        </MemoryRouter>
      </PairProvider>,
    );
    const cpi = (await screen.findByRole("link", { name: "CPI (headline and core)" })).closest(
      "tr",
    )!;
    expect(String(fetchMock.mock.calls[0][0])).toBe("/api/events?pair=GBP_USD");
    expect(within(cpi).getByText("22.4")).toBeTruthy();
    expect(
      within(cpi)
        .getByRole("link", { name: "Backtest CPI (headline and core)" })
        .getAttribute("href"),
    ).toBe("/backtest?pair=GBP_USD&event=US_CPI");
    const pce = screen.getByText("PCE price index").closest("tr")!;
    expect(within(pce).getByText("None yet")).toBeTruthy();
    expect(within(pce).queryByRole("link")).toBeNull();
    // The band names the biggest mover.
    expect(screen.getByText(/the typical move after CPI \(headline and core\)/)).toBeTruthy();
  });
});
