import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventHistory, PastRelease } from "../api";
import { formatFigure, formatSurprise, surpriseWord } from "../figures";
import { PairProvider } from "../pair";
import PastReleasesButton from "./PastReleases";

function release(id: number, iso: string, actual: number | null, forecast: number | null, t60: number): PastRelease {
  return {
    occurrence_id: id, release_at_utc: iso, actual, actual_published: actual, forecast,
    surprise: actual !== null && forecast !== null ? Math.round((actual - forecast) * 10) / 10 : null,
    previous: null, unit: "% m/m", shared_with: [],
    metrics: { instrument: "GBP_USD", pips_t1: -9.1, pips_t5: null, pips_t15: null, pips_t60: t60,
      max_up_60: null, max_down_60: null, range_60: null, null_reason: null, computed_at: iso },
  };
} // prettier-ignore

const cpi: EventHistory = {
  code: "US_CPI",
  name: "CPI (headline and core)",
  currency: "USD",
  impact: "high",
  release_time_local: "08:30:00",
  release_tz: "America/New_York",
  time_verified: true,
  total: 2,
  oldest_at_utc: "2026-11-10T13:30:00Z",
  has_source: true,
  releases: [
    release(9, "2027-01-13T13:30:00Z", 0.4, 0.3, 25.2),
    release(7, "2026-12-10T13:30:00Z", 0.3, null, -43.7),
  ],
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

function open(body: EventHistory) {
  const fetchMock = vi.fn<(path: string) => Promise<Response>>(
    async () => new Response(JSON.stringify(body), { status: 200 }),
  );
  vi.stubGlobal("fetch", fetchMock);
  render(
    <PairProvider>
      <MemoryRouter>
        <PastReleasesButton code={body.code} title="CPI m/m" />
      </MemoryRouter>
    </PairProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Past releases of CPI m/m" }));
  return fetchMock;
}

describe("formatFigure", () => {
  it("prints figures the way calendars do", () => {
    expect(formatFigure(0.3, "% m/m")).toBe("0.3%");
    expect(formatFigure(64, "change")).toBe("64K");
    expect(formatFigure(4.25, null)).toBe("4.25");
    expect(formatFigure(null, "% m/m")).toBe("-");
    expect(formatSurprise(0.1, "% m/m")).toBe("+0.1%");
    expect(formatSurprise(-36, "change")).toBe("-36K");
    const words = (unit: string) => [0.1, 0, -36].map((v) => surpriseWord(v, unit));
    expect(words("% m/m")).toEqual(["Beat", "In line", "Missed"]);
    // More people out of work is no "beat".
    expect(words("%")).toEqual(["Above", "In line", "Below"]);
    expect(words("claims")).toEqual(["Above", "In line", "Below"]);
  });
});

describe("Past releases", () => {
  it("opens a dialog with actual, forecast, surprise and the move after each release", async () => {
    const fetchMock = open(cpi);
    const dialog = await screen.findByRole("dialog", { name: "CPI m/m" });
    expect(String(fetchMock.mock.calls[0][0])).toBe(
      "/api/events/US_CPI/history?limit=24&pair=GBP_USD",
    );
    const jan = (await within(dialog).findByText(/13 Jan 2027/)).closest("tr")!;
    expect(within(jan).getByText("0.4%")).toBeTruthy();
    expect(within(jan).getByText("0.3%")).toBeTruthy();
    expect(within(jan).getByText(/\+0\.1%/)).toBeTruthy();
    expect(within(jan).getByText("Beat").title).toBe("0.4% against a forecast of 0.3% (+0.1%)");
    expect(within(jan).getByText("+25.2")).toBeTruthy();
    const dec = within(dialog)
      .getByText(/10 Dec 2026/)
      .closest("tr")!;
    expect(within(dec).getByText("-43.7")).toBeTruthy();
    expect(within(dialog).getByRole("img", { name: /Actual against forecast/ })).toBeTruthy();
    expect(within(dialog).getByRole("link", { name: "Full history" }).getAttribute("href")).toBe(
      "/events/US_CPI",
    );

    fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("flips moves for the USD side and says when no actuals or forecasts exist", async () => {
    window.localStorage.setItem("fxlens.flipped", "1");
    const boe = {
      ...cpi,
      code: "UK_BOE",
      releases: cpi.releases.map((r) => ({ ...r, actual: null, actual_published: null, forecast: null, surprise: null, unit: null })),
    }; // prettier-ignore
    open(boe);
    const dialog = await screen.findByRole("dialog");
    const dec = (await within(dialog).findByText(/10 Dec 2026/)).closest("tr")!;
    expect(within(dec).getByText("+43.7")).toBeTruthy(); // a GBP/USD fall, seen from the USD side
    expect(within(dialog).getByText(/No actual figures stored for this event/)).toBeTruthy();
    expect(within(dialog).getByText(/No forecasts yet/)).toBeTruthy();
    expect(within(dialog).queryByRole("img", { name: /Actual/ })).toBeNull();
    expect(
      within(dialog).getByRole("img", { name: "USD/GBP move after 60 min (pips)" }),
    ).toBeTruthy();
  });
});
